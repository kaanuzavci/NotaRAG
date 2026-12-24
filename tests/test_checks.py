"""Kod kontrolü testleri (pilotta bulunan durumlar). Çalıştırma: python -m tests.test_checks"""

from src.generation.schema import Question
from src.verification.checks import _CONTEXT_REF, _DEMONSTRATIVE_START, check, mark_duplicates

CTX = [{"page": 16, "text": "Bireyler rölatif uygunluk değerlerine göre seçilir.\nBaşlıca dezavantajı sadece tüm domaini "
        "pozitif değerli olan maksimizasyon problemlerine uygulanabilmesidir."},
       {"page": 11, "text": "Hedef $\longrightarrow$ maksimizasyon $x \in [0, 30]$"}]


def _ref(s: str) -> bool:
    return bool(_CONTEXT_REF.search(s) or _DEMONSTRATIVE_START.search(s))


def test_all() -> None:
    # metne atıf: pilotta gpt-oss ve qwen'den kaçanlar
    assert _ref("Bu seçim stratejisinin temel dezavantajı nedir?")
    assert _ref("Verilen genetik algoritma çözüm örneğinde x aralığı nedir?")
    assert _ref("Genetik algoritmanın aşağıdaki avantajlarından hangisi metinde belirtilmiştir?")
    assert not _ref("Bu nedenle genetik algoritmalar neden tercih edilir?")
    # 2026-10-22, hücre notu orta sınavı: "metindeki bilgilerden çıkarılamaz" kaçmıştı (öğrenci notu görmüyor)
    assert _ref("Bu örneklere dair aşağıdaki ifadelerden hangisi metindeki bilgilerden ÇIKARILAMAZ?")
    # EN→TR pilotunda kaçan: öğrenci değerleri görmüyor
    assert _ref("Verilen uyumluluk (fitness) değerlerine göre 2 numaralı kromozomun sırası kaçtır?")
    assert not _ref("Optimizasyonda verilen kısıtlar ne işe yarar?")
    # D/Y cevabı çıktı dilinde gelebilir
    assert Question(question="GA yalnızca sürekli parametreleri optimize edebilir.", type="true_false",
                    answer="Yanlış", evidence_quote="x" * 5).answer == "false"
    # çözüm adımları tek metin gelebilir: adımlara bölünür, numara atılır
    sol = Question(question="AB – BA farkı için hangisi doğrudur?", type="short_answer", answer="9(A – B)",
                   evidence_quote="AB – BA = 9(A – B)", solution="1. AB = 10A + B. 2. Fark 9(A – B) olur.").solution
    assert sol == ["AB = 10A + B.", "Fark 9(A – B) olur."], sol
    assert Question(question="Hangi adım önce gelir?", type="short_answer", answer="seçim", evidence_quote="xyz",
                    solution="Önce seçim\nSonra çaprazlama").solution == ["Önce seçim", "Sonra çaprazlama"]
    from src.generation.schema import split_steps  # sonuç sayısı ve sıra sayısı madde numarası sanılmaz
    assert split_steps("1. Topla: 3 - 1 = 2. 2. Çarp: 2 x 4 = 8. 3. Bitir.") == ["Topla: 3 - 1 = 2.", "Çarp: 2 x 4 = 8.", "Bitir."]
    assert split_steps("1. 2. Katman, 1. Katmandan gelen veriye ekler.\n2. Bu PDU, 3. Katman için yüktür.") == \
        ["2. Katman, 1. Katmandan gelen veriye ekler.", "Bu PDU, 3. Katman için yüktür."]
    assert split_steps("g(x) = f(x – 2) olur; 2.5 katı.") == ["g(x) = f(x – 2) olur; 2.5 katı."]
    # cevap-şık iki yönlü içerme ('Üç farklı grup' ↔ 'Üç') ve LaTeX'li kanıt
    q = Question(question="Rulet tekerleği seçiminde x hangi aralıkta?", type="multiple_choice",
                 options=["Dört", "Beş", "İki", "Üç"], answer_index=3, answer="Üç farklı grup",
                 evidence_quote="Hedef → maksimizasyon x ∈ [0, 30]")
    r = check(q, CTX)
    assert "answer_option_mismatch" not in r["rejected"] and r["evidence_match"] == "exact" and r["evidence_page"] == 11
    # metinde olmayan kanıt reddedilir
    bad = q.model_copy(update={"evidence_quote": "rulet tekerleği her zaman en iyisidir"})
    assert "evidence_not_found" in check(bad, CTX)["rejected"]
    # duyarlılık testindeki 'iki doğru şık' bozulması kodda da yakalanmalı
    dup = q.model_copy(update={"options": ["Dört", "Başka bir deyişle: Üç", "İki", "Üç"]})
    assert "near_duplicate_options" in check(dup, CTX)["rejected"]
    # ...ama yalnızca sayısı farklı şıklar tekrar sayılmaz (pilotun en iyi 'uygulama' sorusu buna takılmıştı)
    num = q.model_copy(update={"options": ["ρ sayısı 0.25'ten büyük olmalıdır.", "ρ sayısı tam olarak 0.25'e eşit olmalıdır.",
                                           "ρ sayısı 0.75'ten büyük olmalıdır.", "ρ sayısı 0.25'ten küçük olmalıdır."],
                               "answer_index": 3, "answer": "ρ sayısı 0.25'ten küçük olmalıdır."})
    assert "near_duplicate_options" not in check(num, CTX)["rejected"]
    # ...ve aynı kelimelerin farklı sırası da tekrar değil (EN→TR pilotunda iki yanlış alarm)
    order = q.model_copy(update={"options": ["Çaprazlama, Mutasyon, Bitiş", "Seçim, Mutasyon, Çaprazlama",
                                             "Başlatma, Değerlendirme, Seçim", "Seçim, Çaprazlama, Mutasyon"],
                                 "answer_index": 3, "answer": "Seçim, Çaprazlama, Mutasyon"})
    assert "near_duplicate_options" not in check(order, CTX)["rejected"]
    # ...ve öncül kombinasyonları da (doğası gereği alt küme; yanılgı öncüllü zor sorular bu yüzden reddediliyordu)
    combo = q.model_copy(update={"options": ["Yalnız I", "I ve II", "II ve III", "I, II ve III"],
                                 "answer_index": 1, "answer": "I ve II"})
    assert "near_duplicate_options" not in check(combo, CTX)["rejected"]
    mixed = q.model_copy(update={"options": ["Yalnız I", "I ve II", "Üç", "Başka bir deyişle: Üç"]})
    assert "near_duplicate_options" in check(mixed, CTX)["rejected"]  # kombinasyon olmayan şık varsa kural geçerli
    # değer şıkları: sayıları farklıysa tekrar değil
    for opts in (["0,0 V", "0,6 V", "3,4 V", "1,4 V"], ["1, 0, 0, 1", "1, 1", "0, 1", "1, 0"],
                 ["Kaynak: 203.0.113.10:8080 / Hedef: 10.1.1.50:8080", "Kaynak: 203.0.113.10:55001 / Hedef: 10.1.1.50:55002",
                  "Kaynak: 203.0.113.10:8080 / Hedef: 10.1.1.50:55001", "Kaynak: 10.1.1.50:55001 / Hedef: 203.0.113.10:8080"]):
        val = q.model_copy(update={"options": opts, "answer_index": 0, "answer": opts[0]})
        assert "near_duplicate_options" not in check(val, CTX)["rejected"], opts
    same = q.model_copy(update={"options": ["443 portuna /yok", "443 portuna /yok ve /veri", "80 portuna", "8080 portuna"]})
    assert "near_duplicate_options" in check(same, CTX)["rejected"]  # sayılar aynı + alt küme: kural geçerli
    # Gemini cevap alanına açıklamalı cümle yazıyor → red değil (bilişsel düzey deneyinde 12 boşuna red)
    expl = q.model_copy(update={"options": ["%0.1-%6'sı", "%10-%20'si", "%50'si", "%90'ı"], "answer_index": 0,
                                "answer": "Kullanılan pestisitlerin sadece %0.1 ile %6'sı hedef canlıya ulaşır."})
    assert "answer_option_mismatch" not in check(expl, CTX)["rejected"]
    # ...ama cevap metni anahtardan başka bir şıkkı anlatıyorsa gerçek hata
    wrong = expl.model_copy(update={"answer": "Pestisitlerin yarısı, yani %50'si hedef canlıya ulaşır."})
    assert "answer_option_mismatch" in check(wrong, CTX)["rejected"]
    # D/Y cevabı açıklamalı: ilk kelime belirleyici
    tf = Question(question="Organik tarım her zaman verimi düşürür.", type="true_false",
                  answer="Yanlış. Metne göre bu genelleme doğru değildir.", evidence_quote="x" * 5)
    assert tf.answer == "false"
    # kesin ifadeli çeldiriciler (yalnızca-şıklar testinde cevabı ele veren desen)
    absq = q.model_copy(update={"options": ["Sadece tek bir optimum bulabilmesi", "Lokal optimuma takılmadan arayabilmesi",
                                            "Türev bilgisinin zorunlu olması", "Yalnızca ayrık parametrelerle çalışması"],
                                "answer_index": 1, "answer": "Lokal optimuma takılmadan arayabilmesi"})
    assert "absolute_distractors" in check(absq, CTX)["flags"]
    # başka alfabeden sözcük reddedilir; Yunan harfi ve notta geçen alfabe değil
    cyr = q.model_copy(update={"options": ["Dört", "Beş", "двух kat", "Üç"]})
    assert "foreign_script" in check(cyr, CTX)["rejected"]
    heb = q.model_copy(update={"question": "Aנקara ve İzmir ofisleri arasında hangi bağlantı kullanılır?"})
    assert "foreign_script" in check(heb, CTX)["rejected"]  # 2026-10-21: İbranice harf kapsam dışıydı
    assert "foreign_script" not in check(q.model_copy(update={"question": "Rulet tekerleğinde α ve π hangi aralıkta?"}),
                                         CTX)["rejected"]
    assert "foreign_script" not in check(cyr, CTX + [{"page": 2, "text": "Пример: двух"}])["rejected"]
    # yeniden çalıştırma: havuzdaki sorunun tekrarı reddedilir, havuzdaki soruya dokunulmaz (pipeline/request eklemesi)
    pool = [{"q": {"question": "Rulet tekerleği seçiminin başlıca dezavantajı nedir?"},
             "check": {"status": "passed_checks", "rejected": []}}]
    new = [{"q": {"question": "Rulet tekerleği seçiminin başlıca dezavantajı nedir?"},
            "check": {"status": "passed_checks", "rejected": []}},
           {"q": {"question": "Turnuva seçiminde turnuva büyüklüğü neyi etkiler?"},
            "check": {"status": "passed_checks", "rejected": []}}]
    mark_duplicates(new, keep=pool)
    assert new[0]["check"]["rejected"] == ["duplicate"] and new[1]["check"]["status"] == "passed_checks"
    assert pool[0]["check"]["status"] == "passed_checks"
    # zincir soruları: aynı programın başka sayılı durumu tekrar değil; birebir aynı metin tekrar
    Z = lambda t: {"slot_type": "code_chain", "q": {"question": t}, "check": {"status": "passed_checks", "rejected": []}}  # noqa: E731
    chain = [Z("30 km fiberde kayıp 0,2 dB/km, bütçe 16 dB; pay kaç dB?"),
             Z("50 km fiberde kayıp 0,35 dB/km, bütçe 14 dB; pay kaç dB?"),
             Z("30 km fiberde kayıp 0,2 dB/km, bütçe 16 dB; pay kaç dB?")]
    mark_duplicates(chain)
    assert [c["check"]["status"] for c in chain] == ["passed_checks", "passed_checks", "rejected"]
    plain = [{"q": {"question": "50 km fiberde kayıp 0,35 dB/km, bütçe 14 dB; pay kaç dB?"},
              "check": {"status": "passed_checks", "rejected": []}}]
    mark_duplicates(plain, keep=chain[:1])  # zincir olmayan soru zincirle yine benzerlikle karşılaştırılır
    assert plain[0]["check"]["rejected"] == ["duplicate"]


