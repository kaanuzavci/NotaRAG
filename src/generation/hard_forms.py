"""Zor biçimler. Hepsinde soruyu, maddeleri, doğruluk değerlerini ve şıkları KOD kurar; model yalnızca adlandırır ya da
notta sırası yazılı dizileri bulur (anahtar hatası olmaz, şık tekrarı olmaz):

  - değişim yönü ("combo_direction"): zincir programının (chain_model) bir durumunda parametrelerden birini değiştirip
    programı yeniden çalıştırır; "aşağıdaki değişikliklerden hangileri ayrı ayrı yapıldığında X artar?" Etkinin yönü
    SAMPLES ayrı durumda aynı olmalı (yuvarlama ya da sınır durumu tesadüfü maddeye giremez).
  - gereklilik ("combo_need"): bir ara sonucun hangi parametrelere bağlı olduğunu aynı denemeyle bulur; "X hesaplanırken
    aşağıdakilerden hangileri kullanılır?" (en az biri gereksiz).
  - sıralama ("ordering"): notta sırası yazılı 4-6 adımlı diziler (PROMPTS §2x, not başına bir çağrı); adımlar K-L-M-N-P
    harfleriyle karışık verilir, şıklar dizilişler. Şık kuralı öncüllülerdeki gibi: hiçbir konumda doğru öğe dört şıkta
    birden yok, doğru şık şıkların "ortası" ya da konum konum çoğunluk oyu değil (kurnazlıkla bulunmaz).

İlk ikisinin şıkları combo.combo_options ile (her madde şıklara dengeli dağılır; bir maddeyi bilen şıkları kolayca
eleyemez). Parametre ve ara sonuç adları PROMPTS §2y (program başına bir çağrı). Doğrulama öbür öncüllüler gibi
(pattern "combo_…" → verify_mcq öncül öncül).
"""

from __future__ import annotations

import ast
import builtins
import itertools
import json
import random
import re

from src import config
from src import review_store as rs
from src.generation import combo as CB
from src.generation import item_model as IM
from src.generation.schema import Question
from src.llm.router import call, parse_json
from src.prompts import load_prompt
from src.verification.checks import check, locate_evidence

DIR = config.DATA_DIR / "hard_forms"
SAMPLES = 8        # etkinin yönü bu kadar ayrı durumda aynı olmalı
ITEMS = 5          # maddeli sorularda madde sayısı (yetmezse 4)
SEQ_MAX = 8        # not başına istenen en çok dizi
LETTERS_ORDER = ["K", "L", "M", "N", "P"]  # ÖSYM'nin sıralama harfleri; I-V öncül çözümleyicisine karışmasın
# Değişikliğin sözlü biçimi; kod uygulanışı _apply'da
CHANGE_TR = {"up": "iki katına çıkarılırsa", "down": "yarıya indirilirse", "inc": "bir artırılırsa",
             "dec": "bir azaltılırsa"}
SIGN_TR = {1: "artar", -1: "azalır", 0: "değişmez"}
TRAPS = 2          # değişim yönü sorusunda en az bu kadar "başka adımı değiştirir, sorulanı değil" maddesi (2. tur)
ORDER_MIN = 2      # sıralamada her konumun doğru öğesi en az bu kadar şıkta (2. tur; 1: eski kural)


# ---------------------------------------------------------------- program çalıştırma (ayrı süreçte, kısıtlı)

def _apply(v, kind: str):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if kind == "up":
        return v * 2
    if kind == "down":
        return v // 2 if isinstance(v, int) and v % 2 == 0 else v / 2
    if kind == "inc":
        return v + 1
    if kind == "dec":
        return v - 1 if v - 1 >= 1 else None
    return None


