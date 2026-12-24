"""Zincirli soru modeli. Zor = notun 2-3 kuralını zincirleme uygulamak; bu modülde zincir KODLA kurulur ve denetlenir.

Model, notun bağımlı bir zinciri (multihop.extract_chains, §2r) için bir kez küçük bir program yazar: her kural kendi
adım işlevi (step_1(p), step_2(p, r), [step_3(p, r)]), üç yanlış cevap (wrong_1-3: her biri bir adımdaki tek hata,
sonraki adımlar doğru), çözüm cümleleri (explain) ve kök şablonu. Kod:
  1. programı İz B'nin beyaz listesinden geçirir (item_model.validate) ve ayrı süreçte süre sınırıyla çalıştırır;
  2. durumları örnekler; adımları sırayla çalıştırıp anahtarı hesaplar;
  3. ZİNCİRİ DENETLER: her adım, önceki adımın sonucu başka bir değer olunca (başka bir durumun ara sonucu ya da
     bozulmuş değer) başka sonuç vermeli; vermiyorsa adımlar birbirine bağlı değildir ve durum atılır;
  4. hiçbir ara sonuç kökte yazılı olmamalı (öğrenci o adımı yapmak zorunda kalsın);
  5. anahtar ve üç yanlış cevap dört ayrı şık olmalı. Geçen sorunun yapısı bilinir (adım sayısı, çeldiricilerin
hangi adımdan çıktığı): structure alanı. Neden: düzyazıyla "zor yaz" ve bir ölçücü modelle seçme denemeleri tutmadı
(okumada ~%20-38 zor; düzey denetimi zor ile ortayı ayıramadı, eval/sonuclar_duzey_denetimi.md). İz B'nin tek
kurallı kod-önce soruları aynı kurallarda zoru %19'dan %38'e çıkarmıştı; zincir orada kodla denetlenmiyordu. Bir
program birçok durum verir: sonraki sorular model çağrısı olmadan, milisaniyede (dış bağımlılık yalnızca programın
yazıldığı anda)."""

from __future__ import annotations

import ast
import atexit
import builtins
import json
import math
import multiprocessing as mp
import random
import re
import threading
import time

from rapidfuzz import fuzz

from src import config
from src.generation import item_model as IM
from src.llm.router import parse_json
from src.prompts import load_prompt
from src.textnorm import normalize_for_match as norm
from src.verification.checks import _ALL_NONE

# Program deposu (notun malzemesi gibi; sınav akışı ilk zor istekte eksikleri yazar, sonrakiler hazır bulur):
# data/chain_models/<belge>_<dil>.jsonl, zincir başına bir satır {mid, chain, ok, model, llm, none, error, t}.
STORE = config.DATA_DIR / "chain_models"
_STORE_LOCK = threading.Lock()


PREP_MAX_AGE = 900  # işaret dosyası bundan eskiyse hazırlık yarıda kalmış sayılır (süreç düştü)


def mark_path(doc: str):
    """Yüklemedeki program hazırlığı sürerken var olan işaret dosyası (request.prepare_chains)."""
    return STORE / f"{doc}.hazirlaniyor"


def preparing(doc: str) -> bool:
    p = mark_path(doc)
    return p.exists() and time.time() - p.stat().st_mtime < PREP_MAX_AGE


def chain_mid(doc: str, steps: list[str]) -> str:
    """Zincirin kalıcı kimliği (zincir yeniden çıkarılsa da aynı adımlar → aynı program)."""
    return f"{doc}:{'>'.join(steps)}:code_chain"


RULE_DIR = "tek_kural"  # tek kurallı programların (item_model, §2p; orta sınav) alt klasörü, aynı satır biçimi


def load_store(doc: str, language: str = "tr", sub: str = "") -> dict[str, dict]:
    path = STORE / sub / f"{doc}_{language}.jsonl"
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["mid"]] = rec  # sonraki satır öncekini ezer
    return out