def test_highlight() -> None:
    """Kanıtın PDF'te işaretlenmesi, formül yedeği. Sayfa TYT notundaki gibi kurulur: kesirler alt alta (paylar bir
    satırda, paydalar alttaki satırda), harf ve alt rakamı ayrı parça, fontta '≠' yerine '!'. (Harf ve rakam bitişik
    yazılırsa ikinci adım '=' ile '≠'yi ayırmadan ilk benzer satırı bulur: bilinen sınır.)"""
    import pymupdf

    from src import review_store as rs
    page = pymupdf.open().new_page(width=595, height=842)
    for y, (sign, end) in ((200, ("=", "ise Ç.K = R")), (300, ("!", "ise Ç.K = 0"))):
        for x, letter in ((60, "a"), (110, "b"), (160, "c")):
            for dy, digit in ((-9, "1"), (9, "2")):
                page.insert_text((x, y + dy), letter, fontsize=11)
                page.insert_text((x + 9, y + dy + 3), digit, fontsize=7)
        page.insert_text((90, y), "=", fontsize=11)
        page.insert_text((140, y), sign, fontsize=11)
        page.insert_text((200, y), end, fontsize=11)
    page.insert_text((60, 500), "Yani d1 // d2 dir. (d1 ile d2 paralel dogrulardir.)", fontsize=11)
    assert rs._math_tokens("a₁/a₂ ≠ \\alpha") == ["a", "1", "a", "2", "≠", "α"]
    eq = rs._highlight_rects(page, "a1/a2 = b1/b2 = c1/c2 ise Ç.K")
    ne = rs._highlight_rects(page, "a1/a2 = b1/b2 ≠ c1/c2 ise Ç.K")
    assert eq and all(170 < r.y0 < 215 for r in eq), eq  # '=' olan 2. adım (y ≈ 200)
    assert ne and all(270 < r.y0 < 315 for r in ne), ne  # '≠' olan 3. adım (y ≈ 300)
    assert not rs._highlight_rects(page, "1 | 100101 | 3 | 100100")  # yalnızca rakam: tahmin edilmez
    assert not rs._highlight_rects(page, "x1 + x2 = x1x2")  # kelime yok, sayfada da yok


if __name__ == "__main__":
    test_all()
    test_highlight()
    print("checks: tüm testler geçti")
