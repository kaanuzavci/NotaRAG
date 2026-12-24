"""Bilgi kartı (FSRS-5 aralıklı tekrar) testleri (internetsiz, gerçek kayda dokunmaz). Çalıştırma: python -m tests.test_cards"""

import json
import tempfile
from pathlib import Path

from src import cards as C
from src.cards import card_ok, first_seen, gap_days, history, is_due, next_gap, outlook, pick, record, step

DAY = 86400


def test_all() -> None:
    s = step(None, "good", 100)
    assert s["seen"] == 1 and s["last"] == 100 and gap_days(s) == 3 and s["box"] == 3  # ilk Bildim: 3 gün
    # Bildikçe aralık büyür (FSRS-5 varsayılanlarıyla 3 → 11 → 35 gün), kararlılık zamanında tekrarla artar
    t, gaps = 100, []
    for _ in range(3):
        t += gap_days(s) * DAY
        s = step(s, "good", t)
        gaps.append(gap_days(s))
    assert gaps == [11, 35, 101] and s["box"] == 5
    bad = step(s, "bad", t + 101 * DAY)
    assert bad["lapsed"] and gap_days(bad) == 0 and bad["box"] == 1 and bad["s"] < s["s"]  # bilemedim → bugün yine
    assert bad["d"] > s["d"]  # bilinmeyen kart zorlaşır
    assert step(s, "skip", 999) == s  # atla → değişmez (zaman da)
    # Geç tekrar edilip yine bilinen kart, zamanında tekrar edilenden daha çok büyür (unutmaya yakındı)
    s2 = step(None, "good", 0)
    assert step(s2, "good", 10 * DAY)["s"] > step(s2, "good", 3 * DAY)["s"]
    assert not is_due(s2, 3 * DAY - 1) and is_due(s2, 3 * DAY)
    assert is_due(None, 0) and is_due(step(None, "bad", 0), 0)  # yeni ve bilinemeyen kart hemen
    assert next_gap(None, "good", 0) == 3 and next_gap(s2, "bad", 3 * DAY) == 0
    # Deste: önce zamanı gelen tekrarlar (unutulmaya en yakın önce), sonra yeniler; zamanı gelmeyen dışarıda
    items = [{"id": x} for x in "abcde"]
    hist = {"a": step(None, "bad", 0),                      # bilinemedi: hatırlama olasılığı 0 sayılır
            "b": step(None, "good", 0),                     # 3 günlük kart, 10 gün geçti
            "e": step(step(None, "good", 0), "good", 3 * DAY),  # 11 günlük kart, 7 gün geçti: henüz değil
            "c": step(None, "good", 10 * DAY)}              # yeni değerlendirildi
    order = pick(items, hist, 10, now=10 * DAY + 5, seed=1)
    assert order == ["a", "b", "d"]
    assert len(pick(items, hist, 10, now=0, only_due=False)) == 5
    # Kutunun sayıları: 2 kartın zamanı geldi, biri yeni; "c" 3 gün, "e" 4 gün sonra; çok ileridekiler son gözde
    box = outlook(items, hist, 10 * DAY + 5)
    assert box == {"now": [2, 1, 2], "soon": [2, 0, 0, 1, 1] + [0] * 10, "known": 0}
    far = outlook([{"id": "a"}], {"a": {**s, "last": 10 * DAY}}, 10 * DAY + 5)
    assert far["soon"][14] == 1 and far["known"] == 1 and far["now"] == [0, 0, 1]
    # Kart = soru → cevap: şıklara dayanan kökler ve doğru/yanlış karta dönüşmez
    mc = lambda s: {"type": "multiple_choice", "question": s}
    assert card_ok({"type": "short_answer", "question": "C(5,2) kaçtır?"})
    assert card_ok(mc("ALU'nun temel görevi nedir?")) and card_ok(mc("Verileri taşıyan işlev hangisidir?"))
    assert card_ok(mc("Karışan yaklaşık oran yüzde kaçtır?"))  # 'yaklaşık' içindeki 'şık' şık sayılmaz
    assert not card_ok(mc("Aşağıdakilerden hangisi bir seçim yöntemidir?"))
    assert not card_ok(mc("Hangisi kodlama mekanizmalarından biri değildir?"))
    assert not card_ok({"type": "true_false", "question": "Mutasyon çeşitliliği artırır."})
    # 2026-12-01 kart kuralı: şıksız tam, kısa, en çok iki adımlı, kolay
    mc2 = lambda s, **k: {"type": "multiple_choice", "question": s, "options": ["a", "b", "c", "d"], "answer_index": 0, **k}
    assert not card_ok(mc2("Farklı fiziksel iletim ortamları ve bu ortamlarda bilgiyi taşıyan sinyal türleri "
                           "eşleştirmelerinden hangisi doğrudur?"))
    assert not card_ok(mc2("Ağ türleriyle ilgili hangileri doğrudur?"))
    assert not card_ok(mc2("Veri patlamasının üç boyutu hangisinde birlikte verilmiştir?"))
    assert not card_ok(mc2("Shannon sınırı 6 kbit/s olan kanalda 7 kbit/s hedefi hakkında ne söylenebilir?"))
    assert not card_ok(mc2("Hangisi doğru?\nI. Bakır elektrik taşır.\nII. Fiber ışık taşır."))
    assert not card_ok(mc2("Grafikteki dört bit aralığı hangi veriyi gösterir?"))
    assert card_ok(mc2("Şekildeki devrenin akımı kaç A'dir?", pattern="own_question"))  # şekil kartta gösterilir
    assert not card_ok(mc2("Kural nedir?", pattern="matching"))
    assert not card_ok(mc2("x" * 221 + "?"))  # uzun soru
    assert not card_ok(mc2("Görevi nedir?", options=["y" * 91, "b", "c", "d"]))  # uzun cevap
    assert not card_ok({"type": "short_answer", "question": "Süre kaç sn?", "answer": "4", "solution": ["a", "b", "c"]})
    assert card_ok({"type": "short_answer", "question": "Süre kaç sn?", "answer": "4", "solution": ["a", "b"]})
    assert not card_ok(mc2("Bu durum neden ortaya çıkar?", difficulty="hard"))  # sözel zor
    assert card_ok(mc2("Bit hızı kaç bit/s'dir?", difficulty="hard", answer_value="3000", solution=["a", "b"]))
    # Kayıt baştan oynatılınca aynı durum
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "cards.jsonl"
        for r in ("good", "skip", "good", "bad", "good"):
            record("q1", r, p)
        h = history(p)
        assert h["q1"]["seen"] == 4 and h["q1"]["good"] == 3 and h["q1"]["bad"] == 1 and not h["q1"]["lapsed"]
        # Yazılan cevap kayda eklenir ama tekrar düzenini öğrencinin kararı belirler ("neredeyse" → Bildim)
        record("q2", "good", p, typed={"a": "modilasyon", "u": "", "v": "near", "n": "not"})
        last = json.loads(p.read_text(encoding="utf-8").splitlines()[-1])
        assert last["typed"] == {"a": "modilasyon", "u": "", "v": "near"} and history(p)["q2"]["good"] == 1