def _effects_worker(payload: dict) -> dict:
    """Programı kısıtlı ad alanında çalıştırır: SAMPLES geçerli durum, her durumda adım sonuçları ve her değişiklikte
    adım adım etkinin işareti → {"cases": [{p, scenario}], "signs": {değişiklik: [[işaretler] adım başına]}}.
    İşaret: +1 / -1 / 0; sayı olmayan sonuçta eşitse 0, değilse "x" (yön yok)."""
    safe = {name: getattr(builtins, name) for name in IM.FUNCS}
    ns = {"__builtins__": safe}
    try:
        exec(compile(ast.parse(payload["code"]), "<zor biçim>", "exec"), ns)  # noqa: S102 — validate() sonrası
    except Exception as e:  # noqa: BLE001
        return {"error": f"program yüklenemedi: {type(e).__name__}"}
    steps = [ns[f"step_{k}"] for k in (1, 2, 3) if callable(ns.get(f"step_{k}"))]
    valid, given = ns.get("valid"), ns.get("given")
    rnd = random.Random(payload["seed"])

    def run(p: dict) -> list | None:
        try:
            out = [steps[0](dict(p))]
            for f in steps[1:]:
                out.append(f(dict(p), out[-1]))
            return out
        except Exception:  # noqa: BLE001
            return None

    def sign(a, b):
        if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            return 0 if a == b else "x"
        d = b - a
        return 0 if abs(d) <= 1e-9 * max(1.0, abs(a)) else (1 if d > 0 else -1)

    cases, seen = [], set()
    for _ in range(IM.TRIES):
        if len(cases) >= SAMPLES:
            break
        try:
            p = IM._sample(payload["params"], rnd)
        except Exception as e:  # noqa: BLE001
            return {"error": f"parametreler: {e}"}
        key = json.dumps(p, sort_keys=True, ensure_ascii=False)
        if key in seen:
            continue
        seen.add(key)
        try:
            if valid and not valid(dict(p)):
                continue
        except Exception:  # noqa: BLE001
            continue
        rs_ = run(p)
        if rs_ is None:
            continue
        try:
            shown = {**p, **(given(dict(p)) if given else {})}
        except Exception:  # noqa: BLE001
            continue
        cases.append((p, rs_, IM.render(payload["stem"], shown, payload["language"])))
    if len(cases) < SAMPLES:
        return {"error": f"yalnızca {len(cases)} geçerli durum"}
    signs = {}
    for name, kind in payload["changes"]:
        per_case = []
        for p, rs_, _ in cases:
            v = _apply(p.get(name), kind)
            if v is None:
                per_case = None
                break
            out = run({**p, name: v})
            if out is None:
                per_case = None
                break
            per_case.append([sign(a, b) for a, b in zip(rs_, out)])
        if per_case:
            signs[f"{name}|{kind}"] = [sorted({c[k] for c in per_case}, key=str) for k in range(len(steps))]
    return {"cases": [{"p": p, "scenario": sc} for p, _, sc in cases], "signs": signs, "steps": len(steps)}


def effects(model: dict, seed: str, language: str = "tr") -> dict:
    """Programın değişiklik etkileri (chain_model'in süreç havuzunda, zaman aşımıyla)."""
    import multiprocessing as mp

    from src.generation import chain_model as CM
    problem = IM.validate(model.get("code"), CM.NEED)
    if problem or not isinstance(model.get("params"), dict):
        return {"error": f"program kullanılamaz: {problem or 'params yok'}"}
    changes = []
    for name, spec in model["params"].items():
        vals = (spec.get("choices") if isinstance(spec, dict) else None) or [
            spec.get(k) for k in ("min", "max") if isinstance(spec, dict) and spec.get(k) is not None]
        if not vals or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            continue
        changes += [(name, "up"), (name, "down")]
        if all(isinstance(v, int) for v in vals) and max(vals) <= 12:  # sayaç (bağlantı, adım, paket sayısı)
            changes += [(name, "inc"), (name, "dec")]
    payload = {"code": model["code"], "params": model["params"], "stem": model.get("stem") or "",
               "language": language, "seed": seed, "changes": changes}
    try:
        return CM._get_pool().apply_async(_effects_worker, (payload,)).get(IM.TIMEOUT)
    except mp.TimeoutError:
        CM._pool.terminate()
        CM._pool = None
        return {"error": f"program {IM.TIMEOUT} sn içinde bitmedi"}


# ---------------------------------------------------------------- adlar (program başına bir çağrı, PROMPTS §2y)

def names(doc: str, rec: dict, language: str = "tr", role: str = "generate_batch") -> dict | None:
    """Programın parametre ve adım sonucu adları {params: {ad_kodda: ad}, steps: [...], meaningful: [...]};
    data/hard_forms/<belge>_adlar_<dil>.json'da program kimliğine göre saklanır."""
    path = DIR / f"{doc}_adlar_{language}.json"
    store = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if rec["mid"] in store:
        return store[rec["mid"]]
    m = rec["model"]
    prompt = (load_prompt("2y").replace("{output_language}", IM.LANG_NAMES.get(language, language))
              .replace("{stem}", m.get("stem") or "").replace("{code}", m.get("code") or ""))
    try:
        out = parse_json(call(role, prompt, json_mode=True, max_tokens=2000, temperature=0.0).text) or {}
    except (json.JSONDecodeError, ValueError, TypeError):
        return None
    pn, sn = out.get("params") or {}, out.get("steps") or []
    if not isinstance(pn, dict) or not all(isinstance(pn.get(k), str) and pn[k].strip() for k in m["params"]):
        return None
    mean = out.get("meaningful") or [True] * len(sn)
    res = {"params": {k: pn[k].strip() for k in m["params"]}, "steps": [str(s).strip() for s in sn],
           "meaningful": [bool(x) for x in mean]}
    store[rec["mid"]] = res
    DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


