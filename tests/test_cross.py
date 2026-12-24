"""İki haftayı birleştiren sorular (src/generation/cross.py): kod kuralları. API yok.  python -m tests.test_cross"""

from __future__ import annotations

import random
import time
from collections import Counter

from src import request as R
from src.difficulty import effective
from src.generation import cross as X
from src.generation import multihop as MH
from src.verification.verify import option_set

OLD, NEW = "h7", "h8"


def _chunk(doc: str, page: int, text: str) -> dict:
    return {"id": f"{doc}:p{page:03d}:1", "doc": doc, "page": page, "text": text, "language": "tr"}


TEXTS = {
    (OLD, 1): "Saklama komutunda yazmaç güncellenmez.", (OLD, 2): "Sıradaki komutun adresi sayaçta durur.",
    (OLD, 3): "Okunan veri tampon yazmacında bekler.", (NEW, 1): "Dolu hatta her çevrimde bir komut biter.",
    (NEW, 2): "Bekletme ilerlemeyi durdurur.", (NEW, 3): "Boşaltma yanlış yoldaki komutları iptal eder."}
CHUNKS = {c["id"]: c for c in (_chunk(d, p, t) for (d, p), t in TEXTS.items())}


def _part(side: str, doc: str, page: int, k: int) -> dict:
    quotes = [(TEXTS[(doc, page)], f"{doc}:p{page:03d}:1")]
    return {"side": side, "statement": f"Doğru yargı {k} bu cümlede anlatılıyor.",
            "false_version": f"Bozuk yargı {k} bu cümlede anlatılıyor.", "changed": f"{k} değişti.", "quotes": quotes}


def test_merged_ids():
    m = {"rules": [{"id": "r1", "rule": "x", "kind": "formula", "page": 1, "quote": "q"}],
         "chains": [{"id": "c1", "topic": "t", "steps": [{"claim": "s", "page": 1, "quote": "q"}]}],
         "contrasts": [{"id": "c1", "concepts": ["a", "b"], "difference": "d", "page": 1, "quote": "q"}]}
    st = MH.statements(X.merged(m, m))
    assert set(st) == {"ar1", "br1", "ac1.1", "bc1.1", "xac1", "xbc1"}, set(st)
    assert [X.side(s) for s in ("ar1", "bc1.1", "xac1", "xbc1")] == ["a", "b", "a", "b"]
    assert X.crosses(["ar1", "xbc1"]) and not X.crosses(["ar1", "ac1.1"])


def test_open_options():
    opts = [option_set(o) for o in ("Yalnız I", "I ve II", "II ve III", "I ve III")]
    truth = {"I": True, "II": True, "III": False}
    assert X.open_options(opts, truth, {"I"}) == 3
    assert X.open_options(opts, truth, {"I", "II"}) == 1


def test_premise_question_needs_both_weeks():
    for n, parts in ((3, [_part("ab", OLD, 1, 1), _part("a", OLD, 2, 2), _part("b", NEW, 1, 3)]),
                     (5, [_part("ab", OLD, 1, 1), _part("a", OLD, 2, 2), _part("a", OLD, 3, 3), _part("b", NEW, 1, 4),
                          _part("b", NEW, 2, 5)])):
        made = 0
        for seed in range(12):
            it = X.premise_question(parts, random.Random(seed), CHUNKS, "test")
            if it is None:
                continue
            made += 1
            assert min(it["open_options"].values()) >= 2
            assert len(it["premise_sides"]) == n and {c.split(":")[0] for c in it["chunk_ids"]} == {OLD, NEW}
        assert made >= 8, (n, made)


def _term(name: str, doc: str, page: int, mate: str) -> dict:
    return {"term": name, "definition": f"{name} tanımı", "quote": TEXTS[(doc, page)], "page": page,
            "chunk": f"{doc}:p{page:03d}:1", "confusable_with": mate}


def test_everyday_question():
    terms = [_term("PC", OLD, 2, "MDR"), _term("MDR", OLD, 3, "PC"), _term("Stall", NEW, 2, "Flush"), _term("Flush", NEW, 3, "Stall")]
    ex = {X.norm(t["term"]): f"Mutfakta {k} numaralı aşçı sıradaki tabağı bekletip işine devam ediyor." for k, t in enumerate(terms)}
    it = X.everyday_question({"terms": terms, "examples": ex, "why": {}, "scene": "restoran mutfağı", "model": "test"}, CHUNKS, "s")
    assert it and it["open_options"] == {"a": 2, "b": 2}, it and it["open_options"]
    q = it["q"]
    assert "günlük hayat" in q["question"].split("\n")[0] and len(q["options"]) == 4 and len(q["solution"]) == 4
    assert {c.split(":")[0] for c in it["chunk_ids"]} == {OLD, NEW}


