"""Bugün sayfasının planı (src/today.py). API yok.  python -m tests.test_today"""

from __future__ import annotations

from datetime import date, datetime

from src import today as T

DAY = date(2026, 12, 22)
NOW, OLD = datetime(2026, 12, 22, 9).timestamp(), datetime(2026, 12, 18, 9).timestamp()


def _week(k, pct=None, n=20, seen=0, notes=True):
    return {"week": k, "pct": pct, "n": n, "seen": seen, "cards": [seen, n - seen, 0], "notes": [{"doc": f"d{k}"}] if notes else []}


def _course(cid, exams, weeks, tested=(), cards=(), t=OLD):
    """tested / cards: her biri {hafta: cevap sayısı}; bir sınav ya da bir kart günü."""
    q = lambda d: [[w, "s", 1] for w, k in d.items() for _ in range(k)]
    return {"id": cid, "name": cid.upper(), "exams": exams, "weeks": weeks,
            "progress": {"exams": [{"t": t, "q": q(d)} for d in tested], "cards": [{"t": t, "q": q(d)} for d in cards]}}


def _deck(c, **weeks):
    """Açılmamış kartlar: w1=(kaç, kaçı sınavda yanlış yapıldı, bugün açılan)."""
    c["deck"] = {int(k[1:]): {"new": [f"{k}-{i}" for i in range(n)], "wrong": bad, "opened": o} for k, (n, bad, o) in weeks.items()}
    return c


def _exam(day, a, b, name="Final"):
    return {"name": name, "date": day, "from": a, "to": b}


def _kinds(p):
    return [(t["kind"], t.get("weeks"), t.get("mode")) for t in p]


def test_step_of_a_week():
    assert T.step(_week(1), 0) == "cards"  # hiç görülmedi → önce tanış
    assert T.step(_week(1, seen=2), 0) == "cards"  # iki kart görmek tanışmak değil
    assert T.step(_week(1, 60, seen=8), 0) == "exam"  # kartta görüldü, sınavla denenmedi
    assert T.step(_week(1, 95, seen=8), T.TESTED - 1) == "exam"  # kartta bilmek tek başına hazır demek değil
    assert T.step(_week(1, 60, seen=8), T.TESTED) == "weak"
    assert T.step(_week(1, 90, seen=8), T.TESTED) is None
    assert T.step(_week(1, notes=False), 0) is None and T.step(_week(1, n=0), 0) is None


def test_order_and_limit():
    a = _course("uzak", [_exam("2027-01-10", 1, 3)], [_week(1, 60, seen=9), _week(2, 30, seen=9), _week(3, 90, seen=9)], [{1: 6, 2: 6, 3: 6}])
    b = _course("yakin", [_exam("2026-12-30", 1, 2)], [_week(1), _week(2)])
    p = T.plan([a, b], due=78, today=DAY)
    assert _kinds(p) == [("due", None, None), ("week", [1], "cards"), ("week", [2], "weak")]
    assert p[0]["n"] == p[0]["due"] == 78 and p[1]["course"] == "yakin" and p[2]["pct"] == 30
    p = T.plan([a, b], half_exam={"done": 4, "n": 10}, half_cards={"done": 7, "n": 20}, due=5, today=DAY)
    assert [t["kind"] for t in p] == ["half_exam", "half_cards", "week"]  # yarım oturum varken ayrıca tekrar önerilmez


def test_few_cards_wait_for_the_lesson():
    c = _course("a", [_exam("2026-12-30", 1, 2)], [_week(1), _week(2)])
    assert [t["kind"] for t in T.plan([c], due=2, today=DAY)] == ["week", "due", "week"]
    assert [t["kind"] for t in T.plan([], due=2, today=DAY)] == ["due"]