def save_rec(doc: str, rec: dict, language: str = "tr", sub: str = "") -> None:
    with _STORE_LOCK:
        (STORE / sub).mkdir(parents=True, exist_ok=True)
        with (STORE / sub / f"{doc}_{language}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({**rec, "t": time.strftime("%Y-%m-%d %H:%M")}, ensure_ascii=False) + "\n")


def source(sid: str) -> str:
    """Bilgi kimliğinin kaynağı: yordam adımları ("c1.2", "c1.3") aynı yordam "c1"; kural "r3", ayrım "xc2",
    hesaplanabilir kural "k4" kendisi."""
    return sid.split(".")[0]


MIN_SOURCES = 2  # zincir en az bu kadar ayrı kaynaktan


def distinct(steps: list[str]) -> bool:
    return len({source(s) for s in steps}) >= MIN_SOURCES


RULES_MAX = 15


def not_recap(rules: list[dict], chunks: list[dict]) -> list[dict]:
    """Kuralların "geçen hafta" sayfasından gelmeyenleri."""
    recap = {c["id"] for c in chunks if c.get("recap")}
    return [r for r in rules if r.get("chunk") not in recap]


def extract_rules(doc: str, chunks: list[dict], role: str, language: str = "tr", prompt: str = "2t",
                  tag: str = "kurallar") -> list[dict]:
    """Notun hesaplanabilir kuralları (§2t), bir kez: data/chain_models/<belge>_<tag>_<dil>.json. Her alıntı notta aranır
    (checks.locate_evidence); bulunmayan atılır. Dönen kayıtlar malzeme haritasının kural biçiminde (id "k1", rule,
    trap, quote, page, chunk, kind, topic): multihop.statements / material_text aynen kullanır. prompt="2v",
    tag="kosullar": kavramsal notun karar kuralları. "Geçen hafta" sayfaları (chunker._RECAP) girmez: kural önceki
    haftanın konusudur; eski dosyada böyle bir kural varsa verilmez."""
    from src.llm.router import call
    from src.verification.checks import locate_evidence

    path = STORE / f"{doc}_{tag}_{language}.json"
    if path.exists():
        return not_recap(json.loads(path.read_text(encoding="utf-8")), chunks)
    chunks = [c for c in chunks if not c.get("recap")]
    pages = "\n\n".join(f"[s.{c['page']}] {c['text']}" for c in sorted(chunks, key=lambda c: (c["page"], c["id"])))
    prompt = (load_prompt(prompt).replace("{output_language}", IM.LANG_NAMES.get(language, language))
              .replace("{n}", str(RULES_MAX)).replace("{pages}", pages))
    data = None
    for _ in range(2):  # boş / bozuk yanıtta bir kez daha
        r = call(role, prompt, json_mode=True, max_tokens=16000, temperature=0.2)
        try:
            data = parse_json(r.text) or {}
            break
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    if data is None:
        return []  # dosya yazılmaz: sonraki istek yeniden dener
    out = []
    for x in data.get("rules") or []:
        quote = str(x.get("quote") or "").strip()
        kind, chunk = locate_evidence(quote, chunks) if quote else (None, None)
        if not kind or not str(x.get("rule") or "").strip():
            continue
        out.append({"id": f"k{len(out) + 1}", "rule": str(x["rule"]).strip(), "trap": str(x.get("trap") or "").strip(),
                    "quote": quote, "page": chunk["page"], "chunk": chunk["id"], "topic": chunk.get("heading") or "",
                    "kind": str(x.get("kind") or "formula")})
    STORE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


STRONG_DECISIONS = 2


def decision_steps(code: str | None) -> int:
    """Programın kaç adımında öğrenci bir seçim yapıyor: step_* içinde (ya da çağırdığı yardımcıda) koşul (if) ya da
    min / max (hangisi sınırlıyor). Kod yalnızca ayrıştırılır."""
    try:
        with IM._PARSE_LOCK:
            tree = ast.parse(code or "")
    except SyntaxError:
        return 0
    funcs = {f.name: f for f in tree.body if isinstance(f, ast.FunctionDef)}

    def decides(fn: ast.FunctionDef, seen: set[str]) -> bool:
        for x in ast.walk(fn):
            if isinstance(x, (ast.If, ast.IfExp)):
                return True
            if isinstance(x, ast.Call) and isinstance(x.func, ast.Name):
                n = x.func.id
                if n in ("min", "max"):
                    return True
                if n in funcs and not n.startswith("step_") and n not in seen and decides(funcs[n], seen | {n}):
                    return True
        return False

    return sum(decides(f, {n}) for n, f in funcs.items() if re.fullmatch(r"step_[0-9]+", n))


def strong_program(rec: dict) -> bool:
    """Güçlü zor kalıbı: en az STRONG_DECISIONS karar adımı ya da kalıbı okuyan model "B: seçim / tuzak" dedi (read_class).
    Kör okunmuş 47 programda güçlüler 20/23 zor, öbürleri 8/24 (sonradan bulunmuş desen). İki sinyal de süzgeç
    olarak kabul edilmemişti; burada hiçbir program atılmaz: güçlüler zor sınavda önce (request.chain_tier),
    zayıflar sonra; zayıflar ayrıca orta sınava soru verir (request._Flow.medium_from)."""
    return (rec.get("reading") == "B"
            or decision_steps((rec.get("model") or {}).get("code")) >= STRONG_DECISIONS)


def read_class(rec: dict, language: str = "tr") -> str | None:
    """Kalıbın bir örnek sorusunu ölçüm modeli okur (§2zc): "A" doğrudan uygulama, "B" kural seçimi / tuzak; okunamazsa
    None. Program başına bir kez, ~0,005 $ (request._write_programs)."""
    from src.llm.router import AllModelsExhausted, call
    res = cases(rec["model"], rec["mid"], language)
    if not res.get("cases"):
        return None
    c = res["cases"][0]
    prompt = (load_prompt("2zc").replace("{question}", c["question"])
              .replace("{options}", "\n".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(c["options"])))
              .replace("{answer}", f"A) {c['options'][0]}")
              .replace("{solution}", "\n".join(f"{i}. {s}" for i, s in enumerate(c["steps"], 1))))
    try:
        got = parse_json(call("measure", prompt, json_mode=True, max_tokens=2000).text) or {}
    except (AllModelsExhausted, json.JSONDecodeError, ValueError, TypeError):
        return None
    cls = str(got.get("class") if isinstance(got, dict) else "").strip().upper()[:1]
    return cls if cls in ("A", "B") else None


