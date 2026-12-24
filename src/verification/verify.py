"""Kör doğrulama.

Doğrulayıcı, soruyu ÜRETEN modelden farklı bir model ailesidir ve cevap anahtarını görmez:
  çoktan seçmeli → şıklardan birini seçer (+ başka şık da destekleniyor mu?)
  doğru/yanlış    → SUPPORTED / CONTRADICTED / NOT_IN_CONTEXT
  kısa cevap      → kendi cevabını yazar; kodla ya da hakemle (§4d) karşılaştırılır
Ek olarak çoktan seçmeli sorular bağlamsız da sorulur (§6): doğru bilinirse 'low_source_dependence'.

Sonuç etiketleri: verified | needs_review | rejected  (+ gerekçe)
"""

from __future__ import annotations

import json
import re

from rapidfuzz import fuzz

from src.llm.models import ROLES
from src.llm.router import call
from src.prompts import load_prompt
from src.textnorm import normalize_for_match as norm

LETTERS = "ABCD"
CHECK_TR = {  # hesap sorusu red nedenleri (src/generation/compute.py) arayüzde okunur olsun
    "compute_error": "SymPy ifadesi hesaplanamadı",
    "compute_mismatch": "anahtar, kodun hesapladığı sonuç değil",
    "compute_two_correct": "başka bir şık da doğru sonuca eşit",
    "compute_text_mismatch": "şık metnindeki sayı şıkkın değeriyle çelişiyor",
    "all_none_option": "'hepsi / hiçbiri' şıkkı (soru yazım hatası)",
    "foreign_script": "metinde başka alfabeden sözcük (notta yok)",
}


# Aynı şirketin farklı adlı modelleri aynı aile (Gemma = Google = Gemini; *stral = Mistral). Ad önekine bakan kural
# bunları ayrı aile sanıp aile kuralını sessizce çiğnerdi.
_FAMILY_ALIASES = {"gemma": "gemini", "magistral": "mistral", "ministral": "mistral", "pixtral": "mistral",
                   "codestral": "mistral", "devstral": "mistral"}


def family(model: str) -> str:
    """'openai/gpt-oss-120b' → 'gpt-oss', 'qwen/qwen3.8-27b' → 'qwen', 'gemma-4-31b-it' → 'gemini'"""
    name = model.split("/")[-1]
    fam = re.split(r"[\d.-]", name, maxsplit=1)[0] if not name.startswith("gpt-oss") else "gpt-oss"
    return _FAMILY_ALIASES.get(fam, fam)


def verifier_role(generator: str, allow_candidates: bool = False, task: str = "verify") -> str:
    """Üreticiyle aynı aileden olmayan ONAYLI doğrulayıcılardan geçici bir rol zinciri kurar.

    Onaylı doğrulayıcı yoksa hata verir; kalite testinden geçmemiş bir modele sessizce düşmez.
    allow_candidates=True yalnızca model karşılaştırma pilotları içindir (ör. gpt-oss'un ürettiği soruları qwen doğrular).
    task="verify_math": hesap sorusunun kör çözümü (§4e) için ayrıca onaylanmış modeller.
    """
    from src.llm.models import CANDIDATES

    pool = list(ROLES[task])
    if allow_candidates:
        pool += list(CANDIDATES.get(task, {})) + list(ROLES["generate"])
    chain = list(dict.fromkeys(m for m in pool if family(m) != family(generator)))
    if not chain:
        raise RuntimeError(f"{generator} için farklı aileden ONAYLI doğrulayıcı yok (kalite kapısı)")
    role = f"_{task}_not_{family(generator)}{'_cand' if allow_candidates else ''}"
    ROLES[role] = chain
    return role


_PAIR = re.compile(r'"(\w+)"\s*:\s*("(?:[^"\\]|\\.)*"|true|false|null|-?\d+(?:\.\d+)?)')


