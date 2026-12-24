"""Hesap sorusu kontrolü testleri (internetsiz, SymPy). Çalıştırma: python -m tests.test_compute"""

from fractions import Fraction

from src.generation.compute import judge, numbers_in, reasons, validate
from src.generation.generate import _shuffle


def mcq(compute, options, values, key=0):
    return {"type": "multiple_choice", "question": "q", "compute": compute, "options": options,
            "option_values": values, "answer_index": key, "answer": options[key]}


def verdict(q):
    res = judge(q)
    return reasons(res), res


def test_all() -> None:
    # Güvenlik: modelin yazdığı ifade kod olarak çalıştırılmadan önce AST beyaz listesinden geçer
    for bad in ("__import__('os').system('dir')", "x.__class__", "open('a.txt')", "'metin'", "lambda: 1",
                "2**100000", "solve(x, dict=True)", "[c for c in (1, 2)]", "getattr(x, 'a')", "x if 1 else 2"):
        assert validate(bad) is not None, bad
    for ok in ("solve(Eq(2*x + 3, 11), x)[0]", "binomial(5, 2)", "ff(5, 2)", "Rational(3, 4) * 20", "sqrt(2)/2",
               "x1 + x2"):
        assert validate(ok) is None, ok

    assert validate("solve([Eq(3*x + y, 11), Eq(x - y, 1)], (x, y))[x]") is None
    assert validate("solve(x, x)[open]") is not None
    # Denklem sistemi: çözüm sözlüğünden x
    (rej, _), res = verdict(mcq("solve([Eq(3*x + y, 11), Eq(x - y, 1)], (x, y))[x]", ["3", "2", "4", "5"],
                                ["3", "2", "4", "5"]))
    assert rej == [] and res["value"] == "3", (rej, res)

    # Doğru soru: hiçbir red yok
    (rej, flags), res = verdict(mcq("solve(Eq(2*x + 3, 11), x)[0]", ["4", "5", "3", "7"], ["4", "5", "3", "7"]))
    assert res["ok"] and res["key_ok"] and rej == [] and flags == [], (rej, res)
    # Permütasyon / kombinasyon
    (rej, _), _ = verdict(mcq("ff(5, 2)", ["20", "10", "25", "60"], ["20", "10", "25", "60"]))
    assert rej == []
    (rej, _), _ = verdict(mcq("binomial(6, 2)", ["30", "15", "12", "36"], ["30", "15", "12", "36"], key=1))
    assert rej == []

    # Yanlış anahtar → yakalanmalı
    (rej, _), _ = verdict(mcq("solve(Eq(2*x + 3, 11), x)[0]", ["4", "5", "3", "7"], ["4", "5", "3", "7"], key=1))
    assert "compute_mismatch" in rej
    # İki doğru şık (8/2 = 4)
    (rej, _), _ = verdict(mcq("2 + 2", ["4", "8/2", "3", "7"], ["4", "8/2", "3", "7"]))
    assert "compute_two_correct" in rej
    # Şık metni değeriyle çelişiyor: öğrenci '12' görür, kod 4 sanır
    (rej, _), _ = verdict(mcq("2 + 2", ["12", "5", "3", "7"], ["4", "5", "3", "7"]))
    assert "compute_text_mismatch" in rej
    # Çeldiricinin metni doğru sonucu gösteriyor ama değeri farklı yazılmış
    (rej, _), _ = verdict(mcq("2 + 2", ["4", "x = 4", "3", "7"], ["4", "5", "3", "7"]))
    assert "compute_two_correct" in rej and "compute_text_mismatch" in rej

    # Yüzde ve Türkçe ondalık virgül
    (rej, _), _ = verdict(mcq("Rational(1, 4)", ["%25", "%40", "%50", "%75"],
                              ["Rational(1,4)", "Rational(2,5)", "Rational(1,2)", "Rational(3,4)"]))
    assert rej == [], rej
    (rej, _), _ = verdict(mcq("Rational(5, 2)", ["2,5", "3,5", "1,5", "4"], ["5/2", "7/2", "3/2", "4"]))
    assert rej == [], rej
    assert Fraction(5, 2) in numbers_in("x = 2,5 cm") and Fraction(3, 4) in numbers_in("3/4 oranında")
    assert Fraction(-3) in numbers_in("x = –3")  # tipografik eksi

    # İrrasyonel sonuç: metin denetlenemez → yalnızca uyarı
    (rej, flags), _ = verdict(mcq("sqrt(8)", ["2√2", "4", "√6", "3√2"], ["2*sqrt(2)", "4", "sqrt(6)", "3*sqrt(2)"]))
    assert "compute_mismatch" not in rej and "compute_two_correct" not in rej

    # Kısa cevap
    sa = {"type": "short_answer", "question": "q", "compute": "factorial(4)", "answer": "24 farklı şekilde",
          "answer_value": "24"}
    (rej, _), _ = verdict(sa)
    assert rej == [], rej
    (rej, _), _ = verdict({**sa, "answer_value": "12", "answer": "12"})
    assert "compute_mismatch" in rej

    # Hesaplanamayan ifade
    (rej, _), res = verdict(mcq("1/0 + y", ["1", "2", "3", "4"], ["1", "2", "3", "4"]))
    assert rej == ["compute_error"] or "compute_mismatch" in rej, res

    # Şık karıştırma değerleri de taşımalı (yoksa anahtar başka şıkkın değerine bakar)
    q = mcq("2 + 2", ["4", "5", "3", "7"], ["4", "5", "3", "7"])
    for seed in ("a", "b", "c", "d"):
        s = _shuffle(q, seed)
        assert s["options"] == s["option_values"] and s["options"][s["answer_index"]] == "4"
        (rej, _), _ = verdict(s)
        assert rej == [], (seed, rej)

    # Çözümdeki harfli şık atıfları da yeni sıraya çevrilmeli; sorudaki A, B noktaları ya da 'AB' sayısı değişmez
    q = {"type": "multiple_choice", "options": ["dört", "beş", "üç", "yedi"], "answer_index": 0,
         "solution": ["A seçeneği doğru; B ve C şıkları yanlış, f(B) = 26 ve AB sayısı değişmez."]}
    for seed in ("a", "b", "c", "d"):
        s = _shuffle(q, seed)
        new = {o: "ABCD"[k] for k, o in enumerate(s["options"])}
        assert s["solution"] == [f"{new['dört']} seçeneği doğru; {new['beş']} ve {new['üç']} şıkları yanlış, f(B) = 26 "
                                 "ve AB sayısı değişmez."], (seed, s["solution"])
    # Yargı sözcüklü atıf da; "A doğrusu", "A ve B sıfır olamaz" değişmez
    q["solution"] = ["Eşit şans tanınır (A çıkarılır).", "B ve C çıkarılabilir; D çıkarılamaz.", "A, B ve C doğrudur.",
                     "A doğrusu ile AB doğrusu kesişir; A ve B sıfır olamaz."]
    for seed in ("a", "b", "c", "d"):
        s = _shuffle(q, seed)
        n = {o: "ABCD"[k] for k, o in enumerate(s["options"])}
        assert s["solution"] == [f"Eşit şans tanınır ({n['dört']} çıkarılır).",
                                 f"{n['beş']} ve {n['üç']} çıkarılabilir; {n['yedi']} çıkarılamaz.",
                                 f"{n['dört']}, {n['beş']} ve {n['üç']} doğrudur.",
                                 "A doğrusu ile AB doğrusu kesişir; A ve B sıfır olamaz."], (seed, s["solution"])
    # Harften önce sözcüklü atıf; bir harf iki kalıba uysa da bir kez döner ("seçenek A ve B seçenekleri"); "Yanıtlar A
    # ile" gibi kalıp dışı ve "cevap AB" değişmez
    q["solution"] = ["Yalnız I doğru olduğundan doğru seçenek A'dır.", "Cevap B, yanıt C.", "seçenek A ve D seçenekleri",
                     "Cevap AB sayısıdır."]
    for seed in ("a", "b", "c", "d"):
        s = _shuffle(q, seed)
        n = {o: "ABCD"[k] for k, o in enumerate(s["options"])}
        assert s["solution"] == [f"Yalnız I doğru olduğundan doğru seçenek {n['dört']}'dır.",
                                 f"Cevap {n['beş']}, yanıt {n['üç']}.", f"seçenek {n['dört']} ve {n['yedi']} seçenekleri",
                                 "Cevap AB sayısıdır."], (seed, s["solution"])
    # Sırayla atıf; öncül sırası ve "son seçenek olarak" değişmez
    q["solution"] = ["Bu yüzden doğru seçenek ilk ifadedir.", "İkinci şıkka ulaşılır, son seçenek çıkarılamaz.",
                     "Üçüncü öncül ve üçüncü ifade yanlıştır; son seçenek olarak ilaç denenir."]
    for seed in ("a", "b", "c", "d"):
        s = _shuffle(q, seed)
        n = {o: ("birinci", "ikinci", "üçüncü", "dördüncü")[k] for k, o in enumerate(s["options"])}
        big = {"birinci": "Birinci", "ikinci": "İkinci", "üçüncü": "Üçüncü", "dördüncü": "Dördüncü"}
        assert s["solution"] == [f"Bu yüzden doğru seçenek {n['dört']} ifadedir.",
                                 f"{big[n['beş']]} şıkka ulaşılır, {n['yedi']} seçenek çıkarılamaz.",
                                 q["solution"][2]], (seed, s["solution"])


def test_notes() -> None:
    """Kaymış şık notları gösterilmez; düzgün notlar kalır."""
    from src.generation.schema import Question, fix_notes, notes_aligned
    assert notes_aligned(["", "a", "b", "c"], 0) and notes_aligned(["x", "a", "b", "c"], 0)  # anahtara not: kayma değil
    assert not notes_aligned(["x", "", "b", "c"], 0) and notes_aligned(None, 0)
    q = {"type": "multiple_choice", "options": ["a", "b", "c", "d"], "answer_index": 0, "option_notes": ["x", "", "y", "z"]}
    assert fix_notes(q)["option_notes"] is None and q["option_notes"]  # okurken düşer, kayıt değişmez
    ok = {**q, "option_notes": ["", "x", "y", "z"]}
    assert fix_notes(ok) is ok
    made = Question(question="Hangisi doğrudur sorusu?", answer="a", evidence_quote="kanıt", **q)
    assert made.option_notes is None  # üretimde de düşer, soru reddedilmez


if __name__ == "__main__":
    test_notes()
    test_all()
    print("test_compute: tamam")
