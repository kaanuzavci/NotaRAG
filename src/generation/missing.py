"""Eksik bilgi sorusu: öğrenciye bir verisi eksik OLABİLEN bir problem verilir; şıkların ikisi "çözülemez; eksik olan
bilgi: …", ikisi "çözülebilir; cevap …" der. Öğrenci hem çözmek hem verilenlerin yetip yetmediğine karar vermek
zorundadır.

Zincir programından (chain_model) kurulur; hangi şıkkın doğru olduğunu KOD kanıtlar (`_worker`):
  - çıkarılan veri değişince (öbür veriler aynı) cevap değişiyor → problem gerçekten çözülemez;
  - "eksik" diye anılan öbür iki nicelik, çıkarılan veri değişirken aynı kalıyor → bilinseler de problem çözülemez.
    Bu denetim olmadan iki doğru cevap çıkıyordu;
  - eksik hâlde "çözülebilir; cevap …" şıklarının sayısı çıkarılan veriye bakmıyor (öğrenci gerçekten bulabilir).
Aynı programdan iki tür: "eksik" (veri çıkarılır) ve "tam" (özgün kök; doğru şık programın cevabı, yanlışı programın
yanlış öğrencisi). İkisinin şıkları aynı biçimde: 2 "çözülemez" + 2 "çözülebilir"; şık biçimi cevabı ele vermez.

Model yalnızca bir kez, program başına: çıkarılacak veri, kısaltılmış kök, adlar ve iki küçük işlev (PROMPTS §2zd);
data/chain_models/eksik/<belge>_<dil>.jsonl.
"""

from __future__ import annotations

import ast
import builtins
import hashlib
import json
import multiprocessing as mp
import random
import re

from src.generation import chain_model as C
from src.generation import item_model as IM
from src.llm.router import parse_json
from src.prompts import load_prompt

DIR = "eksik"          # chain_model.STORE altındaki klasör
NEED = ("other_1", "other_2", "skip_1", "skip_2")
ALTS = 12              # çıkarılan veri için denenen başka değer
CHANGE_SHARE = 0.75    # bu değerlerin en az bu kadarında cevap değişmeli
ASK = "Bu problem için aşağıdakilerden hangisi doğrudur?"
UNSOLVABLE, SOLVABLE = "Çözülemez; eksik olan bilgi: {}", "Çözülebilir; cevap: {}"


def fields(stem: str) -> list[str]:
    return re.findall(r"\{([A-Za-z]\w*)\}", stem or "")


def _worker(payload: dict) -> dict:
    """payload: code (program + ek işlevler), params, stem, stem_missing, target (None: yalnızca hangi veriler
    çıkarılabilir), unit, seed. → {"need": {veri: cevabı değiştirme payı}} ya da {"cases": [...], "error"}."""
    ns = {"__builtins__": {name: getattr(builtins, name) for name in IM.FUNCS}}
    try:
        exec(compile(ast.parse(payload["code"]), "<eksik bilgi>", "exec"), ns)  # noqa: S102 — validate() sonrası
    except Exception as e:  # noqa: BLE001
        return {"cases": [], "error": f"program yüklenemedi: {type(e).__name__}: {str(e)[:100]}"}
    steps = [ns[f"step_{k}"] for k in (1, 2, 3) if callable(ns.get(f"step_{k}"))]
    valid, given, unit = ns.get("valid"), ns.get("given"), payload["unit"]
    rnd = random.Random(payload["seed"])

    def run(p: dict) -> list:
        out = [steps[0](dict(p))]
        for f in steps[1:]:
            out.append(f(dict(p), out[-1]))
        return out

    def text(v):
        return IM.value_text(v, unit, "tr")

    def ok(p: dict) -> bool:
        try:
            return not valid or bool(valid(dict(p)))
        except Exception:  # noqa: BLE001
            return False

    def variants(p: dict, name: str) -> list[dict]:
        """Yalnızca `name`i başka olan, geçerli ve hesaplanabilen durumlar."""
        out, seen = [], {str(p[name])}
        for _ in range(ALTS * 4):
            v = IM._sample({name: payload["params"][name]}, rnd)[name]
            if str(v) in seen:
                continue
            seen.add(str(v))
            q = {**p, name: v}
            if ok(q):
                out.append(q)
            if len(out) >= ALTS:
                break
        return out

    def changes(p: dict, name: str) -> float | None:
        """`name` değişince cevabın değiştiği durumların payı (en az 2 başka değer yoksa None)."""
        base, vs = text(run(p)[-1]), variants(p, name)
        got = []
        for q in vs:
            try:
                got.append(text(run(q)[-1]) != base)
            except Exception:  # noqa: BLE001
                continue
        return sum(got) / len(got) if len(got) >= 2 else None

    pool = []
    for _ in range(IM.TRIES):
        p = IM._sample(payload["params"], rnd)
        if not ok(p):
            continue
        try:
            if text(run(p)[-1]) is not None:
                pool.append(p)
        except Exception:  # noqa: BLE001
            continue
    if payload["target"] is None:
        need = {}
        for name in payload["params"]:
            xs = [x for x in (changes(p, name) for p in pool[:20]) if x is not None]
            if len(xs) >= 5:
                need[name] = sum(xs) / len(xs)
        return {"need": need}

    target, cases, errors = payload["target"], [], {}

    def err(k: str) -> None:
        errors[k] = errors.get(k, 0) + 1

    for p in pool:
        if len(cases) >= IM.KEEP:
            break
        try:
            rs, share = run(p), changes(p, target)
            if share is None or share < CHANGE_SHARE:
                err("veri çıkarılınca cevap yine belli")
                continue
            blind = {k: v for k, v in p.items() if k != target}  # bu işlevler çıkarılan veriyi okuyamaz
            others = [ns[f"other_{k}"](dict(blind)) for k in (1, 2)]
            skips = [ns[f"skip_{k}"](dict(blind)) for k in (1, 2)]
            wrongs = [ns[f"wrong_{k}"](dict(p)) for k in (1, 2, 3)]
        except Exception as e:  # noqa: BLE001
            err(f"{type(e).__name__}: {str(e)[:60]}")
            continue
        if any(o is None or isinstance(o, bool) for o in others):
            err("öbür nicelik hesaplanamadı")
            continue
        key, st = text(rs[-1]), [text(s) for s in skips]
        wt = [t for t in dict.fromkeys(text(w) for w in wrongs) if t and t != key]
        if None in st or len({key, *st}) < 3 or not wt:
            err("cevap ile atlayan öğrencilerin sonuçları ayrı değil")
            continue
        if C._absurd([rs[-1], *skips]):
            err("saçma sayı")
            continue
        try:
            shown = {**p, **(given(dict(p)) if given else {})}
            lines = [str(s) for s in ns["explain"](dict(p))]
        except Exception as e:  # noqa: BLE001
            err(f"explain: {type(e).__name__}")
            continue
        full, part = (IM.render(payload[k], shown, "tr") for k in ("stem", "stem_missing"))
        if not full or not part:
            err("kökte bilinmeyen alan")
            continue
        if any(C._leaks(v, full, "tr") for v in (*rs, *others)):
            err("bir ara sonuç ya da öbür nicelik kökte yazılı")
            continue
        cases.append({"p": p, "full": full, "part": part, "key": key, "skips": st, "wrongs": wt, "steps": lines[:10],
                      "wrong_index": [i for i, w in enumerate(wrongs) if text(w) in wt]})
    return {"cases": cases, "error": "" if cases else f"uygun durum yok: {errors}", "errors": errors}