def _unwrap(d):
    """gpt-oss yanıtın %19'unda asıl JSON'u "final" anahtarına sarıyor ({"final": {"choice": "B"}} ya da aynısı metin
    olarak); sarılı yanıt boş sayılıyordu → içi açılır."""
    if isinstance(d, dict) and set(d) == {"final"}:
        v = d["final"]
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except json.JSONDecodeError:
                return {}
        return v if isinstance(v, dict) else {}
    return d if isinstance(d, dict) else {}


def _json(text: str) -> dict:
    """Doğrulayıcı yanıtı. Bozuk JSON'da (ör. Nemotron'un 'reason' içinde kaçışsız tırnağı) basit alanlar tek tek
    çıkarılır ('A': 'correct', 'equivalent': true); hiçbiri yoksa {} → karar temkinli tarafta (incelenmeli) kalır."""
    try:
        return _unwrap(json.loads(text))
    except (json.JSONDecodeError, TypeError):
        pass
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    if m:
        try:
            return _unwrap(json.loads(m.group(0)))
        except json.JSONDecodeError:
            pass
    out = {}
    for k, v in _PAIR.findall(text or ""):
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v.strip('"')
    return out


def _fill(section: str, **kw: str) -> str:
    p = load_prompt(section)
    for k, v in kw.items():
        p = p.replace("{" + k + "}", v)
    return p


def _option_label(verdict: dict, key: str) -> tuple[str, str]:
    """Şık bazlı kararlar (§4a, §4e) → (etiket, gerekçe). Yalnızca anahtar 'correct' ise doğrulanır."""
    correct_opts = [c for c in LETTERS if verdict[c] == "correct"]
    if correct_opts == [key]:
        return "verified", "doğrulayıcı yalnızca anahtar şıkkı doğru buldu"
    if key in correct_opts:
        others = ",".join(c for c in correct_opts if c != key)
        return "needs_review", f"anahtar doğru ama {others} de doğru bulundu (birden çok doğru şık?)"
    if not correct_opts:
        return "needs_review", f"doğrulayıcı hiçbir şıkkı kesin doğru bulmadı (anahtar {key}: {verdict[key] or '?'})"
    return "needs_review", f"doğrulayıcı {','.join(correct_opts)} dedi, anahtar {key}"


def _judge(role: str, prompt: str, max_tokens: int, keys: tuple[str, ...]):
    """Doğrulayıcı çağrısı (JSON) → (yanıt, ayrıştırılmış alanlar). Boş ya da ayrıştırılamayan yanıt KARAR SAYILMAZ: aynı
    zincirde sıradaki modele sorulur. 2026-10-15: Nemotron'un boş yanıtı "hiçbir şık doğru değil" okunuyordu; zor
    soru pilotunda yanlış anahtarlı bir soru bu yüzden "yakalanmış" görünmüştü, doğru bir soru da elenmişti.
    Zincirde başka model kalmazsa boş karar döner (needs_review: eski davranış)."""
    from src.llm.router import AllModelsExhausted

    tried: list[str] = []
    r = call(role, prompt, json_mode=True, max_tokens=max_tokens)
    out = _json(r.text)
    while not any(str(out.get(k, "")).strip() for k in keys):
        tried.append(r.model)
        rest = [m for m in ROLES[role] if m not in tried]
        if not rest:
            break
        use = f"{role}_bos{len(tried)}"  # geçici rol: aynı zincir, boş dönen modeller çıkarılmış (models.reasoning ana rolü alır)
        ROLES[use] = rest
        try:
            r, out = (r2 := call(use, prompt, json_mode=True, max_tokens=max_tokens)), _json(r2.text)
        except AllModelsExhausted:
            # Yedek isteğe bağlı: kalanlar kapalı ya da hata veriyorsa boş karar kalır → needs_review. Yükseltilseydi bütün
            # doğrulama "modeller kapalı" diye beklemeye düşüyordu.
            break
    return r, out


