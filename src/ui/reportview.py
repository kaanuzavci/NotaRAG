"""Rapor ekranı (Streamlit özel bileşeni, CCv2; veriyi src/ui/pages/report.py hazırlar, ortak parçalar kit.py).

  Nasıl çalışıyor : havuzdaki gerçek bir sorunun altı durağı (okuma, konu haritası, arama, üretim, kod kontrolü, kör
                    doğrulama). Durağa basınca o soruya orada gerçekten ne olduğu görünür: notun sayfası, bulunan sayfalar,
                    yazılan soru, hesabın sonucu, şık kararları. Durakların altındaki sayılar bütün belgelerin toplamı.
  Ne kadar iyi    : sistemin karnesi. Solda ölçümler, sağda seçilenin resmi; her soru, sorgu ya da kopya bir işaret.
Sunucuya tetik göndermez; bütün seçimler tarayıcıda.
"""

from __future__ import annotations

from src.ui import kit
from src.ui.shelf import Component

_CSS = """
:host { display: block; }
.rp { position: relative; container-type: inline-size; color: #1E2433; font-family: 'Instrument Sans', sans-serif;
  --ink: #1E2433; --sub: #5B6070; --mute: #7D8290; --line: #E7E0D1; --soft: #F1ECE2; --navy: #1F3A5F; --ok: #1F8A5B; --bad: #D0553A; }
.tabs { margin: 10px 6px 26px; } .tabs .t button { font-size: 1.95rem; white-space: nowrap; }
/* ---- yolculuk ---- */
.way { position: relative; border-radius: 30px; color: #FFFDF8; background: linear-gradient(135deg, #24456F, #141F36); overflow: hidden; padding: 30px 40px 38px; }
.way > .motif { position: absolute; inset: 0; width: 100%; height: 100%; fill: none; stroke: #FFFFFF; stroke-width: 1.3; opacity: .05; }
.way button:focus-visible { outline-color: #F4C84B; }
.rail { position: relative; display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); margin: 0 -22px; }
.rail::before, .rail::after { content: ""; position: absolute; top: 25px; left: calc(100% / 12); height: 3px; border-radius: 2px; }
.rail::before { right: calc(100% / 12); background: repeating-linear-gradient(90deg, rgba(255, 255, 255, .3) 0 7px, transparent 7px 14px); }
.rail::after { width: calc(100% / 6 * var(--at)); background: #F4C84B; transition: width .45s cubic-bezier(.3, .8, .3, 1); }
.stn { position: relative; z-index: 1; display: grid; justify-items: center; text-align: center; padding: 0 4px; border-radius: 16px; }
.stn .nd { width: 52px; height: 52px; border-radius: 50%; display: grid; place-items: center; background: #2C4B76; box-shadow: 0 0 0 7px #21406A; color: #C9D6EA; transition: background .25s, color .25s, transform .25s cubic-bezier(.2, .9, .3, 1.4); } .stn .nd svg { width: 22px; height: 22px; }
.stn:hover .nd { background: #3A5F92; color: #FFFFFF; } .stn.past .nd { color: #F4C84B; } .stn.on .nd { background: #F4C84B; color: #1E2433; transform: scale(1.12); }
.stn b { margin-top: 15px; font-size: .92rem; font-weight: 600; color: #D7DEEA; white-space: nowrap; } .stn.on b { color: #FFFFFF; } .stn small { margin-top: 2px; font-size: .8rem; color: #A9B7CD; white-space: nowrap; }
.stage { position: relative; display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 46px; height: 404px; margin-top: 38px; }
.tell { display: flex; flex-direction: column; min-width: 0; } .tell h2 { font: 600 2rem/1.15 'Fraunces', serif; letter-spacing: -.015em; } .tell p { margin-top: 14px; font-size: 1rem; line-height: 1.6; color: #D7DEEA; } .tell p.q { color: #A9B7CD; font-size: .9rem; }
.tell .mv { display: flex; gap: 10px; margin-top: auto; padding-top: 14px; } .tell .arr { width: 46px; height: 46px; border-radius: 50%; display: grid; place-items: center; background: rgba(255, 255, 255, .14); } .tell .arr:hover { background: rgba(255, 255, 255, .25); } .tell .arr.y { background: #F4C84B; color: #1E2433; } .tell .arr.y:hover { background: #FFD75E; } .tell .arr[disabled] { background: rgba(255, 255, 255, .07); color: rgba(255, 255, 255, .35); pointer-events: none; }
.pic { position: relative; min-width: 0; height: 100%; } .go .pic { animation: in .4s cubic-bezier(.2, .8, .3, 1) both; } @keyframes in { from { opacity: 0; transform: translateX(26px); } }
.lf { position: absolute; background: #FFFFFF; border-radius: 5px; overflow: hidden; box-shadow: 0 26px 40px -24px rgba(0, 0, 0, .75); color: #1E2433; } .lf img { display: block; width: 100%; height: auto; }
.scan { position: absolute; left: 0; right: 0; top: 0; height: 74px; background: linear-gradient(transparent, rgba(244, 200, 75, .42)); border-bottom: 2px solid #F4C84B; animation: scan 3.4s ease-in-out .3s infinite alternate; } @keyframes scan { from { transform: translateY(-60px); } to { transform: translateY(290px); } }
.txt { padding: 16px 20px; font-size: .8rem; line-height: 1.55; background: #FFF6D8; } .txt b { display: block; margin-bottom: 4px; font-size: .86rem; } .txt table { border-collapse: collapse; margin-top: 8px; font-size: .75rem; } .txt td { padding: 3px 9px 3px 0; border-bottom: 1px solid #E8D9A8; white-space: nowrap; }
.map { display: grid; align-content: space-between; height: 100%; } .mr { display: grid; grid-template-columns: minmax(0, 1fr) 286px; align-items: center; gap: 18px; font-size: .9rem; color: #B9C5D8; } .mr span:first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pgz { display: flex; gap: 4px; align-items: center; height: 22px; } .pgz i { width: 15px; height: 19px; border-radius: 2px 5px 2px 2px; background: rgba(255, 255, 255, .22); } .mr.on { color: #FFFFFF; font-weight: 600; } .mr.on i { background: #F4C84B; } .mr i.me { background: #FFFFFF; box-shadow: 0 0 0 3px #F4C84B; margin: 0 3px; }
.fnd { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(2, minmax(0, 1fr)); gap: 20px 24px; height: 100%; } .fnd figure { position: relative; margin: 0; min-height: 0; background: #FFFFFF; border-radius: 5px; overflow: hidden; box-shadow: 0 22px 34px -22px rgba(0, 0, 0, .75); animation: up .45s cubic-bezier(.2, .8, .3, 1) calc(var(--k) * 90ms) backwards; } @keyframes up { from { opacity: 0; transform: translateY(26px); } }
.fnd img { width: 100%; height: auto; display: block; } .fnd figcaption { position: absolute; left: 0; right: 0; bottom: 0; display: flex; justify-content: space-between; padding: 7px 13px; font-size: .82rem; font-weight: 600; color: #FFFDF8; background: rgba(20, 31, 54, .88); } .fnd .me { box-shadow: 0 0 0 4px #F4C84B; } .fnd .me figcaption { background: #F4C84B; color: #1E2433; }
.slip { position: absolute; inset: 0; background: #FFFFFF; border-radius: 6px; color: #1E2433; box-shadow: 0 26px 40px -24px rgba(0, 0, 0, .75); display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .slip .a { padding: 30px 30px; } .slip .b { padding: 30px 30px; background: #FBF7EC; border-radius: 0 6px 6px 0; }
.slip .st { font: 500 1.24rem/1.45 'Fraunces', serif; } .slip ul { list-style: none; margin: 18px 0 0; padding: 0; display: grid; gap: 9px; } .slip li { display: flex; align-items: center; gap: 12px; font-size: 1.02rem; } .slip li i { width: 30px; height: 30px; border-radius: 50%; border: 1.6px solid #BDB6A6; display: grid; place-items: center; font-style: normal; font-size: .82rem; font-weight: 700; flex: none; } .slip li.k { font-weight: 650; } .slip li.k i { background: var(--ok); border-color: var(--ok); color: #FFFFFF; }
.slip h4 { margin: 0 0 7px; font-size: .84rem; font-weight: 600; color: #8A6A17; } .slip ol { margin: 0 0 20px; padding-left: 18px; font-size: .9rem; line-height: 1.5; } .slip ol li { display: list-item; font-size: inherit; margin-bottom: 5px; } .slip mark { background: rgba(244, 200, 75, .55); color: inherit; padding: 1px 2px; font-size: .92rem; line-height: 1.6; -webkit-box-decoration-break: clone; box-decoration-break: clone; }
.chk { display: grid; grid-template-rows: 158px minmax(0, 1fr); gap: 24px; height: 100%; } .chk .cut { position: relative; background: #FFFFFF; border-radius: 5px; overflow: hidden; box-shadow: 0 22px 34px -22px rgba(0, 0, 0, .75); } .chk .cut img { width: 100%; height: 100%; object-fit: cover; object-position: left top; display: block; }
.tk { list-style: none; margin: 0; padding: 0 4px; display: grid; align-content: space-between; } .tk li { display: grid; grid-template-columns: 38px minmax(0, 1fr); align-items: center; gap: 16px; font-size: 1.04rem; line-height: 1.4; } .tk .o { width: 38px; height: 38px; border-radius: 50%; display: grid; place-items: center; background: #2FA56F; color: #FFFFFF; } .tk .o svg { width: 20px; height: 20px; stroke-width: 3; } .tk .o path { stroke-dasharray: 24; animation: tk .35s ease-out calc(.25s + var(--k) * .18s) backwards; } @keyframes tk { from { stroke-dashoffset: 24; } } .tk small { color: #A9B7CD; font-size: .86rem; }
.two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 26px; height: 100%; } .two > div { position: relative; background: #FFFFFF; color: #1E2433; border-radius: 6px; padding: 26px 26px; box-shadow: 0 26px 40px -24px rgba(0, 0, 0, .75); } .two h4 { margin: 0; font: 600 1.18rem/1.25 'Fraunces', serif; } .two .wh { margin-top: 4px; font-size: .84rem; color: var(--sub); }
.two p { margin-top: 14px; font: 500 .98rem/1.4 'Fraunces', serif; } .two ul { list-style: none; margin: 15px 0 0; padding: 0; display: grid; gap: 9px; } .two li { display: grid; grid-template-columns: 32px minmax(0, 1fr) 24px; gap: 10px; align-items: center; font-size: 1rem; color: #6A6F7D; } .two li i { width: 30px; height: 30px; border-radius: 50%; border: 1.6px solid #BDB6A6; display: grid; place-items: center; font-style: normal; font-size: .82rem; font-weight: 700; } .two li svg { width: 19px; height: 19px; color: var(--bad); stroke-width: 2.6; } .two li.k { color: #1E2433; font-weight: 650; } .two li.k i { background: var(--navy); border-color: var(--navy); color: #FFFFFF; } .two li.k svg { color: var(--ok); }
.stamp { position: absolute; left: 50%; bottom: 20px; padding: 9px 20px 8px; border: 3.5px solid var(--ok); border-radius: 9px; color: var(--ok); font: 700 1.3rem/1 'Instrument Sans', sans-serif; background: rgba(255, 255, 255, .93); transform: translateX(-50%) rotate(-6deg); animation: stamp .35s cubic-bezier(.3, 1.5, .5, 1) .55s backwards; } @keyframes stamp { from { opacity: 0; transform: translateX(-50%) rotate(-6deg) scale(1.9); } }
/* ---- eleme ---- */
.sift { margin: 44px 6px 0; } .sift h2 { font: 600 1.5rem/1.2 'Fraunces', serif; letter-spacing: -.01em; } .sift .bar { display: flex; gap: 3px; height: 34px; margin-top: 18px; } .sift .bar i { flex: var(--n); min-width: 5px; background: var(--c); } .sift .bar i:first-child { border-radius: 17px 0 0 17px; } .sift .bar i:last-child { border-radius: 0 17px 17px 0; }
.sift .lb { display: flex; justify-content: space-between; gap: 24px; margin-top: 13px; } .sift .lb span { font-size: .9rem; color: var(--sub); } .sift .lb b { display: flex; align-items: center; gap: 8px; font: 600 1.4rem/1.2 'Fraunces', serif; color: var(--ink); }
/* ---- karne ---- */
.krn { position: relative; display: grid; grid-template-columns: 372px minmax(0, 1fr); height: 716px; background: #FFFEFA; border-radius: 10px; box-shadow: 0 34px 54px -40px rgba(30, 36, 51, .7), 0 1px 3px rgba(30, 36, 51, .1); }
.krn::before { content: ""; position: absolute; inset: 12px; border: 1px solid #C9BC98; outline: 1px solid #E4DAC0; outline-offset: 3px; border-radius: 4px; pointer-events: none; }
.krn .l { position: relative; padding: 40px 0 34px 34px; display: flex; flex-direction: column; } .krn .l::after { content: ""; position: absolute; right: 0; top: 0; bottom: 0; width: 34px; background: linear-gradient(90deg, transparent, rgba(30, 36, 51, .07)); pointer-events: none; } .krn .r { position: relative; padding: 40px 46px 36px 44px; display: flex; flex-direction: column; min-width: 0; background: linear-gradient(90deg, rgba(30, 36, 51, .05), transparent 30px); }
.krn .l h2 { padding: 0 12px 16px; font: 600 1.5rem/1.2 'Fraunces', serif; } .rowz { flex: 1; display: grid; grid-auto-rows: 1fr; }
.mk { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 12px; width: 100%; padding: 6px 34px 6px 12px; border-top: 1px dotted #D3C8AC; } .mk:last-child { border-bottom: 1px dotted #D3C8AC; } .mk b { display: block; font-size: 1rem; font-weight: 600; } .mk small { display: block; margin-top: 2px; font-size: .81rem; color: var(--sub); }
.mk .v { font: 600 1.32rem/1 'Fraunces', serif; color: var(--navy); white-space: nowrap; } .mk .v em { font-style: normal; font-size: .9rem; color: var(--mute); } .mk:hover { background: #F8F2E3; } .mk.on { background: linear-gradient(90deg, #FBE8AE, #FBF0CC 80%, transparent); }
.r h3 { font: 600 1.7rem/1.2 'Fraunces', serif; letter-spacing: -.015em; } .r .sy { margin-top: 10px; font-size: 1rem; line-height: 1.55; color: #3E4557; max-width: 62ch; } .r .fig { flex: 1; display: flex; flex-direction: column; justify-content: center; padding: 14px 0 10px; min-width: 0; min-height: 0; } .r .ft { font-size: .84rem; color: var(--sub); }
.go .r .fig, .go .r h3, .go .r .sy { animation: fade .3s ease-out both; } @keyframes fade { from { opacity: 0; transform: translateY(6px); } }
.r .chips { margin: 20px -4px 0; } .r .chips button { height: 32px; padding: 0 13px; }
.ln2 { padding: 9px 0; } .ln2 .c { display: flex; align-items: baseline; justify-content: space-between; gap: 14px; margin-bottom: 7px; font-size: .95rem; } .ln2 .c span small { margin-left: 7px; color: var(--mute); font-size: .82rem; } .ln2.win .c span { font-weight: 650; } .ln2 .c b { font-weight: 650; } .ln2 .c b em { font-style: normal; font-weight: 400; color: var(--sub); font-size: .86rem; margin-left: 8px; }
.tix { display: flex; gap: var(--g, 1px); height: 24px; } .tix i { flex: 1; min-width: 0; max-width: 16px; background: var(--c); border-radius: 1.5px; } .key { display: flex; flex-wrap: wrap; gap: 6px 20px; margin-top: 12px; font-size: .85rem; color: var(--sub); } .key span { display: inline-flex; align-items: center; gap: 7px; } .key i { width: 11px; height: 11px; border-radius: 3px; background: var(--c); } .key i.o { background: none; border: 2px solid var(--bad); border-radius: 50%; } .key i.d { border-radius: 50%; }
.dots { display: flex; flex-wrap: wrap; gap: 4px 3px; } .dots i { width: 13px; height: 13px; border-radius: 50%; background: #2FA56F; } .dots i.no { background: none; border: 2.4px solid var(--bad); } .dots i.w { background: #C9C1AF; }
.dr { display: grid; grid-template-columns: var(--w, 188px) minmax(0, 1fr) 52px; align-items: center; gap: 14px; min-height: 42px; padding: 7px 0; } .dr > span small { display: block; font-weight: 400; color: var(--sub); font-size: .81rem; margin-top: 2px; } .dr > span { font-size: .96rem; font-weight: 550; line-height: 1.35; } .dr > b { text-align: right; font-weight: 650; } .dr + .dr { border-top: 1px dotted #DDD2B8; } .few .dr { grid-template-columns: minmax(0, 1fr) 70px; row-gap: 11px; padding: 15px 0; } .few .dr > b { grid-column: 2; grid-row: 1; font-size: 1.1rem; } .few .dots { grid-column: 1 / -1; grid-row: 2; display: grid; grid-template-columns: repeat(20, minmax(0, 24px)); gap: 6px; } .few .dots i { width: auto; height: auto; aspect-ratio: 1; }
.sep { margin: 16px 0 2px; font-size: .92rem; font-weight: 650; }
.kay { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 40px; } .kay .n { font: 600 2.6rem/1 'Fraunces', serif; } .kay .n em { font-style: normal; font-size: 1.2rem; color: var(--mute); } .kay p { margin: 7px 0 18px; font-size: .95rem; font-weight: 600; } .kay p small { display: block; margin-top: 2px; font-weight: 400; font-size: .84rem; color: var(--sub); }
.pp6 { display: grid; grid-template-columns: repeat(6, 1fr); gap: 7px; } .pp6 i { aspect-ratio: 3 / 3.7; border-radius: 2px 6px 2px 2px; border: 1.5px solid #CFC6B4; background: repeating-linear-gradient(transparent 0 5px, #E8E1D1 5px 6.5px) 50% 6px / 62% 14px no-repeat; transition: background-color .25s, border-color .25s; } .pp6 i.y { border-color: var(--navy); background-color: var(--navy); background-image: repeating-linear-gradient(transparent 0 5px, rgba(255, 255, 255, .5) 5px 6.5px); }
.env { display: grid; grid-template-columns: repeat(6, 26px); gap: 5px 6px; margin-top: 8px; } .env svg { width: 26px; height: 20px; fill: #FBF0CC; stroke: #8A6A17; stroke-width: 1.4; stroke-linejoin: round; }
.big { display: flex; gap: 46px; margin-bottom: 24px; } .big b { display: block; font: 600 2.5rem/1 'Fraunces', serif; } .big span { font-size: .92rem; color: var(--sub); display: block; margin-top: 6px; }
.ql { flex: 0 1 auto; min-height: 0; max-height: 300px; border-bottom: 1px dotted #DDD2B8; overflow-y: auto; scrollbar-width: thin; padding-right: 12px; } .ql div { display: grid; grid-template-columns: minmax(0, 1fr) 118px var(--e, 44px); gap: 16px; align-items: center; padding: 9px 0; border-top: 1px dotted #DDD2B8; font-size: .9rem; line-height: 1.4; } .ql span:first-child { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; } .ql small { color: var(--sub); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .ql b { text-align: right; }
.pic .none { color: #D7DEEA; }
@container (max-width: 980px) { .krn { grid-template-columns: 270px minmax(0, 1fr); height: auto; min-height: 716px; } .mk { padding-right: 24px; } .mk small { display: none; } .krn .r { padding: 38px 32px 34px; } .kay { gap: 22px; } .stage { grid-template-columns: 240px minmax(0, 1fr); gap: 28px; height: 430px; } .txt td:nth-child(n+4) { display: none; } .slip .st { font-size: 1.1rem; } .slip ol { font-size: .84rem; } .slip mark { font-size: .86rem; } .mr { grid-template-columns: minmax(0, 1fr) 240px; } .pgz { gap: 3px; } .pgz i { width: 12px; height: 16px; } .stn b { font-size: .82rem; } .slip .a, .slip .b { padding: 22px; } .dr { --w: 160px !important; } }
@container (max-width: 720px) { .tabs .t { gap: 20px; } .tabs .t button { font-size: 1.4rem; } .txt td:nth-child(n+3) { display: none; } .mk small { display: block; } .way { padding: 24px 18px; } .rail { margin: 0 -8px; } .stn b, .stn small { display: none; } .stn .nd { width: 42px; height: 42px; box-shadow: 0 0 0 4px #21406A; } .rail::before, .rail::after { top: 20px; } .stage { grid-template-columns: minmax(0, 1fr); height: auto; } .pic { height: 400px; } .mr { grid-template-columns: minmax(0, 1fr); gap: 0; } .slip { position: relative; grid-template-columns: minmax(0, 1fr); } .pic.free { height: auto; }
  .krn { grid-template-columns: minmax(0, 1fr); height: auto; } .krn .l { padding: 32px 22px 10px; } .krn .l::after { display: none; } .mk { min-height: 58px; padding-right: 12px; } .krn .r { padding: 26px 30px 34px; background: none; } .dr { grid-template-columns: minmax(0, 1fr) 58px; } .dr .dots { grid-column: 1 / -1; grid-row: 2; } .kay { grid-template-columns: minmax(0, 1fr); } .sift .lb { flex-wrap: wrap; } }
"""