# ---------------------------------------------------------------- değişim yönü ve gereklilik

def _scenario(text: str | None) -> str | None:
    """Program kökünden soru cümlesini atar (son "?"lı cümleler): durum anlatımı kalır."""
    if not text:
        return None
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    while parts and parts[-1].rstrip().endswith("?"):
        parts.pop()
    return " ".join(parts).strip() or None


def _evidence(rec: dict, doc_chunks: list[dict]) -> list[tuple[str, str]]:
    out = []
    for qt in rec["model"].get("evidence_quotes") or []:
        kind, c = locate_evidence(str(qt), doc_chunks)
        if kind:
            out.append((str(qt), c["id"]))
    return out


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _single(signs: list) -> int | None:
    """Bütün durumlarda aynı yön mü? (+1 / -1 / 0) değilse None."""
    return signs[0] if len(signs) == 1 and signs[0] in (1, -1, 0) else None


def direction_question(rec: dict, nm: dict, eff: dict, k: int, rnd: random.Random, chunks: dict[str, dict],
                       doc_chunks: list[dict], want: int = 1) -> dict | None:
    """k. adım sonucu için "hangileri ayrı ayrı yapıldığında … artar (want=1) / azalır (-1)?" sorusu."""
    target = nm["steps"][k] if k < len(nm["steps"]) else None
    if not target or not eff.get("cases"):
        return None
    by_param: dict[str, list[tuple[str, int]]] = {}
    elsewhere: set[str] = set()  # başka bir adımı değiştiren nicelikler
    for key, per_step in eff["signs"].items():
        name, kind = key.split("|")
        if any(j != k and any(x not in (0, "x") for x in signs) for j, signs in enumerate(per_step)):
            elsewhere.add(name)
        s = _single(per_step[k])
        if s is None:
            continue
        by_param.setdefault(name, []).append((kind, s))
    # parametre başına bir değişiklik (öğrenci aynı nicelik için iki zıt maddeyi birbirinden çıkarmasın)
    cands = []
    for name, opts in by_param.items():
        rnd.shuffle(opts)
        cands.append((name, *opts[0]))
    if len(cands) < 4:
        return None
    rnd.shuffle(cands)
    picks = []
    if TRAPS:
        # 2. tur: en az TRAPS "değişmez" tuzağı (nicelik zincirin başka adımını değiştiriyor, sorulanı değil). 1. tur
        # okumasında zor bulunan 3 sorunun üçü de böyleydi (darboğaz, yükleme / indirme, ek yük).
        traps = [c for c in cands if c[2] == 0 and c[0] in elsewhere]
        if len(traps) < TRAPS:
            return None
        picks += traps[:TRAPS]
    # her yönden birer madde (artar / değişmez / azalır): "değişmez" maddesi notu bilmeyeni en çok yanıltır
    for want_sign in (want, 0, -want):
        x = next((c for c in cands if c[2] == want_sign and c not in picks), None)
        if x and (want_sign != 0 or not TRAPS):
            picks.append(x)
    picks += [c for c in cands if c not in picks][: ITEMS - len(picks)]
    picks = picks[:ITEMS]
    rnd.shuffle(picks)
    truth = [s == want for _, _, s in picks]
    if not 1 <= sum(truth) <= len(truth) - 1:
        return None
    quotes = _evidence(rec, doc_chunks)
    if not quotes:
        return None
    case = eff["cases"][0]
    scen = _scenario(case["scenario"])
    if not scen:
        return None
    items = [f"{_cap(nm['params'][n])} {CHANGE_TR[kind]}" for n, kind, _ in picks]
    wrong = {CB.NUMS[i]: f"{target} {SIGN_TR[s]}" for i, (_, _, s) in enumerate(picks) if s != want}
    stem = (f"{scen}\nDiğer koşullar aynı kalmak üzere, aşağıdaki değişikliklerden hangileri ayrı ayrı yapıldığında "
            f"{target} {SIGN_TR[want]}?")
    it = CB._item(stem, items, truth, quotes, wrong, "combo_direction", target, rec.get("llm") or "kod", chunks, rnd)
    if it:
        it.update(material=rec["mid"], slot_type="combo_direction", case=case["p"])
    return it