def _options_verdict(role: str, prompt: str, max_tokens: int, key: str, keys: tuple[str, ...]):
    """Şık bazlı doğrulama (§4a, §4e) + ikinci görüş → (yanıt, alanlar, kararlar, etiket, gerekçe). "Hiçbir şık doğru
    değil" çoğu zaman doğrulayıcının soruyu çözemediğidir (çekimser), karar değil: zor soru pilotunda gpt-oss-20b
    "19 bit" sorusunda aralığın genişliğini atlayıp doğru soruyu eledi. Zincirdeki sıradaki doğrulayıcıya bir kez
    sorulur. Başka bir şıkkı doğru bulan (gerçek anlaşmazlık) ya da birden çok doğru gören ikinci görüşe gitmez:
    yanlış anahtarlı soruyu kabul etme riski artmasın (pilotta yanlış anahtarlı soru böyle yakalandı). 2026-10-17:
    anahtara açıkça "incorrect" diyen de ikinci görüşe GİTMEZ (çekimser değil, anlaşmazlık): bu yolla doğrulanan 5
    sorunun 4'ü hatalıydı (f(2,1) = 52 iken şıklarda 72, işçi probleminde x = 6 iken anahtar 12, kısıtı sağlamayan
    nokta, iki cevaplı çıkarım), 1'i doğruydu. Doğru soru önce."""
    r, out = _judge(role, prompt, max_tokens, keys)
    verdict = {c: str(out.get(c, "")).strip().lower() for c in LETTERS}
    label, why = _option_label(verdict, key)
    rest = [m for m in ROLES[role] if m != r.model]
    if label != "verified" and "correct" not in verdict.values() and verdict[key] != "incorrect" and rest:
        from src.llm.router import AllModelsExhausted
        ROLES[f"{role}_ikinci"] = rest
        try:
            r2, out2 = _judge(f"{role}_ikinci", prompt, max_tokens, keys)
        except AllModelsExhausted:  # ikinci görüş isteğe bağlı: alınamazsa ilk karar (needs_review) kalır
            return r, out, verdict, label, why
        verdict2 = {c: str(out2.get(c, "")).strip().lower() for c in LETTERS}
        label2, why2 = _option_label(verdict2, key)
        if r2.model != r.model:
            why = f"{why}; ikinci doğrulayıcı ({r2.model.split('/')[-1]}): {why2}"
            if label2 == "verified":
                r, out, verdict, label = r2, out2, verdict2, label2
    return r, out, verdict, label, why


# Öncül soruları: doğrulayıcı her öncüle doğru/yanlış der, kombinasyonu kod bulur. Ölçüldü, KAPALI kalıyor: sağlıklı
# ana doğrulayıcıyla §4a hatalıların 2/2'sini yakaladı, doğru soru kaybı 0/39; §4h 2/2 ve 1/39. Kapalıyken §4a.
PREMISE_VERIFY = False
_ROMAN = r"IV|V|I{1,3}"  # V: kombinasyon soruları beş maddeye kadar (src/generation/combo.py)
_STATEMENT = re.compile(rf"(?m)^\s*({_ROMAN})[.)]\s+\S")
_ASK_FALSE = re.compile(r"yanlış|söylenemez|ulaşılamaz|çıkarılamaz|doğru değil|olamaz", re.I)
_ASK_TRUE = re.compile(r"doğru|söylenebilir|ulaşılabilir|çıkarılabilir|yer alır", re.I)


def option_set(o) -> frozenset | None:
    """Öncül kombinasyonu şıkkı ("Yalnız II", "I ve III", "I, II ve III") → öncül kümesi; değilse None."""
    o = re.sub(r"^\s*(yalnız|sadece)\s+", "", str(o), flags=re.I).strip().rstrip(".")
    parts = [p for p in re.split(r"\s*,\s*|\s+ve\s+", o) if p]
    return frozenset(parts) if parts and all(re.fullmatch(_ROMAN, p) for p in parts) else None