def record(slot: dict, made: dict) -> dict:
    """ask() sonucu → depo satırı."""
    r = made.get("result") or {}
    return {"mid": slot["mid"], "chain": slot.get("chain"), "ok": bool(made.get("model")), "model": made.get("model"),
            "llm": made.get("llm"), "none": made.get("none"), "error": r.get("error"),
            "capacity": {k: r.get(k) for k in ("steps", "tried", "valid", "four", "unchained", "leak")}}

NEED = ("step_1", "step_2", "wrong_1", "wrong_2", "wrong_3", "explain")
TRIES, KEEP, TIMEOUT = IM.TRIES, IM.KEEP, IM.TIMEOUT
# Program isteğinin çıktı sınırı (düşünme dahil). 16.000'di: 3.1 Pro'nun düşünmesi doldurunca yanıt yarıda kesiliyor,
# para boşa gidiyordu.
PROGRAM_TOKENS = 32000
ALTS = 6  # bağımlılık denetiminde önceki adım için denenen başka değer (başka durumların ara sonuçları + bozulmuş)


def _perturb(r):
    """Önceki adımın sonucunun bozulmuş hâli (bağımlılık denetimi için; başka durumların değerlerine ek)."""
    if isinstance(r, bool):
        return not r
    if isinstance(r, int):
        return r * 2 + 3
    if isinstance(r, float):
        return r * 1.7 + 1.3
    if isinstance(r, str) and r and set(r) <= set("01"):
        return ("1" if r[0] == "0" else "0") + r[1:]
    if isinstance(r, (list, tuple)) and r:
        return list(r)[::-1] if list(r)[::-1] != list(r) else list(r)[1:]
    return None


def _same(a, b, unit: str, lang: str) -> bool:
    ta, tb = IM.value_text(a, unit, lang), IM.value_text(b, unit, lang)
    return ta is not None and ta == tb


