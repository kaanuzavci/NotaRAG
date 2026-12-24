"""NotaRAG arayüzü. Çalıştırma: .venv\\Scripts\\streamlit run src/app.py  →  http://localhost:8501

Önce giriş (src/ui/auth.py); giriş yapılmadan hiçbir sayfa görünmez. Rol yok; yalnızca Yönetim
(İnceleme · Rapor · Modeller ve Kota) ilk hesapta görünür. Sayfalar (src/ui/pages): Bugün (açılış) · Derslerim · Sınavlarım ·
Profil ve beyin analizi · Sınav Hazırla · Bilgi Kartları · Notlarım (documents.py) · Soru Bankası · Sınav Kâğıdı
Görsel dil: .streamlit/config.toml (tema) + src/ui/style.py (ayrıntılar); ortak soru kartı src/ui/components.py.
"""

import os
import sys
import time
from pathlib import Path

T0 = time.perf_counter()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 'streamlit run src/app.py' için

import streamlit as st

from src import accounts
from src.ui import auth, style

st.set_page_config(page_title="NotaRAG", page_icon=":material/menu_book:", layout="wide",
                   initial_sidebar_state="expanded")
style.inject()

user = auth.current()
if user is None:
    # Sayfa adresleri girişten önce de tanınsın: sınav bağlantısını (/exam?sinav=…) giriş yapmadan açana "Page not found"
    # çıkıyordu. Girişten sonra adres aynı kaldığı için doğrudan o sayfa açılır.
    later = [st.Page(auth.page, title="Giriş", url_path=p.stem) for p in sorted((Path(__file__).parent / "ui" / "pages").glob("[a-z]*.py"))]
    st.navigation([st.Page(auth.page, title="Giriş", icon=":material/login:", default=True), *later], position="hidden").run()
    st.stop()

# Kenar çubuğunda açık renkli logo (koyu zemin); kenar çubuğu kapalıyken üst şeritte mürekkep renkli olanı (kâğıt zemin)
st.logo(str(Path(__file__).parent / "ui" / "logo.svg"), icon_image=str(Path(__file__).parent / "ui" / "logo_ink.svg"),
        size="large")

# Menü: önce öğrencinin günü ve dersleri, sonra araçlar ve notlar. Sistemin iç ekranları (Yönetim) yalnızca ilk
# hesapta: öğrencinin işine yaramıyor.
courses_on = os.environ.get("NOTARAG_DERSLER") != "0"  # Derslerim deneniyor; 0 → gizli ve Notlarım açılış sayfası
pages = {
    "": [
        *([st.Page("ui/pages/today.py", title="Bugün", icon=":material/wb_sunny:", default=True),
           st.Page("ui/pages/courses.py", title="Derslerim", icon=":material/school:")] if courses_on else []),
        st.Page("ui/pages/history.py", title="Sınavlarım", icon=":material/task:"),
        st.Page("ui/pages/profile.py", title="Profil ve beyin analizi", icon=":material/psychology:"),
    ],
    "Çalış": [
        st.Page("ui/pages/exam.py", title="Sınav Hazırla", icon=":material/quiz:"),
        st.Page("ui/pages/cards.py", title="Bilgi Kartları", icon=":material/style:"),
    ],
    "Kaynaklar": [
        st.Page("ui/pages/documents.py", title="Notlarım", icon=":material/auto_stories:", default=not courses_on),
        st.Page("ui/pages/bank.py", title="Soru Bankası", icon=":material/inventory_2:"),
        st.Page("ui/pages/paper.py", title="Sınav Kâğıdı", icon=":material/print:"),
    ],
}
if user["id"] == accounts.legacy_owner():
    pages["Yönetim"] = [
        st.Page("ui/pages/review.py", title="İnceleme", icon=":material/rate_review:"),
        st.Page("ui/pages/report.py", title="Rapor", icon=":material/insights:"),
        st.Page("ui/pages/models.py", title="Modeller ve Kota", icon=":material/speed:"),
    ]
nav = st.navigation(pages, position="sidebar", expanded=True)  # 12'den çok sayfada Streamlit sonunu gizliyordu
from src.ui import guide  # girişten sonra: giriş ekranı hafif kalsın

guide.remind()  # yaklaşan sınav ve bekleyen kart, her sayfada
auth.sidebar(user)  # kenar çubuğunun en altında sabit: kim giriş yaptı, çıkış

PROF = None
if os.environ.get("NOTARAG_ZAMAN") == "profil":  # en pahalı 12 çağrı da yazılır
    import cProfile
    PROF = cProfile.Profile()
    PROF.enable()
try:
    nav.run()
finally:  # NOTARAG_ZAMAN=1: her çizimin sunucu süresi günlüğe
    if os.environ.get("NOTARAG_ZAMAN"):
        print(f"[zaman] {nav.title}: {1000 * (time.perf_counter() - T0):.0f} ms", flush=True)
    if PROF:
        import pstats
        PROF.disable()
        pstats.Stats(PROF).sort_stats("cumulative").print_stats(r"NotaRAG\\src", 12)
