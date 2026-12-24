"""Arayüzün ortak görsel dili: 'akademik baskı + fosforlu kalem'.

Renk ve yazı tipleri .streamlit/config.toml'da; burada yalnızca Streamlit bileşenlerinin karşılamadığı
ayrıntılar (kâğıt dokusu, fosforlu vurgu, kart, akış şeması, sayfa başlığı) ve küçük HTML yardımcıları var.
"""

from __future__ import annotations

import html as _html
import re

import streamlit as st

INK, PAPER, HIGHLIGHT = "#1E2433", "#F7F4ED", "#F2D64B"
STATUS = {  # etiket → (Türkçe, renk, açık zemin)
    "verified": ("Doğrulandı", "#2F6B4F", "#E3EEE7"),
    "needs_review": ("İncelenmeli", "#9A6516", "#F6EBD6"),
    "rejected": ("Reddedildi", "#A0412D", "#F4E1DC"),
}

_CSS = """
<style>
/* Kâğıt dokusu: çok hafif gren (SVG gürültü), göz yormaz */
.stApp {
  background-image:
    url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 0.12 0 0 0 0 0.1 0 0 0 0 0.06 0 0 0 .035 0'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>");
}
.block-container { padding-top: 2rem; max-width: 1180px; }

/* Sayfa başlığı: üst etiket + serif başlık + ince çift çizgi (basılı sınav kâğıdı gibi) */
.nr-kicker { font-family: 'JetBrains Mono', monospace; font-size: .72rem; letter-spacing: .14em;
  text-transform: uppercase; color: #7A6F57; margin-bottom: .15rem; }
.nr-title { font-family: 'Fraunces', serif; font-weight: 650; font-size: 2rem; line-height: 1.1;
  color: #1E2433; margin: 0; padding: 0; }
.nr-lead { color: #4A5163; font-size: 1rem; max-width: 44rem; margin: .45rem 0 0 0; }
.nr-rule { border: 0; border-top: 3px double #CFC5AF; margin: 1rem 0 1.3rem 0; }

/* Seçim düğmeleri (st.pills, st.segmented_control): seçili olan net görünsün (eskiden açık gri, seçilmemişe çok yakındı) */
.stButtonGroup button[data-selected="true"] { background: #1F3A5F !important; border-color: #1F3A5F !important;
  color: #FFFDF8 !important; }
.stButtonGroup button[data-selected="true"] * { color: inherit !important; }
.stButtonGroup button:not([data-selected="true"]):hover { border-color: #1F3A5F !important; color: #1F3A5F !important; }
/* Notlarım araç çubuğu dar pencerede tek satır kalsın ("Ders oluştur" alta düşüyordu): görünüm düğmelerinin simgesi gizlenir */
@media (max-width: 1360px) { .st-key-docs_bar { gap: .5rem !important; } .st-key-docs_view button span:has(> [data-testid="stIconMaterial"]) { display: none; } }
.stButtonGroup button { transition: background .15s, border-color .15s, color .15s; }

/* Kart görünümlü form kutusu (ör. Sınav Hazırla): st.container(key="nr_card_…") */
[class*="st-key-nr_card_"] { background: #FFFDF8; border: 1px solid #E4DCC9; border-radius: 18px; padding: 1.3rem 1.4rem;
  box-shadow: 0 1px 0 rgba(30, 36, 51, .04), 0 18px 34px -30px rgba(30, 36, 51, .55); }

/* Profil resmi (src/ui/style.avatar) */
.nr-avatar { display: inline-grid; place-items: center; flex: none; border-radius: 50%; object-fit: cover;
  font-family: 'Fraunces', serif; font-weight: 600; letter-spacing: .02em;
  box-shadow: 0 0 0 3px #FFFDF8, 0 0 0 4px #E2DAC8; }

/* Sayfa başlığı ve sayı hapları (Notlarım, Sınav Kâğıdı). Üst kısım az yer tutsun, sahne kartların. */
h1.nr-hello-t { font-family: 'Fraunces', serif !important; font-weight: 650 !important; font-size: 1.55rem !important;
  line-height: 1.15 !important; color: #1E2433; margin: 0 !important; padding: 0 !important; }
.nr-hello-stats { display: flex; flex-wrap: wrap; gap: 6px; margin-top: .4rem; }
.nr-hello-stats span { font-size: .8rem; color: #5B5F6B; background: #FFFDF8; border: 1px solid #E8E0CE; border-radius: 999px;
  padding: .12rem .6rem; white-space: nowrap; }
.nr-hello-stats b { color: #1E2433; font-weight: 600; }
/* Bölüm başlığı (profil: üst etiket + serif başlık) */
.nr-sec { margin: 1.6rem 0 .1rem; }
.nr-sec .k { font-family: 'JetBrains Mono', monospace; font-size: .68rem; letter-spacing: .14em; text-transform: uppercase;
  color: #8A7E63; }
.nr-sec h2 { font-family: 'Fraunces', serif; font-weight: 600; font-size: 1.45rem; color: #1E2433; margin: .1rem 0 0;
  padding: 0; }
.nr-sec p { color: #6B6F7B; font-size: .9rem; margin: .25rem 0 0; }
.nr-head { display: flex; align-items: baseline; gap: .3rem 1.1rem; flex-wrap: wrap; margin: .3rem 0 .6rem; }
.nr-head p { color: #5B5F6B; font-size: .92rem; margin: 0; }

/* Kenar çubuğu: menü üstte, hesap kutusu en altta sabit (src/ui/auth.py). İçerik dikey esnek kutu; hesap kutusunun
   sarmalayıcısı üstten 'auto' boşlukla dibe itilir. Menü uzunsa (alçak ekran) kutu menünün ardından gelir, çubuk kayar. */
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] { display: flex; flex-direction: column; height: 100%; }
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { flex: 1 0 auto; display: flex; flex-direction: column;
  padding-top: .5rem; padding-bottom: 1.1rem; }
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] > div { flex: 1 0 auto; display: flex;
  flex-direction: column; }
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] { flex: 1 0 auto; }
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] [data-testid="stLayoutWrapper"]:has(> .st-key-nr_account),
section[data-testid="stSidebar"] .st-key-nr_account { margin-top: auto; }
section[data-testid="stSidebar"] .st-key-nr_account { padding: .85rem .2rem 0; border-top: 1px solid #343D52; flex-wrap: nowrap; }
[data-testid="stSidebarNavSeparator"] { display: none; }
/* hatırlatma (src/ui/guide.py remind): en yakın sınav ve bekleyen kart, hesap kutusunun hemen üstünde */
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] [data-testid="stLayoutWrapper"]:has(> .st-key-nr_remind) { margin-top: auto; }
section[data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(> .st-key-nr_remind) ~ [data-testid="stLayoutWrapper"]:has(> .st-key-nr_account) { margin-top: 0 !important; }
section[data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(> .st-key-nr_remind) .st-key-nr_remind { gap: .15rem; padding-bottom: .3rem; }
.st-key-nr_remind a { align-items: flex-start !important; height: auto !important; padding: .45rem .55rem !important; border-radius: 12px; background: none !important; }
.st-key-nr_remind a:hover { background: rgba(255, 253, 248, .07) !important; }
/* Bağ Bugün sayfasına gider: o sayfadayken Streamlit yazıyı kalınlaştırıp satırı bölüyordu */
.st-key-nr_remind a p, .st-key-nr_remind a p span { font-weight: 400 !important; }
.st-key-nr_remind a p { color: #F3EBD8 !important; font-size: .86rem; line-height: 1.4; white-space: normal; }
.st-key-nr_remind a p small, .st-key-nr_remind a p span { color: #AFA690 !important; }
.st-key-nr_remind a [data-testid="stIconMaterial"] { color: #F2D64B !important; font-size: 1.1rem; margin-top: .05rem; }
.st-key-nr_account [data-testid="stElementContainer"]:has(.nr-who) { flex: 1 1 auto; min-width: 0; }
.st-key-nr_account button { color: #AFA690; padding: .3rem .4rem; }
.st-key-nr_account button:hover { color: #F2D64B; }
.nr-who { display: flex; align-items: center; gap: 11px; min-width: 0; }
.nr-who > div { display: flex; flex-direction: column; gap: .05rem; min-width: 0; }
.nr-who b { color: #F1ECE0; font-weight: 600; font-size: .92rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nr-who span { font-family: 'JetBrains Mono', monospace; font-size: .7rem; color: #8F876F; overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; }
.nr-who .nr-avatar { box-shadow: 0 0 0 2px #2B3550; }

/* Kenar çubuğu açılıp kapanırken sayfa yerinden oynamasın: Streamlit çubuğu kapatınca genişliğini sıfırlıyor, ana alan genişliyor → kartlar büyüyor, her şey aşağı kayıyordu. Geniş ekranda çubuk sabit konumda içeriğin üstünde durur, ana alan hep çubuğun genişliği kadar soldan başlar: kapatınca yalnızca çubuk kayarak gider. Üst şerit saydam ve tıklamayı geçirir; kapalıyken logo ve "»" çubuğun boşalttığı alanda görünür. Dar ekranda (telefon) Streamlit'in kendi davranışı (çubuk içeriğin üstüne açılır) kalır. */
@media (min-width: 769px) {
  section[data-testid="stSidebar"] { position: fixed !important; top: 0; bottom: 0; left: 0; z-index: 1000001;
    width: 300px !important; min-width: 300px !important; max-width: 300px !important; }
  [data-testid="stMain"] { margin-left: 300px; width: calc(100% - 300px) !important;
    transition: margin-left .38s cubic-bezier(.2, .8, .2, 1), width .38s cubic-bezier(.2, .8, .2, 1); }
  /* Çubuk kapanınca sol taraf boş kalmasın: ana alan pencerenin tamamına yayılır, içerik ortaya kayar. Notlarım'da içeriğin genişliği sabit (min(1320 px, pencere − 300 px)): kartlar büyüyüp küçülmez, yeniden dizilmez; yalnızca yumuşakça ortalanır. */
  .stApp:has(section[data-testid="stSidebar"][aria-expanded="false"]) [data-testid="stMain"] { margin-left: 0;
    width: 100% !important; }
}
@media (prefers-reduced-motion: reduce) { [data-testid="stMain"] { transition: none !important; } }
header[data-testid="stHeader"] { position: fixed !important; left: 0 !important; right: 0 !important; width: auto !important;
  background: transparent !important; pointer-events: none !important; }
header[data-testid="stHeader"] button, header[data-testid="stHeader"] a, header[data-testid="stHeader"] img {
  pointer-events: auto; }

/* Pencereler (st.dialog): arkadaki sayfa kararır, bulanıklaşmaz. Eskiden backdrop-filter: blur vardı; pencerenin içi
   (konu listesi, sayfa metni) kayarken tarayıcı her karede arkadaki bütün sayfayı yeniden bulanıklaştırıyordu →
   kaydırma kasıyordu. Düz yarı saydam örtü bedava; pencerenin kendisi ayrı katmanda (will-change) çizilir. */
div[data-testid="stDialog"] { background: rgba(30, 36, 51, .5) !important; }
div[data-testid="stDialog"] > div { background: #FBF8F1 !important; border: 1px solid #E4DCC9; border-radius: 22px !important;
  box-shadow: 0 12px 30px -16px rgba(30, 36, 51, .5); will-change: transform; contain: layout paint; }
div[data-testid="stDialog"] [role="dialog"] h2 p { font-family: 'Fraunces', serif; font-weight: 600; font-size: 1.45rem;
  color: #1E2433; }

/* Fosforlu kalem: sistemin imzası (kanıt vurgusu) */
.nr-hl { background: linear-gradient(104deg, rgba(242,214,75,0) .9%, rgba(242,214,75,.85) 2.4%,
  rgba(242,214,75,.55) 5.8%, rgba(242,214,75,.35) 93%, rgba(242,214,75,.75) 96%, rgba(242,214,75,0) 98%),
  linear-gradient(183deg, rgba(242,214,75,0) 0%, rgba(242,214,75,.25) 7.9%, rgba(242,214,75,0) 15%);
  padding: .05em .35em; border-radius: .6em .3em; -webkit-box-decoration-break: clone; box-decoration-break: clone; }
.nr-hero-hl { background-image: linear-gradient(transparent 62%, rgba(242,214,75,.75) 62%);
  background-size: 0% 100%; background-repeat: no-repeat; animation: nr-swipe 1.1s .25s ease-out forwards; }
@keyframes nr-swipe { to { background-size: 100% 100%; } }

/* Kartlar */
.nr-card { background: #FFFDF8; border: 1px solid #E2DAC8; border-radius: .8rem; padding: 1.15rem 1.3rem;
  box-shadow: 0 1px 0 rgba(30,36,51,.04), 0 8px 24px -18px rgba(30,36,51,.35);
  animation: nr-rise .5s ease-out both; }
.nr-card h4 { font-family: 'Fraunces', serif; margin: 0 0 .35rem 0; font-size: 1.12rem; color: #1E2433; }
.nr-card p { margin: 0; color: #4A5163; }
.nr-card .nr-meta { font-family: 'JetBrains Mono', monospace; font-size: .78rem; color: #7A6F57; }
@keyframes nr-rise { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }

/* Durum rozeti */
.nr-pill { display: inline-block; font-size: .78rem; font-weight: 600; padding: .18rem .62rem; border-radius: 999px;
  border: 1px solid currentColor; margin-right: .35rem; white-space: nowrap; }

/* Soru kartı: basılı sınav kâğıdı */
.nr-exam { background: #FFFDF8; border: 1px solid #E2DAC8; border-radius: .9rem; padding: 1.5rem 1.6rem 1.3rem;
  box-shadow: 0 1px 0 rgba(30,36,51,.04), 0 10px 28px -20px rgba(30,36,51,.4); animation: nr-rise .35s ease-out both; }
.nr-qhead { display: flex; align-items: center; gap: .5rem; flex-wrap: wrap; margin-bottom: 1rem; }
.nr-qnum { font-family: 'JetBrains Mono', monospace; font-size: .78rem; font-weight: 500; letter-spacing: .12em;
  color: #FFFDF8; background: #1E2433; padding: .25rem .6rem; border-radius: .35rem; margin-right: .3rem; }
.nr-chip { font-size: .78rem; color: #5B5F6B; background: #F1ECE0; border: 1px solid #E2DAC8;
  padding: .18rem .55rem; border-radius: 999px; }
/* Soru metni: sınav kâğıdı düzeni. Düz yazı tipi, okunur boyut; paragraflar, öncül satırları (.nr-stmts), kalın soru cümlesi (.nr-ask), üst üste kesir (.nr-frac): components.q_html */
.nr-q { font-family: inherit; font-weight: 400; font-size: 1.06rem; line-height: 1.6; color: #1E2433;
  margin: 0 0 1.1rem; }
.nr-q p { margin: 0 0 .55rem; } .nr-q p:last-child { margin-bottom: 0; }
.nr-q .nr-ask { font-weight: 700; color: #141A28; }
/* Notun kendi sorusunun şekli (components.figure_html): notun sayfasından kırpılmış grafik, soru metninin altında */
.nr-fig { margin: .8rem 0 .2rem; text-align: center; }
.nr-fig img { max-width: 100%; max-height: 300px; border-radius: 8px; border: 1px solid #ECE5D6; background: #FFFFFF; }
.nr-focus .nr-fig img { max-height: min(260px, 30vh); }  /* sınav ekranı: şıklar ekranda kalsın */
.nr-stmts { display: grid; gap: .3rem; margin: .15rem 0 .7rem .2rem; }
.nr-stmts > div { display: grid; grid-template-columns: 2.4rem 1fr; align-items: baseline; }
.nr-stmts b { font-weight: 700; }
.nr-frac { display: inline-flex; flex-direction: column; vertical-align: middle; text-align: center; font-size: .95em;
  line-height: 1.12; margin: 0 .15em; }  /* .82em'de indisli kesir (a₁/a₂) okunmuyordu */
.nr-frac > span:first-child { border-bottom: 1.2px solid currentColor; padding: 0 .18em; }
/* İndis (components._fmt: a1 → a<sub>1</sub>): satır aralığını açmasın, kesrin içinde de okunsun */
.nr-q sub, .nr-opt sub { font-size: .72em; line-height: 0; vertical-align: -.25em; }
.nr-frac sub { font-size: .8em; }
.nr-opts { display: grid; gap: .55rem; }
.nr-opt { display: flex; gap: .85rem; align-items: center; padding: .65rem .9rem; border-radius: .6rem;
  border: 1px solid #E6DECD; background: #FFFFFF; font-size: 1rem; color: #2A3040; }
.nr-opt .l { flex: 0 0 auto; width: 1.9rem; height: 1.9rem; border-radius: 50%; border: 1.5px solid #B9AF98;
  display: inline-flex; align-items: center; justify-content: center; font-family: 'JetBrains Mono', monospace;
  font-weight: 500; font-size: .85rem; color: #6B6150; background: #FBF8F1; }
.nr-opt .ck { margin-left: auto; font-size: .78rem; font-weight: 600; color: #2F6B4F; white-space: nowrap; }
.nr-opt.ok { border-color: #8DB29E; background: #EEF5F0; }
.nr-opt.ok .l { background: #2F6B4F; border-color: #2F6B4F; color: #FFFFFF; }
.nr-opt.bad { border-color: #E3B5AA; background: #FBEFEB; }
.nr-opt.bad .l { background: #A0412D; border-color: #A0412D; color: #FFFFFF; }
.nr-opt.bad .ck { color: #A0412D; }
.nr-why { margin-top: .2rem; padding: .55rem .8rem; border-radius: .5rem; background: #FBF3E2; border: 1px solid #EBD9B4;
  font-size: .92rem; color: #5A4A2A; }
.nr-answer .k + .k, .nr-answer br + .k { margin-top: .5rem; }

/* Sınav: soru başlığı (şıklar Streamlit radyo düğmesiyle seçilir) */
.nr-quiz-q { display: flex; gap: .8rem; align-items: baseline; margin: .1rem 0 .3rem; }
.nr-quiz-q .n { font-family: 'JetBrains Mono', monospace; font-size: .78rem; font-weight: 500; letter-spacing: .1em;
  color: #FFFDF8; background: #1E2433; padding: .2rem .5rem; border-radius: .35rem; white-space: nowrap; }
.nr-quiz-q .t { font-family: 'Fraunces', serif; font-size: 1.18rem; line-height: 1.45; color: #1E2433; }
[data-testid="stForm"] [role="radiogroup"] { gap: .35rem; margin-top: .25rem; }
[data-testid="stForm"] [role="radiogroup"] label { padding: .3rem .4rem; border-radius: .45rem; }
[data-testid="stForm"] [role="radiogroup"] label:hover { background: #F1ECE0; }
[data-testid="stForm"] [role="radiogroup"] label p { font-size: 1rem; color: #2A3040; }
/* Modeller ve Kota: kapasite kutuları, model kartları, ince ölçer çubukları (durum rengi + etiket, yalnızca renk değil) */
.nr-tiles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1rem; margin-bottom: .9rem; }
.nr-tile { background: #FFFDF8; border: 1px solid #E2DAC8; border-radius: .8rem; padding: 1.1rem 1.2rem; }
.nr-tile .k { font-size: .85rem; color: #6B6F7B; }
.nr-tile .v { font-family: 'Fraunces', serif; font-size: 2rem; font-weight: 600; color: #1E2433; line-height: 1.15;
  margin: .25rem 0 .2rem; }
.nr-tile .d { font-size: .85rem; color: #6B6F7B; }
.nr-st { display: inline-flex; align-items: center; gap: .35rem; font-size: .8rem; font-weight: 600; color: #1E2433;
  padding: .15rem .55rem; border-radius: 999px; background: #F1ECE0; white-space: nowrap; }
.nr-st i { width: .55rem; height: .55rem; border-radius: 50%; display: inline-block; }
.nr-mgrid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; }
.nr-mcard { background: #FFFDF8; border: 1px solid #E2DAC8; border-radius: .8rem; padding: 1rem 1.15rem; }
.nr-mcard .top { display: flex; align-items: center; gap: .5rem; flex-wrap: wrap; }
.nr-mcard .name { font-family: 'JetBrains Mono', monospace; font-weight: 500; font-size: .95rem; color: #1E2433; }
.nr-mcard .prov { font-size: .78rem; color: #6B6F7B; border: 1px solid #E2DAC8; border-radius: 999px; padding: .1rem .5rem; }
.nr-mcard .top .nr-st { margin-left: auto; }
.nr-mcard .roles { margin: .55rem 0 .7rem; display: flex; gap: .35rem; flex-wrap: wrap; }
.nr-mcard .meta { display: flex; justify-content: space-between; font-size: .85rem; color: #4A5163; margin-bottom: .3rem; }
.nr-meter { height: 6px; background: #ECE6D8; border-radius: 99px; overflow: hidden; }
.nr-meter b { display: block; height: 100%; border-radius: 99px; }
.nr-mcard .foot { margin-top: .55rem; font-size: .8rem; color: #6B6F7B; }
.nr-chain { display: flex; align-items: center; gap: .4rem; flex-wrap: wrap; }
.nr-chain .arrow { color: #B6A98C; }
.nr-role { display: grid; grid-template-columns: 15rem 1fr; gap: 1rem; padding: .8rem 0; border-bottom: 1px dashed #DCD3C1;
  align-items: start; }
.nr-role:last-child { border-bottom: 0; }
.nr-role .r { font-weight: 600; color: #1E2433; }
.nr-role .w { font-size: .82rem; color: #6B6F7B; margin-top: .3rem; }
@media (max-width: 900px) { .nr-tiles, .nr-mgrid { grid-template-columns: minmax(0, 1fr); }
  .nr-role { grid-template-columns: 1fr; } }
/* ---- Sınav: odak modu ---- */
.nr-qprog .lbl { display: flex; justify-content: space-between; font-size: .86rem; color: #4A5163; margin-bottom: .4rem; }
.nr-qprog .lbl b { color: #1E2433; }
.nr-qprog .bar { height: 8px; background: #E7E0D0; border-radius: 99px; overflow: hidden; }
.nr-qprog .bar i { display: block; height: 100%; border-radius: 99px; transition: width .45s ease;
  background: linear-gradient(90deg, #1F3A5F, #3A7BB8); }
/* Sabit yükseklikler: kısa/uzun soru ve farklı soru tiplerinde düzen oynamasın; yeni soru ortadan büyüyerek gelir */
.nr-focus { background: #FFFDF8; border: 1px solid #E2DAC8; border-radius: 1.1rem; padding: 1.4rem 1.9rem 1.3rem;
  min-height: 10rem; display: flex; flex-direction: column; justify-content: center; transform-origin: 50% 50%;
  box-shadow: 0 1px 0 rgba(30,36,51,.04), 0 18px 40px -28px rgba(30,36,51,.55); animation: nr-pop .32s ease-out both; }
.nr-focus .nr-qhead { margin-bottom: .7rem; }
.nr-focus .nr-q { font-size: clamp(1.02rem, 1.25vw, 1.18rem); line-height: 1.6; margin: 0; }
@keyframes nr-pop { from { opacity: 0; transform: scale(.965); } to { opacity: 1; transform: none; } }
.st-key-nr_answer { min-height: 22rem; margin-top: .6rem; }
/* Streamlit'in çevrilemeyen yazıları (dosya yükleme kutusu, "Press Enter to apply") */
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p { font-size: 0; }
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p::after { content: "Dosya seç"; font-size: .875rem; }
[data-testid="stFileUploaderDropzoneInstructions"] span { font-size: 0; }
[data-testid="stFileUploaderDropzoneInstructions"] span::after { font-size: .875rem; content: "ya da dosyayı buraya bırak"; }
input[accept*=".pdf"] ~ [data-testid="stFileUploaderDropzoneInstructions"] span::after { content: "ya da PDF dosyasını buraya bırak (en çok 200 MB)"; }
input[accept*=".webp"] ~ [data-testid="stFileUploaderDropzoneInstructions"] span::after { content: "JPG, PNG ya da WEBP, en çok 8 MB"; }
[data-testid="InputInstructions"] { font-size: 0 !important; }
[data-testid="InputInstructions"]::after { content: "Enter ile onayla"; font-size: .75rem; }
[data-testid="stTextArea"] [data-testid="InputInstructions"]::after { content: "Ctrl + Enter ile onayla"; }
.st-key-nr_opts input { font-size: 1.1rem; padding: .8rem 1rem; min-height: 3.1rem; }
.nr-sa-help { font-size: .86rem; color: #6B6F7B; margin-top: .55rem; line-height: 1.55; }
.st-key-nr_opts { min-height: 14.5rem; }
.st-key-nr_nav { position: sticky; bottom: 0; z-index: 20; padding: .9rem 0 .7rem;
  background: linear-gradient(to top, #F4F1EA 72%, rgba(244,241,234,0)); }
.st-key-nr_opts button { justify-content: flex-start; text-align: left; min-height: 3.2rem; padding: .6rem 1.1rem;
  border-radius: .9rem; transition: transform .14s ease, box-shadow .14s ease, background-color .14s ease; }
.st-key-nr_opts button:hover { transform: translateY(-2px); box-shadow: 0 10px 22px -14px rgba(30,36,51,.55); }
.st-key-nr_opts button:active { transform: translateY(0) scale(.995); }
.st-key-nr_opts button p { font-size: 1.02rem; text-align: left; line-height: 1.45; }
.st-key-nr_opts button .katex { font-size: .86em !important; }  /* şıktaki kesir (components.opt_md, \dfrac) */
.st-key-nr_opts button > div, .st-key-nr_opts button [data-testid="stMarkdownContainer"] { justify-content: flex-start;
  width: 100%; text-align: left; }
.st-key-nr_opts button[kind="primary"] { box-shadow: 0 0 0 3px rgba(58,123,184,.25); }
.nr-hint { border: 1px solid #EBD9B4; background: #FFF8E6; border-radius: .9rem; padding: .85rem 1.1rem; margin: .55rem 0; }
.nr-hint .h { font-family: 'JetBrains Mono', monospace; font-size: .72rem; letter-spacing: .1em; text-transform: uppercase;
  color: #8A5A12; margin-bottom: .3rem; }
.nr-hint .b { color: #3C4253; line-height: 1.6; }
.nr-hint.new { animation: nr-glow 1.8s ease-out both; }
@keyframes nr-glow { 0% { opacity: 0; transform: translateY(-8px); box-shadow: 0 0 0 0 rgba(242,214,75,0); }
  25% { opacity: 1; transform: none; box-shadow: 0 0 0 7px rgba(242,214,75,.55); }
  100% { box-shadow: 0 0 0 0 rgba(242,214,75,0); } }
.nr-keys { font-size: .78rem; color: #8A8576; text-align: center; margin-top: .4rem; }
.nr-kbd { font-family: 'JetBrains Mono', monospace; font-size: .72rem; color: #4A5163; background: #FFFDF8;
  border: 1px solid #DCD3C1; border-bottom-width: 2px; border-radius: .3rem; padding: 0 .35rem; }
.nr-start { background: linear-gradient(135deg, #1F3A5F 0%, #2C5282 55%, #3A7BB8 100%); color: #F7F4ED;
  border-radius: 1.2rem; padding: 1.8rem 2rem; box-shadow: 0 22px 44px -30px rgba(31,58,95,.9); animation: nr-rise .5s ease-out both; }
.nr-start .k { font-family: 'JetBrains Mono', monospace; font-size: .74rem; letter-spacing: .14em; text-transform: uppercase;
  color: #F2D64B; }
.nr-start h2 { font-family: 'Fraunces', serif; font-size: 2rem; margin: .3rem 0 .5rem; color: #FFFFFF; }
.nr-start .facts { display: flex; gap: 1.6rem; flex-wrap: wrap; margin-top: .9rem; }
.nr-start .facts div { font-size: .85rem; color: #D7DEE8; }
.nr-start .facts b { display: block; font-family: 'Fraunces', serif; font-size: 1.45rem; color: #FFFFFF; font-weight: 600; }
.nr-start .miss { margin-top: 1rem; padding-top: .85rem; border-top: 1px solid rgba(255,255,255,.18); font-size: .92rem;
  color: #E8EDF4; line-height: 1.5; }
.nr-start .miss b { color: #F2D64B; }
.nr-mixnote { margin: .75rem 0 0; font-size: .86rem; color: #6B6F7B; line-height: 1.5; }
/* ---- Sınav: sonuç ---- */
.nr-res { display: grid; grid-template-columns: 220px 1fr; gap: 2rem; align-items: center; background: #FFFDF8;
  border: 1px solid #E2DAC8; border-radius: 1.2rem; padding: 1.6rem 1.8rem; animation: nr-rise .5s ease-out both;
  box-shadow: 0 18px 40px -30px rgba(30,36,51,.55); }
.nr-res .msg { font-family: 'Fraunces', serif; font-size: 1.7rem; color: #1E2433; line-height: 1.2; }
.nr-res .sub { color: #4A5163; margin: .35rem 0 1rem; }
.nr-ring circle.seg { animation: nr-draw 1.1s ease-out both; }
@keyframes nr-draw { from { stroke-dasharray: 0 999; } }
.nr-ring .pct { font-family: 'Fraunces', serif; font-size: 34px; font-weight: 650; fill: #1E2433; }
.nr-ring .lbl { font-size: 12px; fill: #6B6F7B; }
.nr-legend { display: flex; gap: 1rem; justify-content: center; margin-top: .4rem; font-size: .84rem; color: #1E2433; }
.nr-legend i { display: inline-block; width: .65rem; height: .65rem; border-radius: 50%; margin-right: .3rem; }
.nr-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .7rem; }
.nr-kpi { border: 1px solid #E2DAC8; border-radius: .8rem; padding: .7rem .85rem; background: #FFFFFF; }
.nr-kpi .v { font-family: 'Fraunces', serif; font-size: 1.6rem; font-weight: 600; color: #1E2433; }
.nr-kpi .k { font-size: .8rem; color: #6B6F7B; display: flex; align-items: center; gap: .35rem; }
.nr-kpi .k i { width: .55rem; height: .55rem; border-radius: 50%; display: inline-block; }
@media (max-width: 900px) { .nr-res { grid-template-columns: 1fr; } .nr-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.nr-score { display: flex; align-items: baseline; gap: 1rem; flex-wrap: wrap; }
.nr-score .big { font-family: 'Fraunces', serif; font-size: 3rem; font-weight: 650; color: #1E2433; line-height: 1; }
.nr-score .of { color: #6B6F7B; font-size: 1.05rem; }
.nr-src { font-size: .9rem; color: #4A5163; line-height: 1.7; }
.nr-src b { color: #1E2433; font-weight: 600; }
.nr-answer { border: 1.5px dashed #B9AF98; border-radius: .6rem; padding: .7rem .9rem; background: #FFFFFF; }
.nr-answer .k { display: block; font-family: 'JetBrains Mono', monospace; font-size: .72rem; letter-spacing: .1em;
  text-transform: uppercase; color: #8A7E63; margin-bottom: .25rem; }
.nr-label { font-family: 'JetBrains Mono', monospace; font-size: .72rem; letter-spacing: .12em; text-transform: uppercase;
  color: #8A7E63; margin: 1.4rem 0 .45rem; }
.nr-evidence { border-left: 3px solid #E2C443; padding: .7rem 1rem; background: #FFFBEA; border-radius: 0 .5rem .5rem 0;
  font-size: .97rem; line-height: 1.6; color: #3C4253; }
/* Birden çok kaynak cümlesi (components.evidence_html): her biri ayrı satır, solda sayfası */
.nr-evidence > .ev { display: grid; grid-template-columns: 3rem 1fr; align-items: baseline; }
.nr-evidence > .ev + .ev { margin-top: .5rem; }
.nr-evidence > .ev .pg { font-family: 'JetBrains Mono', monospace; font-size: .72rem; letter-spacing: .06em; color: #8A7E63; }
.nr-verdict { display: flex; align-items: center; gap: .65rem; flex-wrap: wrap; margin-top: 1.1rem; padding-top: 1rem;
  border-top: 1px dashed #DCD3C1; color: #4A5163; font-size: .95rem; }
.nr-verdict .nr-pill { margin-right: 0; }
.nr-solution { margin: 0; padding-left: 1.35rem; color: #2A3040; line-height: 1.6; }
.nr-solution li { margin: .15rem 0; padding-left: .2rem; }
.nr-sympy { margin-top: .55rem; font-family: 'JetBrains Mono', monospace; font-size: .8rem; color: #2F6B4F;
  background: #EEF5F0; border: 1px solid #CFE2D6; border-radius: .45rem; padding: .35rem .65rem; display: inline-block; }
.nr-flags { margin: .8rem 0 0; padding: 0; list-style: none; display: grid; gap: .35rem; }
.nr-flags li { font-size: .86rem; color: #8A5A12; background: #FBF3E2; border: 1px solid #EBD9B4;
  border-radius: .45rem; padding: .35rem .65rem; }

/* İnceleme: soru kartı ve kaynak sayfa tek ızgarada; iki kart aynı genişlik, aynı yükseklik, aynı hizada */
.nr-pair { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 2rem; align-items: stretch;
  margin: 1.1rem 0 1.6rem; }
.nr-pair > .nr-exam { display: flex; flex-direction: column; }
.nr-pair > .nr-exam .nr-verdict { margin-top: auto; }
.nr-pair > .nr-exam .nr-grow { flex: 1 1 auto; min-height: 1.1rem; }
/* İnceleme: iki kartın ana alanları (soru + şıklar | kaynak sayfa) aynı boyda; altlarındaki sistem kararı ve sayfa notu ayrı satırda (subgrid), uzunlukları ana alanları uzatmaz. Kesikli çizgiler aynı hizada. */
.nr-pair:has(> .nr-split) { grid-template-rows: auto auto; row-gap: 0; }
.nr-pair > .nr-split { display: grid; grid-row: span 2; grid-template-rows: subgrid; row-gap: 0; }
.nr-split > .nr-main { display: flex; flex-direction: column; min-width: 0; }
/* Sayfa görüntüsü alanın boyunu belirlemez (mutlak konum): alanın boyunu soru verir. Görüntü genişliği (--w) şu üçünün en büyüğü: (1) --c sayfanın alana bütün sığdığı genişlik; (2) kanıtın paragrafı (--pf) alanın genişliğini dolduracak kadar yakın, yazı en çok ~20 px (--r × 5/3); (3) yazı ~12 px (--r, review_store.READ_FONT_PX), kanıt satırları (--ef) alana sığacak kadarla sınırlı; (4) taban: yazı en az ~9 px. Yazısız sayfada (--r 0) yalnızca (1). Alandan büyükse kanıt (--ex, --ey) ortada, kenar taşmaz; küçükse ortalanır. cqw/cqh =.nr-zoom kutusunun boyu. Streamlit resimlere max-width koyuyor: !important */
.nr-split > .nr-main .nr-page-frame { flex: 1 1 auto; position: relative; min-height: 260px; }
.nr-zoom { position: absolute; inset: .8rem; container-type: size; overflow: hidden; border-radius: .25rem;
  cursor: grab; touch-action: none; user-select: none; }
.nr-zoom.drag { cursor: grabbing; }
.nr-zoom img { -webkit-user-drag: none; }
/* Elle yakınlaştırma (components.page_zoom): ipucu üzerine gelince görünür, kişi ayar yapınca kaybolur */
.nr-zoom-tip { position: absolute; right: .5rem; bottom: .5rem; z-index: 2; pointer-events: none; font-size: .74rem;
  color: #FFFDF8; background: rgba(30,36,51,.72); border-radius: 999px; padding: .2rem .6rem; opacity: 0;
  transition: opacity .2s; }
.nr-zoom:hover .nr-zoom-tip { opacity: 1; }
.nr-zoom.used .nr-zoom-tip { opacity: 0; }
.st-key-nr_zoom_js { position: absolute !important; width: 0 !important; height: 0 !important; overflow: hidden; }
.nr-zoom img {
  --c: min(100cqw, calc(100cqh / var(--a)));
  --w: max(var(--c), min(calc(var(--r) * 5px / 3), calc(100cqw / var(--pf))),
           min(calc(var(--r) * 1px), calc(100cqw / var(--ef))), calc(var(--r) * .75px));
  --h: calc(var(--a) * var(--w));
  position: absolute; width: var(--w) !important; height: var(--h) !important; max-width: none !important;
  max-height: none !important;
  border-radius: 0; box-shadow: 0 0 0 1px rgba(30,36,51,.08);
  left: clamp(min(calc(100cqw - var(--w)), calc((100cqw - var(--w)) / 2)), calc(50cqw - var(--ex) * var(--w)),
              max(0px, calc((100cqw - var(--w)) / 2)));
  top: clamp(min(calc(100cqh - var(--h)), calc((100cqh - var(--h)) / 2)), calc(50cqh - var(--ey) * var(--h)),
             max(0px, calc((100cqh - var(--h)) / 2))); }
.nr-split > .nr-foot > .nr-verdict, .nr-split > .nr-foot > .nr-page-note { margin-top: 1rem; padding-top: .85rem; }
.nr-page { background: #FFFDF8; border: 1px solid #E2DAC8; border-radius: .9rem; padding: 1.5rem 1.6rem 1.3rem;
  display: flex; flex-direction: column; box-shadow: 0 1px 0 rgba(30,36,51,.04), 0 10px 28px -20px rgba(30,36,51,.4);
  animation: nr-rise .35s ease-out both; }
.nr-page-head { display: flex; align-items: center; gap: .5rem; flex-wrap: wrap; margin-bottom: 1rem; }
.nr-page-head .doc { font-weight: 600; color: #1E2433; }
.nr-page-head .sec { color: #6B6F7B; font-size: .92rem; }
.nr-page-frame { flex: 1 1 auto; display: flex; align-items: center; justify-content: center; min-height: 300px;
  background: #EFE9DC; border-radius: .6rem; padding: 1rem; }
.nr-page-frame img { display: block; max-width: 100%; max-height: 720px; border-radius: .2rem;
  box-shadow: 0 2px 4px rgba(30,36,51,.12), 0 12px 30px -12px rgba(30,36,51,.35); background: #FFFFFF; }
.nr-page-frame .hidden { text-align: center; color: #8A7E63; font-size: .95rem; line-height: 1.6; }
.nr-page-note { margin-top: .9rem; padding-top: .8rem; border-top: 1px dashed #DCD3C1; font-size: .88rem; color: #6B6F7B; }
.nr-pager { text-align: center; }
.nr-pager .c { font-family: 'JetBrains Mono', monospace; font-size: .8rem; letter-spacing: .12em; color: #1E2433; }
.nr-pager .bar { height: 4px; background: #E7E0D0; border-radius: 99px; margin: .45rem auto .3rem; max-width: 22rem;
  overflow: hidden; }
.nr-pager .bar i { display: block; height: 100%; background: #1F3A5F; border-radius: 99px; }
.nr-pager .s { font-size: .8rem; color: #7A7468; }
@media (max-width: 1000px) { .nr-pair { grid-template-columns: minmax(0, 1fr); } }

section[data-testid="stSidebar"] .nr-foot { font-size: .74rem; color: #8F876F; }

/* ==== Çalışma ekranları (kart kurulumu, oturum özeti, sınav): kâğıt zemin üstünde sakin kartlar. Kart oturumunun
   kendisi ayrı bir bileşen (src/ui/flashcards.py, kendi CSS'iyle). ==== */
:root { --nr-ink: #1E2433; --nr-sub: #4A5163; --nr-mute: #6B6F7B; --nr-paper: #FFFDF8; --nr-edge: #E2DAC8; --nr-hair: #ECE6D8;
  --nr-shadow: 0 1px 2px rgba(30,36,51,.05), 0 12px 30px -18px rgba(30,36,51,.32); --nr-ease: cubic-bezier(.22,1,.36,1);
  --nr-good: #3B8D66; --nr-bad: #C6503A; --nr-skip: #B9AF98; --nr-accent: #3A7BB8; --nr-track: #DCE7F3; }

/* Bitiş özeti (sınav sonucu): tek kart — başlık, büyük sayı + durum kutucukları,
   zorluğa / soru tipine göre ölçerler, konulara göre satırlar (en çok zorlandığın önce). Tek seri → lejant yok;
   değerler hep yazılı (renk tek başına anlam taşımaz); çubuk dolgusu #3A7BB8 kâğıt zeminde 4.4:1. */
.nr-sum { background: var(--nr-paper); border: 1px solid var(--nr-edge); border-radius: 22px; box-shadow: var(--nr-shadow); padding: 1.5rem 1.8rem 1.2rem; }
.nr-sum .title { font-family: 'Fraunces', serif; font-size: 1.4rem; font-weight: 600; color: var(--nr-ink); line-height: 1.25; }
.nr-sum .note { font-size: .9rem; color: var(--nr-sub); margin: .25rem 0 1.1rem; }
.nr-sum .head { display: flex; gap: 2rem; align-items: center; flex-wrap: wrap; }
.nr-sum .hero .k { font-size: .84rem; color: var(--nr-mute); }
.nr-sum .hero .v { font-family: 'Instrument Sans', sans-serif; font-size: 3.3rem; font-weight: 650; line-height: 1; color: var(--nr-ink); letter-spacing: -.02em; }
.nr-sum .hero .d { font-size: .86rem; color: var(--nr-sub); margin-top: .35rem; }
.nr-sum .tiles { flex: 1; min-width: 300px; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .6rem; }
.nr-sum .tile { border: 1px solid var(--nr-hair); border-radius: 14px; padding: .6rem .8rem; background: #FFFFFF; }
.nr-sum .tile .k { font-size: .8rem; color: var(--nr-sub); display: flex; align-items: center; gap: .4rem; }
.nr-sum .tile .k i { width: .55rem; height: .55rem; border-radius: 50%; display: inline-block; }
.nr-sum .tile .v { font-family: 'Instrument Sans', sans-serif; font-size: 1.45rem; font-weight: 650; color: var(--nr-ink); white-space: nowrap; }
.nr-sum .sec { border-top: 1px solid var(--nr-hair); margin-top: 1.15rem; padding-top: .95rem; }
.nr-sum .sec .h { display: flex; justify-content: space-between; align-items: baseline; font-family: 'Instrument Sans', sans-serif;
  font-size: .76rem; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: var(--nr-mute); margin: 0 0 .7rem; }
.nr-sum .sec .h small { font-size: .78rem; font-weight: 500; letter-spacing: 0; text-transform: none; }
.nr-sum .meters { display: grid; grid-template-columns: repeat(var(--n, 3), minmax(0, 1fr)); gap: .8rem 1.6rem; }
.nr-m .t { display: flex; justify-content: space-between; align-items: baseline; gap: .5rem; }
.nr-m .nm { font-size: .92rem; color: var(--nr-ink); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.nr-m .v { font-family: 'Instrument Sans', sans-serif; font-weight: 650; font-size: 1.12rem; color: var(--nr-ink); }
.nr-m .c { font-size: .8rem; color: var(--nr-mute); font-variant-numeric: tabular-nums; }
.nr-m.none .v, .nr-m.none .nm { color: #A39B88; }
.nr-track { height: 8px; border-radius: 4px; background: var(--nr-track); overflow: hidden; margin: .35rem 0 .25rem; }
.nr-track i { display: block; height: 100%; border-radius: 4px; background: var(--nr-accent); }
.nr-tr { display: grid; grid-template-columns: minmax(0, 1fr) 32% 3rem 3.2rem; gap: .9rem; align-items: center; padding: .4rem 0;
  border-bottom: 1px solid #F3EEE3; }
.nr-tr:last-child { border-bottom: 0; }
.nr-tr .nm { display: flex; align-items: center; gap: .5rem; min-width: 0; font-size: .92rem; color: var(--nr-ink); }
.nr-tr .nm span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.nr-tr .nr-track { margin: 0; }
.nr-tr .v { text-align: right; font-weight: 650; color: var(--nr-ink); font-variant-numeric: tabular-nums; }
.nr-tr .c { text-align: right; font-size: .82rem; color: var(--nr-mute); font-variant-numeric: tabular-nums; }
.nr-weak { flex: 0 0 auto; font-size: .72rem; font-weight: 600; color: #A0412D; background: #F4E1DC; border-radius: 999px; padding: .04rem .5rem; }
.nr-sum details > summary { cursor: pointer; font-size: .86rem; color: #2C5F8F; margin-top: .55rem; list-style: none; width: fit-content; }
.nr-sum details > summary::-webkit-details-marker { display: none; }
.nr-sum details > summary:hover { text-decoration: underline; }
.nr-more > summary .l, .nr-more[open] > summary .m { display: none; }
.nr-more[open] > summary .l { display: inline; }
.nr-more[open] { display: flex; flex-direction: column; }
.nr-more[open] > summary { order: 2; }
@media (max-width: 760px) { .nr-sum .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .nr-sum .meters { grid-template-columns: 1fr; } .nr-tr { grid-template-columns: minmax(0, 1fr) 28% 2.8rem 3rem; gap: .6rem; } }

/* Sınav ekranı: kâğıt kart, soru başına renkli ince şerit, sakin şıklar */
.nr-focus { border-radius: 22px; position: relative; overflow: hidden; }
.nr-focus::before { content: ""; position: absolute; left: 0; right: 0; top: 0; height: 5px; background: var(--c, #3A7BB8); }
div.st-key-nr_opts button { border-radius: 16px; }
div.st-key-nr_opts button[kind="primary"] { background: #EEF2F8; border: 1.5px solid #1F3A5F; box-shadow: 0 0 0 3px rgba(31,58,95,.12); }
div.st-key-nr_opts button[kind="primary"] p { color: #1E2433; }

</style>
"""