def _leaks(value, question: str, lang: str) -> bool:
    """Ara sonuç kökte yazılı mı? Tek haneli sayılar sayılmaz (kökte başka anlamda geçmesi olağan)."""
    bare = IM.value_text(value, "", lang)
    if bare is None or len(bare) < 2:
        return False
    return bool(re.search(rf"(?<![\w,.]){re.escape(bare)}(?![\w,]|\.\d)", question))


# bir yanlış şıkkın sayısı doğru cevabınkinin bu kattan uzağındaysa durum atılır. 1000'di; 2026-12-21 kullanıcının
# tarayıcı sınavında "120005 ms" (doğru 125 ms, ×1000 birim hatası) ilk bakışta eleniyordu → 100. 54 programda
# durumların ~%18'i düştü, 5 program (her durumunda ×1000 şık kuran) boşaldı; her belgede ≥7 program kaldı.
ABSURD = 100


def _nums(v) -> list[float]:
    """Sonuçtaki sayılar (sıralı; ikili / liste sonuçlarda her öğe)."""
    if isinstance(v, bool):
        return []
    if isinstance(v, (int, float)):
        return [float(v)]
    if isinstance(v, (list, tuple)):
        return [x for e in v for x in _nums(e)]
    return []


def _absurd(outs: list) -> bool:
    """Saçma çeldirici: bir yanlış şıkkın sayısı doğru cevabın aynı sıradaki sayısından ABSURD kattan uzak. ×1000 birim
    hatası da atılır (ABSURD = 100); ×8 (bit ↔ bayt) kalır."""
    right = _nums(outs[0])
    for w in outs[1:]:
        for a, b in zip(right, _nums(w)):
            if a and b and max(abs(a), abs(b)) / min(abs(a), abs(b)) > ABSURD:
                return True
    return False


def _scaling(step, pool: list, k: int) -> bool:
    """Sahte adım: adım önceki sonucu her durumda ve her değerde AYNI sabitle çarpıyorsa (birim dönüşümü, formüldeki sabit
    çarpan) yeni bir kural uygulamıyor, zincir adımı sayılmaz. Çarpan duruma göre değişiyorsa (ör. baud × log2 M)
    sayılır."""
    ratios = []
    for p, rs in pool[:24]:
        for a in (rs[k - 1], _perturb(rs[k - 1])):
            if isinstance(a, bool) or not isinstance(a, (int, float)) or not a:
                continue
            try:
                out = step(dict(p), a)
            except Exception:  # noqa: BLE001
                return False
            if isinstance(out, bool) or not isinstance(out, (int, float)) or not out:
                return False
            ratios.append(out / a)
    # %2 pay: tam sayıya yuvarlayan dönüşüm (int(r / 1000)) oranı her değerde birebir aynı bırakmaz
    if len(ratios) < 4 or not (all(x > 0 for x in ratios) or all(x < 0 for x in ratios)):
        return False
    mags = [abs(x) for x in ratios]
    return max(mags) / min(mags) <= 1.02


UNITS = True  # birim dönüşümü. False: kök notun birimleriyle kalır