def test_term_pairs():
    m = {"term_sets": [{"terms": [_term("PC", OLD, 2, "MDR"), _term("MDR", OLD, 3, "PC"), _term("Z, Zero", OLD, 1, "PC")]}]}
    assert [(a["term"], b["term"]) for a, b in X.term_pairs(m)] == [("PC", "MDR")]


def _fact(statement: str, doc: str, page: int) -> dict:
    return {"statement": statement, "false_version": statement.replace("yazar", "okur"), "changed": "yazar → okur",
            "quote": TEXTS[(doc, page)], "chunk": f"{doc}:p{page:03d}:1"}


def test_premise_parts_no_repeat():
    """Köprünün ya da öbür öncülün bilgisini tekrar eden yargı alınmaz; kalmazsa soru kurulmaz."""
    bridge = {"statement": "Saklama komutu bellek evresinde veri yazar.", "false_version": "x", "changed": "", "quotes": []}
    same = _fact("Saklama komutu bellek evresinde hedefe veri yazar.", OLD, 1)
    free = _fact("Program sayacı sıradaki komutun adresini yazar.", OLD, 2)
    new = _fact("Boşaltma yanlış yoldaki işleri iptal edip yazar.", NEW, 3)
    parts = X.premise_parts(bridge, {"a": [same, free], "b": [new]}, set(), 1)
    assert [p["side"] for p in parts] == ["ab", "a", "b"] and parts[1]["statement"] == free["statement"]
    assert X.premise_parts(bridge, {"a": [same], "b": [new]}, set(), 1) is None
    other = _fact("Okunan değer tampon yazmacında bekleyip yazar.", OLD, 3)  # başka çiftte kullanılan yargı en son
    for later, first in (({free["quote"]}, other), ({other["quote"]}, free)):
        assert X.premise_parts(bridge, {"a": [free, other], "b": [new]}, set(), 1, later)[1]["statement"] == first["statement"]


def _item(qid: str, *chunks: str, form: str = "gunluk", level: str = "hard") -> dict:
    it = {"id": qid, "chunk_ids": list(chunks), "check": {"status": "passed_checks", "evidence_page": int(chunks[0].split(":")[1][1:])},
          "verification": {"label": "verified"}, "unit": "",
          "q": {"type": "multiple_choice", "question": f"{qid} sorusu", "options": ["a", "b", "c", "d"], "answer_index": 0,
                "difficulty": level, "evidence_quote": f"{qid} için ayrı bir kaynak cümlesi {qid * 3}"}}
    R.place(it)
    return it


def test_joint_only_same_course():
    """Ortak soru: notlarının hepsi seçili + aynı ders klasörü + seçilen konular. Tek notluk soru etkilenmez."""
    both, one = _item("ortak", "h7:p001:1", "h8:p002:1"), _item("tek", "h7:p001:1")
    assert both["docs"] == [OLD, NEW] and both["places"] == [(OLD, 1), (NEW, 2)] and "docs" not in one
    course, apart = [{OLD, NEW, "h9"}], [{OLD}, {NEW, "h9"}]
    assert R.joint_ok(both, [OLD, NEW], course) and not R.joint_ok(both, [OLD, NEW], apart)   # iki ayrı ders: asla
    assert not R.joint_ok(both, [OLD], course) and not R.joint_ok(both, [OLD, NEW], [])       # tek not seçili / klasör yok
    assert R.joint_ok(one, [OLD], [])

    saved, R.topic_cover = R.topic_cover, lambda d: ({1, 2, 3}, set())
    try:
        def exam(docs, topics, courses):
            ctx = {"items": {x["id"]: x for x in (both, one)}, "blocked": set(), "kinds": ["multiple_choice"],
                   "types": {"multiple_choice"}, "hist": {}, "seen": None, "now": time.time(), "chosen": [], "backup": [],
                   "skip": set(), "reviews_left": 0, "premise_left": 5, "type_used": Counter(), "type_cap": 5,
                   "type_level": "hard", "topic_pages": topics, "docs": set(docs), "courses": courses}
            R._select({t: [] for t in topics}, dict.fromkeys(topics, 2), "hard", ctx)
            return set(ctx["chosen"])
        two = {"A": {(OLD, 1)}, "B": {(NEW, 2)}}
        assert exam([OLD, NEW], two, course) == {"ortak", "tek"}
        assert exam([OLD, NEW], two, apart) == {"tek"}
        assert exam([OLD], {"A": {(OLD, 1)}}, course) == {"tek"}
        assert exam([OLD, NEW], {"A": {(OLD, 1)}, "C": {(NEW, 3)}}, course) == {"tek"}  # 8. haftanın o konusu seçilmedi
    finally:
        R.topic_cover = saved


