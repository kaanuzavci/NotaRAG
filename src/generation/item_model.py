"""Kod-önce soru modeli. Model, malzeme haritasındaki bir kural + tuzağı için bir kez küçük bir Python programı yazar:
parametre aralıkları, doğru işlem (solve), üç hatalı işlem (trap_1-3: notun tuzağı + iki gerçek hata), çözüm
adımları (steps) ve kök şablonu. Soruyu kod kurar:
  1. program AST beyaz listesinden geçer (içe aktarma, sınıf, while, lambda, "_" ile başlayan ad, izinsiz öznitelik
     yok; yalnızca izinli yerleşik işlevler) ve ayrı süreçte süre sınırıyla çalışır (compute.py'nin yöntemi);
  2. kod durumları örnekler ve yalnızca anahtar ile üç tuzak sonucunun DÖRT AYRI cevap olduğu durumu tutar: her hata
     cevabı değiştirir (bayraksız sınır devrede), çeldiriciler öğrencinin gerçek hatalarının sonucu olur;
  3. kök, şıklar ve çözüm adımları aynı değerlerden üretilir: anahtar ↔ çözüm ↔ kök tutarsızlığı olamaz;
  4. soru bugünkü yoldan geçer (şema, kanıt alıntısı, şık denetimleri, karıştırma; sonra kör doğrulama ve düzey).
Neden: düzyazıyla "zor yaz" denemeleri okumada %17-36'da kaldı; okumada zor çıkanların biçimi (somut durumda bağımlı
adımlar, bayraksız sınır, kısa değer cevap) kodla zorunlu kılınır (CBIT, arXiv 2511.07932; Gierl'in "radikal"leri).
Bir program birçok farklı durum verir (kapasite: `capacity`), sonraki sorular milisaniyede."""

from __future__ import annotations

import ast
import atexit
import builtins
import json
import multiprocessing as mp
import random
import re
import threading
import time

from src.llm.router import call, parse_json
from src.prompts import load_prompt
from src.textnorm import number_suffix

LANG_NAMES = {"tr": "Turkish", "en": "English"}
# "set" 2026-11-24'te eklendi: zincir programı onu kullandığı için düştü (fizik notu); kümede yan etki yok
FUNCS = {"abs", "all", "any", "bin", "bool", "divmod", "enumerate", "float", "format", "int", "len", "list", "max",
         "min", "pow", "range", "reversed", "round", "set", "sorted", "str", "sum", "tuple", "zip"}
ATTRS = {"join", "split", "replace", "upper", "lower", "strip", "zfill", "count", "startswith", "endswith", "rjust",
         "ljust", "append", "extend", "index", "isdigit", "get", "items", "keys", "values"}  # istemdekinden geniş: zararsız
KEYWORDS = {"reverse", "key"}
_NODES = (ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign, ast.AugAssign, ast.If, ast.For,
          ast.Break, ast.Continue, ast.Pass, ast.Expr, ast.BinOp, ast.BoolOp, ast.UnaryOp, ast.Compare, ast.IfExp,
          ast.Call, ast.keyword, ast.Name, ast.Load, ast.Store, ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set,
          ast.Subscript, ast.Slice, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.comprehension,
          ast.JoinedStr, ast.FormattedValue, ast.Attribute, ast.operator, ast.unaryop, ast.cmpop, ast.boolop)
MAX_CODE = 8000
MAX_STR = 40  # dizgi cevabın en çok uzunluğu (şık kısa değer / durum olsun; 2026-11-24'te 25 → 40: kavramsal
                    # notta cevap iki kararın birleşimi olabiliyor, "bozuk; verilir ve bildirilir", PROMPTS §2u)