# Kart renkleri (pastel): (açık, koyu pastel, yazı, vurgu). Yazı her pastelde ≥ 7:1, vurgu etiket/rozet için
PALETTE = [("#EDE9FE", "#DDD6FE", "#2E1065", "#7C3AED"),   # lavanta
           ("#CCFBF1", "#99F6E4", "#134E4A", "#0D9488"),   # nane
           ("#FFEDD5", "#FED7AA", "#7C2D12", "#EA580C"),   # şeftali
           ("#E0F2FE", "#BAE6FD", "#0C4A6E", "#0284C7"),   # gök
           ("#FCE7F3", "#FBCFE8", "#831843", "#DB2777"),   # gül
           ("#FEF9C3", "#FDE68A", "#713F12", "#CA8A04")]   # tereyağı


# Konu ustalığı (src/mastery.py): durum → (renk, simge, açıklama). Profildeki beyin analizi ve not penceresinin konu
# listesi ortak kullanır; renk tek başına anlam taşımaz (simge + yazı)
MASTERY = {
    "öğrenildi": ("#2E8B57", "✓", "Öğrenildi"),
    "çalışılıyor": ("#D99A1E", "◐", "Çalışılıyor"),
    "zayıf": ("#C4452B", "!", "Zayıf"),
    "başlanmadı": ("#B9B2A3", "○", "Başlanmadı"),
}