def need_question(rec: dict, nm: dict, eff: dict, k: int, rnd: random.Random, chunks: dict[str, dict],
                  doc_chunks: list[dict]) -> dict | None:
    """k. adım sonucu hesaplanırken hangi parametreler kullanılır? Kullanılan = en az bir değişikliği bütün durumlarda
    sonucu değiştiriyor; kullanılmayan = hiçbir değişikliği hiçbir durumda değiştirmiyor; arada kalan maddeye girmez."""
    target = nm["steps"][k] if k < len(nm["steps"]) else None
    if not target or not eff.get("cases"):
        return None
    status: dict[str, bool] = {}
    by_param: dict[str, list[list]] = {}
    for key, per_step in eff["signs"].items():
        by_param.setdefault(key.split("|")[0], []).append(per_step[k])
    for name, lists in by_param.items():
        if any(0 not in s and "x" not in s for s in lists):
            status[name] = True
        elif all(s == [0] for s in lists):
            status[name] = False
    params = list(status)
    if len(params) < 4:
        return None
    rnd.shuffle(params)
    params = params[:ITEMS]
    truth = [status[n] for n in params]
    if not 1 <= sum(truth) <= len(truth) - 1:
        return None
    quotes = _evidence(rec, doc_chunks)
    case = eff["cases"][0]
    scen = _scenario(case["scenario"])
    if not quotes or not scen:
        return None
    items = [_cap(nm["params"][n]) for n in params]
    wrong = {CB.NUMS[i]: f"{target} buna bağlı değildir" for i, n in enumerate(params) if not status[n]}
    stem = f"{scen}\nBu durumda {target} hesaplanırken aşağıdaki niceliklerden hangileri kullanılır?"
    it = CB._item(stem, items, truth, quotes, wrong, "combo_need", target, rec.get("llm") or "kod", chunks, rnd)
    if it:
        it.update(material=rec["mid"], slot_type="combo_need", case=case["p"])
    return it


# ---------------------------------------------------------------- sıralama

def sequences(doc: str, chunks: list[dict], language: str = "tr", role: str = "generate_batch") -> list[dict]:
    """Notta sırası yazılı diziler (PROMPTS §2x), bir kez: data/hard_forms/<belge>_diziler_<dil>.json. Her adımın
    alıntısı notta aranır; biri bulunmazsa dizi atılır (sıra notun dediği olmalı)."""
    path = DIR / f"{doc}_diziler_{language}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    pages = "\n\n".join(f"[s.{c['page']}] {c['text']}" for c in sorted(chunks, key=lambda c: (c["page"], c["id"])))
    prompt = (load_prompt("2x").replace("{output_language}", IM.LANG_NAMES.get(language, language))
              .replace("{n}", str(SEQ_MAX)).replace("{pages}", pages))
    data = None
    for _ in range(2):  # boş / bozuk yanıtta bir kez daha
        try:
            data = parse_json(call(role, prompt, json_mode=True, max_tokens=16000, temperature=0.2).text) or {}
            break
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    if data is None:
        return []
    out = []
    for s in data.get("sequences") or []:
        steps = [re.sub(r"^\s*(\d+[.)]|[a-eA-E][.)])\s*", "", str(x)).strip() for x in s.get("steps") or []]
        quotes = [str(x) for x in s.get("quotes") or []]
        if not 4 <= len(steps) <= 6 or len(quotes) != len(steps) or len({x.casefold() for x in steps}) < len(steps):
            continue
        found = [locate_evidence(q, chunks) for q in quotes]
        if not all(kind for kind, _ in found):
            continue
        out.append({"title": str(s.get("title") or "").strip(), "steps": steps, "quotes": quotes,
                    "chunks": [c["id"] for _, c in found], "pages": [c["page"] for _, c in found]})
    DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def _kendall(a: tuple, b: tuple) -> int:
    pos = {x: i for i, x in enumerate(b)}
    r = [pos[x] for x in a]
    return sum(r[i] > r[j] for i in range(len(r)) for j in range(i + 1, len(r)))


