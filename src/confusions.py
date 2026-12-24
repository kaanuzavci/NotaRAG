"""Karıştırdıklarım: kişinin yanlış cevaplarından, hangi iki kavramı birbirine karıştırdığı. LLM yok.

Yanlış cevap iki türden biriyse girer:
  pair      : doğru şık da seçilen şık da kısa bir kavram adı ("Organizasyon" yerine "Mimari").
  statement : öncüllü soruda yanlış değerlendirilen yargı ("I ve III" yerine "I ve II" → III atlandı, II doğru sanıldı);
              yalnızca kökü durum anlatmayan sorudan ("Aşağıdakilerden hangileri doğrudur?"): yargı tek başına anlaşılsın.
Sayı seçilen, sıralama ya da eşleştirme listesi ("LAN, MAN, WAN") ve uzun cümle şıklı yanlışlar girmez: orada karışan iki kavram yoktur, yeri yanlış defteridir.
Yalnızca defterde hâlâ duran sorular (past.wrongs); aynı çift başka soruda da karıştıysa sayısı artar.
"""

from __future__ import annotations

import re

from src.past import wrongs
from src.textnorm import normalize_for_match as norm
from src.textnorm import stem_blocks, tr_lower

TERM_WORDS = 5   # kavram adı en çok bu kadar sözcük
STEM_WORDS = 14  # kökü bundan uzun ya da sayı içeren öncüllü soruda yargılar kökteki duruma bağlıdır
_COMBO_NOTE = re.compile(r"cevaba gir|öncül|\b[IVX]{1,3}\b")  # şık bileşimini anlatan not, tek yargıyı anlatmaz
_SET = re.compile(r"(yalnız(ca)?\s+)?[IVX]+((\s*,\s*|\s+ve\s+)[IVX]+)*", re.I)
_NEG = re.compile(r"yanlış|değildir|söylenemez|ulaşılamaz|çıkarılamaz|beklenmez|hariç", re.I)


def is_term(text: str) -> bool:
    """Kısa bir kavram adı mı? Sayı, öncül bileşimi, sıralama / eşleştirme listesi ("LAN, MAN, WAN") ve tırnaklı değer değildir."""
    return len(text.split()) <= TERM_WORDS and not re.search(r"\d|[=<>]", text) and not _SET.fullmatch(text.strip()) \
        and not re.search(r'[,;"“”]', re.sub(r"\([^)]*\)", "", text))


def picked_set(option: str) -> set[str] | None:
    """'I ve III' → {'I', 'III'}; öncül bileşimi değilse None."""
    return set(re.findall(r"\b[IVX]+\b", option)) if _SET.fullmatch(option.strip()) else None


def combo_note(note: str) -> bool:
    """Şık notu öncül bileşimini mi anlatıyor ("IV de cevaba girer")? Soru yanında değilken anlamsızdır."""
    return bool(_COMBO_NOTE.search(note))


def of_question(q: dict, picked: int) -> list[dict]:
    """Bir yanlış cevabın gösterdiği karışıklıklar."""
    a, b = q["options"][q["answer_index"]], q["options"][picked]
    note = (q.get("option_notes") or [""] * len(q["options"]))[picked] or ""
    right, mine = picked_set(a), picked_set(b)
    if right is not None and mine is not None:
        blocks = stem_blocks(q["question"])
        stem = " ".join(x[1] for x in blocks if x[0] == "p")
        if _NEG.search(stem) or len(stem.split()) > STEM_WORDS or re.search(r"[\d$=]", stem):  # ters soru ya da durum anlatan kök
            return []
        said, off = {x[1].rstrip("."): x[2] for x in blocks if x[0] == "s"}, sorted(right ^ mine)
        note = note if len(off) == 1 and not combo_note(note) else ""
        return [{"kind": "statement", "text": said[k], "true": k in right, "note": note} for k in off if k in said]
    if is_term(a) and is_term(b):
        return [{"kind": "pair", "right": a, "mine": b, "note": note}]
    return []


def about(term: str, doc: str, items: dict[str, dict], chunks: list[dict]) -> tuple[str, int | None]:
    """Notun bu kavram için söylediği cümle: cevabı bu kavram olan bir sorunun kaynağı, yoksa notta kavramın geçtiği ilk
    düzgün cümle. Bulunmazsa boş (uydurulmaz)."""
    t = norm(term)
    for it in items.values():
        q = it["q"]
        if it.get("doc") == doc and q.get("type") == "multiple_choice" and norm(q["options"][q["answer_index"]]) == t \
                and t in norm(q.get("evidence_quote") or ""):
            return q["evidence_quote"], it.get("check", {}).get("evidence_page")
    low = tr_lower(term)
    for c in chunks:
        for s in re.split(r"(?<=[.!?])\s+|\n+", c["text"]):
            s = s.strip(" •✓-*#|")
            if 40 <= len(s) <= 260 and re.search(rf"\b{re.escape(low)}", tr_lower(s)) and "|" not in s:
                return s, c["page"]
    return "", None


def collect(rows: list[dict], states: dict[str, dict], items: dict[str, dict], keep) -> list[dict]:
    """Kişinin açık karışıklıkları, en çok tekrarlanan ve en yeni önce. keep(soru): görülebilen, engellenmemiş soru.
    [{kind, doc, ids, n, t, quote, quotes, …}]; aynı çift (yönü önemsiz) ya da aynı yargı bir kez."""
    out: dict[tuple, dict] = {}
    for w in wrongs(rows, states)[0]:
        it = items.get(w["id"])
        if w["kind"] != "bad" or not it or not keep(it) or not isinstance(w["answer"], int) or it["q"].get("type") != "multiple_choice" \
                or w["answer"] >= len(it["q"]["options"]) or w["answer"] == it["q"]["answer_index"]:
            continue
        quotes = [x for x in dict.fromkeys([it["q"].get("evidence_quote")] + list(it["q"].get("evidence_quotes") or [])) if x]
        for c in of_question(it["q"], w["answer"]):
            key = (it["doc"], *(sorted((norm(c["right"]), norm(c["mine"]))) if c["kind"] == "pair" else (norm(c["text"]),)))
            e = out.setdefault(key, {**c, "doc": it["doc"], "ids": [], "t": w["t"], "quotes": quotes,
                                     "quote": _closest(c.get("text") or c.get("right"), quotes)})
            e["ids"].append(w["id"])
    for e in out.values():
        e["n"] = len(e["ids"])
    return sorted(out.values(), key=lambda e: (-e["n"], e["kind"] != "pair", -e["t"]))


def _closest(text: str, quotes: list[str]) -> str:
    """Sorunun kaynak cümlelerinden yargıya en yakını (öncüllü sorunun her yargısı başka cümleye dayanabilir)."""
    from rapidfuzz import fuzz
    return max(quotes, key=lambda x: fuzz.token_set_ratio(norm(text), norm(x)), default="")


def questions(e: dict, items: dict[str, dict], blocked: set[str], n: int = 10) -> list[str]:
    """Karışıklığı çalıştıran sorular: yanlış yapılanlar, sonra aynı notta iki kavramı birlikte soran hazır sorular."""
    from src.request import usable
    ids = list(e["ids"])
    if e["kind"] == "pair":
        a, b = norm(e["right"]), norm(e["mine"])
        for it in items.values():
            opts = [norm(o) for o in it["q"].get("options") or []]
            if it.get("doc") == e["doc"] and it["id"] not in ids and it["id"] not in blocked and a in opts and b in opts and usable(it):
                ids.append(it["id"])
    return ids[:n]