def _premise_parts(q: dict) -> tuple[list[frozenset], list[str], bool] | None:
    """I-II-III sorusu mu? → (şıkların kombinasyonları, kökteki öncül numaraları, doğruları mı soruyor). Şıklar
    kombinasyon değilse, öncüller satır başında "I." diye bulunamazsa ya da sorunun doğruları mı yanlışları mı
    istediği anlaşılamazsa None (→ §4a)."""
    sets = [option_set(o) for o in q.get("options") or []]
    if None in sets:
        return None
    text = q.get("question", "")
    found = list(_STATEMENT.finditer(text))
    nums = list(dict.fromkeys(m.group(1) for m in found))
    if len(sets) != 4 or not nums or not set().union(*sets) <= set(nums):
        return None
    # Soru cümlesi öncüllerden sonra ("… hangileri doğrudur?") ya da önce ("… ilgili hangileri doğrudur?\nI. …")
    after = " ".join(x for x in text[found[-1].start():].split("\n")[1:] if x.strip())
    head = [x for x in re.split(r"[.\n]", text[:found[0].start()]) if x.strip()]
    ask = after if re.search(r"hangi", after, re.I) else (head[-1] if head else "")
    want_true = False if _ASK_FALSE.search(ask) else (True if _ASK_TRUE.search(ask) else None)
    return None if want_true is None else (sets, nums, want_true)


def _premise_label(judged: dict, sets: list[frozenset], want_true: bool, key: int) -> tuple[str | None, str]:
    """Öncül kararları → (etiket, gerekçe); bir öncülde karar yoksa (None, …): çekimser."""
    if any(v not in ("true", "false") for v in judged.values()):
        return None, "doğrulayıcı en az bir öncülde karar veremedi"
    target = frozenset(n for n, v in judged.items() if (v == "true") == want_true)
    match = [i for i, s in enumerate(sets) if s == target]
    shown = f"{'doğru' if want_true else 'yanlış'} öncüller: {', '.join(sorted(target)) or 'hiçbiri'}"
    if match == [key]:
        return "verified", f"öncül öncül doğrulandı ({shown})"
    if not match:
        return "needs_review", f"öncül öncül: {shown}; bu kombinasyon şıklarda yok"
    return "needs_review", f"öncül öncül: {shown} → {LETTERS[match[0]]}, anahtar {LETTERS[key]}"


def _premise_verdict(role: str, q: dict, context: str, parts: tuple, key: int):
    """§4h + çekimserde (bir öncülde karar yok) sıradaki doğrulayıcıya bir kez → (yanıt, alanlar, şık kararları,
    etiket, gerekçe). Kararını vermiş ama anahtardan ayrılan doğrulayıcı ikinci görüşe gitmez (§4a ile aynı ilke)."""
    sets, nums, want_true = parts
    keys = ", ".join(f'"{n}": "true|false|unknown"' if i == 0 else f'"{n}": "..."' for i, n in enumerate(nums))
    prompt = _fill("4h", context=context, question=q["question"], statement_keys=keys)

    def ask(r_role: str):
        r, out = _judge(r_role, prompt, 800, tuple(nums))
        judged = {n: str(out.get(n, "")).strip().lower() for n in nums}
        return r, out, judged, *_premise_label(judged, sets, want_true, key)

    r, out, judged, label, why = ask(role)
    rest = [m for m in ROLES[role] if m != r.model]
    if label is None and rest:
        from src.llm.router import AllModelsExhausted
        ROLES[f"{role}_ikinci"] = rest
        try:
            r2, out2, judged2, label2, why2 = ask(f"{role}_ikinci")
            if r2.model != r.model:
                why = f"{why}; ikinci doğrulayıcı ({r2.model.split('/')[-1]}): {why2}"
                if label2 is not None:
                    r, out, judged, label = r2, out2, judged2, label2
        except AllModelsExhausted:  # ikinci görüş isteğe bağlı
            pass
    decided = all(v in ("true", "false") for v in judged.values())
    target = frozenset(n for n, v in judged.items() if (v == "true") == want_true)
    verdict = {c: ("correct" if sets[i] == target else "incorrect") if decided else "unknown"
               for i, c in enumerate(LETTERS)}  # arayüz ve kayıt şık kararı bekliyor
    return r, {**out, "statements": judged}, verdict, label or "needs_review", why


