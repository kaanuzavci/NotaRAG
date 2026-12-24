"""Örnek ders (src/demo.py): uydurma geçmiş gerçek kayıtlara yazılmaz, bugünü aşmaz, ders hesabından geçer. API yok.
python -m tests.test_demo"""

from __future__ import annotations

import tempfile
import time
from datetime import date, datetime
from pathlib import Path

from src import appdb

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
appdb.PATH = Path(_TMP.name) / "app.sqlite"  # gerçek hesaplara dokunma

from src import cards as K  # noqa: E402
from src import courses as C  # noqa: E402
from src import demo as D  # noqa: E402
from src import mastery as M  # noqa: E402
from src.difficulty import ATTEMPTS  # noqa: E402

DOCS = D.DOCS[:9]
TODAY = date(2026, 12, 22)
NOW = datetime(2026, 12, 22, 12).timestamp()


def _pool() -> list[dict]:
    lv = ("easy", "medium", "hard")
    return [{"id": f"{d}-{i}", "doc": d, "q": {"type": "multiple_choice", "difficulty": lv[i % 3]}, "check": {"evidence_page": i % 6 + 1}}
            for d in DOCS for i in range(30)]


def _rows():
    items = _pool()
    return items, *D.rows(items, items, DOCS, lambda it: f"konu {it['check']['evidence_page'] // 3}", TODAY, NOW)


def test_rows_stay_in_the_past():
    items, attempts, reviews = _rows()
    assert len({a["request"] for a in attempts}) >= 10 and len({date.fromtimestamp(r["t"]) for r in reviews}) >= 15
    assert max(r["t"] for r in attempts + reviews) <= NOW + 3600 and {r["id"] for r in attempts + reviews} <= {i["id"] for i in items}
    assert (attempts, reviews) == _rows()[1:]  # aynı gün hep aynı geçmiş


def test_student_improves():
    attempts = _rows()[1]
    cut = len(attempts) // 3
    share = lambda xs: sum(a["correct"] for a in xs) / len(xs)  # noqa: E731
    assert share(attempts[-cut:]) > share(attempts[:cut]) + .1


def test_goes_through_course_math():
    items, attempts, reviews = _rows()
    maps = {d: [{"title": f"{d} A", "pages": [1, 2, 3]}, {"title": f"{d} B", "pages": [4, 5, 6]}] for d in DOCS}
    hist = K.fold(reviews)
    course = D.course(DOCS, TODAY)
    board = C.board(course, M.analyze(items, maps, M.question_states(attempts, hist))["docs"], maps)
    assert [w["week"] for w in board["weeks"] if w["pct"] is not None] == list(range(1, 10)) and course["demo"]
    assert all(sum(t["lv"]) == t["n"] for w in board["weeks"] for t in w["topics"])
    places = {i["id"]: {"doc": i["doc"], "page": i["check"]["evidence_page"], "level": i["q"]["difficulty"]} for i in items}
    p = C.progress(course, board["weeks"], attempts, reviews, places, maps)
    assert sum(len(e["q"]) for e in p["exams"]) == len(attempts) and sum(len(e["q"]) for e in p["cards"]) == len(reviews)
    assert any(q[2] == 2 for e in p["exams"] for q in e["q"])  # boş bırakılan sorular da var
    assert C.next_exam(course["exams"], TODAY)["name"] == "Final"


def test_switch_and_no_real_writes():
    before = {p: p.stat().st_mtime_ns for p in ATTEMPTS.parent.glob("*.jsonl")}
    assert not D.enabled("u1")
    D.set_enabled("u1", True)
    assert D.enabled("u1") and not D.enabled("u2")
    D.set_enabled("u1", False)
    assert not D.enabled("u1") and D.build({"baska"}) is None
    _rows()
    assert before == {p: p.stat().st_mtime_ns for p in ATTEMPTS.parent.glob("*.jsonl")}


if __name__ == "__main__":
    t = time.time()
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("tamam", name)
    print(f"{time.time() - t:.1f} sn")
