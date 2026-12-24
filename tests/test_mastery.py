"""Beyin analizi (src/mastery.py) testleri: LLM yok, gerçek kayda dokunmaz. Çalıştırma: python -m tests.test_mastery"""

import time

from src import mastery as M

DAY = 86400


def test_topic_and_states() -> None:
    topics = [{"title": "Seçilim", "pages": [3, 4]}, {"title": "Çaprazlama", "pages": [5]}]
    assert M.topic_of(4, topics) == "Seçilim" and M.topic_of(5, topics) == "Çaprazlama" and M.topic_of(9, topics) == "Diğer"
    # En son kanıt kazanır: sınavda yanlış, sonra kartta bildi → biliyor; kartta 4. kutu → uzun süreli
    attempts = [{"id": "a", "correct": False, "t": 100}, {"id": "b", "correct": True, "t": 100},
                {"id": "c", "correct": True, "t": 500}]
    cards = {"a": {"box": 2, "last": 200, "seen": 1}, "c": {"box": 1, "last": 300, "seen": 2},
             "d": {"box": 5, "last": 50, "seen": 4}, "e": {"box": 1, "last": 0, "seen": 0}}
    s = M.question_states(attempts, cards)
    assert s["a"]["state"] == "known" and s["b"]["state"] == "known"
    assert s["c"]["state"] == "known"  # kart (t=300) sınavdan (t=500) eski: son kanıt sınav
    assert s["d"]["state"] == "strong" and "e" not in s  # hiç değerlendirilmemiş kart sayılmaz


def test_blank() -> None:
    """Boş bırakılan soru kanıt değildir: durumu değiştirmez, görülmüş sayılmaz, ayrıca sayılır."""
    row = lambda q, t, **kw: {"id": q, "correct": False, "t": 1.79e9 + t, "request": "r", "user": "u", **kw}  # noqa: E731
    att = [row("a", 1), {**row("b", 1, answer=2), "correct": True}, row("b", 2), row("c", 1, answer=0), row("c", 2), row("d", 1)]
    s = M.question_states(att, {"d": {"box": 3, "last": 0.5, "seen": 1}})
    assert {q: x["state"] for q, x in s.items()} == {"a": "blank", "b": "known", "c": "weak", "d": "known"}
    t = M.analyze([{"id": q, "doc": "ga"} for q in "abcd"], {}, s)["docs"][0]
    assert (t["n"], t["seen"], t["known"], t["blank"]) == (4, 3, 2, 1)
    m = M.summarize(att, [], {}, set())  # başarı yalnızca verilen cevaplardan
    assert (m["correct"], m["answered"], m["blank"]) == (1, 2, 4)
    old = [{"id": "x", "correct": False, "t": 1, "request": "eski"}]  # ilk günlerin kaydı: cevap hiç saklanmıyordu
    assert M.question_states(old, {})["x"]["state"] == "weak"
    from src import difficulty as D, jsonl, request as R  # madde analizi de boşları orana katmaz
    keep = D.real_attempts, jsonl.read
    try:
        D.real_attempts, jsonl.read = (lambda: att), (lambda _p: att)
        assert R.item_stats() == {"b": {"n": 1, "correct": 1, "rate": 1.0}, "c": {"n": 1, "correct": 0, "rate": 0.0}}
    finally:
        D.real_attempts, jsonl.read = keep


def test_topic_status() -> None:
    assert M.topic_status(5, 0, 0) == "başlanmadı"
    assert M.topic_status(5, 1, 0) == "çalışılıyor"  # tek yanlış: zayıf demek için az
    assert M.topic_status(5, 3, 1) == "zayıf"
    assert M.topic_status(10, 4, 4) == "öğrenildi" and M.topic_status(10, 3, 3) == "çalışılıyor"  # en az 4 soru
    assert M.topic_status(2, 2, 2) == "öğrenildi"  # konuda 2 soru varsa ikisi yeter