def _units(p, rs, steps, outs, shown, shown_given, stem, unit, lang, seed) -> dict | None:
    """Durumun verilen değerlerinden birini ikisini (ve belki cevabı) başka birimle yaz (units.plan). Program özgün
    değerlerle çalıştığı için anahtar değişmez. "Çevirmeyi unutan" öğrencinin cevabı (gösterilen sayı notun birimiyle
    programa verilince çıkan sonuç) inandırıcıysa (ABSURD içinde, öteki şıklardan ayrı) anahtardan en uzak yanlış
    şıkkın yerine konur: dönüşüm böylece atlanabilir bir süs değil, sorunun parçası olur."""
    from src.generation import units as U
    rnd = random.Random(f"{seed}|{json.dumps(p, sort_keys=True, ensure_ascii=False)}|birim")
    pl = U.plan(stem, shown, unit, outs, rnd, IM.number_text)
    if not pl:
        return None
    new_unit, vals = pl["unit"], list(pl["outs"] or outs)
    new_texts = [IM.value_text(v, new_unit, lang) for v in vals]
    if any(t is None for t in new_texts) or len({t.casefold() for t in new_texts}) < 4:
        return None
    trap = None
    for d in pl["donusumler"]:
        if d["alan"] not in p or d["alan"] in shown_given or isinstance(p[d["alan"]], bool):
            continue
        try:
            q = {**p, d["alan"]: d["yeni"]}
            r = steps[0](dict(q))
            for f in steps[1:]:
                r = f(dict(q), r)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(r, bool) or not isinstance(r, (int, float)) or not isinstance(outs[0], (int, float)):
            continue
        if not r or not vals[0]:  # 0 _absurd'dan kaçar ("0 kanal": 47000 Hz kHz sanılınca tam kısım 0)
            continue
        if pl["cevap"]:
            r = U.cevir(r, pl["cevap"]["kaynak"], pl["cevap"]["hedef"])
        t = IM.value_text(r, new_unit, lang)
        shown_r = float(IM.number_text(r, "en"))
        if not shown_r or abs(shown_r - r) > 0.05 * abs(r):  # yuvarlanınca başka sayı ("0,00008" → "0")
            continue
        if t is None or t.casefold() in {x.casefold() for x in new_texts} or _absurd([vals[0], r]):
            continue
        nums = [(j, v) for j, v in enumerate(vals) if j and isinstance(v, (int, float)) and not isinstance(v, bool)
                and v and vals[0]]
        if len(nums) < 3:
            continue
        j = max(nums, key=lambda jv: abs(math.log(abs(jv[1] / vals[0]))))[0]
        new_texts[j] = t
        trap = {"index": j, "alan": d["alan"],
                "note": f"{IM.number_text(d['yeni'])} {d['hedef']} birimi çevrilmeden {d['kaynak']} gibi kullanılmış."}
        break
    bas, son = U.aciklama(pl, rs[-1], IM.number_text)
    return {"stem": pl["stem"], "shown_extra": pl["shown_extra"], "texts": new_texts, "key": vals[0],
            "donusumler": pl["donusumler"], "cevap": pl["cevap"], "trap": trap, "bas": bas, "son": son}


