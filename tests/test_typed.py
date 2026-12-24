"""Yazarak cevaplama testleri (internetsiz): hangi kart yazılabilir, yazılan cevap doğru / neredeyse / yanlış mı.
Çalıştırma: python -m tests.test_typed"""

from src.typed import UNITS, asked_unit, judge, numbers, quantity, spec, unit_of


def q(answer: str, question: str = "Bu işleme ne ad verilir?") -> dict:
    return {"type": "short_answer", "question": question, "answer": answer}


BW = "İşaretin bant genişliği nedir?"
# (beklenen, soru, yazılan, seçilen birim, sonuç)
CASES = [
    # Terim: büyük / küçük harf, Türkçe harf, çekim eki, kod yazımı fark etmez
    ("Modülasyon", None, "modulasyon", "", "good"), ("Modülasyon", None, "modülasyon işlemi", "", "good"),
    ("Entegre devreler", None, "entegre devre", "", "good"), ("Yapay zekâ", None, "yapay zeka", "", "good"),
    ("super()", None, "super", "", "good"), ("os.rmdir()", None, "rmdir()", "", "good"),
    ("Devriği (Transpozu)", None, "transpozu", "", "good"), ("Full-duplex", None, "full duplex", "", "good"),
    # Neredeyse: bir iki harf fark ya da eksik kelime → karar öğrencinin
    ("Modülasyon", None, "modilasyon", "", "near"), ("Granüler gürültü", None, "gürültü", "", "near"),
    ("Robert Hooke", None, "Hooke", "", "near"), ("Kuantalama", None, "kuvantalama", "", "near"),
    # Başka terim: ne kadar benzerse benzesin yanlış
    ("Denetimli öğrenme", None, "denetimsiz öğrenme", "", "bad"), ("Asenkron iletim", None, "senkron iletim", "", "bad"),
    ("Makro", None, "mikro", "", "bad"), ("Modülasyon", None, "demodülasyon", "", "bad"), ("TCP", None, "UDP", "", "bad"),
    ("Frekans modülasyonu", None, "genlik modülasyonu", "", "bad"), ("Gen", None, "", "", "bad"),
    # Sayı + birim: aynı değer başka birimle doğru; birim yanlışsa neredeyse
    ("200 kHz", BW, "200", "kHz", "good"), ("200 kHz", BW, "0,2", "MHz", "good"), ("200 kHz", BW, "200 kHz", "", "good"),
    ("200 kHz", BW, "200", "MHz", "near"), ("200 kHz", BW, "200", "bit/s", "near"), ("200 kHz", BW, "200", "", "near"),
    ("200 kHz", BW, "20", "kHz", "bad"), ("200 kHz", BW, "250", "kHz", "bad"),
    ("8 ms", "Toplam süre kaç ms olur?", "8", "", "good"), ("2 katı", "Hız nasıl değişir?", "2", "kat", "good"),
    ("%80", "Verim nedir?", "80", "%", "good"), ("17.000 litre", "Ne kadar su gerekir?", "17000", "L", "good"),
    # Sayı: yazılış fark etmez, yuvarlama neredeyse, tam sayıda bir fazlası yanlış
    ("5.000", "Kaç kişi?", "5000", "", "good"), ("0.890", "Oran kaçtır?", "0,89", "", "good"), ("3/4", "Oran kaçtır?", "0,75", "", "good"),
    ("1,67", "Oran kaçtır?", "1,7", "", "bad"), ("1,667", "Oran kaçtır?", "1,67", "", "near"), ("300", "Kaçtır?", "301", "", "bad"),
    ("-20", "Kaçtır?", "20", "", "bad"), ("3 tane", "Kaçtır?", "3", "", "good"), ("189", "Kaçtır?", "yüz", "", "bad"),
    # Bit dizisi: rakam rakam
    ("0010", "Kod sözcüğü nedir?", "0010", "", "good"), ("0010", "Kod sözcüğü nedir?", "10", "", "bad"),
    ("1101 0011", "Kod sözcüğü nedir?", "11010011", "", "good"),
]


def test_all() -> None:
    bad = [(e, a, u, w, got) for e, t, a, u, w in CASES if (got := judge(q(e, t or q("")["question"]), a, u))[0] != w]
    assert not bad, bad
    assert judge(q("Nitrat"), "nitrit", vocab=frozenset({"nitrit"}))[0] == "bad"  # notta geçen başka kelime
    # Birim tablosu: simge tek yerde durur, metindeki adlar tabloya bağlanır
    names = [u for _, col in UNITS for u, _, _ in col]
    assert len(names) == len(set(names)) and all(unit_of(u) == u for u in names)
    assert (unit_of("saniye"), unit_of("kbps"), unit_of("bit / sembol"), unit_of("elma")) == ("s", "kbit/s", "bit/sembol", None)
    assert asked_unit("Gecikme kaç ms olur?") == "ms" and asked_unit("Kaç bittir? Hız kaç bit/s'dir?") == "bit/s"
    assert asked_unit("Yüzde kaç artar?") == "%" and asked_unit("Kaç cihaz var?") == ""
    assert numbers("5.000") == {5000.0, 5.0} and numbers("0.890") == {0.89} and numbers("1.2.3") == set()
    assert quantity("≈ 30 kHz") == ({30.0}, "kHz") and quantity("3. konum") is None and quantity("4 ve 1") is None
    # Hangi kart yazılabilir
    assert spec(q("200 kHz", BW)) == {"k": "num", "unit": "ask", "words": 1}
    assert spec(q("200 kHz", "Kaç Hz? Bant genişliği kaç kHz'dir?"))["unit"] == "kHz"  # birimi soru söylüyor: sorulmaz
    assert spec(q("Granüler gürültü"))["words"] == 2 and spec(q("0101", "Kod nedir?"))["k"] == "bits"
    for ans, text in [("Büyüktür", "Kırılma indisi kılıfınkine göre nasıldır?"), ("n sayısına", "Neye bağlıdır?"),
                      ("Hayır", "Bu süre hesaba katılır mı?"), ("Seviye korunur", "'0' geldiğinde ne olur?"),
                      ("Toprağın örtüsüz kalması", "Erozyonun temel nedeni nedir?"), ("3, 5 ve 7", "Hangi konumlar?"),
                      ("Frekansını", "Dalganın hangi özelliğini kontrol eder?")]:
        assert spec(q(ans, text)) is None, ans


if __name__ == "__main__":
    test_all()
    print(f"test_typed: {len(CASES)} cevap ve kart seçme kuralları doğru")