def test_analyze_memory_activity() -> None:
    items = [{"id": f"q{i}", "doc": "ga", "check": {"evidence_page": p}} for i, p in enumerate([3, 3, 4, 5, 9])]
    maps = {"ga": [{"title": "Seçilim", "pages": [3, 4]}, {"title": "Çaprazlama", "pages": [5]}]}
    states = {"q0": {"state": "weak", "t": 1}, "q1": {"state": "weak", "t": 1}, "q2": {"state": "known", "t": 1}}
    r = M.analyze(items, maps, states)
    doc = r["docs"][0]
    assert [t["title"] for t in doc["topics"]] == ["Seçilim", "Çaprazlama", "Diğer"]  # haritadaki sıra
    sec = doc["topics"][0]
    assert (sec["n"], sec["seen"], sec["known"], sec["status"]) == (3, 3, 1, "zayıf")
    assert doc["topics"][1]["status"] == "başlanmadı" and r["weak"][0]["title"] == "Seçilim"
    assert (doc["n"], doc["seen"], doc["known"]) == (5, 3, 1)
    mem = M.memory({"a": {"box": 1, "seen": 1}, "b": {"box": 3, "seen": 2}, "c": {"box": 5, "seen": 5},
                    "d": {"box": 4, "seen": 4}, "x": {"box": 5, "seen": 5}}, alive={"a", "b", "c", "d"})
    assert mem == {"kısa": 1, "pekişiyor": 1, "uzun": 2}  # havuzdan çıkmış soru (x) sayılmaz
    now = time.mktime((2026, 10, 8, 15, 0, 0, 0, 0, -1))
    act = M.activity([{"t": now - 60}, {"t": now - 2 * DAY}], [{"t": now - 120, "result": "good"},
                                                                {"t": now - 30, "result": "skip"}], now=now)
    assert len(act) == 14 and act[-1] == 2 and act[-3] == 1 and sum(act) == 3  # "Atla" çalışma sayılmaz


def test_calendar_streak_weekly() -> None:
    """Profilin takvimi, serisi, haftalık gelişimi, düzeye ve nota göre başarı."""
    now = time.mktime((2026, 12, 3, 15, 0, 0, 0, 0, -1))  # perşembe
    att = [{"id": "e1", "t": now - 60, "correct": True}, {"id": "m1", "t": now - DAY, "correct": False},
           {"id": "m1", "t": now - DAY + 5, "correct": True, "retry": True}, {"id": "h1", "t": now - 9 * DAY, "correct": True}]
    rows = [{"id": "e1", "t": now - 2 * DAY, "result": "good"}, {"id": "e1", "t": now - 3 * DAY, "result": "skip"}]
    days = M.calendar(att, rows, weeks=3, now=now)
    assert len(days) == 14 + 4 and time.localtime(days[0]["t"]).tm_wday == 0  # 2 tam hafta + pzt-prş
    assert (days[-1]["exam"], days[-2]["exam"], days[-3]["cards"], days[-4]["cards"]) == (1, 2, 1, 0)  # Atla sayılmaz
    assert M.streak(days) == (3, 3)  # bugün, dün, önceki gün
    assert M.streak(days[:-1]) == (2, 2) and M.streak([{"exam": 0, "cards": 0}]) == (0, 0)
    w = M.weekly(att, weeks=3, now=now)
    assert [x["n"] for x in w] == [0, 1, 3] and w[-1]["ok"] == 2
    assert time.localtime(w[-1]["t"]).tm_wday == 0 and time.localtime(w[-1]["t"]).tm_mday == 30  # 30 Kasım pzt
    lv = M.by_level(att, {"e1": "easy", "m1": "medium", "h1": "hard"})
    assert lv == {"easy": {"n": 1, "ok": 1}, "medium": {"n": 1, "ok": 0}, "hard": {"n": 1, "ok": 1}}  # ikinci deneme yok
    act = M.doc_activity(att, rows, {"e1": "A", "m1": "B", "h1": "B"})
    assert act["A"] == {"last": now - 60, "n": 1, "ok": 1} and act["B"]["n"] == 3 and act["B"]["ok"] == 2