def verify_mcq(q: dict, context: str, role: str, light: bool = False) -> dict:
    opts = {f"option_{c.lower()}": o for c, o in zip(LETTERS, q["options"])}
    key = LETTERS[q["answer_index"]]
    # Kodla kurulan kombinasyon sorularında (combo.py) her zaman öncül öncül: maddeler bağımsız, kombinasyonu kod bilir
    premise = _premise_parts(q) if PREMISE_VERIFY or str(q.get("pattern") or "").startswith("combo") else None
    if premise:
        r, out, verdict, label, why = _premise_verdict(role, q, context, premise, q["answer_index"])
    else:
        r, out, verdict, label, why = _options_verdict(role, _fill("4a", context=context, question=q["question"], **opts),
                                                       800, key, tuple(LETTERS))
    if light:  # yalnızca ana doğrulama; bilgi amaçlı §6/§6b atlanır (token bütçesi kısıtlı deneyler için)
        return {"label": label, "why": why, "verifier": r.model, "verifier_reason": out.get("reason", ""),
                "option_verdicts": verdict}
    # Bağlamsız tahmin testi (§6) ve yalnızca-şıklar testi (§6b). Boş yanıt "yanlış tahmin" değildir: sıradaki modele
    # sorulur, hiçbiri yanıtlamazsa None (bilinmiyor) kalır.
    def guess(prompt: str):
        pick = str(_judge(role, prompt, 300, ("choice",))[1].get("choice", "")).strip().upper()[:1]
        return pick == key if pick else None
    return {"label": label, "why": why, "verifier": r.model, "verifier_reason": out.get("reason", ""),
            "option_verdicts": verdict, "closed_book_correct": guess(_fill("6", question=q["question"], **opts)),
            "choices_cue": guess(_fill("6b", **opts))}


def evidence_check(q: dict, role: str) -> dict:
    """Kanıt alıntısı cevap anahtarını destekliyor mu. Kör değil: denetleyici anahtarı görür ama anahtara karar vermez (onu
    kör doğrulayıcı yaptı), yalnızca alıntıya bakar. → {"label": supports | partial | other | unrelated | "" (yanıt
    yok), "reason", "checker"}."""
    opts = {f"option_{c.lower()}": o for c, o in zip(LETTERS, q["options"])}
    key = LETTERS[q["answer_index"]]
    prompt = _fill("4i", question=q["question"], key=f"{key}) {q['options'][q['answer_index']]}",
                   quote=q.get("evidence_quote", ""), **opts)
    r, out = _judge(role, prompt, 800, ("label",))
    return {"label": str(out.get("label", "")).strip().lower(), "reason": out.get("reason", ""), "checker": r.model}


COMPLETE_SLOTS = ("code_chain", "code_model")
COMPLETE_KINDS = ("chain", "combo", "misconception_premises", "matching", "story", "cloze", "ordering", "own_question", "figure")


def needs_missing_check(it: dict) -> bool:
    """Modelin serbest yazdığı soru mu. Kodla kurulan (zincir, öncüllü, eşleştirme, sıralama), hocanın kendi sorusu ve
    görselli soru sorulmaz: verileri metne kod koyar ya da veri şeklin içindedir."""
    q = it["q"]
    return (q["type"] in ("multiple_choice", "short_answer") and it.get("slot_type") not in COMPLETE_SLOTS
            and not q.get("figure") and not str(q.get("pattern") or "").startswith(COMPLETE_KINDS))