def order_options(n: int, rnd: random.Random) -> tuple[list[tuple], int] | None:
    """Doğru diziliş (0..n-1) + 3 çeldirici. Kesin kurallar: her konumda doğru öğe en çok 3 şıkta (bir konumu bilen
    hepsini eleyemez), doğru şık şıkların ortası (Kendall uzaklığı toplamı en küçük) ya da konum konum çoğunluk oyu
    değil. Tercih: çeldiriciler doğruya yakın (1-3 yer değiştirme), ilk ve son konum en çok 2 şıkta (en çok bilinen).
    2. tur: doğru öğe her konumda en az ORDER_MIN şıkta. 1. turda anahtar çoğu zaman ilk öğesi doğru olan tek şıktı:
    ilk adımı bilen gerisine bakmadan buluyordu. Bu kuralla 5 öğede 1-3 yer değiştirmeli üçlü hiç yok (bütün üçlüler
    sayıldı), uzaklık sınırı 3'ten başlayıp kurulana kadar genişler; arama rastgele değil, bütün üçlüler."""
    key = tuple(range(n))
    perms = [p for p in itertools.permutations(range(n)) if p != key]
    scored = []
    for hi in range(3, n * (n - 1) // 2 + 1):
        near = [p for p in perms if _kendall(p, key) <= hi]
        for trio in itertools.combinations(near, 3):
            opts = [key, *trio]
            if any(not ORDER_MIN <= sum(o[i] == i for o in opts) <= 3 for i in range(n)):
                continue
            dist = [sum(_kendall(a, b) for b in opts) for a in opts]
            if min(dist) == dist[0]:
                continue
            majority = tuple(max(range(n), key=lambda x: (sum(o[i] == x for o in opts), -x)) for i in range(n))
            if majority == key:
                continue
            ends = sum(sum(o[i] == i for o in opts) > 2 for i in (0, n - 1))
            scored.append(((ends, sum(_kendall(t, key) for t in trio)), trio))
        if scored:
            break
    if not scored:
        return None
    best = min(s for s, _ in scored)
    trio = rnd.choice([t for s, t in scored if s == best])
    return [key, *trio], 0  # şıkların sırası order_question'da görünen harflere göre (anahtar hep A olmasın)


def order_question(seq: dict, rnd: random.Random, chunks: dict[str, dict], model: str) -> dict | None:
    """Dizi → sıralama sorusu. 6 adımlı dizide ardışık 5 adım (alt dizinin sırası da notun sırası)."""
    steps, quotes, cids = seq["steps"], seq["quotes"], seq["chunks"]
    if len(steps) > len(LETTERS_ORDER):
        s = rnd.randrange(len(steps) - len(LETTERS_ORDER) + 1)
        steps, quotes, cids = (x[s:s + len(LETTERS_ORDER)] for x in (steps, quotes, cids))
    n = len(steps)
    built = order_options(n, rnd)
    if built is None:
        return None
    opts, key = built
    # gösterim: adımlar karışık harflenir (harf sırası doğru sıra ya da tersi olmasın)
    while True:
        shown = rnd.sample(range(n), n)
        if shown != list(range(n)) and shown != list(range(n))[::-1]:
            break
    letter = {step: LETTERS_ORDER[i] for i, step in enumerate(shown)}
    key_opt = opts[key]
    opts = sorted(opts, key=lambda o: [letter[x] for x in o])  # sınavlardaki gibi harf sırasıyla
    key = opts.index(key_opt)
    texts = [" – ".join(letter[x] for x in o) for o in opts]
    title = seq["title"].rstrip(".") or "Aşağıdaki adımlar"
    stem = (f"{_cap(title)} aşağıda karışık olarak verilmiştir:\n"
            + "\n".join(f"{LETTERS_ORDER[i]}. {steps[s]}" for i, s in enumerate(shown))
            + "\nBunların doğru sıralanışı aşağıdakilerden hangisidir?")
    notes = []
    for i, o in enumerate(opts):
        if i == key:
            notes.append("")
            continue
        wrong = next((a, b) for a, b in zip(o, o[1:]) if a > b)
        notes.append(f"{letter[wrong[1]]} ({steps[wrong[1]]}), {letter[wrong[0]]} adımından önce gelir.")
    q = Question(question=stem, type="multiple_choice", options=texts, answer_index=key, answer=texts[key],
                 evidence_quote=quotes[0], evidence_quotes=list(quotes), bloom_level="understand", difficulty="hard",
                 pattern="ordering", option_notes=notes)
    ctx = [chunks[c] for c in dict.fromkeys(cids)]
    it = {"unit": title, "pages": sorted({c["page"] for c in ctx}), "model": model, "chunk_ids": list(dict.fromkeys(cids)),
          "q": q.model_dump(), "check": check(q, ctx), "slot_type": "ordering", "material": f"sira:{title}"}
    it["id"] = rs.question_id(it)
    return it