def _chain_worker(payload: dict) -> dict:
    """Programı kısıtlı ad alanında çalıştır, durumları örnekle; zinciri, sızıntıyı ve dört ayrı şıkkı denetle."""
    safe = {name: getattr(builtins, name) for name in IM.FUNCS}
    ns = {"__builtins__": safe}
    try:
        exec(compile(ast.parse(payload["code"]), "<zincir modeli>", "exec"), ns)  # noqa: S102 — validate() sonrası
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"program yüklenemedi: {type(e).__name__}: {str(e)[:120]}", "cases": []}
    steps = [ns[f"step_{k}"] for k in (1, 2, 3) if callable(ns.get(f"step_{k}"))]
    wrongs = [ns[f"wrong_{k}"] for k in (1, 2, 3)]
    valid, given, explain = ns.get("valid"), ns.get("given"), ns["explain"]
    rnd = random.Random(payload["seed"])
    unit, lang, stem = payload["unit"], payload["language"], payload["stem"]
    stats = {"tried": 0, "valid": 0, "four": 0, "unchained": 0, "leak": 0, "absurd": 0}
    errors: dict[str, str] = {}

    def err(kind: str, e: Exception) -> None:
        errors.setdefault(kind, f"{type(e).__name__}: {str(e)[:100]}")

    # 1. geçerli durumlar ve ara sonuçları
    pool, seen = [], set()
    for _ in range(payload["tries"]):
        stats["tried"] += 1
        try:
            p = IM._sample(payload["params"], rnd)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"parametreler: {e}", "cases": []}
        key_p = json.dumps(p, sort_keys=True, ensure_ascii=False)
        if key_p in seen:
            continue
        seen.add(key_p)
        try:
            if valid and not valid(dict(p)):
                continue
        except Exception as e:  # noqa: BLE001
            err("valid", e)
            continue
        try:
            rs = [steps[0](dict(p))]
            for f in steps[1:]:
                rs.append(f(dict(p), rs[-1]))
        except Exception as e:  # noqa: BLE001
            err("step", e)
            continue
        stats["valid"] += 1
        pool.append((p, rs))
    # 2. sahte adım: yalnızca sabitle ölçekleyen adım sayılmaz; gerçek adım 2'den azsa program zincir değil
    fake = [k for k in range(1, len(steps)) if _scaling(steps[k], pool, k)]
    stats["scaling"] = len(fake)
    if pool and len(steps) - len(fake) < 2:
        return {"ok": False, "cases": [], "steps": len(steps), **stats, "errors": errors,
                "error": "adım yalnızca sabitle ölçekliyor (birim dönüşümü ya da tek formülün sabit çarpanı): zincir değil"}
    # 3. zincir, sızıntı, dört ayrı şık
    cases = []
    for i, (p, rs) in enumerate(pool):
        chained = True
        for k in range(1, len(steps)):
            alts = [x[1][k - 1] for x in pool[i + 1:] + pool[:i]
                    if not _same(x[1][k - 1], rs[k - 1], "", lang)][:ALTS - 1] + [_perturb(rs[k - 1])]
            moved = False
            for a in alts:
                if a is None:
                    continue
                try:
                    out = steps[k](dict(p), a)
                except Exception:  # noqa: BLE001 — başka değerle çöküyorsa o değeri kullanıyor demektir
                    moved = True
                    break
                if not _same(out, rs[k], "", lang):
                    moved = True
                    break
            if not moved:
                chained = False
                break
        if not chained:
            stats["unchained"] += 1
            continue
        try:
            outs = [rs[-1]] + [w(dict(p)) for w in wrongs]
        except Exception as e:  # noqa: BLE001
            err("wrong", e)
            continue
        if _absurd(outs):
            stats["absurd"] += 1
            continue
        texts = [IM.value_text(v, unit, lang) for v in outs]
        if any(t is None for t in texts):
            errors.setdefault("value", f"desteklenmeyen sonuç: {str(outs)[:80]}")
            continue
        if len({t.casefold() for t in texts}) < 4:
            continue
        stats["four"] += 1
        try:
            shown_given = given(dict(p)) if given else {}
            shown = {**p, **shown_given}
            lines = [str(s) for s in explain(dict(p))]
        except Exception as e:  # noqa: BLE001
            err("given/explain", e)
            continue
        conv = (_units(p, rs, steps, outs, shown, shown_given, stem, unit, lang, payload["seed"])
                if payload.get("units") else None)
        q_stem, key_v = stem, rs[-1]
        if conv:
            q_stem, texts, key_v = conv["stem"], conv["texts"], conv["key"]
            shown = {**shown, **conv["shown_extra"]}
            lines = conv["bas"] + lines + conv["son"]
            stats["units"] = stats.get("units", 0) + 1
        question = IM.render(q_stem, shown, lang)
        if question is None:
            errors.setdefault("stem", "kökte bilinmeyen alan ya da süslü parantez")
            continue
        if _leaks(key_v, question, lang) or _leaks(rs[-1], question, lang):
            errors.setdefault("leak", "anahtar kökte yazılı")
            continue
        if any(_leaks(r, question, lang) for r in rs[:-1]):
            stats["leak"] += 1
            errors.setdefault("leak_mid", "bir ara sonuç kökte yazılı")
            continue
        if len(cases) < payload["keep"]:
            case = {"p": p, "question": question, "options": texts, "steps": lines[:10],
                    "mid": [IM.value_text(r, "", lang) for r in rs[:-1]]}
            if conv:
                case["units"] = {"donusumler": conv["donusumler"], "cevap": conv["cevap"], "trap": conv["trap"]}
            cases.append(case)
    why = ("" if cases else
           "adımlar birbirine bağlı değil" if stats["valid"] and stats["unchained"] == len(pool) else
           "uygun durum yok; " + "; ".join(f"{k}: {v}" for k, v in errors.items()))
    return {"ok": bool(cases), "cases": cases, "steps": len(steps) - len(fake), **stats, "error": why[:400],
            "errors": errors}


_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        _pool = mp.get_context("spawn").Pool(1)
    return _pool


@atexit.register
def _close() -> None:
    if _pool is not None:
        _pool.terminate()