def test_per_user() -> None:
    """Kartlar kişiye özel: aynı kural, herkesin kendi değerlendirmeleri. Kişi alanı olmayan eski satırlar ilk hesabın."""
    from src import accounts, appdb
    with tempfile.TemporaryDirectory() as d:
        appdb.PATH = Path(d) / "app.sqlite"
        p = Path(d) / "cards.jsonl"
        record("q1", "good", p)  # girişten önceki dönem (kişi alanı yok)
        kaan = accounts.create("kaan", "parola123")["id"]  # ilk hesap: eski satırların sahibi
        demo = accounts.create("demo", "parola123")["id"]
        record("q1", "good", p, user=kaan)
        record("q1", "bad", p, user=demo)
        record("q2", "skip", p, user=demo)
        assert history(p, user=kaan)["q1"]["good"] == 2  # eski + yeni: iki kez bildi
        assert history(p, user=demo)["q1"]["box"] == 1 and "q1" not in history(p, user="baskasi")
        assert history(p)["q1"]["seen"] == 3  # kişi verilmezse bütün satırlar
        seen = first_seen(p)
        assert set(seen) == {(kaan, "q1"), (demo, "q1")}  # atla sayılmaz: cevap görülmemiş olabilir


def test_card_pool() -> None:
    """Kart havuzu (src/generation/card_gen.py; API yok): istem yer tutucuları dolar, dosyadaki kartlar kimlik, belge ve
    card_only ile okunur; sınav havuzuna (request.all_items) girmez."""
    from src.generation import card_gen as G
    from src.review_store import question_id
    unit = {"pages": [3], "text": "Bir sistemin giriş gücü ... " * 40}
    p = G.prompt([unit], "tr", ["ASCII nedir?"])
    assert "{" + "units}" not in p and "{" + "covered}" not in p and "{" + "output_language}" not in p
    assert "### U1 — pages [3]" in p and "  - ASCII nedir?" in p and "Turkish" in p
    assert G.n_cards("x" * 100) == 1 and G.n_cards("x" * 1000) == 2 and G.n_cards("x" * 9000) == 5
    it = {"model": "m", "chunk_ids": ["notA:p003:1"], "q": {"question": "Hız birimi nedir?", "type": "short_answer",
          "answer": "bit/s"}, "check": {"status": "passed_checks", "rejected": []}, "verification": {"label": "verified"}}
    old = G.DIR
    with tempfile.TemporaryDirectory() as d:
        G.DIR = Path(d)
        (Path(d) / "notA_tr.jsonl").write_text(json.dumps(it, ensure_ascii=False) + "\n", encoding="utf-8")
        got = G.load_all()
        G.DIR = old
    qid = question_id(it)
    assert set(got) == {qid} and got[qid]["doc"] == "notA" and got[qid]["card_only"]
    from src import request as R
    assert qid not in R.all_items()