TRIES = 400         # örneklenen durum
KEEP = 60           # tutulan uygun durum (kapasite bunların sayısı; tavan)
TIMEOUT = 10
_FIELD = re.compile(r"\{([A-Za-z]\w*)\}(['’][a-zçğıöşü]+\b)?")
# Python 3.11'de ast.parse iş parçacıklarında aynı anda çağrılınca "AST constructor recursion depth mismatch"
# (SystemError) verebiliyor: İz B ölçümü 8 paralel ölçümde bununla düştü. Ayrıştırma tek sırada.
_PARSE_LOCK = threading.Lock()


NEED = ("solve", "trap_1", "trap_2", "trap_3", "steps")


def validate(code: str, need: tuple[str, ...] = NEED) -> str | None:
    """Program güvenli ve izinli mi? Sorun varsa açıklama, yoksa None. need: bulunması gereken işlevler (zincir
    modelinde step_1, step_2, wrong_1-3, explain: chain_model)."""
    if not isinstance(code, str) or not code.strip():
        return "boş program"
    if len(code) > MAX_CODE:
        return "program çok uzun"
    try:
        with _PARSE_LOCK:
            tree = ast.parse(code)
    except SyntaxError as e:
        return f"sözdizimi hatası: {e.msg} (satır {e.lineno})"
    names = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            names.add(node.name)
        elif not isinstance(node, (ast.Assign, ast.Expr)):
            return f"üst düzeyde izinsiz yapı: {type(node).__name__}"
    for node in ast.walk(tree):
        if not isinstance(node, _NODES):
            return f"izinsiz yapı: {type(node).__name__}"
        if isinstance(node, ast.FunctionDef) and (node.decorator_list or node.args.vararg or node.args.kwarg):
            return "süsleyici ya da *args yok"
        for ident in (getattr(node, "id", None), getattr(node, "name", None) if isinstance(node, ast.FunctionDef) else None,
                      getattr(node, "arg", None) if isinstance(node, (ast.arg, ast.keyword)) else None):
            if isinstance(ident, str) and ident.startswith("_"):
                return f"izinsiz ad: {ident}"
        if isinstance(node, ast.Attribute) and node.attr not in ATTRS:
            return f"izinsiz öznitelik: {node.attr}"
        if isinstance(node, ast.keyword) and node.arg not in KEYWORDS:
            return f"izinsiz anahtar kelime: {node.arg}"
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str, bool, type(None))):
            return "izinsiz sabit"
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and isinstance(node.right, ast.Constant) \
                and isinstance(node.right.value, (int, float)) and abs(node.right.value) > 64:
            return "üs çok büyük"
    for fn in need:
        if fn not in names:
            return f"{fn} işlevi yok"
    return None


# ---------------------------------------------------------------- biçim (işçi süreçte de kullanılır)

def number_text(v: float | int, language: str = "tr") -> str:
    """Sayı → şık metni: tam sayı olduğu gibi; ondalık 1-3 basamak (büyüklüğe göre), Türkçede virgül."""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        v = int(v)
    if isinstance(v, int):
        return str(v)
    digits = 1 if abs(v) >= 100 else 2 if abs(v) >= 1 else 3
    s = f"{v:.{digits}f}".rstrip("0").rstrip(".")
    return s.replace(".", ",") if language == "tr" else s


_NUM = r"[-+]?\d+(?:\.\d+)?"
_NUM_STR = re.compile(rf"{_NUM}(?:\s*[-+]\s*\d+(?:\.\d+)?)?\s*[jλπ]?")


def text_number(s: str, language: str = "tr", bare: bool = True) -> str:
    """Programın metin olarak verdiği sayı ("28.0j", "-14.0 + 14.0j", "0.75λ") → Türkçe yazım. Bütünü sayı olmayan metne
    dokunulmaz; bare=False: j, λ, π taşımayan yalın sayıya da ("1.1" sürüm numarası olabilir)."""
    if language != "tr" or not _NUM_STR.fullmatch(s) or not (bare or s[-1] in "jλπ"):
        return s
    return re.sub(r"(\d+)\.(\d+)", lambda m: m.group(1) + ("," + d if (d := m.group(2).rstrip("0")) else ""), s)