def color(i: int) -> tuple[str, str, str, str]:
    return PALETTE[i % len(PALETTE)]


def focus_css(max_width: str = "1120px", top: str = "1.3rem", extra: str = "") -> str:
    """Odak ekranları (kart oturumu, sınav çözme, giriş): kenar çubuğu gizlenir ve ana alan pencerenin tamamına yayılıp
    ortalanır. Eskiden yalnızca çubuk gizleniyordu; ana alan çubuğun yerini (margin-left: 300px) tutmaya devam ediyor,
    içerik pencerenin ortasından 150 px sağda, yamuk duruyordu. extra: aynı <style> bloğuna eklenecek kurallar (Markdown
    HTML bloğu ilk </style>'ta biter, ikinci blok metin olarak görünür)."""
    return f"""<style>
section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] {{ display: none !important; }}
[data-testid="stMain"] {{ margin-left: 0 !important; width: 100% !important; }}
.block-container, [data-testid="stMainBlockContainer"] {{ max-width: min({max_width}, 94vw); margin-left: auto; margin-right: auto;
  padding-top: {top}; }}
{extra}
</style>"""


def inject() -> None:
    # st.html içeriği ana sayfanın stillerinden yalıtılıyor (sınıflar uygulanmıyordu: 'CEVAPDoğru' gibi yapışık
    # metinler). Stil ve HTML bloklarını st.markdown(unsafe_allow_html) ile basmak sınıfları ana belgeye bağlar.
    html(_CSS)