def test_extra_five_only_when_short():
    """Zor sınavda dördüncü 5 öncüllü yalnızca hazır soru yetmiyorsa; 4 öncüllü ek yerden giremez."""
    def prem(qid: str, page: int, k: int) -> dict:
        it = _item(qid, f"h7:p{page:03d}:1")
        it["q"].update(pattern="combo_statements", options=["Yalnız I", "I ve II", "II ve III", "I ve III"],
                       question="Hangileri doğrudur?\n" + "\n".join(f"{r}. {qid} yargı" for r in ("I", "II", "III", "IV", "V")[:k]),
                       evidence_quote=f"{qid * 9} kaynağı")
        return it

    def exam(items: list[dict], left: int = 3, n: int = 10) -> tuple[int, int, dict, int]:
        src = {"A": [{"doc": OLD, "page": p} for p in range(1, 40)]}
        ctx = {"items": {x["id"]: x for x in items}, "blocked": set(), "kinds": ["multiple_choice"], "types": {"multiple_choice"},
               "hist": {}, "seen": None, "now": time.time(), "chosen": [], "backup": [], "skip": set(), "reviews_left": 0,
               "premise_left": left, "type_used": Counter(), "type_cap": 5, "type_level": "hard", "docs": {OLD}, "courses": []}
        miss = R._extra_five(src, R._select(src, {"A": n}, "hard", ctx), n, ctx)
        five = sum(R.premise_style(ctx["items"][i]["q"]) for i in ctx["chosen"])
        assert ctx["skip"] == set()
        return len(ctx["chosen"]), five, miss, ctx["premise_left"]

    word = ("elma", "kiraz", "vişne", "armut", "badem", "ceviz", "fındık", "limon", "turunç", "zeytin", "üzüm", "nar")
    fives = [prem(word[k], k + 1, 5) for k in range(6)]
    plain = [_item(w + "düz", f"h7:p{k + 20:03d}:1") for k, w in enumerate(word)]
    assert R.premise_room(10, "hard") == 3
    assert exam(fives + plain[:6]) == (10, 4, {}, 0)         # 9 hazır + dördüncü
    assert exam(fives + plain[:4]) == (8, 4, {"A": 2}, 0)    # beşinci girmez, kalanı üretilir
    ready, five, miss, _ = exam(fives + plain)               # hazır soru yetiyor: sınır 3 kalır
    assert (ready, miss) == (10, {}) and five <= 3
    fours = [prem(word[k], k + 1, 4) for k in range(6)]
    assert exam(fours + plain[:6])[:2] == (9, 3)


def test_stamp_levels():
    """Kullanıcının koyduğu düzeyler; gerçek öğrenci verisi ezer."""
    old = {**X.stamp(_item("s", "h7:p001:1", "h8:p002:1"), "gunluk"), "set_level": "hard"}
    assert effective(old)["level"] == "medium"  # havuza zor diye yazılmıştı; karar değişince dosyaya dokunmadan iner
    for form, level in {"oncul3": "medium", "oncul5": "hard", "gunluk": "medium", "zincir": "medium"}.items():
        it = X.stamp(_item("s", "h7:p001:1", "h8:p002:1"), form)
        assert "id" not in it and effective(it)["level"] == level and effective(it)["source"] == "kullanıcı"
        assert effective(it, real={"level": "easy", "n": 99, "p": 0.9})["level"] == "easy"


def test_same_course():
    """Üretim kapısı: iki not aynı kişinin aynı klasöründe değilse birleştirilmez."""
    import sqlite3

    from src import appdb
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE folder_docs (user_id TEXT, folder_id TEXT, doc TEXT)")
    con.executemany("INSERT INTO folder_docs VALUES (?, ?, ?)",
                    [("u1", "mimari", "h7"), ("u1", "mimari", "h8"), ("u1", "ag", "n1"), ("u2", "x", "h7"), ("u2", "y", "n1")])
    saved, appdb.connect = appdb.connect, lambda: con
    try:
        assert X.same_course("h7", "h8") and X.same_course("h8", "h7")
        assert not X.same_course("h7", "n1") and not X.same_course("h7", "yok")
    finally:
        appdb.connect = saved


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
