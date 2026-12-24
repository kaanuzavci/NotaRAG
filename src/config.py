"""Proje ayarları. API anahtarları ve model adları .env'den okunur."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
# OpenAI uyumlu ek sağlayıcılar (isteğe bağlı; anahtar yoksa bu modeller hiç denenmez)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
CEREBRAS_API_KEY = os.getenv("CEREBRAS_API_KEY", "")
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "")

# Vertex AI: servis hesabı anahtarı dosyada,.env'de değil. Kredi TL cinsinden (₺14.694,68 ≈ 300 $); harcama USD
# fiyatlarla sayılır, TL'ye bu oranla çevrilip gösterilir. Tavanı aşan ya da bitiş gününü geçen çağrı yapılmaz
# (ledger.vertex_open); deneme kendiliğinden ücretli olmaz, tavan krediyi sunuma kadar korumak için.
VERTEX_KEY_FILE = ROOT / "secrets" / "vertex.json"
VERTEX_LOCATION = os.getenv("VERTEX_LOCATION", "global")  # Gemini 3.x Flash global uç noktada; 429'u da azaltıyor
VERTEX_CAP_USD = float(os.getenv("VERTEX_CAP_USD", "250"))
VERTEX_UNTIL = os.getenv("VERTEX_UNTIL", "2027-01-13")  # denemenin son günü (90 gün)
VERTEX_TRY_PER_USD = float(os.getenv("VERTEX_CREDIT_TRY", "14694.68")) / 300

# Model seçimi ve sırası: src/llm/models.py (ROLES), .env'den ROLE_<ROL>=model1,model2 ile değiştirilebilir.

# Toplu üretim zincirinin (generate_batch: Gemini 3.8 / 3.5 Flash) düşünme düzeyi. Sınırsızken çağrı başına ~7-8 bin
# çıkış token'ı yazıyordu, çoğu düşünme ("içerikten yanlış" kuralından sonra 13-16 bin): 10 orta soru ~0,65 $, 45
# sayfalık not + orta sınav ~1,1 $. Sınav sorusu üretimi (kolay / orta; zor Argon / Pro'da, dokunulmadı) "medium",
# belge işlemenin toplu işleri (toplu üretim, konu haritası, bilgi yapısı) "low". Boş = modelin varsayılanı
# (sınırsız). Kalite tek ölçümle denetlenir; düşerse geri alınır.
GEN_THINK_REQUEST = os.getenv("GEN_THINK_REQUEST", "medium")
GEN_THINK_BULK = os.getenv("GEN_THINK_BULK", "low")

DATA_DIR = ROOT / "data"
PARSED_DIR = DATA_DIR / "parsed"
VISION_CACHE_DIR = DATA_DIR / "vision_cache"
VISION_DPI = 150
# Hesaplar, oturumlar, belge kaydı (src/appdb.py). Ortam değişkeniyle başka dosyaya yönlendirilebilir: deneme
# kurulumu gerçek hesaplara dokunmadan çalışsın (ör. ikinci bir Streamlit'i geçici veritabanıyla açmak)
APP_DB = Path(os.getenv("NOTARAG_APP_DB") or DATA_DIR / "app.sqlite")

# Belgelerin arayüzde ve dışa aktarımda görünen kısa adları (dosya adı → ad)
DOC_NAMES = {"7.Hafta Sunu Dosyası": "Yapay Zeka", "4_ENERJİ, TARIM, BESLENME": "Ekoloji",
             "english": "Genetic Algorithms", "tyt-matematik": "TYT Matematik", "istek": "Sınav isteklerinden",
             "Hafta_01_Bilgisayar_Mimarisi_ve_Organizasyonuna_Giris": "Bilgisayar Mimarisi",
             "Hafta_02_Bilgisayar_Performansina_Giris": "Bilgisayar Performansı"}


def offline() -> bool:
    """Hiçbir sağlayıcının anahtarı yok: yeni soru, anlatım ve not okuma yapılamaz. Ekranlar üretim düğmesi göstermez,
    hazır sorularla devam ettirir (eskiden "15 dk bekleniyor" deyip kalıyordu)."""
    return not (GROQ_API_KEY or GEMINI_API_KEY or OPENROUTER_API_KEY or CEREBRAS_API_KEY or MISTRAL_API_KEY
                or VERTEX_KEY_FILE.exists())


def doc_name(stem: str) -> str:
    """Listede adı yoksa (arayüzden yeni yüklenen belge) dosya adının okunur hali: alt çizgi → boşluk."""
    return DOC_NAMES.get(stem) or stem.replace("_", " ").strip()