def missing_check(q: dict, role: str) -> dict:
    """Soru kendi metniyle çözülebiliyor mu, yoksa bir verisi unutulmuş mu. Not ve anahtar gösterilmez: §4a'nın
    doğrulayıcısı notu okuduğu için boşluğu slaytın örneğinden dolduruyor ve fark etmiyor (Booth sorusu: M
    verilmemişti). "Eksik" demek için denetleyici o veriye iki değer verip iki ayrı cevap bulmalı; bulamadıysa ya da
    cevaplar aynıysa soru tamdır. Eksik dediyse itiraz bir kez daha sorulur (§4m): dersi çalışmış öğrenciyi
    gerçekten durdurur mu, titizlik mi. → {"missing": eksik veri ya da "", "example", "checker", "pedantic"}."""
    opts = "Options:\n" + "\n".join(f"{c}) {o}" for c, o in zip(LETTERS, q["options"])) if q["type"] == "multiple_choice" else ""
    r, out = _judge(role, _fill("4l", question=q["question"], options=opts), 1500, ("complete",))
    one, two = (" ".join(str(out.get(f"answer_{k}") or "").split()).lower() for k in (1, 2))
    lost = str(out.get("missing") or "").strip()
    base = {"missing": "", "checker": r.model, "reason": out.get("reason", ""), "example": "", "pedantic": ""}
    if not (str(out.get("complete", "")).strip().lower() == "no" and lost and one and two and one != two):
        return base
    example = f"{out.get('value_1')} → {out.get('answer_1')}; {out.get('value_2')} → {out.get('answer_2')}"
    r, out = _judge(role, _fill("4m", question=q["question"], options=opts, missing=lost, example=example), 1200, ("verdict",))
    valid = str(out.get("verdict", "")).strip().lower() == "valid"
    return {**base, "example": example, "missing": lost if valid else "", "pedantic": "" if valid else lost, "student": out.get("student", "")}


def verify_computed(q: dict, computed: dict, context: str, role: str) -> dict:
    """Hesap sorusu (§4e): doğrulayıcı soruyu yalnızca metinden kör çözer; ifade, çözüm ve anahtar gösterilmez.
    Kod (SymPy) modelin kendi ifadesini doğruladı; burada sorulan şeyin o ifade olduğu doğrulanır."""
    from src.generation.compute import numbers_in

    mcq = q["type"] == "multiple_choice"
    options = ("Options:\n" + "\n".join(f"{c}) {o}" for c, o in zip(LETTERS, q["options"]))) if mcq else ""
    prompt = _fill("4e", context=context, question=q["question"], options=options)
    if mcq:
        r, out, verdict, label, why = _options_verdict(role, prompt, 2000, LETTERS[q["answer_index"]],
                                                       ("result", *LETTERS))
    else:
        r, out = _judge(role, prompt, 2000, ("result",))
    result = str(out.get("result", "")).strip()
    base = {"verifier": r.model, "verifier_reason": out.get("reason", ""), "blind_answer": result,
            "computed_value": computed.get("value")}
    if mcq:
        if label == "verified":
            why = "kod hesabı ve kör çözüm aynı şıkkı buldu"
        return {"label": label, "why": why, "option_verdicts": verdict, **base}
    target = numbers_in(computed.get("value", ""))
    if len(target) == 1 and target[0] in numbers_in(result):
        return {"label": "verified", "why": "kod hesabı ve kör çözüm aynı sonucu buldu", **base}
    j = call(role, _fill("4d", question=q["question"], answer_1=q["answer"], answer_2=result or "(boş)"),
             json_mode=True, max_tokens=300)
    eq = _json(j.text)
    label = "verified" if eq.get("equivalent") is True else "needs_review"
    return {"label": label, "why": ("hakem: kör çözüm eşdeğer" if label == "verified" else
                                    f"kör çözüm farklı: {result or '?'} (kod: {computed.get('value')})"), **base}


