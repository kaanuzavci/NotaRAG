"""Bilgi Kartları'nın başlangıç ve bitiş ekranı (Streamlit özel bileşeni, CCv2; sayfa src/ui/pages/cards.py, oturumun kendisi
flashcards.py, ortak parçalar kit.py).

  Kart kutusu (box) : bir kartotek çekmecesi. Her not bir ayraç, ders ders dizili; basınca ayraç kalkar, o notun kartları
                      seçilir (hiçbiri seçili değilse hepsi). Çekmecenin etiketinde çekilecek deste. Altta önümüzdeki iki
                      hafta: hangi gün kaç kartın tekrarı geliyor (FSRS).
  Oturum sonu (end) : çalışılan deste, çalışıldığı sırayla masaya yay gibi serilir (köşesinde bildim / bilemedim). Karta
                      basınca altta çizgili bir fiş olarak açılır: soru, cevap, yazdığın, nottaki cümle. Yanında kartların
                      ne zaman geri geleceği ve konular.
Tetik (setTriggerValue "act", JSON): {"do": "start", "docs", "n", "write", "only"} | {"do": "resume"} |
{"do": "docs"} | {"do": "bad" | "again" | "box"} | {"do": "src", "id", "at"}.
"""

from __future__ import annotations

from src.ui import kit
from src.ui.shelf import Component

