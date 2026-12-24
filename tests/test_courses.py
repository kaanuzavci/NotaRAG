"""Dersler (src/courses.py): hafta tahmini, kayıt, hafta durumu, eşit dağılım. API yok.  python -m tests.test_courses"""

from __future__ import annotations

import tempfile
import time
from datetime import date
from pathlib import Path

from src import appdb, library

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
appdb.PATH = Path(_TMP.name) / "app.sqlite"  # gerçek hesaplara dokunma

from src import courses as C  # noqa: E402


def _setup() -> None:
    with appdb.connect() as con:
        for u in ("u1", "u2"):
            con.execute("INSERT OR IGNORE INTO users (id, name, created) VALUES (?, ?, ?)", (u, u, time.time()))
        for d in ("a", "b", "c", "gizli"):
            con.execute("INSERT OR IGNORE INTO documents (doc, name, file, sha256, pages, created) VALUES (?, ?, ?, ?, 40, 1)",
                        (d, d.upper(), d + ".pdf", d))
            con.execute("INSERT OR IGNORE INTO doc_access (doc, user_id, since) VALUES (?, ?, 1)",
                        (d, "u2" if d == "gizli" else "u1"))


def test_guess_week():
    for name, want in (("Hafta 03 Performans", 3), ("Halk Sagligi 2. Hafta Saglik", 2), ("ozellikleri 6.hafta", 6),
                       ("7.Hafta Sunu Dosyası", 7), ("ders 10 sunum", 10), ("ds_lec08_lineer", 8),
                       ("Fizik A Bolum2-Duzgun", 2), ("Fizik B Konu-3", 3), ("Genetic Algorithms", None),
                       ("SHM155 Biyoloji", None), ("TYT Matematik 2026", None), ("Hafta 45", None)):
        assert C.guess_week(name) == want, (name, C.guess_week(name), want)


def test_save_and_read():
    _setup()
    cid = C.save("u1", "Ağlar", [{"doc": "a", "parts": [{"week": 1}]},
                                 {"doc": "b", "parts": [{"week": 2, "from": 1, "to": 20}, {"week": 3, "from": 21, "to": 40}]},
                                 {"doc": "gizli", "parts": [{"week": 4}]}],
                 [{"name": "Final", "date": "2027-06-10", "from": 8, "to": 14}, {"name": "Vize", "date": "2027-04-12", "from": 1, "to": 7}])
    c = C.all_courses("u1")[0]
    assert c["id"] == cid and c["weeks"] == 14 and [e["name"] for e in c["exams"]] == ["Vize", "Final"]
    assert {n["doc"] for n in c["notes"]} == {"a", "b"}  # göremediği not derse girmez
    assert C.all_courses("u2") == []
    # klasöre sonradan eklenen notun haftası yok; düzenleme bütün hâlini yazar
    library.move_to_folder("u1", ["c"], cid)
    assert next(n for n in C.all_courses("u1")[0]["notes"] if n["doc"] == "c")["parts"] == []
    C.save("u1", "Bilgisayar Ağları", [{"doc": "c", "parts": [{"week": 5}]}], [], 10, cid)
    c = C.all_courses("u1")[0]
    assert (c["name"], c["weeks"], [n["doc"] for n in c["notes"]], c["exams"]) == ("Bilgisayar Ağları", 10, ["c"], [])


def test_bad_input_writes_nothing():
    _setup()
    n = len(C.all_courses("u1"))
    for notes, exams in (([{"doc": "a", "parts": [{"week": 15}]}], []),
                         ([{"doc": "a", "parts": [{"week": 1, "from": 30, "to": 10}]}], []),
                         ([{"doc": "a", "parts": [{"week": 1, "from": 1, "to": 99}]}], []),
                         ([{"doc": "a", "parts": [{"week": 1}, {"week": 2}]}], []),
                         ([], [{"name": "Vize", "date": "12/04", "from": 1, "to": 7}]),
                         ([], [{"name": "Vize", "date": None, "from": 9, "to": 7}]), ([], [{"name": " "}])):
        try:
            C.save("u1", "Bozuk", notes, exams)
            raise SystemExit(f"kabul edildi: {notes} {exams}")
        except library.LibraryError:
            pass
    assert len(C.all_courses("u1")) == n


def _t(title, n, seen, known, status="çalışılıyor"):
    return {"title": title, "n": n, "seen": seen, "known": known, "weak": 0, "strong": 0, "status": status}


COURSE = {"id": "x", "name": "Ders", "weeks": 5, "exams": [], "notes": [
    {"doc": "a", "parts": [{"week": 1, "from": None, "to": None}]},
    {"doc": "b", "parts": [{"week": 2, "from": 1, "to": 20}, {"week": 3, "from": 21, "to": 40}]}, {"doc": "c", "parts": []}]}