def test_mark_agrees_with_readiness():
    """Yalnızca kartla %82: "denenmedi"; sınavla da iyi olunca "hazır". Defterin sayısı bayraktakiyle aynı."""
    w = [{**_week(1, 82, seen=11), "state": "iyi"}, {**_week(2, 90, seen=12), "state": "iyi"}, {**_week(3), "state": "başlanmadı"}]
    c = T.mark(_course("a", [_exam("2026-12-30", 1, 3)], w, [{2: 6}]), DAY)
    assert [x["show"] for x in c["weeks"]] == ["denenmedi", "hazır", "başlanmadı"] and [x["stage"] for x in c["weeks"]] == [1, 3, 0]
    assert c["ready"] == T.exams([c], DAY)[0]["ready"] == [1, 3] and c["way"] == 44


def test_daily_share_until_the_exam():
    """64 açılmamış kart, 6 gün: son üç gün tekrara kalır, günde 22; önce zayıf hafta. Gün içinde pay değişmez, biter."""
    ws, ex = [_week(1, 90, seen=9), _week(2, 40, seen=9), _week(3)], [_exam("2026-12-28", 1, 3, "Vize")]
    c = _course("a", ex, ws, [{1: 6, 2: 6}])
    x = T.load(_deck(c, w1=(12, 0, 0), w2=(20, 3, 0), w3=(44, 0, 0)), DAY)
    assert (x["left"], x["rate"], x["short"], x["focus"], x["why"]) == (64, 22, False, 2, "başarın %40")  # hazır haftanın 12 kartı istenmez
    assert x["new"][:20] == [f"w2-{i}" for i in range(20)] and x["new"][20:] == ["w3-0", "w3-1"]
    x = T.load(_deck(c, w1=(12, 2, 0), w2=(5, 0, 15), w3=(44, 0, 0)), DAY)
    assert x["left"] == 51 and x["rate"] == 22 and len(x["new"]) == 7 and x["opened"] == 15  # 15'i açıldı, 7'si kaldı
    assert T.load(_deck(c, w2=(0, 0, 20), w3=(42, 0, 2)), DAY)["new"] == []  # bugünlük tamam
    assert T.load(_deck(c, w1=(12, 2, 0)), DAY)["new"] == ["w1-0"]  # hazır haftanın yalnızca yanlışları


def test_daily_share_limits():
    ws = [_week(1), _week(2)]
    for day, rate, short in (("2026-12-23", 30, True), ("2026-12-24", 30, True), ("2026-12-26", 30, False), ("2027-01-05", 6, False)):
        x = T.load(_deck(_course("a", [_exam(day, 1, 2)], ws), w1=(40, 0, 0), w2=(20, 0, 0)), DAY)
        assert (x["rate"], x["short"]) == (rate, short), day
    assert T.load(_deck(_course("a", [_exam("2026-12-22", 1, 2)], ws), w1=(9, 0, 0)), DAY) is None  # sınav bugün: yeni kart yok
    assert T.load(_deck(_course("a", [], ws), w1=(9, 0, 0)), DAY) is None and T.load(_course("a", [_exam("2026-12-30", 1, 2)], ws), DAY) is None


def test_daily_deck_replaces_week_cards():
    """Kart payı olan derste "haftanın kartlarıyla başla" ayrıca önerilmez; deste tekrarlarla başlar, sınavı yakın dersle sürer."""
    a = _deck(_course("uzak", [_exam("2027-01-05", 1, 2)], [_week(1), _week(2)]), w1=(22, 0, 0), w2=(22, 0, 0))
    b = _deck(_course("yakin", [_exam("2026-12-28", 1, 2, "Vize")], [_week(1, 40, seen=9), _week(2)], [{1: 6}]), w1=(6, 1, 0), w2=(12, 0, 0))
    p = T.plan([a, b], due=3, today=DAY)
    assert _kinds(p) == [("due", None, None), ("week", [1], "weak")] and (p[0]["n"], p[0]["due"], p[0]["new"]) == (13, 3, 10)
    assert [(x["exam"], x["rate"], x["new"], x["focus"]) for x in p[0]["loads"]] == [("Vize", 6, 6, 1), ("Final", 4, 4, 1)]
    assert T.deck([a, b], ["t1", "t2", "w1-0"], DAY) == ["t1", "t2", "w1-0", *(f"w1-{i}" for i in range(1, 6))]