def _run(payload: dict) -> dict:
    try:
        return C._get_pool().apply_async(_worker, (payload,)).get(IM.TIMEOUT)
    except mp.TimeoutError:
        C._pool.terminate()
        C._pool = None
        return {"cases": [], "error": f"program {IM.TIMEOUT} sn içinde bitmedi"}


def removable(model: dict, seed: str = "") -> list[str]:
    """Kökte bir kez geçen ve cevabı her durumda değiştiren veriler. given() ile kökte dolaylı yazılan veri de listeye
    girmez: kökte kendi adıyla geçmiyor."""
    if IM.validate(model.get("code"), C.NEED):
        return []
    got = _run({"code": model["code"], "params": model["params"], "target": None, "unit": str(model.get("unit") or ""),
                "seed": seed}).get("need") or {}
    f = fields(model.get("stem") or "")
    return [n for n, share in got.items() if share >= CHANGE_SHARE and f.count(n) == 1]


def cases(model: dict, extra: dict, seed: str) -> dict:
    """Program + §2zd yanıtı → kanıtlanmış durumlar {"cases", "error"}."""
    target, code = extra.get("target"), str(extra.get("code") or "")
    f, g = fields(model.get("stem") or ""), fields(extra.get("stem_missing") or "")
    if target not in f or sorted(g) != sorted(x for x in f if x != target):
        return {"cases": [], "error": "stem_missing öbür verilerin hepsini içermiyor ya da hedef veri hâlâ içinde"}
    others = extra.get("others")
    if not isinstance(others, list) or len(others) != 2 or not all(
            isinstance(o, dict) and str(o.get("name") or "").strip() for o in others):
        return {"cases": [], "error": "others iki nicelik değil"}
    names = [str(extra.get("target_name") or "").strip().casefold(), *(o["name"].strip().casefold() for o in others)]
    if not all(names) or len(set(names)) < 3:
        return {"cases": [], "error": "adlar boş ya da aynı"}
    if problem := IM.validate(code, NEED):
        return {"cases": [], "error": f"ek işlevler reddedildi: {problem}"}
    with IM._PARSE_LOCK:
        own = {n.name for n in ast.parse(code).body if isinstance(n, ast.FunctionDef)}
        old = {n.name for n in ast.parse(model["code"]).body if isinstance(n, ast.FunctionDef)}
    if own & old:  # programın kendi işlevini ezerse anahtar değişir
        return {"cases": [], "error": f"programın işlevi yeniden yazılmış: {sorted(own & old)}"}
    return _run({"code": model["code"] + "\n\n" + code, "params": model["params"], "stem": model["stem"],
                 "stem_missing": extra["stem_missing"], "target": target, "unit": str(model.get("unit") or ""),
                 "seed": seed})