def verify_tf(q: dict, context: str, role: str) -> dict:
    r, out = _judge(role, _fill("4b", context=context, question=q["question"]), 600, ("label",))
    lab = str(out.get("label", "")).upper()
    want = "SUPPORTED" if q["answer"] == "true" else "CONTRADICTED"
    if lab == want:
        label, why = "verified", f"metin ifadeyi {'destekliyor' if want == 'SUPPORTED' else 'çürütüyor'}"
    elif lab == "NOT_IN_CONTEXT":
        label, why = "rejected", "ifade metinde yok: doğru ya da yanlış olduğu dokümandan anlaşılamaz"
    else:
        label, why = "needs_review", f"doğrulayıcı {lab or '?'} dedi, beklenen {want}"
    return {"label": label, "why": why, "verifier": r.model, "verifier_reason": out.get("reason", "")}


def verify_short(q: dict, context: str, role: str) -> dict:
    r = call(role, _fill("4c", context=context, question=q["question"]), max_tokens=400)
    blind = r.text.strip()
    if "INSUFFICIENT_CONTEXT" in blind:
        return {"label": "needs_review", "why": "doğrulayıcı bağlamda cevap bulamadı", "verifier": r.model,
                "blind_answer": blind}
    a, b = norm(blind), norm(q["answer"])
    if a == b or fuzz.token_set_ratio(a, b) >= 90:
        return {"label": "verified", "why": "kör cevap aynı (kodla eşleşti)", "verifier": r.model, "blind_answer": blind}
    j = call(role, _fill("4d", question=q["question"], answer_1=q["answer"], answer_2=blind), json_mode=True,
             max_tokens=300)
    eq = _json(j.text)
    label = "verified" if eq.get("equivalent") is True else "needs_review"
    return {"label": label, "why": ("hakem: eşdeğer" if label == "verified" else "hakem: farklı cevap"),
            "verifier": r.model, "blind_answer": blind, "verifier_reason": eq.get("reason", "")}


def verify_new(item: dict, chunks_by_id: dict[str, dict], light: bool = True) -> dict:
    """Havuza girecek yeni sorunun tam denetimi (sınav isteği, not işleme, kart): kör doğrulama + eksik veri. Doğrulanan
    sorunun verisi eksikse incelemeye düşer, öğrenciye gösterilmez."""
    v = verify_item(item, chunks_by_id, light=light)
    if v["label"] != "verified" or not needs_missing_check(item):
        return v
    m = missing_check(item["q"], verifier_role(item["model"]))
    if m["missing"]:
        return {**v, "label": "needs_review", "why": f"sorunun verisi eksik: {m['missing']}", "missing": m}
    return {**v, "complete": True}


def verify_item(item: dict, chunks_by_id: dict[str, dict], light: bool = False,
                allow_candidates: bool = False) -> dict:
    """Kod kontrolünden geçmiş bir soruyu doğrular; reddedilmişlere dokunmaz. (Üretimde verify_new; ölçümler bunu çağırır.)"""
    if item["check"]["status"] == "rejected":
        return {"label": "rejected", "why": "kod kontrolü: " + ", ".join(CHECK_TR.get(r, r) for r in item["check"]["rejected"])}
    context = "\n\n".join(f"[s.{chunks_by_id[c]['page']}] {chunks_by_id[c]['text']}" for c in item["chunk_ids"])
    q = item["q"]
    if q.get("figure"):  # görselli soru: doğrulayıcı metin modeli, şekli görme modelinin dökümünden okur
        f = q["figure"]
        context += f"\n\n[şekil, s.{f['page']}] {f.get('title', '')}\n{f.get('description', '')}"
    if q.get("compute"):
        role = verifier_role(item["model"], allow_candidates=allow_candidates, task="verify_math")
        return verify_computed(q, item["check"].get("computed", {}), context, role)
    role = verifier_role(item["model"], allow_candidates=allow_candidates)
    if q["type"] == "multiple_choice":
        return verify_mcq(q, context, role, light=light)
    fn = {"true_false": verify_tf, "short_answer": verify_short}[q["type"]]
    return fn(q, context, role)