def test_only_weeks_of_the_next_exam():
    c = _course("c", [_exam("2026-12-09", 1, 2, "Vize"), _exam("2026-12-29", 3, 4)],
                [_week(1, 10, seen=9), _week(2, 5, seen=9), _week(3, 70, seen=9), _week(4, notes=False)], [{1: 6, 2: 6, 3: 6}])
    assert [t["weeks"] for t in T.plan([c], today=DAY)] == [[3]]  # geçmiş vizenin haftaları önerilmez


def test_week_studied_today_is_not_offered_again():
    ws, ex = [_week(1, 60, seen=9), _week(2)], [_exam("2027-01-10", 1, 2)]
    assert _kinds(T.plan([_course("c", ex, ws, [{1: T.DAY_ENOUGH}], t=NOW)], today=DAY)) == [("week", [2], "cards")]
    assert _kinds(T.plan([_course("c", ex, ws, [{1: 5}], [{1: 5}], t=NOW)], today=DAY)) == [("week", [2], "cards")]  # kart + sınav birlikte
    assert _kinds(T.plan([_course("c", ex, ws, [{1: 6}], t=NOW)], today=DAY))[0] == ("week", [1], "weak")


def test_tight_time_starts_the_unseen_first():
    ws = [_week(1, 30, seen=9), _week(2), _week(3), _week(4), _week(5)]
    far, near = (_course("c", [_exam(d, 1, 5)], ws, [{1: 6}]) for d in ("2027-01-10", "2026-12-26"))
    assert _kinds(T.plan([far], today=DAY))[0] == ("week", [1], "weak")
    assert _kinds(T.plan([near], today=DAY))[0] == ("week", [2], "cards")  # 5 hafta, 4 gün: önce hiç başlanmayan


def test_rehearsal_once_a_day():
    ws, ex = [_week(1, 70, seen=9), _week(2, 90, seen=9), _week(3, n=0)], [_exam("2026-12-23", 1, 3)]
    p = T.plan([_course("c", ex, ws, [{1: 6, 2: 6}])], today=DAY)
    assert _kinds(p) == [("rehearsal", [1, 2], "exam"), ("week", [1], "weak")] and p[0]["days"] == 1
    assert _kinds(T.plan([_course("c", ex, ws, [{1: 6, 2: 6}], t=NOW)], today=DAY)) == [("week", [1], "weak")]  # bugün yapıldı
    one = _course("t", [_exam("2026-12-23", 1, 1)], [_week(1, 70, seen=9)], [{1: 6}])
    assert [t["kind"] for t in T.plan([one], today=DAY)] == ["week"]  # tek haftalık sınavda prova ile hafta aynı şey


def test_wrongs_and_missing_date():
    done = _course("c", [_exam("2027-01-10", 1, 1)], [_week(1, 95, seen=9)], [{1: 6}])
    assert T.plan([done], wrongs=T.WRONGS - 1, today=DAY) == []
    assert [t["kind"] for t in T.plan([done], wrongs=T.WRONGS, today=DAY)] == ["wrongs"]
    undated = _course("u", [], [_week(1, 95, seen=9)], [{1: 6}])
    assert [(t["kind"], t["course"]) for t in T.plan([done, undated], today=DAY)] == [("date", "u")]


def test_without_courses():
    weak = [{"doc": "d", "title": f"k{i}"} for i in range(9)]
    p = T.plan([], weak=weak, today=DAY)
    assert [t["kind"] for t in p] == ["topics"] and len(p[0]["topics"]) == 5
    assert T.plan([], today=DAY) == []


def test_exams_ahead():
    ws = [_week(1, 95, seen=9), _week(2, 95, seen=9), _week(3, n=0)]
    cs = [_course("a", [_exam("2026-12-22", 1, 3), _exam("2026-12-01", 1, 2), _exam("2027-06-01", 1, 2)], ws, [{1: 6, 2: 2}]),
          _course("b", [_exam("2027-01-05", 1, 2), {"name": "Ödev", "date": None, "from": 1, "to": 1}], [])]
    assert [(e["course"], e["days"], e["cover"], e["ready"]) for e in T.exams(cs, DAY)] == [("a", 0, 0, [1, 2]), ("b", 14, 1, [0, 0])]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("tamam", name)
