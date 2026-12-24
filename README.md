# NotaRAG

PDF ders notundan soru ve cevap üreten, ürettiği soruyu nota dayanarak kontrol eden ve sınav olarak sunan bir web uygulaması. Selçuk Üniversitesi Bilgisayar Mühendisliği Uygulamaları Projesi kapsamında geliştirdim.

Bir dil modeline "bana 10 soru yaz" demek kolay, zor olan yazdığı sorunun doğru olduğundan emin olmak. Projenin ağırlığı bu yüzden üretimde değil kontrolde: her soru notun bir sayfasına ve cümlesine bağlanır, kontrolü geçemeyen soru sınava girmez.

![Bugün sayfası](ekran/bugun.png)

## Neler yapıyor

- Notu okur, konularına ayırır ve sorularını hazırlar. Formülü ya da tablosu resim olan sayfaları görsel modelle okur.
- Seçilen konu, zorluk ve soru sayısına göre sınav hazırlar. İpucu verir, sonunda konu konu sonuç gösterir.
- Yanlış yapılan sorunun çözümünü ve nottaki kaynak sayfasını açar.
- Aynı sorulardan aralıklı tekrar (FSRS) yapan bilgi kartları çıkarır.
- Dersleri, haftaları ve sınav tarihlerini takip edip o gün neye çalışılacağını önerir.
- Sınavı kitapçık ve optik formla PDF olarak ya da Moodle'a aktarılacak biçimde verir.

| Sınav | Sonuç |
|---|---|
| ![Sınav ekranı](ekran/sinav.png) | ![Sonuç ekranı](ekran/sonuc.png) |

## Nasıl çalışıyor

```
PDF → sayfaları okuma → bölümlere ayırma → vektör dizini ve konu listesi
                                                   ↓
sınav isteği → ilgili sayfaları arama → hazır soru var mı? → varsa hemen sınav
                                                   ↓ yoksa
                                    soru üretme → kontrol → sınav
```

Kontrol iki adımdan oluşuyor:

1. **Kod:** Sorunun dayandığı alıntı notta gerçekten geçiyor mu, şıklar tutarlı mı, doğru cevap kendini ele veriyor mu? Hesap sorularında sonuç SymPy ile yeniden hesaplanır.
2. **İkinci model:** Üretenden farklı bir dil modeli soruyu cevap anahtarını görmeden çözer. Cevaplar uyuşmazsa soru elenir.

Kullandıklarım: Python 3.11, Streamlit, ChromaDB, PyMuPDF, SQLite, Gemini (okuma, üretim, vektörler) ve gpt-oss (kontrol).

## Ölçüm sonuçları

| Ne ölçüldü | Sonuç |
|---|---|
| Arama: doğru sayfa ilk 5 sonuçta mı (145 sorgu) | %99 |
| Kontrol: bilerek bozulan 32 sorudan yakalanan | 29 |
| Kontrol: 34 doğru sorudan boşuna elenen | 1 |
| Denenen ders notu | 36 |
| Kontrolü geçen kullanılabilir soru | 2.998 |

En iyi aramayı vektör araması verdi. BM25 ve ikisinin birleşimini de denedim, bu notlarda daha iyi olmadılar.

## Bilinen eksikler

- Zorluk etiketi en zayıf nokta. "Orta" etiketli soruların bir kısmı aslında kolay.
- Yeni bir notta zor soru hazırlamak hem yavaş hem pahalı. Hazır sorusu olan notta sınav hemen açılıyor.
- El yazısı ve taranmış notlar denenmedi.

## Çalıştırma

Python 3.11 gerekir.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -c constraints.txt -r requirements.txt
copy .env.example .env      # GEMINI_API_KEY ve GROQ_API_KEY alanlarını doldurun
.venv\Scripts\streamlit run src/app.py
```

Açılan sayfada hesap oluşturup Notlarım sayfasından PDF yükleyebilirsiniz. Komut satırından işlemek için: `python -m src.pipeline "not.pdf"`.

Denemelerde kullandığım ders notları başkalarına ait olduğu için depoda yok.

## Testler

```powershell
.venv\Scripts\python -m tests.test_cards      # her dosya tek başına çalışır
```

Testler dil modeli çağırmaz. 29 dosyanın 25'i doğrudan çalışır; `test_parser`, `test_pipeline`, `test_difficulty` ve `test_exampaper` depoda olmayan ders notlarına ihtiyaç duyar.

## Klasörler

| Klasör | İçerik |
|---|---|
| `src/ingestion`, `src/chunking`, `src/retrieval` | PDF okuma, bölümlere ayırma, arama |
| `src/generation` | Soru üretimi: çoktan seçmeli, hesap, eşleştirme, öncüllü sorular |
| `src/verification` | Alıntı, şık ve hesap kontrolleri, ikinci modelle çözüm |
| `src/llm` | Model çağrıları, kota ve harcama takibi |
| `src/ui` | Streamlit sayfaları |
| `PROMPTS.md` | Dil modellerine giden istemler (kod buradan okur) |
| `tests` | Testler |