def test_exam_pulls_the_card_before_it() -> None:
    """Sırası sınavdan sonraya düşen kart, sınavdan önceki FINAL_DAYS günden birine çekilir; önce olan yerinde kalır."""
    day, exam = 86400, 1000 * 86400
    st = lambda ago, s, **k: {"last": exam - ago * day, "s": s, "lapsed": False, "seen": 1, **k}
    assert C.gap_days(st(10, 30)) == 30  # sınav yok → kendi aralığı
    for ago in range(5, 12):
        g = C.gap_days(st(ago, 30, exam=exam))
        assert ago - C.FINAL_DAYS <= g < ago, (ago, g)
    assert C.gap_days(st(10, 4, exam=exam)) == C.interval_days(4)  # zaten sınavdan önce
    assert C.gap_days(st(2, 30, exam=exam)) == 30  # son günlerde görüldü, bir daha çekilmez
    assert C.gap_days({**st(5, 30, exam=exam), "lapsed": True}) == 0
    items, far, near = [{"id": "a"}, {"id": "b"}], st(40, 3, exam=exam), st(40, 9, exam=exam - 5 * day)
    assert C.pick(items, {"a": far, "b": near}, 2, exam - 6 * day) == ["b", "a"]  # sınavı yakın olan önce
    print("sınava göre kart sırası: tamam")


def test_fixed_text_keeps_the_question() -> None:
    """Elle düzeltilen metin (review_store.fix_text): kimlik, doğru şık ve düzey aynı kalır; uymayan düzeltme uygulanmaz."""
    from src import request as R
    from src import review_store as rs
    q = {"question": "Kaç?\nÇizim", "options": ["1\nA", "2\nB"], "answer_index": 1, "answer": "2\nB"}
    new = rs.fix_text(q, {"question": "Kaç?", "options": ["1", "2"]})
    assert (new["question"], new["options"], new["answer"], new["answer_index"]) == ("Kaç?", ["1", "2"], "2", 1)
    assert q["answer"] == "2\nB" and rs.fix_text(q, None) is q  # asıl kayıt değişmez
    assert rs.fix_text(q, {"options": ["1"]})["options"] == q["options"]  # şık sayısı tutmuyor
    assert rs.fix_text(q, {"option_notes": ["eksik", ""]})["option_notes"] == ["eksik", ""]
    assert rs.fix_text(q, {"evidence_quotes": ["λ/2"]})["evidence_quote"] == "λ/2"
    assert "option_notes" not in rs.fix_text(q, {"option_notes": [""]})
    for qid, f in rs.fixes().items():  # gerçek düzeltmeler havuzda ve uygulanmış
        it = R.all_items()[qid]["q"]
        assert not f.get("solution") or it["solution"] == f["solution"] and all(s.strip() for s in it["solution"])
        if not (f.get("question") or f.get("options")):  # yalnızca çözüm adımları onarıldı: cevap metnine dokunulmadı
            continue
        assert (it["type"] == "short_answer" or it["answer"] == it["options"][it["answer_index"]]) and set(it["options"]) == set(f.get("options") or it["options"])
    print("elle düzeltilen metin: tamam")


if __name__ == "__main__":
    test_all()
    test_per_user()
    test_card_pool()
    test_exam_pulls_the_card_before_it()
    test_fixed_text_keeps_the_question()
    print("cards: tüm testler geçti")
