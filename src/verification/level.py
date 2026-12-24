"""Düzey denetimi: düzey, sorunun öğrenciden istediği işle tanımlanır.

  kolay  notta yazanı tanıma / hatırlama
  orta   notun TEK kuralını yeni bir duruma uygulama
  zor    notun 2-3 kuralını zincirleme uygulama (birinin sonucu öbürünün girdisi); her çeldirici bir adımdaki hatanın
         sonucu

Bugünkü cetvel (notsuz dikkatli çözümün düşünme çabası, difficulty.effective) kör okumayla zayıf uyuşuyordu (D2:
okumada zor 11 Argon sorusunun 4'üne zor dedi). Burada "zor hissettiriyor mu" sorulmaz; çözüm VERİ olarak
yazdırılır, düzeye kod karar verir:
  - üreticiden farklı aileden bir model (verify.verifier_role) soruyu ANAHTARI GÖRMEDEN notla çözer ve PROMPTS §4k'ye
    göre yazar: adımlar (her adımın dayandığı not cümlesi, önceki adımın sonucunu kullanıp kullanmadığı), tanımayla
    bulunup bulunamayacağı, yeni bir durum sorup sormadığı, öbür şıkların hangi adım hatasından çıktığı;
  - kod alıntılanan kuralları notta arar (checks.locate_evidence: uydurulmuş kural sayılmaz), ayrı kuralları ve bağımlı
    adımları sayar, denetçinin cevabını anahtarla karşılaştırır (farklıysa düzey yok: soru belirsiz olabilir).
"""

from __future__ import annotations

from rapidfuzz import fuzz

from src.textnorm import normalize_for_match as norm
from src.verification.checks import locate_evidence
from src.verification.verify import LETTERS, _fill, _judge

SAME_RULE = 85  # iki alıntı bu benzerlikte (rapidfuzz, normalleştirilmiş) aynı kural sayılır
HARD_TRAPS = 2  # zor: en az bu kadar çeldirici bir adım hatasından çıkmalı (üçü de beklenir; biri zayıf olabilir)


def context_of(it: dict, chunks: dict[str, dict]) -> str:
    return "\n\n".join(f"[s.{chunks[c]['page']}] {chunks[c]['text']}" for c in it.get("chunk_ids", []) if c in chunks)


def analyze(it: dict, chunks: dict[str, dict], role: str) -> dict:
    """Denetçinin çözümü (§4k) + modeli. Boş ya da ayrıştırılamayan yanıtta zincirdeki sıradaki model (_judge)."""
    q = it["q"]
    opts = {f"option_{c.lower()}": o for c, o in zip(LETTERS, q["options"])}
    r, out = _judge(role, _fill("4k", context=context_of(it, chunks), question=q["question"], **opts), 4000,
                    ("steps", "answer"))
    return {**out, "checker": r.model}


def _rules(steps: list, notes: list[dict]) -> tuple[list[int], int]:
    """(notta bulunan ayrı kuralların adım sıraları, notta bulunmayan alıntı sayısı). Aynı cümlenin ikinci alıntısı
    yeni kural sayılmaz."""
    found, seen, missing = [], [], 0
    for k, s in enumerate(steps):
        quote = str((s or {}).get("rule") or "").strip() if isinstance(s, dict) else ""
        if len(norm(quote)) < 8:
            continue
        kind, _ = locate_evidence(quote, notes)
        if kind is None:
            missing += 1
            continue
        if any(fuzz.ratio(norm(quote), x) >= SAME_RULE for x in seen):
            continue
        seen.append(norm(quote))
        found.append(k)
    return found, missing


def decide(a: dict, it: dict, chunks: dict[str, dict]) -> dict:
    """Denetçinin çözümünden düzey: {level: easy | medium | hard | None, why, rules, dependent, traps, agree, ...}."""
    q = it["q"]
    steps = a.get("steps") if isinstance(a.get("steps"), list) else []
    notes = [chunks[c] for c in it.get("chunk_ids", []) if c in chunks]
    found, missing = _rules(steps, notes)
    answer = str(a.get("answer") or "").strip().upper()[:1]
    key = LETTERS[q["answer_index"]]
    # bağımlılık: ilk kuraldan sonraki bir kural adımı (ya da arada bir hesap adımı üzerinden) önceki sonucu kullanıyor
    dependent = len(found) >= 2 and any(bool((steps[k] or {}).get("uses_previous")) for k in found[1:])
    opts = a.get("options") if isinstance(a.get("options"), dict) else {}
    traps = 0
    for c in LETTERS[:len(q["options"])]:
        if c == answer:
            continue
        try:
            traps += int((opts.get(c) or {}).get("step") or 0) >= 1
        except (TypeError, ValueError, AttributeError):
            pass
    recognition, new_case = a.get("recognition") is True, a.get("new_case") is True
    out = {"rules": len(found), "missing_rules": missing, "steps": len(steps), "dependent": dependent,
           "traps": traps, "recognition": recognition, "new_case": new_case, "answer": answer, "agree": answer == key,
           "checker": a.get("checker")}
    if not steps or not answer:
        return {**out, "level": None, "why": "denetçi çözüm yazmadı"}
    if answer != key:
        return {**out, "level": None, "why": f"denetçi {answer} buldu, anahtar {key} (soru belirsiz olabilir)"}
    if recognition:
        return {**out, "level": "easy", "why": "notta yazanı tanımakla bulunuyor"}
    if not new_case and len(found) <= 1:
        return {**out, "level": "easy", "why": "yeni bir durum yok, tek bilgi"}
    if len(found) >= 2 and dependent and traps >= HARD_TRAPS:
        return {**out, "level": "hard", "why": f"{len(found)} kural zincirleme, {traps} çeldirici adım hatasından"}
    why = ("kurallar birbirine bağlı değil" if len(found) >= 2 and not dependent else
           f"çeldiricilerin {traps}'i adım hatasından" if len(found) >= 2 else "tek kural yeni duruma")
    return {**out, "level": "medium", "why": why}


def check(it: dict, chunks: dict[str, dict], role: str) -> dict:
    """Tek çağrı: çözüm (§4k) → düzey kararı. Yalnızca çoktan seçmeli (öbürlerinde level None)."""
    if it["q"].get("type") != "multiple_choice" or len(it["q"].get("options") or []) != 4:
        return {"level": None, "why": "yalnızca dört şıklı çoktan seçmeli denetlenir"}
    a = analyze(it, chunks, role)
    return {**decide(a, it, chunks), "analysis": a}