MAPS = {"a": [{"title": "A1", "pages": [1, 2]}], "b": [{"title": "B1", "pages": [3, 4]}, {"title": "B2", "pages": [19, 21, 22]}]}
MASTERY = [{"doc": "a", "topics": [_t("A1", 10, 6, 2, "zayıf"), _t("Diğer", 2, 0, 0)]},
           {"doc": "b", "topics": [_t("B1", 5, 2, 2), _t("B2", 8, 8, 8, "öğrenildi"), _t("Diğer", 3, 3, 0)]}]


def test_board():
    b = C.board(COURSE, MASTERY, MAPS)
    w = {x["week"]: x for x in b["weeks"]}
    assert (w[1]["n"], w[1]["pct"], w[1]["state"]) == (12, 33, "zayıf")
    assert w[2]["pct"] is None and w[2]["state"] == "az veri"  # 2 soruyla yüzde yazılmaz
    assert w[3]["state"] == "iyi" and [t["title"] for t in w[3]["topics"]] == ["B2"]  # sayfalarının çoğu 21-40'ta
    assert w[4]["state"] == "not yok" and b["loose"] == ["c"]
    assert C.summary(b["weeks"])["seen"] == 16


def test_groups():
    b = C.board(COURSE, MASTERY, MAPS)["weeks"]
    assert C.topic_groups(b) == [[("a", "A1")], [("b", "B1")], [("b", "B2")]]
    assert len(C.topic_groups(b, weak_first=True)) == 5  # zayıf ve az verili hafta iki pay
    assert C.interleave([["a", "b", "c"], ["x"], ["y", "b"]]) == ["a", "x", "y", "b", "c"]
    assert C.note_week(COURSE, "b", 30) == 3 and C.note_week(COURSE, "a", 9) == 1 and C.note_week(COURSE, "c", 1) is None


def test_progress():
    items = {"q1": {"doc": "a", "page": 1, "level": "easy"}, "q2": {"doc": "b", "page": 22, "level": "hard"},
             "q3": {"doc": "z", "page": 1, "level": "easy"}, "q4": {"doc": "c", "page": 5, "level": None}}
    day = 1_790_000_000
    att = [{"id": "q1", "correct": False, "request": "eski", "t": day - 9e5},  # ilk günlerde cevap saklanmıyordu: boş değil
           {"id": "q1", "correct": True, "answer": 2, "request": "r", "t": day, "user": "u"},
           {"id": "q2", "correct": False, "request": "r", "t": day, "user": "u"},   # boş bırakıldı
           {"id": "q3", "correct": True, "answer": 0, "request": "r", "t": day, "user": "u"},  # başka dersin sorusu
           {"id": "q2", "correct": True, "answer": 1, "request": "r", "retry": True, "t": day + 60, "user": "u"}]
    cards = [{"id": "q4", "result": "good", "t": day}, {"id": "q1", "result": "skip", "t": day}, {"id": "q1", "result": "bad", "t": day + 5}]
    p = C.progress(COURSE, C.board(COURSE, MASTERY, MAPS)["weeks"], att, cards, items, MAPS)
    assert [e["id"] for e in p["exams"]] == ["eski", "r"] and p["exams"][0]["q"][0][2] == 0
    assert [(w, p["topics"][k], r, lv) for w, k, r, lv in p["exams"][1]["q"]] == [(1, "A1", 1, 0), (3, "B2", 2, 2)]
    assert len(p["cards"]) == 1 and [(w, ok) for w, _, ok in p["cards"][0]["q"]] == [(0, 1), (1, 0)]  # hafta 0: haftasız not


def test_next_exam():
    ex = [{"name": "Vize", "date": "2027-04-12", "from": 1, "to": 7}, {"name": "Final", "date": "2027-06-10", "from": 8, "to": 14},
          {"name": "Ödev", "date": None, "from": 1, "to": 2}]
    assert C.next_exam(ex, date(2027, 4, 3))["days"] == 9 and C.next_exam(ex, date(2027, 4, 13))["name"] == "Final"
    assert C.next_exam(ex, date(2027, 7, 1)) is None


def test_exam_clock():
    from datetime import timedelta
    _setup()
    at = lambda k: (date.today() + timedelta(days=k)).isoformat()
    assert C.exam_clock("u2") is None  # dersi yok
    C.save("u1", "Saat", [{"doc": "c", "parts": [{"week": 1, "from": 1, "to": 20}, {"week": 2, "from": 21, "to": 40}]}],
           [{"name": "Vize", "date": at(3), "from": 1, "to": 1}, {"name": "Final", "date": at(20), "from": 1, "to": 2},
            {"name": "Eski", "date": at(-3), "from": 1, "to": 2}])
    clock = C.exam_clock("u1")
    of = lambda doc, page: clock({"doc": doc, "check": {"evidence_page": page}})
    start = lambda k: time.mktime((date.today() + timedelta(days=k)).timetuple())
    assert of("c", 5) == start(3) and of("c", 30) == start(20) and of("başka", 1) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("tamam", name)
