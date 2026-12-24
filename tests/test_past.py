"""Geçmiş sınavlar ve yanlış defteri (src/past.py). Çalıştırma: python -m tests.test_past (dosya ve API kullanmaz)."""

from src import past


def row(q, ok, t, req="s1", **kw):
    return {"id": q, "correct": ok, "t": t, "request": req, "user": "u", **kw}


def test_exams():
    rows = [row("a", True, 10, answer=1), row("b", False, 10, answer=0), row("c", False, 10),
            row("b", True, 20, answer=2, retry=True), row("d", True, 5, "s0")]
    got = past.exams(rows)
    assert [(e["req"], e["t"], e["retry"]) for e in got] == [("s1", 20, True), ("s1", 10, False), ("s0", 5, False)]
    assert (got[1]["n"], got[1]["ok"], got[1]["bad"], got[1]["blank"]) == (3, 1, 1, 1)
    assert got[1]["marks"][1] == ("b", "bad", 0)


def test_old_rows():
    """İlk günlerin kayıtlarında ne kişi ne cevap var: cevapsız yanlış "boş" sayılmaz."""
    rows = [{"id": "a", "correct": False, "t": 1, "request": "eski"}]
    assert past.exams(rows)[0]["bad"] == 1


def test_wrongs():
    rows = [row("a", False, 10, answer=1), row("b", False, 10), row("c", False, 10, answer=3), row("d", False, 10, answer=0),
            row("a", False, 20, "s2"),               # önce yanlış, sonra boş: yanlış olarak ve o cevapla kalır
            row("c", True, 20, "s2", answer=2)]      # sonradan doğru: defterden çıkar
    states = {"a": {"state": "weak"}, "b": {"state": "weak"}, "c": {"state": "known"}, "d": {"state": "known"}}  # d: kartta bildi
    left, fixed = past.wrongs(rows, states)
    assert {w["id"]: (w["kind"], w["answer"]) for w in left} == {"a": ("bad", 1), "b": ("blank", None)}
    assert fixed == 2  # c sınavda, d kartta düzeldi
    again, _ = past.wrongs(rows + [row("c", False, 30, "s3", answer=0)], {**states, "c": {"state": "weak"}})
    assert again[0]["id"] == "c"  # yeniden yanlış: geri gelir, en üstte


def test_answers():
    items = {"a": {"q": {"type": "multiple_choice", "answer_index": 2}}, "b": {"q": {"type": "short_answer", "answer": "12"}}}
    marks = [("a", "ok", None), ("b", "ok", None), ("c", "blank", None), ("d", "bad", 1)]
    assert past.answers(marks, items) == {"a": 2, "b": "12", "d": 1}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