def value_text(v, unit: str = "", language: str = "tr") -> str | None:
    """Sonuç → şık metni (birimiyle). Desteklenmeyen tür ya da uzun dizgi: None."""
    if isinstance(v, (list, tuple)):
        v = " ".join(str(x) for x in v)
    if isinstance(v, str):
        v = text_number(v.strip(), language)
        return v if 0 < len(v) <= MAX_STR else None
    if not isinstance(v, (int, float)) or isinstance(v, bool) or v != v or v in (float("inf"), float("-inf")):
        return None
    s, unit = number_text(v, language), unit.strip()  # model birimi " ns" diye yazabiliyor: "9 yol"
    if not unit:
        return s
    if unit == "%":
        return "%" + s
    return s + unit if unit[0] in ".'’" else f"{s} {unit}"


def given_text(v: float | int, language: str = "tr") -> str:
    """Kökteki verilen sayı: şıktaki gibi yuvarlanmaz."""
    s = number_text(v, language)
    if isinstance(v, bool) or not isinstance(v, float) or v.is_integer():
        return s
    exact = f"{v:.10g}"
    if "e" in exact or float(s.replace(",", ".")) == v:
        return s
    return exact.replace(".", ",") if language == "tr" else exact


def render(stem: str, values: dict, language: str = "tr") -> str | None:
    """Kök şablonu → kök. Şablonda bilinmeyen alan ya da artık süslü parantez: None. Sayılar given_text ile; Türkçede
    sayıdan sonraki ek sayının okunuşuna uydurulur (şablonda tek ek yazılı: "{v}'tür" → "56'dır", textnorm.number_suffix)."""
    def one(m: re.Match) -> str:
        if m.group(1) not in values:
            raise KeyError(m.group(1))
        v, tail = values[m.group(1)], m.group(2) or ""
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return text_number(str(v), language, bare=False) + tail
        s = given_text(v, language)
        if tail and language == "tr":
            tail = tail[0] + number_suffix(s, tail[1:], percent=m.string[:m.start()].endswith("%"))
        return s + tail
    try:
        out = _FIELD.sub(one, stem)
    except KeyError:
        return None
    return None if "{" in out or "}" in out else out


# ---------------------------------------------------------------- işçi süreç

def _sample(spec: dict, rnd: random.Random) -> dict:
    p = {}
    for name, s in spec.items():
        if isinstance(s, dict) and "choices" in s and s["choices"]:
            p[name] = rnd.choice(list(s["choices"]))
        elif isinstance(s, dict) and "min" in s and "max" in s:
            lo, hi, step = int(s["min"]), int(s["max"]), max(1, int(s.get("step") or 1))
            p[name] = rnd.randrange(lo, hi + 1, step) if hi >= lo else lo
        else:
            raise ValueError(f"parametre tanımı anlaşılmadı: {name}")
    return p