def html(markup: str) -> None:
    """HTML bloğunu ana belgeye bas (boş satır içermemeli; Markdown HTML bloğunu orada keser).
    lang="tr": CSS büyük harf dönüşümü Türkçe kuralla yapılsın ('ipucu' → 'İPUCU', 'IPUCU' değil)."""
    markup = re.sub(r"\n\s*\n", "\n", markup)
    st.markdown(markup if markup.lstrip().startswith("<style") else f'<div lang="tr">{markup}</div>',
                unsafe_allow_html=True)


def esc(s: object) -> str:
    return _html.escape(str(s))


def header(kicker: str, title: str, lead: str = "", hero_word: str | None = None) -> None:
    """Sayfa başlığı. hero_word verilirse başlıktaki o kelime fosforlu kalemle 'çizilir'."""
    t = esc(title)
    if hero_word and hero_word in title:
        t = t.replace(esc(hero_word), f'<span class="nr-hero-hl">{esc(hero_word)}</span>', 1)
    lead_html = f'<p class="nr-lead">{esc(lead)}</p>' if lead else ""
    html(f'<div class="nr-kicker">{esc(kicker)}</div><h1 class="nr-title">{t}</h1>{lead_html}<hr class="nr-rule">')


def avatar(user: dict, b64: str | None, size: int = 40) -> str:
    """Yuvarlak profil resmi; resim yoksa adın baş harfleri kişiye özgü pastel zeminde (renk kimlikten)."""
    if b64:
        return (f'<img class="nr-avatar" src="data:image/jpeg;base64,{b64}" alt="" '
                f'style="width:{size}px;height:{size}px">')
    words = (user.get("name") or user.get("username") or "?").split()
    initials = "".join(w[0] for w in words[:2]).upper()
    c1, c2, ink, a = color(sum(map(ord, user.get("id") or "x")))
    return (f'<span class="nr-avatar" style="width:{size}px;height:{size}px;background:{c2};color:{ink};'
            f'font-size:{size * .38:.0f}px">{esc(initials)}</span>')


def pill(label: str) -> str:
    name, fg, bg = STATUS.get(label, (label, "#4A5163", "#ECE7DC"))
    return f'<span class="nr-pill" style="color:{fg};background:{bg}">{esc(name)}</span>'


def card(title: str, body: str, meta: str = "", delay: float = 0.0) -> str:
    m = f'<div class="nr-meta">{esc(meta)}</div>' if meta else ""
    return f'<div class="nr-card" style="animation-delay:{delay:.2f}s"><h4>{esc(title)}</h4><p>{body}</p>{m}</div>'
