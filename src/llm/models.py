"""Model kayıt defteri: her iş (rol) için sıralı model zinciri ve bilinen ücretsiz katman limitleri.

Kotalar model başına ayrı tutulur; bir model günlük kotasını doldurunca zincirdeki sıradakine geçilir. Limitler
ölçümle bulundu ve sağlayıcılar değiştirebilir; 429 gelirse defter modeli o gün için zaten "dolu" işaretler,
buradaki sayılar yalnızca gereksiz denemeyi önler.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    name: str
    provider: str            # gemini | vertex | groq | openrouter | cerebras | mistral (son üçü OpenAI uyumlu, router._OPENAI_COMPAT)
    rpd: int | None          # istek/gün (None = bilinmiyor)
    rpm: int | None = None   # istek/dakika
    tpm: int | None = None   # token/dakika
    tpd: int | None = None   # token/gün (Groq: kayan 24 saat penceresi; asıl bağlayıcı sınır)
    vision: bool = False
    tz: str = "UTC"          # günlük kotanın sıfırlandığı saat dilimi
    price: tuple[float, float] | None = None  # ücretli sağlayıcıda USD / 1M token (girdi, çıktı + düşünme)


MODELS: dict[str, ModelSpec] = {m.name: m for m in [
    # Gemini: günlük kota Pasifik gece yarısı sıfırlanır (Türkiye ~10:00). 2.5-flash: 20/gün (hata mesajından).
    ModelSpec("gemini-2.5-flash", "gemini", rpd=20, rpm=5, vision=True, tz="America/Los_Angeles"),
    ModelSpec("gemini-3.5-flash", "gemini", rpd=20, rpm=5, vision=True, tz="America/Los_Angeles"),
    ModelSpec("gemini-3.5-flash-lite", "gemini", rpd=20, rpm=5, vision=True, tz="America/Los_Angeles"),
    ModelSpec("gemini-3.1-flash-lite", "gemini", rpd=20, rpm=5, vision=True, tz="America/Los_Angeles"),
    # Hesapta listelenen yeni flash modelleri; kotaları model başına ayrı. İstek sınırlı, token sınırlı değil → toplu
    # üretim (§2b) için uygun. Kalite kapısından geçmeden zincire girmez.
    ModelSpec("gemini-3.6-flash", "gemini", rpd=20, rpm=5, vision=True, tz="America/Los_Angeles"),
    ModelSpec("gemini-3.7-flash", "gemini", rpd=20, rpm=5, vision=True, tz="America/Los_Angeles"),
    ModelSpec("gemini-3.8-flash", "gemini", rpd=20, rpm=5, vision=True, tz="America/Los_Angeles"),
    # Gemma 4. İçerik üretmez/doğrulamaz: zorluk ölçümünde "benzetilmiş öğrenci" (src/simulate.py) — literatürde
    # zayıf/orta modeller öğrenci zorluğunu güçlülerden iyi taklit ediyor. Kota iddiası dakikada 30 istek / 15 bin token
    # (topluluk listesi, doğrulanmadı) → temkinli sınırlar.
    ModelSpec("gemma-4-26b-a4b-it", "gemini", rpd=None, rpm=15, tpm=15_000, tz="America/Los_Angeles"),
    ModelSpec("gemma-4-31b-it", "gemini", rpd=None, rpm=15, tpm=15_000, tz="America/Los_Angeles"),
    # Vertex AI: aynı Gemini modelleri, deneme kredisinden ödenir (günlük istek kotası yok, harcama tavanı var:
    # ledger.vertex_open). Fiyatlar Google'ın Vertex fiyat sayfasından. 3.8 Flash'ın 31 Aralık'a kadarki 0,75 / 3,75 $'ı
    # "harcamanın %50'si kredi olarak geri" diye veriliyor → sayaç tam fiyatla tutar: tavan gerçek harcamadan önce dolar,
    # sonra değil.
    ModelSpec("vertex/gemini-3.8-flash", "vertex", rpd=None, vision=True, price=(1.50, 7.50)),
    ModelSpec("vertex/gemini-3.5-flash", "vertex", rpd=None, vision=True, price=(1.50, 9.00)),
    ModelSpec("vertex/gemini-2.5-flash", "vertex", rpd=None, vision=True, price=(0.30, 2.50)),
    # Yalnızca ölçüm deneyi: zayıf çözücü. gpt-oss-20b Vertex'te yok ("missing"), 2.5 Flash-Lite da (404, global uç
    # nokta); 3.1 Flash-Lite yanıt veriyor. Fiyat doğrulanmadı: temkinli 0,25 / 1,50 $ sayılır (sayaç gerçekten önce
    # dolar).
    ModelSpec("vertex/gemini-3.1-flash-lite", "vertex", rpd=None, price=(0.25, 1.50)),
    # Daha güçlü Vertex modelleri: onaysız, yalnızca deney ve kalite kapısı testi için. Argon'un 30 Kasım'a kadarki 2 /
    # 10 $'ı da kredi iadesiyle → tam fiyat sayılır.
    ModelSpec("vertex/gemini-3.1-pro-preview", "vertex", rpd=None, vision=True, price=(2.00, 12.00)),
    ModelSpec("vertex/gemini-4-argon", "vertex", rpd=None, vision=True, price=(4.00, 20.00)),
    # 2026-11-22 model listesinde; ikincil kaynaklara göre Argon'la aynı sınıf ve fiyat (resmî sayfadan doğrulanmadı →
    # Argon'un tam fiyatı: sayaç temkinli tarafta). Yalnızca deney (ROLE_GENERATE_HARD); görüntü denenmedi.
    ModelSpec("vertex/gemini-4-carbon", "vertex", rpd=None, price=(4.00, 20.00)),
    # Vertex'teki açık modeller (Model Garden MaaS, OpenAI uyumlu uç nokta; router._vertex_openai), 2026-10-15'te
    # çalıştığı görüldü: onaylı Groq doğrulayıcılarının aynı modeli, ama günlük token sınırı yok, krediden ödenir
    # (doğrulama ~0,0003 $) → aile kuralının zorunlu kıldığı Google dışı doğrulama ücretsiz kotayı beklemez.
    ModelSpec("vertex/openai/gpt-oss-120b-maas", "vertex", rpd=None, price=(0.09, 0.36)),
    ModelSpec("vertex/openai/gpt-oss-20b-maas", "vertex", rpd=None, price=(0.07, 0.25)),
    # Groq: yanıt başlıklarından 1000 istek/gün, 8000 token/dk. Asıl bağlayıcı sınır token/gün: qwen için hata mesajından
    # "tokens per day (TPD): Limit 200000". gpt-oss için henüz görülmedi; aynı varsayıldı (429 gelince mesajdaki bekleme
    # süresi uygulanır, değer gerekirse güncellenir).
    ModelSpec("openai/gpt-oss-120b", "groq", rpd=1000, tpm=8000, tpd=200_000),
    # Groq'ta görüntü kabul eden tek model. EN s53 tablosu 36/36 doğru.
    ModelSpec("qwen/qwen3.8-27b", "groq", rpd=1000, tpm=8000, tpd=200_000, vision=True),
    ModelSpec("openai/gpt-oss-20b", "groq", rpd=1000, tpm=8000, tpd=200_000),
    # Ek doğrulama kapasitesi adayları: OpenRouter ücretsiz modelleri: dakikada 20, günde 50 istek (bir kez 10 $ kredi
    # alınınca günde 1.000), UTC'de sıfırlanır. Nemotron yeni bir model ailesi: hem Gemini'nin hem qwen'in ürettiği
    # soruları doğrulayabilir.
    ModelSpec("openrouter/nvidia/nemotron-3-ultra-550b-a55b:free", "openrouter", rpd=50, rpm=20),
    ModelSpec("openrouter/nvidia/nemotron-3-super-120b-a12b:free", "openrouter", rpd=50, rpm=20),
    ModelSpec("openrouter/qwen/qwen3.8-27b:free", "openrouter", rpd=50, rpm=20, vision=True),
    # Cerebras: kalıcı ücretsiz katman yok (kart + 30 günlük 5 $ deneme kredisi); model başına günde 1M token, dk'da 5 istek.
    ModelSpec("cerebras/gpt-oss-120b", "cerebras", rpd=None, rpm=5, tpm=30_000, tpd=1_000_000),
    ModelSpec("cerebras/qwen-3.8-27b", "cerebras", rpd=None, rpm=5, tpm=30_000, tpd=1_000_000),
    # Mistral: Experiment planı (ayda 1 milyar token) kalktı; Free planda ayda 10 $ API kredisi, Large yok. En güçlü açık
    # model Medium 3.5 (sabit sürüm adı; 'latest' takma adı onay kanıtını kayan bir modele bağlardı). Yeni aile: hem
    # Gemini'nin hem qwen'in sorularını doğrulayabilir. Sınırlar Admin → API → Limits'ten: medium 1 istek/sn, 20.000
    # token/dk (asıl bağlayıcı: doğrulama çağrısı ~2.000 token → dakikada ~10 çağrı).
    ModelSpec("mistral/mistral-medium-2604", "mistral", rpd=None, rpm=60, tpm=20_000),
]}


def _chain(env: str, default: list[str]) -> list[str]:
    v = os.getenv(env)
    return [x.strip() for x in v.split(",")] if v else default


# KALİTE KAPISI: bir model bir role ancak o rolün kalite testini geçtiyse ONAYLI olur ve otomatik zincire girer.
# Kota dolunca sistem onaysız bir modele sessizce GEÇMEZ; bekler (kuyruk). Kota hızı etkiler, kaliteyi değil.
# Aday modeller test edilene kadar yalnızca elle (.env ROLE_<ROL>=…) kullanılabilir.
# Vertex kopyaları aynı modelin başka uç noktası: onay kanıtı AI Studio'daki modelinki, zincirin başında durur
# (kredi varken ücretsiz kota harcanmaz; tavan dolunca ya da deneme bitince zincir ücretsiz modellerle aynen sürer).
_SAME = "aynı modelin Vertex kopyası (onay: {}); bağlantı testi 2026-10-15"
APPROVED: dict[str, dict[str, str]] = {
    "vision": {
        "vertex/gemini-2.5-flash": _SAME.format("gemini-2.5-flash"),
        "vertex/gemini-3.5-flash": _SAME.format("gemini-3.5-flash"),
        # Gemini önde: token değil istek sınırlı (20/gün/model) → qwen'in token bütçesi üretime kalır
        "gemini-2.5-flash": "21 sayfa; YZ s11 10 tablo + EN s52/62 görselle birebir (2026-10-01/02)",
        "gemini-3.5-flash": "10 sayfa; EN s52 tablo matematiksel tutarlı, s62 kod birebir (2026-10-02)",
        "qwen/qwen3.8-27b": "21 sayfa; EN s53 36/36 hücre, YZ s4 + EN s41/s89 formüller birebir (2026-10-03)",
    },
    "generate": {
        "qwen/qwen3.8-27b": "pilot v2: YZ 11/13, EN→TR 12/12 doğrulandı; anlama/uygulama sorusu üretiyor",
    },
    # Toplu üretim (§2b): bir istekte bir belgenin tüm birimleri. Kalite kapısı: aynı 12 birimde (EN→TR) qwen birim
    # başına 12 istekle 11/12 iken tek istekle 3.8-flash 11/11, 3.5-flash 11/12
    "generate_batch": {
        "vertex/gemini-3.8-flash": _SAME.format("gemini-3.8-flash"),
        "vertex/gemini-3.5-flash": _SAME.format("gemini-3.5-flash"),
        "gemini-3.8-flash": "toplu: 12 birim tek istek, 11/11 doğrulandı, 0 dayanaksız (2026-10-03)",
        "gemini-3.5-flash": "toplu: 12 birim tek istek, 11/12 doğrulandı; doğrulananların 8/11'i anlama düzeyi",
    },
    # "Zor" istenen üretim (sınav isteği, zorlaştırma). Kalite kapısı: zor soru pilotu: başarı = yapı zor ∧ doğrulandı ∧
    # notsuz çaba ≥ zor eşiği ∧ notlu çözüm doğru. Yalnızca güçlü modeller. Flash yedekleri çıkarıldı: Argon yoğunken
    # zincir sessizce 3.8 Flash'a düşüyordu; ds_lec08 zor 10'un 9 yeni sorusunun 9'u Flash'tandı (sınav 4 zor + 5 orta),
    # zor isteklerin yeni sorularında 260'ta 56. İkisi de yoğunsa sınav akışı bekleyip aynı zinciri yeniden dener
    # (request._Flow._strong), daha zayıf modele geçmez. 2026-11-23: Argon 21 Kasım'dan beri çoğu çağrıda 429 "Resource
    # exhausted" (21 Kas 18 başarılı / 242 hata, 23 Kas 7 / 96; Ekim'de ~490 / 1); hesap kısıtlı değil (konsolda Argon
    # kotası 500 milyon token, hiçbir kota %90'a varmadı), ortak kapasitesi dolu. Bir akşam Pro öne alındı; aynı gece D2
    # / D2b Argon'u açıkça daha zor buldu: okumada Argon %79, Pro %36, zor şablonuna çözüm alanı eklenince Pro %50 →
    # önceden yazılan kurala göre **Argon önde, Pro yedek**. Argon yoğunken router._shared_busy beklemeden Pro'ya geçer
    # ve Argon'u 2 dk sormaz: sınav süresi Argon'un yoğunluğundan etkilenmez.
    "generate_hard": {
        "vertex/gemini-4-argon": ("zor soru pilotu: uygulama istemiyle 7/12, zorlaştırmayla 6/10 soru zor ve doğrulandı "
                                  "(10 birimin 6'sında); bugünkü istemle 4/10. kör okuma: başarılı 13 sorunun "
                                  "anahtarları doğru, sayılar notta (2026-10-15). D2b (2026-11-23): aynı 16 kuralda "
                                  "okumada zor %79 (Pro %50)"),
        # Argon'dan ayrı kapasite. Token başına Argon'un tam fiyatından ucuz ama daha uzun düşünüyor.
        "vertex/gemini-3.1-pro-preview": ("model deneyi (eval/sonuclar_kok_neden.md §6, 2026-10-27): aynı 16 kural, kör "
                                          "okuma; okumada zor 3/12 (Argon 2/12), hatalı 1/13 (Argon 1/13). D2b "
                                          "(2026-11-23): zor şablonuna pattern / trap / solution alanları eklenince "
                                          "okumada %50 (alanlarsız %36; Pro şablonda olmayan alanı yazmıyordu)"),
    },
    "verify": {
        # Önde: aynı model Vertex'te (krediden, günlük token sınırı yok; doğrulama ~0,0003 $). Yaklaşık beşte bir boş / bozuk
        # yanıt veriyor; boş yanıt karar sayılmaz, zincirde sıradakine gidilir (verify._judge). verify_math için onaylanmadı:
        # hesapta 28/39 (eşik %90), uyuşmazlıkların çoğu boş yanıt.
        "vertex/openai/gpt-oss-120b-maas": ("yeterlilik testi (2026-10-15): kasıtlı hatalar 19/19, sağlam sorular 9/11 "
                                            "(2 ret boş yanıttan), kaydırılmış hesap anahtarı 10/10"),
        "openai/gpt-oss-120b": "duyarlılık testi: kasıtlı hataların 17/17'si yakalandı (2026-10-03)",
        "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free": ("yeterlilik testi (kısa, 2026-10-04): kasıtlı hatalar 10/10, sağlam sorular 6/6; OpenRouter ücretsiz, günde 50 istek; yeni aile → hem Gemini'nin hem qwen'in sorularını doğrulayabilir"),
        # Üçüncü sırada: iki gpt-oss'un kayan 24 saatlik kotası dolunca (sınav istekleri doğrulamayı bekletiyordu).
        # Ailesi farklı olduğundan yalnızca qwen'in ÜRETMEDİĞİ soruları doğrular (Gemini'nin ürettikleri).
        "qwen/qwen3.8-27b": ("duyarlılık testi (sade mod, Gemini 3.8 soruları): 19/19 yakalandı; sağlam sorularda "
                             "9/11 doğrulandı, 2 kısa cevap 'bağlamda yok' deyip incelemeye düştü — temkinli, "
                             "hatalı soru geçirmedi (2026-10-04)"),
    },
    "judge": {
        "openai/gpt-oss-120b": "kısa cevap eşdeğerliği; duyarlılık testinde yanlış kısa cevap 1/1",
    },
    # Hesap sorusunun kör çözümü (§4e) ayrı bir yetenek: metin doğrulamayı geçen her model matematikte güçlü değil.
    "verify_math": {
        "openai/gpt-oss-120b": "akıl yürütme modeli; §4e için 20b ile aynı aile",
        "openai/gpt-oss-20b": "TYT hesap soruları: SymPy'den geçen 30 problemin 30'unda aynı sonucu buldu (2026-10-04)",
        "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free": ("yeterlilik testi (kısa, 2026-10-04): SymPy'nin doğruladığı 12 hesap sorusunda 12/12 (qwen'in yanıldığı yuvarlak masa ve ANANAS dahil), kaydırılmış anahtar 5/5"),
    },
    # Zorluk cetveli (içerik üretmez, doğrulamaz): çoktan seçmeli sorunun notsuz dikkatli çözümündeki düşünme token'ı
    # (src/simulate.effort). Gemma'nın (ücretsiz, çoğu zaman yoğun) yerine; Vertex kapanınca Gemma benzetimine dönülür.
    "measure": {
        "vertex/gemini-3.5-flash": ("TurkishMMLU 182 soru (gerçek öğrenci doğru oranı): çaba ↔ öğrenci ρ = −0,45, Gemma "
                                    "aynı sorularda −0,39; ≥ 713 token'ın %72'si gerçekten zor (eval/sonuclar_olcer.md). "
                                    "Ayar dışı 718 soruda (2026-10-16): ρ −0,28, ≥ 713'ün %38'i gerçekten zor, %92'si "
                                    "orta ya da zor (eval/sonuclar_kalibrasyon.md): 'kolay değil' için güvenilir"),
    },
    # "Bunu anlamadım" anlatımı (src/explain.py, PROMPTS §9). Anahtar modele verilmez; kendi bulduğu cevap anahtarla
    # aynı değilse anlatım gösterilmez.
    "explain": {
        "vertex/gemini-3.8-flash": ("8 gerçek yanlış cevapta (8 ayrı not) 8'inde cevap anahtarla aynı, alıntı notta; kör okuma: 8 anlatım da doğru ve"
                                    " sorunun takıldığı yeri açıklıyor; ~0,01 $, 5-13 sn; istem kısaltılınca 4'ü yeniden, 4'ü de doğru (2026-12-23)"),
        "gemini-3.8-flash": "aynı modelin ücretsiz uç noktası (günde 20 istek)",
    },
}
CANDIDATES: dict[str, dict[str, str]] = {
    "vision": {"gemini-3.5-flash-lite": "test edilmedi", "gemini-3.1-flash-lite": "test edilmedi"},
    "generate": {"openai/gpt-oss-120b": "pilot v2: 10/13; çeldiriciler zayıf (yalnızca-şıklar 5/6), çoğu hatırlama"},
    "verify": {"gemini-2.5-flash": "duyarlılık testi yapılmadı",
               "openai/gpt-oss-20b": ("2026-10-18'e kadar onaylıydı (duyarlılık 20/20); 9 ile bölümden kalanı 13 diyen "
                                      "hatalı bir zor soruyu doğruladı → çıkarıldı, ana zincirde değil"),
               "openrouter/nvidia/nemotron-3-super-120b-a12b:free": "yeterlilik testi bekliyor (OPENROUTER_API_KEY)",
               "cerebras/gpt-oss-120b": "onaylı modelin başka sağlayıcıdaki kopyası; kısa yeterlilik testi bekliyor (CEREBRAS_API_KEY)",
               "mistral/mistral-medium-2604": "yeterlilik testi bekliyor (MISTRAL_API_KEY; Free plan, ayda 10 $ kredi)"},
    "verify_math": {"cerebras/gpt-oss-120b": "yeterlilik testi bekliyor (CEREBRAS_API_KEY)",
                    "mistral/mistral-medium-2604": "yeterlilik testi bekliyor (MISTRAL_API_KEY)",
                    "qwen/qwen3.8-27b": ("zor kombinatorik iki problemde ikisinde de yanıldı (yuvarlak masayı düz sıra "
                                         "saydı: 1440 ≠ 360; ANANAS: 120 ≠ 12); SymPy doğruydu (2026-10-04)")},
    "judge": {"openai/gpt-oss-20b": "test edilmedi"},
    "generate_hard": {"vertex/gemini-3.8-flash": ("2026-11-22'ye kadar yedekti; zor soru pilotunda zor başarısı %10-20 "
                                                  "(düz 1/9, uygulama 2/10, zorlaştırma 1/8) → çıkarıldı"),
                      "vertex/gemini-4-carbon": ("2026-11-22 model listesinde; Argon'la aynı sınıf (ikincil kaynaklar). "
                                                 "İlk deneme (eval/sonuclar_kok_neden.md §7): 6 soruda okumada 3 Z-, "
                                                 "hatalı 0 (karar yok, örneklem küçük); soru başına ~0,28 $, çağrı "
                                                 "başına 18-32 bin token → sınav akışı için pahalı ve yavaş")},
}

# Rol → model zinciri: yalnızca onaylılar (.env'den ROLE_<ROL>=m1,m2 ile elle değiştirilebilir)
ROLES: dict[str, list[str]] = {role: _chain(f"ROLE_{role.upper()}", list(models)) for role, models in APPROVED.items()}


def reasoning(role: str) -> str:
    """gpt-oss'un gizli akıl yürütme düzeyi (low | medium | high); diğer modeller yok sayar.

    Varsayılan medium: bütün onay testleri bununla yapıldı. Deney için .env ya da ortamda REASONING_<ROL>=low.
    Geçici doğrulayıcı rolleri ('_verify_not_gemini', '_verify_math_not_qwen_cand') ana rolün ayarını alır.
    """
    base = role.lstrip("_").split("_not_")[0]
    return os.getenv(f"REASONING_{base.upper()}", "medium")