def _cases_worker(payload: dict) -> dict:
    """Programı kısıtlı ad alanında çalıştır, durumları örnekle; uygun durumlar (dört ayrı cevap) ve sayımlar."""
    safe = {name: getattr(builtins, name) for name in FUNCS}
    ns = {"__builtins__": safe}
    try:
        exec(compile(ast.parse(payload["code"]), "<soru modeli>", "exec"), ns)  # noqa: S102 — validate() sonrası
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"program yüklenemedi: {type(e).__name__}: {str(e)[:120]}"}
    fn = {k: ns.get(k) for k in ("solve", "trap_1", "trap_2", "trap_3", "steps", "valid", "given")}
    rnd = random.Random(payload["seed"])
    unit, lang, stem = payload["unit"], payload["language"], payload["stem"]
    cases, seen, errors = [], set(), {}
    stats = {"tried": 0, "valid": 0, "four": 0}

    def err(kind: str, e: Exception) -> None:
        errors.setdefault(kind, f"{type(e).__name__}: {str(e)[:100]}")

    for _ in range(payload["tries"]):
        stats["tried"] += 1
        try:
            p = _sample(payload["params"], rnd)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"parametreler: {e}"}
        key_p = json.dumps(p, sort_keys=True, ensure_ascii=False)
        if key_p in seen:
            continue
        seen.add(key_p)
        try:
            if fn["valid"] and not fn["valid"](dict(p)):
                continue
        except Exception as e:  # noqa: BLE001
            err("valid", e)
            continue
        stats["valid"] += 1
        try:
            outs = [fn[k](dict(p)) for k in ("solve", "trap_1", "trap_2", "trap_3")]
        except Exception as e:  # noqa: BLE001
            err("solve/trap", e)
            continue
        texts = [value_text(v, unit, lang) for v in outs]
        if any(t is None for t in texts):
            errors.setdefault("value", f"desteklenmeyen sonuç: {[type(v).__name__ for v in outs]} {str(outs)[:80]}")
            continue
        if len({t.casefold() for t in texts}) < 4:
            continue
        stats["four"] += 1
        try:
            shown = {**p, **(fn["given"](dict(p)) if fn["given"] else {})}
            steps = [str(s) for s in fn["steps"](dict(p))]
        except Exception as e:  # noqa: BLE001
            err("given/steps", e)
            continue
        question = render(stem, shown, lang)
        if question is None:
            errors.setdefault("stem", "kökte bilinmeyen alan ya da süslü parantez")
            continue
        bare = value_text(outs[0], "", lang)
        if re.search(rf"(?<![\w,.]){re.escape(bare)}(?![\w,]|\.\d)", question):
            errors.setdefault("leak", "anahtar kökte yazılı")
            continue
        if len(cases) < payload["keep"]:
            cases.append({"p": p, "question": question, "options": texts, "steps": steps[:8]})
    return {"ok": bool(cases), "cases": cases, **stats,
            "error": "" if cases else ("dört ayrı cevap veren durum yok; " + "; ".join(f"{k}: {v}" for k, v in errors.items()))[:400],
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


def cases(model: dict, seed: str, language: str = "tr", tries: int = TRIES, keep: int = KEEP) -> dict:
    """Bir soru modelinden uygun durumlar → {"ok", "cases": [{p, question, options (anahtar önce), steps}], "tried",
    "valid", "four", "error"}. Program önce beyaz listeden geçer; ayrı süreçte TIMEOUT saniye."""
    global _pool
    problem = validate(model.get("code"))
    if problem:
        return {"ok": False, "error": f"program reddedildi: {problem}", "cases": []}
    if not isinstance(model.get("params"), dict) or not model["params"]:
        return {"ok": False, "error": "params yok", "cases": []}
    if not isinstance(model.get("stem"), str) or len(model["stem"]) < 15:
        return {"ok": False, "error": "kök şablonu yok", "cases": []}
    payload = {"code": model["code"], "params": model["params"], "stem": model["stem"], "unit": str(model.get("unit") or ""),
               "language": language, "seed": seed, "tries": tries, "keep": keep}
    try:
        return _get_pool().apply_async(_cases_worker, (payload,)).get(TIMEOUT)
    except mp.TimeoutError:
        _pool.terminate()
        _pool = None
        return {"ok": False, "error": f"program {TIMEOUT} sn içinde bitmedi", "cases": []}


# ---------------------------------------------------------------- model isteği ve soru

def _prompt(slot: dict, language: str) -> str:
    unit = (f"### Unit — pages {slot['unit']['pages']}\nMaterial:\n{slot['material_text']}\n"
            f"Context:\n{slot['unit']['text']}\n")
    return (load_prompt("2p").replace("{output_language}", LANG_NAMES.get(language, language))
            .replace("{unit}", unit))


BUSY_TRIES = 6  # geçici yoğunlukta (Vertex 429 / 503) en çok bu kadar bekleyip aynı zincirle yeniden dene


def _call(role: str, prompt: str, think: str | None = None, max_tokens: int = 16000):
    """Geçici yoğunlukta beklenir, yedeğe geçilmez. Kota dolması gibi kalıcı durum çağırana gider. think: Gemini düşünme
    düzeyi."""
    from src.llm.router import AllModelsExhausted
    for k in range(BUSY_TRIES):
        try:
            return call(role, prompt, json_mode=True, max_tokens=max_tokens, temperature=0.4, think=think)
        except AllModelsExhausted as e:
            if not e.transient or k == BUSY_TRIES - 1:
                raise
            time.sleep(min(120, max(30, e.retry_in or 0) * (k + 1)))


def ask(slot: dict, language: str = "tr", role: str = "generate_hard", seed: str = "") -> dict:
    """Yuva için soru modeli iste, durumlarını kur. Program kurulamazsa hatasıyla bir kez onarım istenir.
    Dönen: {"model": {...} | None, "result": cases() sonucu, "calls": [{"model", "sec"}], "none": neden}."""
    base = _prompt(slot, language)
    prompt, calls, last = base, [], {"ok": False, "error": "", "cases": []}
    for attempt in range(2):
        t0 = time.time()
        r = _call(role, prompt)
        calls.append({"model": r.model, "sec": round(time.time() - t0, 1)})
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
        if attempt == 0:  # onarım: aynı istem + önceki yanıt + hata (önbellek anahtarı değişir)
            prompt = (base + "\n\nYour previous answer could not be used. Previous answer:\n" + (r.text or "")[:12000]
                      + f"\n\nProblem found by code: {last.get('error')}\nWrite the corrected JSON.")
    return {"model": None, "result": last, "calls": calls}


def raw_question(model: dict, case: dict) -> dict:
    """Uygun durum → §2 şemasında soru (anahtar 0. şıkta; karıştırma _postprocess'te)."""
    notes = [str(n) for n in (model.get("trap_notes") or [])][:3]
    quotes = [str(q) for q in (model.get("evidence_quotes") or []) if str(q).strip()]
    return {"question": case["question"], "type": "multiple_choice", "options": list(case["options"]),
            "answer_index": 0, "answer": case["options"][0],
            "option_notes": [""] + notes if len(notes) == 3 else None,
            "evidence_quote": quotes[0] if quotes else "", "evidence_quotes": quotes,
            "bloom_level": "apply", "difficulty": "hard", "solution": case["steps"],
            "trap": notes[0] if notes else None, "pattern": "rule_application"}


def build(slot: dict, made: dict, k: int = 0, level: str = "hard") -> dict | None:
    """ask() sonucunun k. durumundan havuz kaydı (bugünkü şema + kod denetimleri + karıştırma). level "medium": orta
    sınavın tek kurallı kod sorusu: çeşit sınırı program başına (chain_id)."""
    from src.generation.generate import _postprocess
    if not made.get("model") or not made["result"].get("cases"):
        return None
    case = made["result"]["cases"][k % len(made["result"]["cases"])]
    raw = {**raw_question(made["model"], case), "difficulty": level}
    out = _postprocess([raw], slot["unit"], made.get("llm") or "kod")
    if not out:
        return None
    it = out[0]
    if level == "medium":
        it["q"]["chain_id"] = slot.get("type_id") or slot.get("mid")
    it.update(material=slot.get("mid"), slot_type="code_model", requested_difficulty=level, case=case["p"],
              item_model={k2: made["model"].get(k2) for k2 in ("params", "code", "stem", "unit", "trap_notes",
                                                                  "evidence_quotes")},
              capacity={k2: made["result"].get(k2) for k2 in ("tried", "valid", "four")} | {"cases": len(made["result"]["cases"])})
    return it
