"""Örnek ders: grafikleri dolu görmek için uydurulmuş on haftalık çalışma geçmişi.

Gerçek kayıtlara (data/review/*.jsonl) HİÇBİR ŞEY yazılmaz: sınav cevapları soruların zorluk ölçümüne de giriyor
(difficulty.fresh_attempts), uydurma cevap ölçümü bozar. Satırlar bellekte, gerçek kayıtla aynı biçimde kurulur; ders ve
profil ekranları aynı hesaptan (courses.board / progress, mastery.summarize) geçer. Sorular ve konular gerçek notlardan.

Uydurulan öğrenci: her hafta o haftanın notuna çalışır, hafta sonu sınav olur, vizeden önce tekrar yapar. Başta zayıf,
çalıştıkça iyileşir; bazı konularda takılır. Aynı gün içinde hep aynı sonuç çıkar (tohum sabit). Kişi başına açılıp
kapanır (settings: demo:<kişi>).
"""

from __future__ import annotations

import math
import random
import time
from datetime import date, timedelta

from src import appdb

ID, NAME = "ornek", "Örnek Ders"
DOCS = [f"ders_{k}_sunum" for k in (1, 2, 3, 4, 5, 7, 8, 9, 10)]
DOCS_MIN = 5
WEEKS, TODAY_WEEK = 12, 10  # dönem 12 hafta; bugün 10. haftanın içinde
LEVEL = {"easy": .9, "medium": 0.0, "hard": -.8}


def enabled(user_id: str) -> bool:
    with appdb.connect() as con:
        return con.execute("SELECT 1 FROM settings WHERE key = ? AND value = '1'", (f"demo:{user_id}",)).fetchone() is not None


def set_enabled(user_id: str, on: bool) -> None:
    with appdb.connect() as con:
        con.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                    (f"demo:{user_id}", "1" if on else "0"))


def course(docs: list[str], today: date) -> dict:
    """Derslerim'deki biçimiyle ders (courses.all_courses): vize geçti, final 12 gün sonra."""
    monday = today - timedelta(days=today.weekday())
    return {"id": ID, "name": NAME, "weeks": WEEKS, "demo": True,
            "notes": [{"doc": d, "parts": [{"week": k, "from": None, "to": None}]} for k, d in enumerate(docs, 1)],
            "exams": [{"name": "Vize", "date": (monday - timedelta(days=(TODAY_WEEK - 6) * 7 - 2)).isoformat(), "from": 1, "to": 5},
                      {"name": "Final", "date": (today + timedelta(days=12)).isoformat(), "from": 6, "to": WEEKS}]}