_CSS = """
:host { display: block; }
.cx { position: relative; container-type: inline-size; color: #1E2433; font-family: 'Instrument Sans', sans-serif; --a: #2C3E68; --a2: #18223F;
  --ink: #1E2433; --sub: #5B6070; --mute: #7D8290; --line: #E7E0D1; --soft: #F1ECE2; --navy: #1F3A5F; --ok: #1F8A5B; --red: #C23B26; --brass: #C9A24B; }
.hd { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin: 10px 6px 24px; min-height: 48px; }
.hd h1 { position: relative; isolation: isolate; font: 600 1.95rem/1.2 'Fraunces', serif; letter-spacing: -.015em; white-space: nowrap; }
.hd h1::after { content: ""; position: absolute; z-index: -1; left: -3px; right: -3px; bottom: 1px; height: 13px; border-radius: 3px 8px 4px 7px; background: #F4C84B; opacity: .6; transform: rotate(-.6deg); }
.back1 { display: inline-flex; align-items: center; gap: 12px; height: 48px; padding: 0 18px 0 8px; border-radius: 999px; background: #ECE6DA; font-size: .9rem; font-weight: 600; } .back1:hover { background: #E1D9C9; }
.back1 i { width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; background: #F4C84B; color: #3A2B05; } .back1 small { font-weight: 500; font-size: .84rem; color: var(--sub); }
.cx > .chips { margin: -4px 0 22px 6px; }

/* ---- kart kutusu ---- */
.two { display: grid; grid-template-columns: minmax(0, 1.42fr) minmax(0, 1fr); gap: 52px; }
.bx { position: relative; display: flex; flex-direction: column; min-height: 500px; filter: drop-shadow(0 34px 30px rgba(30, 36, 51, .26)); }
/* çekmecenin içi: arka duvar + iki yan. Sıralar arkaya doğru daralır, öndeki sıra arkadakini örter */
.in { position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: flex-end; padding: 26px 26px 0; border-radius: 20px 20px 0 0;
  background: linear-gradient(90deg, rgba(0, 0, 0, .34), transparent 7% 93%, rgba(0, 0, 0, .34)), linear-gradient(#10172B, #1B2544); }
.in.sc { max-height: 420px; overflow-y: auto; justify-content: flex-start; scrollbar-width: thin; scrollbar-color: rgba(255, 255, 255, .3) transparent; }
.rw { position: relative; isolation: isolate; flex: none; height: var(--h); display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 9px; margin: 0 calc(var(--d) * 4px); z-index: var(--z); padding: 0 8px; }
.rw::before { content: ""; position: absolute; left: 0; right: 0; z-index: 2; top: 31px; height: 74px; border-radius: 7px 7px 0 0; background: linear-gradient(#F3ECDC, #D9CFB9); box-shadow: 0 -3px 7px -2px rgba(0, 0, 0, .38), inset 0 1px 0 #FFFDF6; }
.tb { position: relative; height: 52px; padding: 0 13px 20px 14px; z-index: 1; display: flex; align-items: center; gap: 7px; min-width: 0; border-radius: 10px 10px 0 0; font-size: .84rem; font-weight: 600; color: #575040;
  background: linear-gradient(#DCD3C0, #CFC5B0 60%); box-shadow: 0 -2px 5px -2px rgba(0, 0, 0, .35), inset 0 1px 0 rgba(255, 255, 255, .55); transition: transform .26s cubic-bezier(.2, .9, .3, 1.35), background .15s; }
.tb.on { color: var(--c); background: linear-gradient(var(--p), var(--q) 60%); } .tb.up { transform: translateY(-9px); } .tb:hover { transform: translateY(-5px); } .tb.up:hover { transform: translateY(-12px); }
.tb span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .tb b { font-weight: 700; font-size: .78rem; opacity: .78; } .tb.no { opacity: .72; } .tb:focus-visible { outline-color: #F4C84B; outline-offset: -3px; }
.rw i.e { height: 0; }
.enter .rw { animation: rise .5s cubic-bezier(.2, .85, .25, 1.1) both; animation-delay: calc(var(--k) * 45ms); } @keyframes rise { from { transform: translateY(46px); opacity: 0; } }
/* çekmecenin ön yüzü: keten doku, pirinç etiketlik ve kulp */
.fr { position: relative; z-index: 90; height: 150px; flex: none; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; border-radius: 8px 8px 20px 20px; margin: 0 -7px;
  background: repeating-linear-gradient(0deg, rgba(255, 255, 255, .028) 0 1px, transparent 1px 3px), repeating-linear-gradient(90deg, rgba(0, 0, 0, .05) 0 1px, transparent 1px 3px), linear-gradient(170deg, #3B4F80, var(--a) 45%, #1D294B);
  box-shadow: inset 0 2px 0 rgba(255, 255, 255, .22), inset 0 -10px 22px -10px rgba(0, 0, 0, .5), 0 -9px 16px -6px rgba(0, 0, 0, .5); }
.pl { position: relative; display: flex; align-items: center; gap: 16px; min-width: 292px; height: 92px; padding: 0 30px; background: #FFFBF0; border-radius: 5px; justify-content: center;
  box-shadow: 0 0 0 5px #D8B566, 0 0 0 6.5px #8E6C22, inset 0 2px 6px rgba(60, 40, 10, .28), 0 9px 12px -2px rgba(0, 0, 0, .45); }
.pl::before, .pl::after { content: ""; position: absolute; top: 50%; width: 7px; height: 7px; margin-top: -3.5px; border-radius: 50%; background: radial-gradient(circle at 35% 30%, #FBE9B5, #8E6C22); } .pl::before { left: 8px; } .pl::after { right: 8px; }
.pl > b { font: 600 3.5rem/1 'Fraunces', serif; letter-spacing: -.04em; } .pl div { font-size: .9rem; line-height: 1.4; color: var(--sub); } .pl div b { display: block; font-size: 1rem; color: var(--ink); }
.pull { width: 92px; height: 20px; border-radius: 4px 4px 46px 46px; background: linear-gradient(#F0D390, #B78E3A 55%, #7E5E1C); box-shadow: 0 7px 8px -3px rgba(0, 0, 0, .5), inset 0 1px 0 rgba(255, 255, 255, .6); }
.pop .pl > b { animation: pop .28s ease-out; } @keyframes pop { 40% { transform: scale(1.09); } }
.opts .hint { min-height: 1.5em; } .opts .spr + .hint { margin-top: 14px; min-height: 3em; } .opts .spr .on, .sw[aria-checked="true"] i { background: var(--a); }

/* ---- önümüzdeki iki hafta: her gün bir deste ---- */
.cal { margin: 54px 6px 0; } .cal .ch { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 8px 24px; margin-bottom: 8px; } .cal h2, .nx h2, .tpx h2 { font: 600 1.3rem/1.2 'Fraunces', serif; letter-spacing: -.01em; }
.cal .sl { margin: 0; }
.dys { display: grid; grid-template-columns: repeat(14, minmax(0, 1fr)); align-items: end; border-bottom: 9px solid; border-image: linear-gradient(#D9CDB4, #C5B594) 1; padding: 0 6px; }
.dy { height: 158px; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; font-size: .9rem; } .dy > b { margin-bottom: 7px; font-weight: 650; } .dy.z > b { font-weight: 500; color: #B5AE9E; margin-bottom: 9px; }
.dls { display: grid; grid-template-columns: repeat(14, minmax(0, 1fr)); padding: 9px 6px 0; text-align: center; font-size: .8rem; color: var(--sub); } .dls .t { font-weight: 700; color: var(--ink); } .dls span { white-space: nowrap; }
/* kart destesi, yandan: kart kenarları + en üstte yatık kart yüzü */
.stk { position: relative; width: 52px; display: flex; flex-direction: column; align-items: center; } .stk u { display: block; width: 46px; height: 7px; border-radius: 2px; background: linear-gradient(#FFFEFA, #E9E1CF); box-shadow: 0 1px 0 #BDB198, 0 0 0 .5px rgba(30, 36, 51, .12); transform: translateX(var(--x)); }
.stk u:first-child { width: 42px; height: 13px; margin-bottom: -2px; border-radius: 3px; background: linear-gradient(120deg, var(--p), var(--q)); box-shadow: 0 0 0 .8px rgba(30, 36, 51, .16); transform: translateX(var(--x)) skewX(-24deg); }
.enter .stk u { animation: drop .4s cubic-bezier(.3, .9, .4, 1) both; animation-delay: calc(var(--k) * 26ms + 180ms); } @keyframes drop { from { opacity: 0; translate: 0 -26px; } }
.zero { padding: 40px 20px; text-align: center; color: var(--sub); line-height: 1.55; }

/* ---- oturum sonu: masaya serilen deste ---- */
.eh { position: relative; display: grid; grid-template-columns: 292px minmax(0, 1fr); gap: 30px; align-items: center; height: 322px; padding: 0 44px 0 42px; border-radius: 26px; color: #FFFDF8; overflow: hidden;
  background: radial-gradient(120% 150% at 72% 0%, #41568A 0%, var(--a) 42%, var(--a2) 100%); box-shadow: 0 34px 50px -36px rgba(30, 36, 51, .85); }
.eh .motif { position: absolute; inset: 0; width: 100%; height: 100%; fill: none; stroke: #FFFFFF; stroke-width: 1.2; opacity: .07; }
.sc1 { position: relative; } .sc1 b.p { display: block; font: 600 5.9rem/.95 'Fraunces', serif; letter-spacing: -.05em; } .sc1 b.p small { font-size: .5em; letter-spacing: 0; margin-right: 3px; opacity: .8; vertical-align: .32em; }
.sc1 h1 { font: 600 1.28rem/1.3 'Fraunces', serif; margin-top: 14px; } .sc1 p { margin-top: 9px; font-size: .9rem; line-height: 1.5; color: #C6CEE0; }
.rib { --cw: 104px; --ch: 148px; position: relative; height: 230px; } .rib.two2 { --cw: 76px; --ch: 104px; } .rc { position: absolute; left: var(--l); top: var(--t); width: var(--cw); height: var(--ch); border-radius: 11px; padding: 11px 0 0 10px; display: flex; flex-direction: column; align-items: flex-start; justify-content: flex-start; background: linear-gradient(150deg, #FFFDF6, var(--q)); color: var(--c); text-align: left;
  box-shadow: 0 0 0 1px rgba(20, 28, 52, .16), -5px 6px 12px -5px rgba(8, 12, 28, .55); rotate: var(--r); transform-origin: 50% 130%; transition: translate .22s cubic-bezier(.2, .9, .3, 1.3); }
.rc::after { content: ""; position: absolute; inset: 7px; border-radius: 6px; border: 1.3px solid currentColor; opacity: .2; } .rc svg.i { width: 17px; height: 17px; stroke-width: 3.2; display: block; } .rc .no { display: block; margin-top: 5px; width: 17px; text-align: center; font-size: .72rem; font-weight: 700; opacity: .75; }
.rc .mid { position: absolute; left: 0; right: 0; top: 52px; display: grid; place-items: center; opacity: .5; } .rc .mid svg.i { width: 40px; height: 40px; stroke-width: 2.2; }
.two2 .rc { padding: 9px 0 0 5px; border-radius: 8px; border-left: 3px solid var(--c); } .two2 .rc::after, .two2 .rc .mid { display: none; } .two2 .rc svg.i { width: 12px; height: 12px; } .two2 .rc .no { width: 12px; font-size: .62rem; }
.rc:hover { translate: 0 -12px; } .rc.on { translate: 0 -24px; box-shadow: 0 0 0 3px #F4C84B, -5px 10px 16px -5px rgba(8, 12, 28, .6); } .rc:focus-visible { outline-color: #F4C84B; }
.two2 .rc.on { translate: 0 -9px; }
.enter .rc { animation: deal .55s cubic-bezier(.2, .85, .25, 1) both; animation-delay: calc(var(--k) * var(--s)); } @keyframes deal { from { opacity: 0; left: 0; rotate: -14deg; } }
.dn { display: grid; grid-template-columns: minmax(0, 1.42fr) minmax(0, 1fr); gap: 40px; margin-top: 34px; height: 560px; }
/* çizgili fiş: üstte kırmızı çizgi, altta mavi satırlar (gerçek bir kartotek kartı) */
.fis { position: relative; display: grid; grid-template-rows: 66px minmax(0, 1fr) 64px; min-height: 0; border-radius: 10px; background: #FFFEFA; box-shadow: 0 30px 46px -36px rgba(30, 36, 51, .7), 0 1px 3px rgba(30, 36, 51, .12); }
.fis::before, .fis::after { content: ""; position: absolute; z-index: -1; inset: 0; border-radius: 10px; background: #F1EADB; box-shadow: 0 1px 3px rgba(30, 36, 51, .14); transform: rotate(.8deg) translate(4px, 6px); } .fis::after { transform: rotate(-.7deg) translate(-3px, 9px); background: #F7F2E6; }
.dn > div { min-width: 0; min-height: 0; } .fw { position: relative; isolation: isolate; display: grid; }
.fh { display: flex; align-items: center; justify-content: space-between; gap: 14px; margin: 0 30px; border-bottom: 2px solid #D98673; } .st1 { display: inline-flex; align-items: center; gap: 9px; font-weight: 650; color: var(--c); } .st1 svg.i { width: 19px; height: 19px; stroke-width: 3; } .st1 small { font-weight: 500; font-size: .85rem; color: var(--sub); }
.fb { overflow-y: auto; padding: 20px 30px 14px; scrollbar-width: thin; scrollbar-color: #D8CDB8 transparent; background: repeating-linear-gradient(transparent 0 35px, #E3EAF2 35px 36px) 0 15px local; }
.fq { font: 600 1.22rem/36px 'Fraunces', serif; } .fq p { margin: 0; } .fq .nr-stmts > div { display: grid; grid-template-columns: 2.1rem 1fr; } .fq .nr-fig img { max-width: 100%; max-height: 180px; }
.nr-frac { display: inline-flex; flex-direction: column; vertical-align: middle; text-align: center; font-size: .82em; line-height: 1.08; margin: 0 .14em; } .nr-frac > span:first-child { border-bottom: 1px solid currentColor; padding: 0 .15em; } .fb sub { font-size: .72em; line-height: 0; vertical-align: -.25em; }
.rwz { display: grid; grid-template-columns: 116px minmax(0, 1fr); line-height: 36px; font-size: 1rem; } .rwz.f { margin-top: 36px; } .rwz > small { font-size: .86rem; color: var(--sub); } .rwz b { font: 600 1.12rem/36px 'Fraunces', serif; } .rwz mark { background: linear-gradient(transparent 20%, rgba(244, 200, 75, .6) 20% 82%, transparent 82%); color: inherit; padding: 0 4px; margin-left: -4px; -webkit-box-decoration-break: clone; box-decoration-break: clone; } .rwz q { quotes: none; }
.ff { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 0 30px; } .ff .btn { border-radius: 999px; background: #FFFEFA; } .ff div { display: flex; gap: 9px; } .arr { width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; background: #F1ECE2; } .arr:hover { background: #E5DDCD; } .arr[disabled] { opacity: .35; pointer-events: none; }
.turn .fis { animation: lay .28s cubic-bezier(.2, .8, .2, 1); } @keyframes lay { from { opacity: .2; transform: translateY(-14px) rotate(-.8deg); } }
.nx { display: grid; grid-template-rows: auto auto minmax(0, 1fr) auto; } .bck { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); align-items: end; border-bottom: 9px solid; border-image: linear-gradient(#D9CDB4, #C5B594) 1; margin-top: 4px; } .bck .dy { height: 134px; }
.bcl { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); padding-top: 8px; font-size: .82rem; font-weight: 600; text-align: center; color: var(--sub); }
.tpx { min-height: 0; overflow: hidden; margin-top: 26px; } .tpx h2 { margin-bottom: 6px; } .tr1 { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 16px; height: 36px; border-bottom: 1px dotted #CFC5B0; font-size: .92rem; font-weight: 550; } .tr1 > span:first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mks { display: flex; gap: 4px; } .mks i { width: 12px; height: 16px; border-radius: 3px; background: var(--c); } .mks .num { font-size: .86rem; font-weight: 650; }
.go2 { display: grid; gap: 10px; } .go2 div { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; } .go2 .btn { height: 46px; border-radius: 999px; background: #ECE6DA; border: 0; font-size: .9rem; } .go2 .btn:hover { background: #E1D9C9; }
@container (max-width: 1000px) { .two { gap: 40px; } .in { padding: 24px 14px 0; } .rw { gap: 0 6px; padding: 0 6px; } .tb { padding-left: 10px; padding-right: 9px; font-size: .79rem; gap: 5px; } }
@container (max-width: 820px) {
  .two, .dn { grid-template-columns: minmax(0, 1fr); gap: 38px; height: auto; } .dys, .dls { grid-template-columns: repeat(7, minmax(0, 1fr)); } .dys > :nth-child(n+8), .dls > :nth-child(n+8) { display: none; }
  .eh { grid-template-columns: minmax(0, 1fr); height: auto; padding: 30px 28px 10px; gap: 18px; } .fis { min-height: 460px; } .tpx { margin-bottom: 26px; }
}
@container (max-width: 520px) { .rw { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 6px; } .hd { flex-wrap: wrap; } .in { padding: 22px 12px 0; } .nums { gap: 24px; } .rwz { grid-template-columns: minmax(0, 1fr); } .pl { min-width: 0; } .sc1 b.p { font-size: 4.6rem; } .rib { --cw: 84px; --ch: 122px; height: 200px; } .rib.two2 { --cw: 60px; height: 236px; } .two2 .rc .no, .two2 .rc svg.i { display: none; } .fh, .fb, .ff { margin-left: 0; margin-right: 0; padding-left: 20px; padding-right: 20px; } }
"""