_HTML = '<div class="rp" role="region" aria-label="Rapor"></div>'

_JS = r"""
const L = "ABCDEFGH", GLASS = svg('<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>'), EYE = svg('<path d="M3 3l18 18M10 6.2A9.6 9.6 0 0 1 21.5 12a14 14 0 0 1-2.6 3.3M6.4 7.6A13.6 13.6 0 0 0 2.5 12a10 10 0 0 0 13 5.2"/>')
const PATH = svg('<circle cx="5" cy="6" r="2.4"/><circle cx="19" cy="6" r="2.4"/><circle cx="12" cy="19" r="2.4"/><path d="M7.4 6h9.2M6.2 8.1l4.7 8.7M17.8 8.1l-4.7 8.7"/>'), CALC = svg('<rect x="4" y="3" width="16" height="18" rx="2.5"/><path d="M8 7.5h8M8 12.5h.01M12 12.5h.01M16 12.5h.01M8 16.5h.01M12 16.5h.01M16 16.5h.01"/>')
const row = (n, f) => Array.from({ length: n }, (_, i) => f(i)).join("")

// ---------------------------------------------------------------- bir sorunun yolculuğu
const STN = [
  { k: "read", name: "Okuma", icon: I.doc, title: "Önce not okunur" },
  { k: "map", name: "Konu haritası", icon: PATH, title: "Sayfalar konulara ayrılır" },
  { k: "find", name: "Arama", icon: GLASS, title: "Konunun sayfaları bulunur" },
  { k: "write", name: "Üretim", icon: I.edit, title: "Soru cevabıyla yazılır" },
  { k: "check", name: "Kod kontrolü", icon: CALC, title: "Kod soruyu denetler" },
  { k: "blind", name: "Kör doğrulama", icon: EYE, title: "Başka bir model çözer" },
]
const TELL = {
  read: (e, t) => [`Yazılar, tablolar ve formüller sayfa sayfa metne çevrilir. Düzgün okunamayan sayfaya bir model resim olarak bakar.`, `${e.name}, sayfa ${e.page}. Toplam ${fmt(t.vision)} sayfa resimden okundu.`],
  map: (e) => [`Her not bir kez konularına ayrılır. Sınavda konu seçebilmen ve soruların nota yayılması buradan gelir.`, `${e.name}: ${e.pages} sayfa, ${e.topics.length} konu.`],
  find: (e) => [`Arama kelimeye değil anlama bakar. Soru yalnızca bulunan bu sayfalardan yazılır, notta olmayan sorulmaz.`, `Aranan konu: ${e.topic}`],
  write: (e) => [`Üretici model bulunan sayfaları okur; soruyu, şıkları, cevabı ve çözümü birlikte yazar. Dayandığı cümleyi de göstermek zorundadır.`, `Yazan model: ${e.writer}`],
  check: () => [`Bu adımda yapay zekâ yoktur. Program, dayanak cümleyi sayfada arar ve hesabı baştan yapar. Tutmayan soru elenir.`, ``],
  blind: (e) => [`Farklı bir firmanın modeli soruyu cevap anahtarını görmeden çözer. Aynı şıkkı bulmazsa soru öğrenciye gitmez.`, ``],
}
const PIC = {
  read: (e) => `<div class="lf" style="left:0;top:0;width:88%;max-height:334px"><img src="${e.img}" alt="Notun ${e.page}. sayfası"><span class="scan"></span></div><div class="lf txt" style="right:0;bottom:0;width:62%"><b>${esc(e.head)}</b>${esc(e.lines[0] || "")}${e.table.length ? `<table>${e.table.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</table>` : ""}</div>`,
  map: (e) => `<div class="map">${e.topics.map((t) => `<div class="mr${t.title === e.topic ? " on" : ""}"><span title="${esc(t.title)}">${esc(t.title)}</span><span class="pgz" aria-label="${t.pages.length} sayfa">${t.pages.slice(0, 14).map((p) => `<i class="${p === e.page ? "me" : ""}" title="Sayfa ${p}"></i>`).join("")}</span></div>`).join("")}</div>`,
  find: (e) => e.found.length ? `<div class="fnd">${e.found.map((f, k) => `<figure class="${f.page === e.page ? "me" : ""}" style="--k:${k}"><img src="${f.img}" alt="Sayfa ${f.page}"><figcaption><span>${f.page === e.page ? "Sorunun çıktığı sayfa" : `Sayfa ${f.page}`}</span><span class="num">%${f.near} yakın</span></figcaption></figure>`).join("")}</div>` : `<div class="none">Bu sorunun arama kaydı yok.</div>`,
  write: (e) => `<div class="slip"><div class="a"><div class="st">${e.q}</div><ul>${e.opts.map((o, i) => `<li class="${i === e.key ? "k" : ""}"><i>${L[i]}</i><span>${o}</span></li>`).join("")}</ul></div><div class="b">${e.steps.length ? `<h4>Çözümü</h4><ol>${e.steps.map((s) => `<li>${s}</li>`).join("")}</ol>` : ""}<h4>Notta dayandığı cümle</h4><mark>${e.quote}</mark></div></div>`,
  check: (e) => `<div class="chk"><div class="cut">${e.cut ? `<img src="${e.cut}" alt="Dayanak cümle sayfada işaretli">` : ""}</div><ul class="tk">${e.checks.map(([a, b], k) => `<li style="--k:${k}"><span class="o">${I.tick}</span><span>${a}${b ? `<br><small>${b}</small>` : ""}</span></li>`).join("")}</ul></div>`,
  blind: (e) => `<div class="two"><div><h4>Soruyu yazan</h4><div class="wh">${esc(e.writer)}</div><p>${e.q}</p><ul>${e.opts.map((o, i) => `<li class="${i === e.key ? "k" : ""}"><i>${L[i]}</i><span>${o}</span></li>`).join("")}</ul></div><div><h4>Cevabı görmeden çözen</h4><div class="wh">${esc(e.solver)}</div><p>${e.q}</p><ul>${e.opts.map((o, i) => `<li class="${e.verdicts[i] ? "k" : ""}"><i>${L[i]}</i><span>${o}</span>${e.verdicts[i] ? I.tick : I.x}</li>`).join("")}</ul></div><span class="stamp">Aynı cevap</span></div>`,
}
const wave = MOTIF[0]().join("")
function journey(S) {
  const t = S.totals, s = STN[S.at], num = { read: [t.pages, "sayfa"], map: [t.topics, "konu"], find: [t.chunks, "not parçası"], write: [t.made, "soru"], check: [t.passed, "soru geçti"], blind: [t.verified, "soru doğrulandı"] }
  const [a, b] = S.ex ? TELL[s.k](S.ex, t) : ["Havuza ilk hesap sorusu girince burada örneğiyle görünür.", ""]
  const cut = [["#1F3A5F", t.verified, "doğrulandı"], ["#D49A2A", t.passed - t.verified, "kör doğrulamada elendi"], ["#D0553A", t.made - t.passed, "kod kontrolünde elendi"]]
  return `<div class="way"><svg class="motif" viewBox="0 0 250 330" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${wave}</svg>
    <div class="rail" style="--at:${S.at}" role="tablist" aria-label="Duraklar">${STN.map((x, i) => `<button class="stn${i === S.at ? " on" : i < S.at ? " past" : ""}" role="tab" aria-selected="${i === S.at}" data-at="${i}"><span class="nd">${x.icon}</span><b>${x.name}</b><small class="num">${fmt(num[x.k][0])} ${num[x.k][1]}</small></button>`).join("")}</div>
    <div class="stage"><div class="tell"><h2>${s.title}</h2><p>${a}</p>${b ? `<p class="q">${esc(b)}</p>` : ""}<div class="mv"><button class="arr" data-at="${S.at - 1}" aria-label="Önceki durak" ${S.at ? "" : "disabled"}>${I.back}</button><button class="arr y" data-at="${S.at + 1}" aria-label="Sonraki durak" ${S.at < STN.length - 1 ? "" : "disabled"}>${I.open}</button></div></div>
      <div class="pic${s.k === "write" ? " free" : ""}">${S.ex ? PIC[s.k](S.ex) : ""}</div></div></div>
    <div class="sift"><h2>Yazılan ${fmt(t.made)} sorudan kaçı kaldı?</h2><div class="bar" aria-hidden="true">${cut.map(([c, n]) => `<i style="--n:${n};--c:${c}"></i>`).join("")}</div><div class="lb">${cut.map(([c, n, l]) => `<span><b class="num"><i class="dt" style="--c:${c}"></i>${fmt(n)}</b>${l}</span>`).join("")}</div></div>`
}

// ---------------------------------------------------------------- karne
const dots = (ok, n, cls = "no") => `<span class="dots" aria-hidden="true">${row(n, (i) => `<i class="${i < ok ? "" : cls}"></i>`)}</span>`
const line = (name, sub, ok, n, cls) => `<div class="dr"><span>${esc(name)}${sub ? `<small>${sub}</small>` : ""}</span>${dots(ok, n, cls)}<b class="num">${ok}/${n}</b></div>`
const env = `<svg viewBox="0 0 26 20" aria-hidden="true"><path d="M1.5 1.5h23v17h-23z"/><path d="M1.5 2.5L13 11 24.5 2.5" fill="none"/></svg>`
const HITS = [["#1F3A5F", "ilk sırada"], ["#5A79A8", "ilk 3'te"], ["#9FB4D6", "ilk 5'te"], ["#EAE3D3", "bulunamadı"]]
const SUBJ = {
  search: { name: "Arama", ask: "Doğru sayfa bulunuyor mu?", val: (m) => { const r = m.groups[0].rows[0]; return [r.at5, m.groups[0].n] },
    say: (m, S) => { const g = m.groups.find((x) => x.key === S.group) || m.groups[0], miss = (t) => g.n - g.rows.find((r) => r.tech === t).at5, a = miss("vektör"), b = miss("BM25")
      return `${g.key === "en" ? "Burada soru Türkçe, not İngilizce. " : ""}Kelimeye bakan arama ${g.n} sorunun ${b ? `${b} tanesinde doğru sayfayı kaçırdı` : "hepsinde doğru sayfayı buldu"}. Anlama bakan arama ${a ? `yalnızca ${a} tanesinde kaçırdı` : b ? "hepsinde buldu" : "da öyle"}.` },
    fig: (m, S) => { const g = m.groups.find((x) => x.key === S.group) || m.groups[0]
      return `<div class="chips">${m.groups.map((x) => `<button class="${x === g ? "on" : ""}" data-group="${x.key}" aria-pressed="${x === g}">${x.name}<span class="num">${x.n}</span></button>`).join("")}</div><div class="fig">${g.rows.map((r, k) => { const c = [r.at1, r.at3 - r.at1, r.at5 - r.at3, g.n - r.at5]
        return `<div class="ln2${k ? "" : " win"}"><div class="c"><span>${r.name}<small>${r.tech}</small></span><b class="num">%${Math.round(100 * r.at5 / g.n)}<em>${r.at5}/${g.n}</em></b></div><div class="tix" style="--g:${g.n > 80 ? 1 : 3}px" role="img" aria-label="${c.map((n, i) => `${n} ${HITS[i][1]}`).join(", ")}">${c.map((n, i) => `<i style="--c:${HITS[i][0]}"></i>`.repeat(n)).join("")}</div></div>` }).join("")}<div class="key">${HITS.map(([c, l]) => `<span><i style="--c:${c}"></i>${l}</span>`).join("")}</div></div>` },
    foot: (m) => `Her çizgi bir soru. ${m.groups[0].n} soru, 3 ders notu.` },
  source: { name: "Kaynağın etkisi", ask: "Nota dayanmak ne kazandırıyor?", val: (m) => [m.rows[1].notla, m.rows[1].n],
    say: () => "Aynı 30 konu üç kez soruldu. Yanlış sayfa verilen modelin soruları kendi içinde çoğunlukla doğru, ama istenen konunun notuyla tutmuyor.",
    fig: (m, S) => `<div class="chips"><button class="${S.by === "notla" ? "on" : ""}" data-by="notla">Notla tutuyor mu?</button><button class="${S.by === "bilgiyle" ? "on" : ""}" data-by="bilgiyle">Genel bilgiye göre doğru mu?</button></div><div class="fig"><div class="kay">${m.rows.map((r) => `<div><div class="n num">${r[S.by]}<em>/${r.n}</em></div><p>${r.name}<small>${r.sub}</small></p><div class="pp6" aria-hidden="true">${row(r.n, (i) => `<i class="${i < r[S.by] ? "y" : ""}"></i>`)}</div></div>`).join("")}</div></div>`,
    foot: () => "Her kâğıt bir soru. 6 nottan 5'er konu, soruları aynı model yazdı." },
  trap: { name: "Hata yakalama", ask: "Bozuk soru fark ediliyor mu?", val: (m) => m.sum,
    say: (m) => `Doğrulanmış sorulara bilerek ince hatalar konuldu. Sistem ${m.sum[1]} bozuk sorunun ${m.sum[0]} tanesini geri çevirdi.`,
    fig: (m) => `<div class="fig">${m.rows.map((r) => line(r.name, r.sub, r.ok, r.n)).join("")}${m.good ? line("Sağlam sorular", "Yanlışlıkla elenen olmamalı", m.good[0], m.good[1]) : ""}${m.plain.length ? `<div class="sep">Kaba hatalarda, modele göre</div>${m.plain.map((r) => line(r.name, "", r.ok, r.n)).join("")}` : ""}<div class="key"><span><i class="d" style="--c:#2FA56F"></i>doğru karar</span><span><i class="o"></i>yanlış karar</span></div></div>`,
    foot: () => "Kaba hatalar: yanlış anahtar, iki doğru şık, notta olmayan bilgi, ters çevrilmiş doğru / yanlış." },
  calc: { name: "Hesap kontrolü", ask: "Yanlış hesap yakalanıyor mu?", val: (m) => m.sum,
    say: () => "Hesap sorularında sonucu model değil program yeniden hesaplıyor.",
    fig: (m) => `<div class="fig few">${m.rows.map((r) => line(r.name, r.sub, r.ok, r.n)).join("")}<div class="key"><span><i class="d" style="--c:#2FA56F"></i>doğru karar</span><span><i class="o"></i>yanlış karar</span></div></div>`,
    foot: (m) => `${m.n} hesap sorusunun her birine ayrı ayrı hata eklendi.` },
  level: { name: "Zorluk", ask: "İstenen zorlukta soru geliyor mu?", val: (m) => [m.rows.reduce((a, r) => a + r.ok, 0), m.rows.reduce((a, r) => a + r.n, 0)],
    say: (m) => { const [e, , h] = m.rows
      return `Geliştirirken hiç denenmemiş ${m.docs} nottan kolay, orta ve zor sınav istendi. Kolayda ${e.ok === e.n ? "hepsi" : `${e.ok} soru`} tuttu, zorda ise ${h.n} sorunun yalnızca ${h.ok} tanesi. Sistemin en zayıf yanı bu.` },
    fig: (m) => `<div class="fig few">${m.rows.map((r) => line(r.name, r.sub, r.ok, r.n)).join("")}<div class="key"><span><i class="d" style="--c:#2FA56F"></i>istenen zorlukta</span><span><i class="o"></i>daha kolay</span></div></div>`,
    foot: (m) => `Soruları, ne istendiğini bilmeyen ayrı bir model okudu. Orta sınavda orta ve üstü, zor sınavda zora yakın olan da sayıldı. Yanlış cevaplı soru ${m.wrong ? `${m.wrong} tane` : "çıkmadı"}.` },
  bloom: { name: "Bilişsel düzey", ask: "Her soru nota dayanıyor mu?", val: (m) => { const n = m.rows.reduce((a, r) => a + r.n, 0); return [n - m.unfounded, n] },
    say: (m) => `Aynı bölümlerden önce yalnızca bilgi, sonra yalnızca uygulama sorusu istendi. İkisinde de notta dayanağı olmayan soru ${m.unfounded || "çıkmadı"}${m.unfounded ? " tane" : ""}.`,
    fig: (m) => `<div class="fig few">${m.rows.map((r) => line(r.name, r.none ? `${r.none} bölümden soru çıkmadı` : "Her bölümden soru çıktı", r.ok, r.n)).join("")}<div class="key"><span><i class="d" style="--c:#2FA56F"></i>doğrulandı</span><span><i class="o"></i>elendi</span></div></div>`,
    foot: (m) => `${m.units} bölüm. Uygulanacak kuralı olmayan bölümde model soru uydurmadı, boş bıraktı.` },
  batch: { name: "Toplu üretim", ask: "Tek istekte kalite düşüyor mu?", val: (m) => { const r = m.rows[m.rows.length - 1]; return [r.ok, r.n] },
    say: () => "12 bölümün sorusunu ayrı ayrı istemek 12 istek harcıyor. Hepsi tek istekte yazdırılınca kalite aynı kaldı.",
    fig: (m) => `<div class="fig">${m.rows.map((r) => `<div class="dr" style="--w:268px"><span style="display:grid;grid-template-columns:minmax(0,1fr);gap:8px"><span>${esc(r.name)}<small>${r.calls} istek</small></span><span class="env">${env.repeat(r.calls)}</span></span>${dots(r.ok, r.n, "w")}<b class="num">${r.ok}/${r.n}</b></div>`).join("")}<div class="key"><span><i class="d" style="--c:#2FA56F"></i>doğrulandı</span><span><i class="d" style="--c:#C9C1AF"></i>doğrulanamadı</span></div></div>`,
    foot: () => "İngilizce slayttan Türkçe soru, aynı kontroller." },
  human: { name: "İnsan değerlendirmesi", ask: "Okuyan kişi de onaylıyor mu?", val: (m) => m.n ? [m.ok, m.n] : null,
    say: (m) => m.n ? `İnceleme sayfasında ${m.n} soru okundu${m.ok === m.n ? ", hepsi onaylandı" : `, ${m.n - m.ok} tanesi reddedildi`}.` : "Henüz karar yok. İnceleme sayfasında verdiğin kararlar burada birikir.",
    fig: (m) => m.n ? `<div class="fig"><div style="margin-bottom:20px">${m.rows.map((r) => line(r.name, "", r.ok, r.n)).join("")}${m.reasons.length ? `<div class="key">Red nedenleri: ${m.reasons.map(([a, n]) => `${esc(a)} (${n})`).join(", ")}</div>` : ""}</div><div class="ql" style="--e:82px" tabindex="0" aria-label="Okunan sorular">${m.list.map((r) => `<div><span>${r.q}</span><small title="${esc(r.doc)}">${esc(r.doc)}</small><b style="font-weight:600;color:var(${r.ok ? "--ok" : "--bad"})">${r.ok ? "onaylandı" : "reddedildi"}</b></div>`).join("")}</div></div>` : `<div class="fig"></div>`,
    foot: (m) => m.n && m.n < 30 ? "Sayı az; kesin bir oran için daha çok soru okunmalı." : "" },
  pupil: { name: "Öğrenci sonuçları", ask: "Hangi sorularda yanılınıyor?", val: (m) => m.n ? [`%${Math.round(100 * m.rate)}`] : null,
    say: (m) => m.n ? "Çok kişinin yanlış yaptığı bir soru, cevap anahtarı hatasının işareti olabilir. En düşük oranlılar üstte." : "Henüz çözülmüş sınav yok.",
    fig: (m) => m.n ? `<div class="fig"><div class="big"><div><b class="num">${fmt(m.n)}</b><span>cevaplanan soru</span></div><div><b class="num">%${Math.round(100 * m.rate)}</b><span>ortalama doğru</span></div><div><b class="num">${m.reported}</b><span>bildirilen soru</span></div></div><div class="ql" tabindex="0" aria-label="En düşük doğru oranlı sorular">${m.low.map((r) => `<div><span>${r.q}</span><small title="${esc(r.doc)}">${esc(r.doc)}</small><b class="num">${r.ok}/${r.n}</b></div>`).join("")}</div></div>` : `<div class="fig"></div>`,
    foot: () => "Her kişinin bir soruyu yalnızca ilk görüşü sayılır; boşlar girmez." },
}
function card(S) {
  const keys = Object.keys(SUBJ).filter((k) => S.marks[k]), k = keys.includes(S.sub) ? S.sub : keys[0]
  if (!k) return `<div class="none">Henüz ölçüm yok.</div>`
  const s = SUBJ[k], m = S.marks[k]
  return `<div class="krn"><div class="l"><h2>Sistemin karnesi</h2><div class="rowz" role="tablist" aria-orientation="vertical">${keys.map((x) => { const v = SUBJ[x].val(S.marks[x])
    return `<button class="mk${x === k ? " on" : ""}" role="tab" aria-selected="${x === k}" data-sub="${x}"><span><b>${SUBJ[x].name}</b><small>${SUBJ[x].ask}</small></span><span class="v num">${v ? `${v[0]}${v.length > 1 ? `<em>/${v[1]}</em>` : ""}` : "–"}</span></button>` }).join("")}</div></div>
    <div class="r" role="tabpanel"><h3>${s.ask}</h3><p class="sy">${s.say(m, S)}</p>${s.fig(m, S)}<div class="ft">${s.foot(m)}</div></div></div>`
}

// ---------------------------------------------------------------- çizim
function render(root, go) {
  const S = root._s, focus = root.getRootNode().activeElement?.dataset || {}
  root.classList.toggle("go", !!go)
  root.innerHTML = `<div class="tabs"><div class="t" role="tablist">${[["how", "Nasıl çalışıyor"], ["good", "Ne kadar iyi"]].map(([k, t]) => `<button role="tab" aria-selected="${S.tab === k}" class="${S.tab === k ? "on" : ""}" data-tab="${k}">${t}</button>`).join("")}</div></div>${S.tab === "how" ? journey(S) : card(S)}`
  const back = "at" in focus ? `.stn[data-at="${S.at}"]` : "sub" in focus ? `[data-sub="${focus.sub}"]` : "tab" in focus ? `[data-tab="${focus.tab}"]` : "group" in focus ? `[data-group="${focus.group}"]` : "by" in focus ? `[data-by="${focus.by}"]` : ""
  if (back) root.querySelector(back)?.focus({ preventScroll: true })
}
export default function (component) {
  const { data, parentElement } = component, root = parentElement.querySelector(".rp")
  if (!root || !data || root._tok === data.tok) return
  const o = root._s || {}
  root._s = { ...data, tab: o.tab || "how", at: o.at || 0, sub: o.sub || "search", group: o.group || "all", by: o.by || "notla" }
  root._tok = data.tok
  render(root, true)
  const go = (patch, anim) => { Object.assign(root._s, patch); render(root, anim) }
  root.onclick = (ev) => { const t = ev.target.closest("button"); if (!t || t.disabled) return
    const D = t.dataset
    if ("tab" in D) go({ tab: D.tab }, true)
    if ("at" in D) go({ at: +D.at }, true)
    if ("sub" in D) go({ sub: D.sub }, true)
    if ("group" in D) go({ group: D.group })
    if ("by" in D) go({ by: D.by }) }
  root.onkeydown = (ev) => { const S = root._s, d = { ArrowRight: 1, ArrowLeft: -1 }[ev.key]
    if (!d || S.tab !== "how" || !ev.target.closest?.(".way")) return
    const at = S.at + d; if (at >= 0 && at < STN.length) { ev.preventDefault(); go({ at }, true) } }
}
"""

_VIEW = Component("nr_report", html=_HTML, css=kit.CSS + _CSS, js=kit.JS + _JS)


def view(key: str, data: dict) -> None:
    """Ekranı çizer. data: tok, totals {pages, vision, topics, chunks, made, passed, verified}, ex (örnek sorunun durakları ya
    da None), marks {ölçüm: verisi} (verisi olmayan ölçüm listede görünmez)."""
    _VIEW(key=key, data=data)