def rows(items: list[dict], card_pool: list[dict], docs: list[str], topic_of, today: date, now: float) -> tuple[list, list]:
    """(sınav cevapları, kart değerlendirmeleri). items: notların kullanılabilir soruları; topic_of(öğe) → konu adı."""
    rnd = random.Random(20261222)
    week_of = {d: k for k, d in enumerate(docs, 1)}
    by_week, cards_by = {}, {}
    for src, out in ((items, by_week), (card_pool, cards_by)):
        for it in sorted(src, key=lambda x: x["id"]):
            if it["doc"] in week_of:
                out.setdefault(week_of[it["doc"]], []).append(it)
    gift: dict[str, float] = {}   # konuya yatkınlık: çoğu orta, bazısı belirgin zayıf
    seen: dict[str, int] = {}
    monday = today - timedelta(days=today.weekday() + 7 * (TODAY_WEEK - 1))

    def at(day: date, hour: float) -> float:
        return time.mktime(day.timetuple()) + hour * 3600

    def know(it: dict, t: float, bonus: float = 0.0) -> float:
        topic = it["doc"] + topic_of(it)
        g = gift.setdefault(topic, rnd.gauss(0, .55) - (1.5 if rnd.random() < .14 else 0))
        grown = 2.1 * (t - at(monday, 0)) / (7 * 86400 * TODAY_WEEK)  # on haftada çalışma alışkanlığı oturur
        return 1 / (1 + math.exp(-(-.75 + grown + g + bonus + .75 * min(3, seen.get(it["id"], 0)))))

    attempts, reviews = [], []

    def exam(day: date, hour: float, weeks: list[int], n: int, half: bool = False) -> None:
        t = at(day, hour)
        if t > now:
            return
        pool = {w: rnd.sample(by_week[w], len(by_week[w])) for w in weeks if by_week.get(w)}
        picked = [pool[w].pop() for k in range(n) for w in [list(pool)[k % len(pool)]] if pool and pool[w]]
        for k, it in enumerate(picked):
            blank = rnd.random() < .04 or (half and k > n * .3)
            ok = not blank and rnd.random() < know(it, t, LEVEL.get(it["q"].get("difficulty"), 0.0))
            attempts.append({"id": it["id"], "correct": ok, "request": f"ornek-{t:.0f}", "retry": False, "t": t, "user": ID,
                             **({} if blank else {"answer": 0})})
            seen[it["id"]] = seen.get(it["id"], 0) + 1

    def session(day: date, hour: float, week: int, n: int) -> None:
        t = at(day, hour)
        if t > now:
            return
        old = [it for w in range(1, week) for it in cards_by.get(w, []) if seen.get(it["id"])]
        new = cards_by.get(week, []) or old
        picked = rnd.sample(old, min(len(old), n // 2)) + rnd.sample(new, min(len(new), n - n // 2))
        for k, it in enumerate(dict((x["id"], x) for x in picked).values()):
            ok = rnd.random() < know(it, t, .35)
            reviews.append({"id": it["id"], "result": "good" if ok else "bad", "t": t + 20 * k, "user": ID})
            seen[it["id"]] = seen.get(it["id"], 0) + 1

    last = len(docs)
    for w in range(1, TODAY_WEEK + 1):
        start, week = monday + timedelta(days=7 * (w - 1)), min(w, last)
        for d in sorted(rnd.sample(range(5), 3 if w != 7 else 1)):  # 7. hafta (vize sonrası) az çalışılmış
            session(start + timedelta(days=d), rnd.choice([10, 16, 20]), week, rnd.randint(10, 24))
        if w <= last:
            exam(start + timedelta(days=5), 14, [w], 10, half=w == 3)
        if w in (5, 6):
            exam(start + timedelta(days=0 if w == 6 else 6), 19, list(range(1, 6)), 20)
        if w in (4, 8, 10):
            exam(start + timedelta(days=1), 21, list(range(max(1, w - 3), min(w, last) + 1)), 15)
    session(today, 0.2, last, 14)
    return sorted(attempts, key=lambda r: r["t"]), sorted(reviews, key=lambda r: r["t"])


def build(visible: set[str], today: date | None = None, now: float | None = None) -> dict | None:
    """{course, attempts, cards, history, places, mastery} ya da None (notlar kişinin listesinde yoksa)."""
    from src import cards as K
    from src import mastery as M
    from src import request as R
    from src.topics import topic_map

    today, now = today or date.today(), now or time.time()
    docs = [d for d in DOCS if d in visible]
    if len(docs) < DOCS_MIN:
        return None
    blocked, maps = R.blocked_ids(), {d: topic_map(d, build_missing=False) for d in docs}
    items = [it for it in R.all_items().values() if it["doc"] in docs and R.usable(it) and it["id"] not in blocked
             and not it.get("docs")]
    place = lambda it: M.topic_of(it.get("check", {}).get("evidence_page"), maps[it["doc"]])  # noqa: E731
    pool = K.pool(docs)
    attempts, reviews = rows(items, pool, docs, place, today, now)
    hist = K.fold(reviews)
    return {"course": course(docs, today), "attempts": attempts, "cards": reviews, "history": hist,
            "places": {x["id"]: {"doc": x["doc"], "page": x.get("check", {}).get("evidence_page"), "level": x["q"].get("difficulty")}
                       for x in items + pool},
            "mastery": M.summarize(attempts, reviews, hist, set(docs))}