_HTML = '<div class="cx" role="region" aria-label="Bilgi kartları"></div>'

_JS = r"""
const WD = ["Paz", "Pzt", "Sal", "Çar", "Per", "Cum", "Cmt"], sumBy = (xs, f) => xs.reduce((a, x) => a + f(x), 0)
const KIND = { good: ["#1F7A52", "#D5EADD", I.tick, "Bildin"], bad: ["#B4402A", "#F8D9D0", I.x, "Bilemedin"], skip: ["#7A7364", "#E6DFD0", svg('<path d="M5 12h14"/>'), "Atladın"] }
const pen = I.edit, note = svg('<path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/><path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/>'), again = svg('<path d="M3 12a9 9 0 1 0 3-6.700L3 8"/><path d="M3 3v5h5"/>')
// yandan görünen deste: n kart → en çok 14 kenar (çok kartta bir kenar birkaç kart); hafif kayık dizilir
function stack(n, unit, [p, q], at) {
  const k = n ? Math.max(1, Math.round(n / unit)) : 0
  return `<div class="stk" style="--p:${p};--q:${q}">${Array.from({ length: k }, (_, i) => `<u style="--x:${rnd(Math.sin((at + 2) * 12.9 + i * 4.7) * 2.6)}px;--k:${k - i + at}"></u>`).join("")}</div>`
}

// ---------------------------------------------------------------- kart kutusu
const counts = (S, d) => S.write ? d.typed : d.cards            // [tekrar zamanı, yeni, sırası gelmedi]
const chosen = (S) => S.sel.length ? S.docs.filter((d) => S.sel.includes(d.id)) : S.docs
function deck(S) {  // çekilecek deste: önce daha önce görülenler (zamanı gelen; anahtar kapalıysa sırası gelmeyenler de), sonra yeniler
  const ds = chosen(S), [due, fresh, later] = [0, 1, 2].map((i) => sumBy(ds, (d) => counts(S, d)[i])), old = due + (S.only ? 0 : later), a = Math.min(S.n, old)
  return { old: a, fresh: Math.min(S.n - a, fresh), all: old + fresh }
}
function drawer(S) {
  const rows = []
  for (const g of S.groups) { const ds = S.docs.filter((d) => d.group === g.key); for (let i = 0; i < ds.length; i += S.per) rows.push(ds.slice(i, i + S.per)) }
  while (rows.length < 5) rows.unshift([])
  const R = rows.length, h = Math.max(36, Math.min(46, Math.floor(374 / R)))
  S.long = R * h > 400
  return rows.map((r, k) => `<div class="rw" style="--h:${h}px;--d:${Math.min(R - 1 - k, 9)};--z:${k + 1};--k:${k}">${Array.from({ length: S.per }, (_, i) => { const d = r[i]
    if (!d) return '<i class="e"></i>'
    const [p, q, c] = S.pal[S.groups.findIndex((g) => g.key === d.group) % S.pal.length], v = counts(S, d), n = v[0] + v[1] + (S.only ? 0 : v[2]), up = S.sel.includes(d.id)
    const tip = S.tips.push(`<b>${esc(d.name)}</b><br>${[[v[0], "tekrar zamanı"], [v[1], "yeni"], [v[2], "sırası gelmedi"]].filter(([x]) => x).map(([x, l]) => `${x} ${l}`).join("<br>") || (S.write ? "yazılabilen kart yok" : "kart yok")}`) - 1
    return `<button class="tb${up || !S.sel.length ? " on" : ""}${up ? " up" : ""}${n ? "" : " no"}" style="--p:${p};--q:${q};--c:${c}" data-doc="${esc(d.id)}" aria-pressed="${up}" data-tip="${tip}" data-small><span>${esc(d.name)}</span><b class="num">${n}</b></button>` }).join("")}</div>`).join("")
}
function calendar(S) {
  const ds = chosen(S), days = Array.from({ length: 14 }, (_, i) => sumBy(ds, (d) => d.soon[i])), more = sumBy(ds, (d) => d.soon[14]), unit = Math.max(1, Math.max(...days) / 14), now = new Date()
  const lab = (i) => { const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + i); return i === 0 ? "Bugün" : i === 1 ? "Yarın" : `${WD[d.getDay()]} ${d.getDate()}` }
  const st = [[sumBy(ds, (d) => d.cards[1]), "#A9B7CC", "hiç görmediğin"], [more, "#CFC7B6", "iki haftadan sonra"], [sumBy(ds, (d) => d.known), "#1F8A5B", "ustalaştığın"]]
  return `<section class="cal"><div class="ch"><h2>Tekrarı gelecek kartlar</h2><div class="sl">${st.filter(([n]) => n).map(([n, c, l]) => `<span><i class="dt" style="--c:${c}"></i><b class="num">${fmt(n)}</b> ${l}</span>`).join("")}</div></div>
    ${days.some(Boolean) || more ? `<div class="dys">${days.map((n, i) => `<div class="dy${n ? "" : " z"}">${n ? `<b class="num">${n}</b>${stack(n, unit, i ? ["#DCE6F3", "#BDCFE4"] : ["#FBE08C", "#F0BF38"], i)}` : "<b>·</b>"}</div>`).join("")}</div><div class="dls">${days.map((_, i) => `<span class="${i ? "" : "t"}">${lab(i)}</span>`).join("")}</div>`
      : '<div class="zero">Çalıştığın kartlar burada güne göre sıraya girer.</div>'}</section>`
}
function box(S) {
  const D = deck(S), got = D.old + D.fresh, same = (g) => S.sel.length && S.sel.length === S.docs.filter((d) => d.group === g.key).length && S.docs.every((d) => S.sel.includes(d.id) === (d.group === g.key))
  const hint = !got ? S.only ? "Bugün sırası gelen kart yok. Anahtarı kapatırsan öbür kartlar da gelir." : S.write ? "Bu notlarda cevabı yazılabilen kart yok." : "Bu notlarda kart yok." : got < S.n ? `Bu seçimde ${got} kart var.` : ""
  const pick = (k, v, on, label) => `<button class="${on ? "on" : ""}" data-set="${k}" data-v="${v}" aria-pressed="${on}">${label}</button>`
  const H = S.half
  return `<div class="hd"><h1>Bilgi Kartları</h1>${H ? `<button class="back1" data-resume title="Yarım kalan desteye dön"><i>${I.cards}</i>Yarım kalan desten<small class="num">${H.left} kart kaldı</small></button>` : ""}</div>
    ${S.docs.length ? "" : `<div class="two"><div class="bx"><div class="in">${drawer(S)}</div><div class="fr"><div class="pl"><b class="num">0</b><div><b>kart</b>kutun daha boş</div></div><i class="pull"></i></div></div><div class="opts"><div><h3>Henüz kartın yok</h3><p class="hint">Ders notunu ekleyince doğrulanan sorular burada karta dönüşür.</p></div><button class="go1" data-docs>${I.plus}Not ekle</button></div></div>`}
    ${S.docs.length ? full(S, D, got, hint, pick, same) : ""}<div class="tip" role="status"></div>`
}
function full(S, D, got, hint, pick, same) {
  const rows = drawer(S)
  return `${S.groups.length > 1 ? `<div class="chips"><button class="${S.sel.length ? "" : "on"}" data-group="">Bütün notlar</button>${S.groups.map((g, i) => `<button class="${same(g) ? "on" : ""}" data-group="${esc(g.key)}"><i class="dt" style="--c:${S.pal[i % S.pal.length][3]}"></i>${esc(g.name)}</button>`).join("")}</div>` : ""}
    <div class="two"><div class="bx"><div class="in${S.long ? " sc" : ""}">${rows}</div><div class="fr"><div class="pl"><b class="num">${got}</b><div><b>kart</b>${got ? [D.old ? `${D.old} tekrar` : "", D.fresh ? `${D.fresh} yeni` : ""].filter(Boolean).join(", ") : "çekilecek kart yok"}</div></div><i class="pull"></i></div></div>
      <div class="opts"><div><h3>Kaç kart?</h3><div class="nums" role="group">${S.decks.map((k) => pick("n", k, S.n === k, k).replace('class="', 'class="num ')).join("")}</div></div>
        <div><h3>Nasıl cevaplayacaksın?</h3><div class="spr" role="group">${pick("write", "", !S.write, `${I.cards}Kartı çevir`)}${pick("write", "1", S.write, `${pen}Yazarak`)}</div><p class="hint">${S.write ? "Cevabını yazarsın, birimini tablodan seçersin. Cevabı sayı ya da terim olan kartlar gelir." : "Cevabı aklından söylersin, sonra kartı çevirip bakarsın."}</p></div>
        <button class="sw" role="switch" aria-checked="${S.only}" data-set="only" data-v="${S.only ? "" : "1"}"><i></i><span>Yalnızca zamanı gelenler ve yeniler</span></button>
        <p class="hint">${hint}</p>
        <button class="go1" data-start ${got && !S.busy ? "" : "disabled"}>${S.busy ? '<span class="busy"></span>Hazırlanıyor…' : `${I.cards}Kartlara başla`}</button></div></div>
    ${calendar(S)}`
}

// ---------------------------------------------------------------- oturum sonu
const gapText = (d) => d <= 0 ? "Bugün yine" : d === 1 ? "Yarın" : d < 30 ? `${d} gün sonra` : d < 365 ? `${Math.round(d / 30)} ay sonra` : "1 yıl sonra"
// fişte ileri / geri sırası: önce bilemediklerin, sonra atladıkların, sonra bildiklerin
const order = (S) => ["bad", "skip", "good"].flatMap((r) => S.items.map((x, i) => x.r === r ? i : -1).filter((i) => i >= 0))
function ribbon(S) {
  const N = S.items.length, two = N > 26, half = two ? Math.ceil(N / 2) : N  // kalabalık deste iki sıraya serilir
  return S.items.map((x, i) => { const row = i < half ? 0 : 1, n = row ? N - half : half, k = row ? i - half : i, t = n === 1 ? .5 : k / (n - 1), u = 2 * t - 1, [c, q, ic] = KIND[x.r]
    return `<button class="rc${i === S.at ? " on" : ""}" style="--l:calc((100% - var(--cw)) * ${rnd(t * 100) / 100});--t:${rnd((two ? 6 + row * 112 : 40) + (two ? 12 : 26) * u * u)}px;--r:${rnd(u * (two ? 4 : 8))}deg;--q:${q};--c:${c};--k:${i};--s:${rnd(Math.min(40, 700 / N))}ms" data-at="${i}" aria-label="${i + 1}. kart, ${KIND[x.r][3]}">${ic}<span class="no num">${i + 1}</span><span class="mid">${ic}</span></button>` }).join("")
}
function slip(S) {
  const x = S.items[S.at], [c, , ic, word] = KIND[x.r], ks = order(S), at = ks.indexOf(S.at), same = ks.filter((i) => S.items[i].r === x.r)
  const V = { good: "", near: "neredeyse", bad: "" }
  return `<div class="fw"><article class="fis" aria-live="polite"><div class="fh"><span class="st1" style="--c:${c}">${ic}${word}<small class="num">${same.indexOf(S.at) + 1} / ${same.length}</small></span><small style="font-size:.85rem;color:var(--sub)">${esc(x.where)}</small></div>
    <div class="fb"><div class="fq">${x.q}</div><div class="rwz f"><small>Cevap</small><div><b><mark>${x.ans}</mark></b></div></div>
      ${x.typed ? `<div class="rwz"><small>Yazdığın</small><div><b style="color:${x.typed.v === "good" ? KIND.good[0] : x.typed.v === "near" ? "#86600A" : KIND.bad[0]}">${esc(x.typed.a)}${x.typed.u ? ` ${esc(x.typed.u)}` : ""}</b></div></div>` : ""}
      ${x.ev.length ? `<div class="rwz"><small>Notunda</small><div>${x.ev.map((e) => `<q>${e}</q>`).join("<br>")}</div></div>` : ""}</div>
    <div class="ff">${x.ev.length || x.pl ? `<button class="btn" data-src="${esc(x.id)}">${note}Notta aç</button>` : "<span></span>"}<div><button class="arr" data-step="-1" aria-label="Önceki kart" ${at > 0 ? "" : "disabled"}>${I.back}</button><button class="arr" data-step="1" aria-label="Sonraki kart" ${at < ks.length - 1 ? "" : "disabled"}>${I.open}</button></div></div></article></div>`
}
function nextUp(S) {
  const by = new Map(); S.items.filter((x) => x.r !== "skip").forEach((x) => { const k = gapText(x.gap), a = by.get(k) || [x.gap, 0]; a[1]++; by.set(k, a) })
  const cols = [...by].sort((a, b) => a[1][0] - b[1][0]), cut = cols.slice(0, 4); if (cols.length > 4) cut[3] = ["Daha sonra", [999, sumBy(cols.slice(3), (x) => x[1][1])]]
  const unit = Math.max(1, Math.max(1, ...cut.map((x) => x[1][1])) / 11)
  const tp = new Map(); S.items.filter((x) => x.r !== "skip").forEach((x) => { const a = tp.get(x.topic) || []; a.push(x.r); tp.set(x.topic, a) })
  const bad = (a) => a.filter((r) => r === "bad").length, rows = [...tp].sort((a, b) => bad(b[1]) - bad(a[1]) || b[1].length - a[1].length).slice(0, 4), nb = S.items.filter((x) => x.r === "bad").length
  return `<div class="nx"><h2>Ne zaman geri gelecekler?</h2>${cut.length ? `<div><div class="bck">${cut.map(([, [g, n]], i) => `<div class="dy"><b class="num">${n}</b>${stack(n, unit, g <= 0 ? ["#F8D9D0", "#E9A898"] : ["#D5EADD", "#A6D1B8"], i)}</div>`).join("")}</div><div class="bcl">${cut.map(([l]) => `<span>${l}</span>`).join("")}</div></div>` : '<div class="zero">Bu destede değerlendirdiğin kart yok.</div>'}
    <div class="tpx">${rows.length ? `<h2>${rows.every(([, a]) => bad(a)) ? "Zorlandığın konular" : "Konular"}</h2>${rows.map(([t, a]) => `<div class="tr1"><span title="${esc(t)}">${esc(t)}</span><span class="mks" aria-label="${a.length - bad(a)} bildin, ${bad(a)} bilemedin">${a.length > 10 ? `<b class="num">${a.length - bad(a)}/${a.length}</b>` : [...a].sort().reverse().map((r) => `<i style="--c:${r === "good" ? "#2FA56F" : "#D0553A"}"></i>`).join("")}</span></div>`).join("")}` : ""}</div>
    <div class="go2">${nb ? `<button class="go1" data-do="bad">${again}Bilemediğin ${nb} kartı yeniden çalış</button><div><button class="btn" data-do="again">Aynı deste</button><button class="btn" data-do="box">Kart kutusu</button></div>` : `<button class="go1" data-do="box">${I.cards}Yeni deste çek</button><div style="grid-template-columns:1fr"><button class="btn" data-do="again">Aynı desteyi yeniden çalış</button></div>`}</div></div>`
}
function end(S) {
  const c = (r) => S.items.filter((x) => x.r === r).length, g = c("good"), b = c("bad"), s = c("skip"), n = g + b, wr = S.items.filter((x) => x.typed), wok = wr.filter((x) => x.typed.v === "good").length
  const line = !n ? "Kartların hepsini atladın" : !b ? `${n === 1 ? "Tek kartı" : `${n} kartın hepsini`} bildin` : !g ? `${n} kartın hepsi yine gelecek` : `${n} kartın ${g} tanesini bildin`
  return `<div class="eh">${motif({ cover: 0 })}<div class="sc1"><b class="p num">${n ? `<small>%</small>${Math.round(100 * g / n)}` : "–"}</b><h1>${line}</h1><p>${[`${S.mins} dakika`, S.best > 1 ? `üst üste en çok ${S.best}` : "", s && n ? `${s} atlanan` : ""].filter(Boolean).join(", ")}${wr.length ? `<br>${wr.length} cevap yazdın, ${wok} doğru` : ""}</p></div>
      <div class="rib${S.items.length > 26 ? " two2" : ""}">${ribbon(S)}</div></div><div class="dn">${slip(S)}${nextUp(S)}</div>`
}

// ---------------------------------------------------------------- çizim
function render(root, how) {
  const S = root._s; S.tips = []
  const at = root.getRootNode().activeElement?.dataset || {}
  root.classList.toggle("enter", how === "enter"); root.classList.toggle("turn", how === "turn"); root.classList.toggle("pop", how === "pop")
  root.innerHTML = S.view === "end" ? end(S) : box(S)
  const back = "doc" in at ? `[data-doc="${CSS.escape(at.doc)}"]` : "set" in at ? `[data-set="${at.set}"]${at.set === "only" ? "" : `[data-v="${at.v}"]`}` : "group" in at ? `[data-group="${CSS.escape(at.group)}"]` : "at" in at ? `[data-at="${at.at}"]` : "step" in at ? `[data-step="${at.step}"]` : ""
  if (back) root.querySelector(back)?.focus({ preventScroll: true })
}
export default function (component) {
  const { data, parentElement, setTriggerValue } = component, root = parentElement.querySelector(".cx")
  if (!root || !data) return
  if (root._s && root._tok === data.tok) { root._s.fire = setTriggerValue; return }
  const old = root._s && root._s.view === data.view ? root._s : null, P = data.pick || {}
  root._s = data.view === "end" ? { ...data, at: data.at ?? order(data)[0] ?? 0 }
    : { ...data, sel: (old ? old.sel : P.docs || []).filter((d) => data.docs.some((x) => x.id === d)), n: old ? old.n : P.n || 20, write: old ? old.write : !!P.write, only: old ? old.only : P.only ?? true }
  const S0 = root._s
  S0.fire = setTriggerValue; S0.busy = false; root._tok = data.tok
  const fit = () => { const w = root.clientWidth, per = w && w <= 520 ? 2 : 3, ch = per !== root._s.per; root._s.per = per; return ch }
  fit(); render(root, old ? "" : "enter")
  if (root._ro) root._ro.disconnect()
  root._ro = new ResizeObserver(() => { if (fit() && root._s.view === "box") render(root) }); root._ro.observe(root)
  tipper(root, (k) => root._s.tips[k])
  const send = (o) => { const S = root._s; S.busy = true; S.fire("act", JSON.stringify({ ...o, k: String(Date.now()) })); setTimeout(() => { S.busy = false }, 5000) }
  const step = (d) => { const S = root._s, ks = order(S), i = ks[ks.indexOf(S.at) + d]; if (i != null) { S.at = i; render(root, "turn") } }
  root.onclick = (ev) => { const S = root._s, t = ev.target.closest("button"); if (!t || S.busy || t.disabled) return
    const D = t.dataset
    if ("doc" in D) { S.sel = S.sel.includes(D.doc) ? S.sel.filter((x) => x !== D.doc) : [...S.sel, D.doc]; if (S.sel.length === S.docs.length) S.sel = []; return render(root, "pop") }
    if ("group" in D) { S.sel = D.group ? S.docs.filter((d) => d.group === D.group).map((d) => d.id) : []; return render(root, "pop") }
    if ("set" in D) { S[D.set] = D.set === "n" ? +D.v : !!D.v; return render(root, "pop") }
    if ("start" in D) { send({ do: "start", docs: S.sel, n: S.n, write: S.write, only: S.only }); return render(root) }
    if ("docs" in D) return send({ do: "docs" })
    if ("resume" in D) return send({ do: "resume" })
    if ("at" in D) { S.at = +D.at; return render(root, "turn") }
    if ("step" in D) return step(+D.step)
    if ("src" in D) return send({ do: "src", id: D.src, at: S.at })
    if ("do" in D) return send({ do: D.do }) }
  root.onkeydown = (ev) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[ev.key]; if (d && root._s.view === "end") { ev.preventDefault(); step(d) } }
}
"""

_VIEW = Component("nr_cards", html=_HTML, css=kit.CSS + _CSS, js=kit.JS + _JS)


def view(key: str, data: dict) -> str | None:
    """Ekranı çizer; tıklanan eylemin JSON'u ya da None. data: tok, view ("box" | "end"), pal (grup renkleri).
    box: groups [{key, name}], docs [{id, name, group, cards, typed: [tekrar, yeni, sırası gelmedi], soon: 14 gün + sonrası,
    known}], decks, pick {docs, n, write, only}, half {left} | None. end: items [{id, r, q, ans, ev, where, pl, topic, gap,
    typed}], mins, best, at (açık kart)."""
    res = _VIEW(key=key, data=data, on_act_change=lambda: None)
    return getattr(res, "act", None) or None