def cases(model: dict, seed: str, language: str = "tr", tries: int = TRIES, keep: int = KEEP,
          units: bool | None = None) -> dict:
    """Zincir modelinden uygun durumlar → {"ok", "cases": [{p, question, options (anahtar önce), steps, mid,
    [units]}], "steps", "tried", "valid", "four", "unchained", "leak", "units", "error"}. units: birim dönüşümü
    (None → UNITS)."""
    global _pool
    problem = IM.validate(model.get("code"), NEED)
    if problem:
        return {"ok": False, "error": f"program reddedildi: {problem}", "cases": []}
    if not isinstance(model.get("params"), dict) or not model["params"]:
        return {"ok": False, "error": "params yok", "cases": []}
    if not isinstance(model.get("stem"), str) or len(model["stem"]) < 15:
        return {"ok": False, "error": "kök şablonu yok", "cases": []}
    payload = {"code": model["code"], "params": model["params"], "stem": model["stem"],
               "unit": str(model.get("unit") or ""), "language": language, "seed": seed, "tries": tries, "keep": keep,
               "units": UNITS if units is None else units}
    try:
        return _get_pool().apply_async(_chain_worker, (payload,)).get(TIMEOUT)
    except mp.TimeoutError:
        _pool.terminate()
        _pool = None
        return {"ok": False, "error": f"program {TIMEOUT} sn içinde bitmedi", "cases": []}


def _prompt(slot: dict, language: str, prompt: str = "2s") -> str:
    unit = (f"### Unit — pages {slot['unit']['pages']}\nChain:\n{slot['material_text']}\n"
            f"Context:\n{slot['unit']['text']}\n")
    return (load_prompt(prompt).replace("{output_language}", IM.LANG_NAMES.get(language, language))
            .replace("{unit}", unit))


def ask(slot: dict, language: str = "tr", role: str = "generate_hard", seed: str = "", prompt: str = "2s",
        think: str | None = None) -> dict:
    """Zincir için program iste, durumlarını kur; kurulamazsa kodun bulduğu hatayla bir kez onarım. prompt="2u": kavramsal
    notun nitel kuralları. Dönen: {"model": {...} | None, "result": cases() sonucu, "calls": [...], "none": neden,
    "llm": model}."""
    base = _prompt(slot, language, prompt)
    prompt, calls, last = base, [], {"ok": False, "error": "", "cases": []}
    for attempt in range(2):
        t0 = time.time()
        r = IM._call(role, prompt, think, PROGRAM_TOKENS)
        calls.append({"model": r.model, "sec": round(time.time() - t0, 1), "thoughts": getattr(r, "thoughts", None)})
        try:
            m = parse_json(r.text)
        except (json.JSONDecodeError, ValueError, TypeError):
            m = None
        if isinstance(m, dict) and m.get("none"):
            return {"model": None, "result": last, "calls": calls, "none": str(m["none"])[:200]}
        if not isinstance(m, dict):
            last = {"ok": False, "error": "JSON okunamadı", "cases": []}
        else:
            last = cases(m, seed or slot.get("mid", ""), language)
            if last.get("ok"):
                return {"model": m, "result": last, "calls": calls, "llm": r.model}
        if attempt == 0:
            prompt = (base + "\n\nYour previous answer could not be used. Previous answer:\n" + (r.text or "")[:12000]
                      + f"\n\nProblem found by code: {last.get('error')}\nWrite the corrected JSON.")
    return {"model": None, "result": last, "calls": calls}


# Yuva malzemesinin satırı (multihop.material_text): "1. Rule (formula): <kuralın özeti> [s.12] «<notun cümlesi>»"
_STATED = re.compile(r"^\d+\. [^:\n]+: ([^\n]+?) \[s\.\d+\] «([\s\S]+?)»$", re.M)


def note_quotes(quotes: list, material_text: str) -> list[str]:
    """Programın kanıtları; notun cümlesi yerine kuralın özeti kopyalanmışsa yerine o kuralın nottaki cümlesi. 2026-12-23
    (ds_lec09): kodla kurulan 170 sorunun 21'i (6 not) bu yüzden "kanıt bulunamadı" diye reddedilmişti; parası
    ödenmiş zor kalıplar sınava hiç soru veremiyordu. Kanıt denetimi aynen: cümle yine notta aranır."""
    stated = [(norm(t), q) for t, q in _STATED.findall(material_text or "")]
    out = []
    for q in map(str, quotes):
        text, quote = max(stated, key=lambda s: fuzz.ratio(norm(q), s[0]), default=("", ""))
        out.append(quote if text and fuzz.ratio(norm(q), text) >= 90 else q)
    return list(dict.fromkeys(out))