def ask(rec: dict, role: str = "generate_hard") -> dict:
    """Program için §2zd yanıtını ister; kod reddederse hatasıyla bir kez onarım. → {"extra", "none", "error", "llm"}."""
    m = rec["model"]
    cand = removable(m, rec["mid"])
    if not cand:
        return {"extra": None, "error": "çıkarılabilir veri yok", "calls": 0}
    base = (load_prompt("2zd").replace("{output_language}", "Turkish").replace("{stem}", m["stem"])
            .replace("{code}", m["code"]).replace("{unit}", str(m.get("unit") or "(none)"))
            .replace("{candidates}", ", ".join(cand)))
    prompt, error = base, ""
    for k in range(2):
        r = IM._call(role, prompt)
        try:
            x = parse_json(r.text)
        except (json.JSONDecodeError, ValueError, TypeError):
            x = None
        if isinstance(x, dict) and x.get("none"):
            return {"extra": None, "none": str(x["none"])[:200], "calls": k + 1, "llm": r.model}
        if isinstance(x, dict):
            error = (cases(m, x, rec["mid"])["error"] if x.get("target") in cand
                     else "target listedeki adlardan biri değil")
            if not error:
                return {"extra": x, "calls": k + 1, "llm": r.model}
        else:
            error = "JSON okunamadı"
        prompt = (base + "\n\nYour previous answer could not be used. Previous answer:\n" + (r.text or "")[:8000]
                  + f"\n\nProblem found by code: {error}\nWrite the corrected JSON.")
    return {"extra": None, "error": error, "calls": 2}


def question(rec: dict, extra: dict, case: dict, lacking: bool) -> dict:
    """Durum → §2 şemasında soru (anahtar 0. şıkta; karıştırma _postprocess'te)."""
    m = rec["model"]
    o1, o2 = extra["others"]
    un = lambda name: UNSOLVABLE.format(name.strip().rstrip("."))  # noqa: E731
    notes = [str(n) for n in extra.get("skip_notes") or []] + ["", ""]
    traps = [str(n) for n in m.get("trap_notes") or []] + ["", "", ""]
    why = [f"Bu bilgi eksik değildir. {str(o.get('why') or '').strip()}" for o in (o1, o2)]
    if lacking:
        stem = case["part"]
        opts = [un(extra["target_name"]), un(o1["name"]), SOLVABLE.format(case["skips"][0]), SOLVABLE.format(case["skips"][1])]
        opt_notes = ["", why[0], notes[0], notes[1]]
        solution = [str(extra.get("why_missing") or "").strip(), why[0],
                    f"Bu yüzden {extra['target_name']} bilinmeden tek bir cevap bulunamaz."]
    else:
        stem = case["full"]
        opts = [SOLVABLE.format(case["key"]), un(o1["name"]), un(o2["name"]), SOLVABLE.format(case["wrongs"][0])]
        opt_notes = ["", why[0], why[1], traps[case["wrong_index"][0]]]
        solution = ["Verilenler yeterlidir.", *case["steps"]]
    quotes = [str(q) for q in m.get("evidence_quotes") or [] if str(q).strip()]
    return {"question": f"{stem}\n{ASK}", "type": "multiple_choice", "options": opts, "answer_index": 0,
            "answer": opts[0], "option_notes": opt_notes, "evidence_quote": quotes[0] if quotes else "",
            "evidence_quotes": quotes, "bloom_level": "apply", "difficulty": "hard", "solution": solution,
            "trap": None, "pattern": "missing_data"}


def build(rec: dict, extra: dict, lacking: bool, doc_chunks: list[dict], seed: str = "") -> dict | None:
    """Kanıtlanmış bir durumdan havuz kaydı (kod kontrolleri + şık karıştırma); doğrulama çağıranda."""
    from src.generation.generate import _postprocess
    from src.verification.checks import locate_evidence
    got = cases(rec["model"], extra, rec["mid"])["cases"]
    if not got:
        return None
    rnd = random.Random(hashlib.sha1(f"{rec['mid']}|{lacking}|{seed}".encode()).hexdigest())
    ctx = {}
    for qt in rec["model"].get("evidence_quotes") or []:
        kind, c = locate_evidence(str(qt), doc_chunks)
        if kind:
            ctx[c["id"]] = c
    if not ctx:
        return None
    unit = {"title": "Eksik bilgi", "pages": sorted({c["page"] for c in ctx.values()}), "chunks": list(ctx.values())}
    case = rnd.choice(got)
    it = _postprocess([question(rec, extra, case, lacking)], unit, rec.get("llm") or "kod")[0]
    it.update(material=rec["mid"], slot_type="missing_data", requested_difficulty="hard", case=case["p"],
              lacking=lacking)
    if isinstance(it["q"], dict):
        it["q"]["chain_id"] = rec["mid"]
    return it