def test_personal_order() -> None:
    """Kişiye göre sınav seçimi (request.personal_order): zamanı gelmiş yanlışlar önce (sınavın en çok %30'u),
    sonra görülmemişler; aralık yanlış sayısıyla büyür (1, 3, 7, 14 gün); geçmiş yoksa sıra aynen kalır."""
    from src import request as R
    now = 1_000 * DAY
    hist = {"due1": {"wrong": 1, "ok": False, "t": now - 2 * DAY},     # 1. yanlış, 2 gün önce → zamanı geldi (1 gün)
            "due2": {"wrong": 1, "ok": False, "t": now - 5 * DAY},
            "due3": {"wrong": 1, "ok": False, "t": now - 9 * DAY},
            "notyet": {"wrong": 2, "ok": False, "t": now - 2 * DAY},   # 2. yanlış: 3 gün bekler → henüz değil
            "okold": {"wrong": 0, "ok": True, "t": now - 30 * DAY},
            "oknew": {"wrong": 1, "ok": True, "t": now - 1 * DAY}}    # yanlıştı ama son cevabı doğru → tekrar değil
    ids = ["oknew", "new1", "due1", "notyet", "due2", "new2", "okold", "due3"]
    order = R.personal_order(ids, hist, quota=5, now=now)
    assert order[:2] == ["due1", "due2"]                 # 5 soruluk sınavda en çok ceil(1,5) = 2 tekrar önde
    assert order[2:4] == ["new1", "new2"]                # sonra görülmemişler
    assert order[4] == "due3"                            # payı aşan tekrar, görülmüşlerden önce
    assert order[5:7] == ["okold", "oknew"]              # doğru yapılmışlar: en eskisi önce
    assert order[-1] == "notyet"                         # zamanı gelmemiş yanlış en sonda
    assert sorted(order) == sorted(ids)
    assert R._due({"wrong": 4, "ok": False, "t": now - 13 * DAY}, now) is False   # 4. yanlıştan sonra 14 gün
    assert R._due({"wrong": 9, "ok": False, "t": now - 14 * DAY}, now) is True
    assert R.personal_order(["a", "b"], {}, 2, now) == ["a", "b"]  # giriş yok / geçmiş yok: rastgele sıra korunur
    # Sınır bütün sınava: payı bitmişse (max_review=0) zamanı gelmiş yanlış, görülmemişlerin arkasına geçer
    assert R.personal_order(["due1", "new1"], hist, quota=1, now=now, max_review=0)[0] == "new1"
    assert R.history(None) == {}
    # Sınava girecekler: çözülmüş sorular boşluğu doldurmaz, yedek olur → eksik yeni üretilir
    take, spare = R.pick(order, hist, quota=5, now=now, max_review=2)
    assert take == ["due1", "due2", "new1", "new2"]          # 5 istendi: 4 uygun soru, 1 eksik (üretilecek)
    assert set(spare) == {"due3", "okold", "oknew", "notyet"}
    take, spare = R.pick(["okold", "oknew"], hist, quota=2, now=now, max_review=1)
    assert take == [] and spare == ["okold", "oknew"]        # hepsi çözülmüş: hepsi üretilecek, ikisi yedek
    # Sınav sayfası hesap sorularını ister ama yalnızca dört şıklı biçimde
    assert R.allowed_types(["multiple_choice", "computed"]) == {"multiple_choice"}
    assert R.allowed_types(["computed"]) == {"multiple_choice", "short_answer"}
    req = {"pool_ids": ["a"], "new_ids": [], "backup_ids": ["b", "c"], "params": {"n": 3}, "status": "partial"}
    saved = R.all_items
    R.all_items = lambda: {k: {"id": k} for k in "abc"}
    try:
        assert [x["id"] for x in R.items_of(req)] == ["a"]   # üretim sürerken yedek kullanılmaz
        req["status"] = "done"
        assert [x["id"] for x in R.items_of(req)] == ["a", "b", "c"] and R.reused(req) == 2
    finally:
        R.all_items = saved


if __name__ == "__main__":
    test_topic_and_states()
    test_blank()
    test_topic_status()
    test_analyze_memory_activity()
    test_calendar_streak_weekly()
    test_personal_order()
    print("mastery: tüm testler geçti")