def case_order(cases: list[dict], rnd: random.Random) -> list[int]:
    """Programın durumları hangi sırayla soruya dönsün: karışık; "Hiçbiri" / "Hepsi" şıklı durumlar yok (kod denetimi
    hepsini reddeder), aynı doğru cevabı veren durumlar sona; yalnızca tırnak içindeki adı değişen cevap da aynıdır.
    Yalnızca sıra: soru sayısı azalmaz."""
    order = [k for k, c in enumerate(cases) if not any(_ALL_NONE.match(str(o)) for o in c.get("options") or [])]
    rnd.shuffle(order)
    seen, first, rest = set(), [], []
    for k in order:
        key = re.sub(r"'[^']*'", "''", str((cases[k].get("options") or [k])[0]))
        (rest if key in seen else first).append(k)
        seen.add(key)
    return first + rest


def raw_question(model: dict, case: dict) -> dict:
    """Uygun durum → §2 şemasında soru (anahtar 0. şıkta; karıştırma _postprocess'te)."""
    notes = [str(n) for n in (model.get("trap_notes") or [])][:3]
    trap = (case.get("units") or {}).get("trap")
    if trap and len(notes) == 3:  # birim çevrilmemiş çeldiricisi bir program şıkkının yerini aldı
        notes[trap["index"] - 1] = trap["note"]
    quotes = [str(q) for q in (model.get("evidence_quotes") or []) if str(q).strip()]
    return {"question": case["question"], "type": "multiple_choice", "options": list(case["options"]),
            "answer_index": 0, "answer": case["options"][0],
            "option_notes": [""] + notes if len(notes) == 3 else None,
            "evidence_quote": quotes[0] if quotes else "", "evidence_quotes": quotes,
            "bloom_level": "apply", "difficulty": "hard", "solution": case["steps"],
            "trap": notes[0] if notes else None, "pattern": "chain"}


def build(slot: dict, made: dict, k: int = 0, level: str = "hard") -> dict | None:
    """ask() sonucunun k. durumundan havuz kaydı (bugünkü şema + kod denetimleri + karıştırma) ve yapı bilgisi.
    level "medium": zayıf kalıptan orta sınav sorusu (düzeyi difficulty.effective "yapı": orta)."""
    from src.generation.generate import _postprocess
    if not made.get("model") or not made["result"].get("cases"):
        return None
    case = made["result"]["cases"][k % len(made["result"]["cases"])]
    model = {**made["model"], "evidence_quotes": note_quotes(made["model"].get("evidence_quotes") or [],
                                                            slot.get("material_text", ""))}
    raw = {**raw_question(model, case), "difficulty": level}
    out = _postprocess([raw], slot["unit"], made.get("llm") or "kod")
    if not out:
        return None
    it = out[0]
    it["q"]["chain_id"] = slot.get("type_id") or slot.get("mid")  # çeşit sınırı program başına (hard_types.type_of)
    ws = made["model"].get("wrong_steps")
    ws = list(ws) if isinstance(ws, list) else None
    trap = (case.get("units") or {}).get("trap")
    if ws and trap and len(ws) >= trap["index"]:
        ws[trap["index"] - 1] = "birim"
    it.update(material=slot.get("mid"), slot_type="code_chain", requested_difficulty=level, case=case["p"],
              structure={"steps": made["result"].get("steps"), "chained": True, "mid_results": case.get("mid"),
                         "wrong_steps": ws, "units": case.get("units")},
              item_model={k2: made["model"].get(k2) for k2 in ("params", "code", "stem", "unit", "wrong_steps",
                                                                  "trap_notes", "evidence_quotes")},
              capacity={k2: made["result"].get(k2) for k2 in ("tried", "valid", "four", "unchained", "leak")}
              | {"cases": len(made["result"]["cases"])})
    return it
