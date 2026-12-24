"""Derslerim ve profil ekranlarının ortak parçaları.

Aynı görsel dil iki yerde ayrı yazılmasın: düğmeler, sekmeler (altı fosforlu kalemle çizili), konu satırı (halka + ad),
grafik kutusu, ipucu, halka çizimi, kapak desenleri ve tarih yazıları. Kullananlar: courseview, brain, cardsview, todayview, historyview, examview, guide.
Kapsayıcı öğe şu değişkenleri tanımlar: --ink --sub --mute --line --soft --navy; grafik çizgisinin rengi --b.
"""

CSS = """
* { box-sizing: border-box; }
button { font: inherit; color: inherit; cursor: pointer; border: 0; background: none; padding: 0; text-align: left; }
button:focus-visible, input:focus-visible, select:focus-visible { outline: 2px solid var(--navy); outline-offset: 2px; }
h1, h2, h3, p { margin: 0; }
svg.i { width: 16px; height: 16px; flex: none; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.num { font-variant-numeric: tabular-nums; }
.btn { display: inline-flex; align-items: center; justify-content: center; gap: 7px; height: 38px; padding: 0 15px; border-radius: 11px;
  font-size: .88rem; font-weight: 600; border: 1px solid var(--line); background: #FFFFFF; white-space: nowrap; transition: border-color .15s, background .15s; }
.btn:hover { border-color: #CFC6B4; background: #FFFDF8; }
.btn.pri { background: var(--navy); border-color: var(--navy); color: #FFFFFF; } .btn.pri:hover { background: #18304F; }
.btn.sm { height: 30px; padding: 0 11px; font-size: .78rem; border-radius: 9px; }
.btn.ghost { border-color: transparent; background: transparent; color: var(--sub); } .btn.ghost:hover { background: var(--soft); }
.btn.red { color: #A93A23; }
.btn[disabled] { opacity: .45; cursor: default; pointer-events: none; }
.empty { padding: 34px 20px; text-align: center; color: var(--mute); font-size: .92rem; line-height: 1.5; }
.back { display: inline-flex; align-items: center; gap: 6px; font-size: .88rem; font-weight: 600; color: var(--sub); margin-bottom: 8px; border-radius: 6px; } .back:hover { color: var(--ink); }
.dt { width: 9px; height: 9px; border-radius: 50%; background: var(--c); flex: none; display: inline-block; }
@keyframes draw { from { stroke-dashoffset: 1; } to { stroke-dashoffset: 0; } }
/* sekmeler, süzgeç, konu satırı */
.gb { white-space: nowrap; display: inline-flex; align-items: center; gap: 7px; height: 38px; padding: 0 16px; border-radius: 999px; font-size: .86rem; font-weight: 600; color: #FFFDF8; background: rgba(255, 255, 255, .14); transition: background .15s; }
.gb:hover { background: rgba(255, 255, 255, .25); } .hero button:focus-visible { outline-color: #F4C84B; }
.tabs { display: flex; align-items: flex-end; justify-content: space-between; gap: 20px; margin: 38px 6px 22px; }
.tabs .t { display: flex; gap: 30px; } .tabs .t button { position: relative; font: 600 1.5rem/1.2 'Fraunces', serif; letter-spacing: -.015em; color: #8B8779; padding-bottom: 9px; }
.tabs .t button:hover { color: var(--ink); } .tabs .t button.on { color: var(--ink); }
.tabs .t button.on::after { content: ""; position: absolute; left: -3px; right: -3px; bottom: 5px; height: 11px; border-radius: 3px 8px 4px 7px; background: #F4C84B; opacity: .6; z-index: -1; transform: rotate(-.6deg); }
.tabs .t { isolation: isolate; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 2px 14px; }
.chips button { display: inline-flex; align-items: center; gap: 8px; height: 34px; padding: 0 14px; border-radius: 999px; font-size: .85rem; font-weight: 550; color: var(--sub); } .chips button:hover { background: #ECE6DA; }
.chips button.on { background: var(--ink); color: #FFFDF8; } .chips .num { opacity: .75; }
.topics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 2px 34px; }
.tpc { display: grid; grid-template-columns: 48px minmax(0, 1fr) 36px; align-items: center; gap: 15px; width: 100%; min-height: 72px; padding: 9px 12px; border-radius: 20px; transition: background .15s; }
.tpc:hover { background: #FFFDF8; box-shadow: 0 14px 28px -22px rgba(30, 36, 51, .5); }
.tpc .o { position: relative; width: 48px; height: 48px; display: grid; place-items: center; } .tpc .o svg { position: absolute; inset: 0; transform: rotate(-90deg); } .tpc .o b { font-size: .84rem; font-weight: 650; }
.tpc .n { display: block; font-size: .97rem; font-weight: 600; line-height: 1.3; } .tpc small { display: block; margin-top: 2px; font-size: .8rem; color: var(--sub); }
.tpc .go { width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; color: #A49E8F; transition: background .15s, color .15s; } .tpc:hover .go { background: var(--navy); color: #FFFFFF; } .go svg { width: 15px; height: 15px; }
.more { display: flex; justify-content: center; margin-top: 18px; }
.none { padding: 48px 20px; text-align: center; color: var(--sub); font-size: .95rem; }
/* seçim ekranı parçaları (Derslerim hazırlık ekranı, kart kutusu): sayı, hap düğme, anahtar, başlat; --a: vurgu rengi */
.opts { display: flex; flex-direction: column; justify-content: space-between; gap: 24px; padding: 4px 0; }
.opts h3 { font-size: .95rem; font-weight: 650; margin-bottom: 13px; } .opts .hint { font-size: .86rem; line-height: 1.5; color: var(--sub); }
.nums { display: flex; gap: 34px; } .nums button { position: relative; isolation: isolate; font: 600 2.5rem/1.1 'Fraunces', serif; letter-spacing: -.02em; color: #A49E8F; padding: 0 3px; } .nums button:hover { color: var(--ink); } .nums .on { color: var(--ink); }
.nums .on::after { content: ""; position: absolute; left: -5px; right: -5px; bottom: 5px; height: 15px; border-radius: 3px 9px 4px 8px; background: #F4C84B; opacity: .65; z-index: -1; transform: rotate(-1deg); }
.spr { display: flex; flex-wrap: wrap; gap: 10px; } .spr button { display: flex; align-items: center; gap: 11px; height: 46px; padding: 0 18px 0 14px; border-radius: 999px; background: #ECE6DA; font-size: .9rem; font-weight: 600; } .spr button:not(.on):hover { background: #E1D9C9; }
.spr span { display: flex; align-items: flex-end; gap: 3px; height: 18px; } .spr u { width: 5px; border-radius: 2px; background: currentColor; opacity: .75; } .spr .on { background: var(--a); color: #FFFDF8; }
.sw { display: flex; align-items: center; gap: 12px; font-size: .93rem; font-weight: 550; } .sw i { width: 46px; height: 27px; border-radius: 99px; background: #D5CCBA; position: relative; transition: background .15s; } .sw i::after { content: ""; position: absolute; left: 3px; top: 3px; width: 21px; height: 21px; border-radius: 50%; background: #FFFFFF; box-shadow: 0 1px 3px rgba(0, 0, 0, .25); transition: transform .15s; }
.sw[aria-checked="true"] i { background: var(--a); } .sw[aria-checked="true"] i::after { transform: translateX(19px); }
.go1 { display: flex; align-items: center; justify-content: center; gap: 10px; width: 100%; height: 60px; border-radius: 999px; background: #F4C84B; color: #3A2B05; font-size: 1.05rem; font-weight: 650; transition: background .15s; } .go1:hover { background: #FFD766; } .go1 svg.i { width: 19px; height: 19px; }
.go1[disabled] { background: #ECE6DA; color: var(--sub); pointer-events: none; } .busy { width: 18px; height: 18px; border-radius: 50%; border: 2.5px solid rgba(58, 43, 5, .25); border-top-color: currentColor; animation: turn .8s linear infinite; } @keyframes turn { to { transform: rotate(360deg); } }
/* cevap kâğıdı önizlemesi ve düzey seçimi (Derslerim hazırlık ekranı, Sınav Hazırla) */
.prep { display: grid; grid-template-columns: minmax(0, 1.06fr) minmax(0, 1fr); gap: 54px; min-height: 540px; }
.sheet { position: relative; padding: 26px 30px 24px 58px; background: #FFFFFF; border-radius: 6px; box-shadow: 0 30px 50px -36px rgba(30, 36, 51, .6), 0 1px 3px rgba(30, 36, 51, .1); display: flex; flex-direction: column; gap: 20px; }
.sheet::before { content: ""; position: absolute; left: 18px; top: 26px; bottom: 26px; width: 17px; background: repeating-linear-gradient(#1E2433 0 5px, transparent 5px 18px); }
.sheet::after { content: ""; position: absolute; right: 0; top: 0; border: 17px solid; border-color: #F6F1E7 #F6F1E7 #E4DCCB #E4DCCB; border-radius: 0 0 0 5px; }
.sheet .sh { display: grid; grid-template-columns: minmax(0, auto) minmax(0, auto) auto; padding-right: 26px; border-bottom: 2px solid var(--a); padding-bottom: 13px; gap: 22px; }
.sheet .sh small { display: block; font-size: .74rem; font-weight: 600; color: var(--a); margin-bottom: 3px; } .sheet .sh b { display: block; font: 600 1.08rem/1.25 'Fraunces', serif; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.slots { flex: 1; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(10, minmax(34px, 1fr)); grid-auto-flow: column; column-gap: 34px; }
.sq { display: grid; grid-template-columns: 62px 22px repeat(4, 25px); align-items: center; justify-content: space-between; gap: 4px; }
.sq .wk { font-size: .78rem; font-weight: 650; white-space: nowrap; color: var(--ink); } .sq .no { font-size: .84rem; font-weight: 650; text-align: right; padding-right: 3px; }
.sq i { width: 25px; height: 25px; border-radius: 50%; display: grid; place-items: center; font: 600 .68rem/1 'Instrument Sans', sans-serif; color: var(--a); border: 1.6px solid var(--a); }
.sq.off { opacity: .2; } .sq.off .no { font-weight: 500; } .sq.nw { animation: ink .32s ease-out both; animation-delay: calc(var(--k) * 28ms); } @keyframes ink { from { opacity: .2; transform: translateX(-5px); } }
.lvl { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); } .lvl button { display: flex; flex-direction: column; align-items: center; text-align: center; font-size: .92rem; font-weight: 600; }
.lvl .c { width: 70px; height: 70px; border-radius: 50%; display: flex; align-items: flex-end; justify-content: center; gap: 4px; padding-bottom: 22px; margin-bottom: 9px; background: #ECE6DA; transition: background .15s, transform .25s cubic-bezier(.3, 1.5, .5, 1); } .lvl button:hover .c { transform: scale(1.06); }
.lvl .c u { width: 7px; border-radius: 3px; background: #BDB4A1; } .lvl .c u.f { background: var(--ink); } .lvl small { font-weight: 400; font-size: .8rem; color: var(--sub); margin-top: 1px; }
.lvl .on .c { background: var(--a); } .lvl .on .c u { background: rgba(255, 253, 248, .32); } .lvl .on .c u.f { background: #FFFDF8; }
/* grafik kutusu ve ipucu */
.duo { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 22px; }
.gr { padding: 26px 28px 20px; border-radius: 28px; background: #FFFDF8; box-shadow: 0 24px 46px -38px rgba(30, 36, 51, .55); min-width: 0; }
.gr .gh { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; min-height: 66px; }
.gr h2 { font: 600 1.3rem/1.2 'Fraunces', serif; letter-spacing: -.01em; } .gr .gh p { margin-top: 5px; font-size: .84rem; color: var(--sub); }
.tr { text-align: right; } .tr b { display: inline-flex; align-items: center; gap: 6px; font: 600 1.6rem/1 'Fraunces', serif; } .tr small { display: block; margin-top: 5px; font-size: .78rem; color: var(--sub); }
.tr svg { width: 17px; height: 17px; stroke-width: 3; }
.split { display: flex; gap: 2px; height: 12px; margin-top: 16px; } .split i { background: var(--c); min-width: 3px; } .split i:first-child { border-radius: 6px 0 0 6px; } .split i:last-child { border-radius: 0 6px 6px 0; } .split i:only-child { border-radius: 6px; }
.sl { display: flex; flex-wrap: wrap; gap: 6px 22px; margin: 11px 0 18px; font-size: .86rem; color: var(--sub); } .sl span { display: inline-flex; align-items: center; gap: 7px; } .sl b { color: var(--ink); font-weight: 650; }
.plot { display: block; width: 100%; overflow: visible; } .plot text { font: 500 11.5px 'Instrument Sans', sans-serif; fill: #7D8290; } .plot .v { font-weight: 650; font-size: 13px; fill: #1E2433; }
.plot .hit { fill: transparent; cursor: pointer; outline: none; } .plot .hz { opacity: 0; } .plot g:hover > .hz, .plot g:focus-within > .hz { opacity: 1; }
.enter .plot .ln { stroke-dasharray: 1; animation: draw .9s ease-out both; }
.ph0 { height: 250px; display: grid; place-items: center; text-align: center; color: var(--sub); font-size: .92rem; line-height: 1.55; }
.log { margin-top: 38px; } .log h2 { font: 600 1.3rem/1.2 'Fraunces', serif; margin: 0 6px 12px; }
.lg { display: grid; grid-template-columns: 40px 128px minmax(0, 1fr) 210px 52px; align-items: center; gap: 16px; min-height: 60px; padding: 6px 12px; border-radius: 18px; cursor: default; outline-offset: -2px; } .lg:hover { background: #FFFDF8; }
.lg .k { width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; background: #E3E9F2; color: var(--navy); } .lg .k.c { background: #F6E9C4; color: #6B4A08; }
.lg .d { font-size: .88rem; color: var(--sub); } .lg .w { font-size: .94rem; font-weight: 600; min-width: 0; } .lg .w small { display: block; font-weight: 400; font-size: .8rem; color: var(--sub); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lg .split { margin: 0; height: 9px; } .lg .y { text-align: right; font-weight: 650; }
.tip { position: absolute; z-index: 20; width: 316px; padding: 15px 17px; border-radius: 16px; background: #1E2433; color: #E9E6DE; font-size: .82rem; line-height: 1.45; pointer-events: none; opacity: 0; transform: translateY(5px); transition: opacity .12s, transform .12s; box-shadow: 0 22px 40px -18px rgba(30, 36, 51, .8); }
.tip.s { width: auto; max-width: 316px; padding: 10px 13px; }
.tip.on { opacity: 1; transform: none; } .tip .a { display: flex; align-items: baseline; justify-content: space-between; color: #B7BBC6; } .tip .a b { font: 600 1.35rem/1 'Fraunces', serif; color: #FFFFFF; }
.tip .e { display: flex; flex-wrap: wrap; gap: 3px 13px; margin-top: 8px; } .tip .e span { display: inline-flex; align-items: center; gap: 6px; } .tip h4 { margin: 11px 0 2px; font-size: .74rem; font-weight: 600; color: #B7BBC6; }
.tip ul { margin: 0; padding: 0; list-style: none; } .tip li { display: flex; justify-content: space-between; gap: 12px; color: #FFFFFF; } .tip li span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .tip li em { font-style: normal; color: #B7BBC6; flex: none; }
@container (max-width: 900px) {
  .duo, .topics { grid-template-columns: minmax(0, 1fr); }
  .lg { grid-template-columns: 40px minmax(0, 1fr) 90px 48px; } .lg .d { grid-column: 2; grid-row: 2; margin-top: -10px; } .lg .w small { display: none; }
}
@media (prefers-reduced-motion: reduce) { *, *::after, *::before { transition: none !important; animation: none !important; } }
"""

JS = r"""
const MON = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
const svg = (p) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${p}</svg>`
const I = {
  back: svg('<path d="M15 5l-7 7 7 7"/>'), plus: svg('<path d="M12 5v14M5 12h14"/>'), edit: svg('<path d="M4 20h4L19 9l-4-4L4 16z"/>'),
  quiz: svg('<path d="M9 11l2 2 4-4"/><rect x="4" y="3" width="16" height="18" rx="2"/>'),
  cards: svg('<rect x="3" y="7" width="13" height="14" rx="2"/><path d="M8 3h11a2 2 0 0 1 2 2v12"/>'),
  target: svg('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>'), x: svg('<path d="M6 6l12 12M18 6L6 18"/>'),
  tick: svg('<path d="M5 12.5l4.5 4.5L19 7"/>'), doc: svg('<path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"/>'),
  open: svg('<path d="M9 6l6 6-6 6"/>'), split: svg('<path d="M12 4v16M4 8h5M4 16h5M15 8h5M15 16h5"/>'),
  bulb: svg('<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1.1 2.2h5c.1-1 .5-1.7 1.1-2.2A6 6 0 0 0 12 3z"/>'),
  wand: svg('<path d="M5 19L16 8M14 4v3M19 9h-3M18 4l-2 2"/>'), trash: svg('<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>'),
}
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]))
const fmt = (n) => Number(n || 0).toLocaleString("tr-TR")
const RES = { ok: ["#1F8A5B", "doğru"], bad: ["#D0553A", "yanlış"], blank: ["#C9C1AF", "boş"] }
const rnd = (n) => Math.round(n * 10) / 10
// Kapak deseni: ders başına ayrı çizgi motifi (dalga, halka, pul, tepe, ışın, örgü)
const MOTIF = [
  () => Array.from({ length: 15 }, (_, i) => `<path d="M-10 ${i * 26} q 32 -20 64 0 t 64 0 t 64 0 t 64 0 t 64 0"/>`),
  () => Array.from({ length: 15 }, (_, i) => `<circle cx="225" cy="290" r="${14 + i * 21}"/>`),
  () => Array.from({ length: 10 }, (_, r) => Array.from({ length: 7 }, (_, k) => { const x = k * 46 + (r % 2 ? 23 : 0), y = r * 34 + 26; return [22, 14, 6].map((q) => `<path d="M${x - q} ${y} a ${q} ${q} 0 0 1 ${2 * q} 0"/>`).join("") }).join("")),
  () => Array.from({ length: 13 }, (_, i) => `<path d="M-10 ${70 + i * 23} C 50 ${i * 23 - 10}, 90 ${120 + i * 21}, 150 ${52 + i * 23} S 230 ${i * 24}, 270 ${66 + i * 23}"/>`),
  () => Array.from({ length: 25 }, (_, i) => `<path d="M0 330 L ${rnd(480 * Math.cos(i * Math.PI / 48))} ${rnd(330 - 480 * Math.sin(i * Math.PI / 48))}"/>`),
  () => Array.from({ length: 17 }, (_, i) => `<path d="M${i * 34 - 200} 340 L ${i * 34 + 40} -10"/><path d="M${i * 34 - 90} -10 L ${i * 34 + 150} 340"/>`),
]
const motif = (c) => `<svg class="motif" viewBox="0 0 250 330" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${MOTIF[c.cover % MOTIF.length]().join("")}</svg>`
const ring = (size, w, share, track, col) => { const r = (size - w) / 2, L = 2 * Math.PI * r
  return `<svg width="${size}" height="${size}" aria-hidden="true" fill="none"><circle cx="${size / 2}" cy="${size / 2}" r="${rnd(r)}" stroke="${track}" stroke-width="${w}"/>${share ? `<circle cx="${size / 2}" cy="${size / 2}" r="${rnd(r)}" stroke="${col}" stroke-width="${w}" stroke-linecap="round" stroke-dasharray="${rnd(L * share)} ${rnd(L)}"/>` : ""}</svg>` }
function split(a, keys) {
  return `<div class="split" aria-hidden="true">${keys.filter((k) => a[k]).map((k) => `<i style="flex:${a[k]};--c:${RES[k][0]}"></i>`).join("")}</div>`
}
const dt = (t) => { const d = new Date(t * 1000); return `${d.getDate()} ${MON[d.getMonth()]}` }
const dts = (t) => { const d = new Date(t * 1000); return `${d.getDate()} ${MON[d.getMonth()].slice(0, 3)}` }
const agoText = (t) => { const a = new Date(t * 1000), b = new Date(), n = Math.round((new Date(b.getFullYear(), b.getMonth(), b.getDate()) - new Date(a.getFullYear(), a.getMonth(), a.getDate())) / 864e5); return n < 1 ? "bugün" : n === 1 ? "dün" : `${n} gün önce` }
// Eksendeki tarihler: en çok beş; aynı gün iki kez yazılmaz
const ticks = (rows, room) => { const n = rows.length, k = Math.min(n, Math.max(2, Math.min(5, Math.floor(room / 84)))); const ks = n === 1 ? [0] : [...new Set(Array.from({ length: k }, (_, i) => Math.round(i * (n - 1) / (k - 1))))]; return ks.filter((i, j) => !j || dts(rows[i].t) !== dts(rows[ks[j - 1]].t)) }
const bars = (hs, on) => hs.map((h, i) => `<u class="${on == null || i < on ? "f" : ""}" style="height:${h}px"></u>`).join("")
function numbers(P, all) { return `<div><h3>${P.kind === "cards" ? "Kaç kart?" : "Kaç soru?"}</h3><div class="nums" role="group">${all.map((k) => `<button class="num ${P.n === k ? "on" : ""}" data-set="n" data-v="${k}" aria-pressed="${P.n === k}">${k}</button>`).join("")}</div></div>` }
// ---------------------------------------------------------------- gelişim (c: {progress, weeks, where?}; S: {picked, tips, log})
const noted = (c) => c.weeks.filter((w) => w.notes.length).map((w) => w.week)
const same = (a, b) => a.length > 0 && a.length === b.length && a.every((x) => b.includes(x))
function tally(q, card) {
  const a = { n: q.length, ok: 0, bad: 0, blank: 0, lv: [0, 0, 0], tp: new Map(), wk: new Set() }
  q.forEach(([w, t, r, l]) => { a[r === 1 ? "ok" : r === 2 ? "blank" : "bad"]++; if (!card && l >= 0) a.lv[l]++; if (w) a.wk.add(w)
    if (r === 2) return  // boş bırakılan soru "zorlandığın konu" sayılmaz
    const x = a.tp.get(t) || [0, 0]; x[0]++; if (r === 1) x[1]++; a.tp.set(t, x) })
  a.ans = a.ok + a.bad; a.pct = a.ans ? Math.round(100 * a.ok / a.ans) : null  // boşlar yüzdeye girmez, ayrıca yazılır
  a.half = a.blank * 2 > a.n  // çoğu boş: yarım bırakılmış sınav; çizgiye ve karşılaştırmaya girmez
  return a
}
// S.picked: seçili haftalar (profilde bütün notlar); haftası belli olmayan kayıt yalnızca hepsi seçiliyken sayılır
function history(S, c) {
  const all = same(noted(c), S.picked), keep = ([w]) => S.picked.includes(w) || (!w && all)
  const cut = (rows, card) => rows.map((r) => ({ t: r.t, card, ...tally(r.q.filter(keep), card) })).filter((r) => r.n)
  return { exams: cut(c.progress.exams, false), cards: cut(c.progress.cards, true) }
}
const total = (rows) => rows.reduce((a, r) => ({ n: a.n + r.n, ok: a.ok + r.ok, bad: a.bad + r.bad, blank: a.blank + r.blank }), { n: 0, ok: 0, bad: 0, blank: 0 })
// İlk ve son çalışmaların soru ağırlıklı başarısı (6+ kayıtta 3'er, 4-5'te 2'şer; daha azı bir şey söylemez)
function trend(rows, what) {
  const k = rows.length >= 6 ? 3 : rows.length >= 4 ? 2 : 0
  if (!k) return ""
  const p = (r) => { const a = total(r); return Math.round(100 * a.ok / Math.max(1, a.ok + a.bad)) }, a = p(rows.slice(0, k)), b = p(rows.slice(-k)), d = b - a, near = Math.abs(d) < 5
  return `<div class="tr" title="Soru sayısına göre ağırlıklı ortalama"><b class="num">${near ? "" : svg(d > 0 ? '<path d="M5 19L19 5M9 5h10v10"/>' : '<path d="M5 5l14 14M19 9v10H9"/>').replace('class="i"', `class="i" style="color:${d > 0 ? RES.ok[0] : RES.bad[0]}"`)}${near ? "Aynı düzeyde" : `${d > 0 ? "+" : "−"}${Math.abs(d)} puan`}</b><small>ilk ${k} ${what} %${a}, son ${k} ${what} %${b}</small></div>`
}
function tipHtml(S, c, r) {
  const tp = [...r.tp].map(([k, [n, ok]]) => ({ name: c.progress.topics[k] === "Diğer" ? "Öbür sorular" : c.progress.topics[k], n, ok }))
  const list = (h, xs) => xs.length ? `<h4>${h}</h4><ul>${xs.slice(0, 3).map((x) => `<li><span>${esc(x.name)}</span><em class="num">${x.ok}/${x.n}</em></li>`).join("")}</ul>` : ""
  const e = r.card ? [["ok", "bildin"], ["bad", "bilemedin"]] : [["ok", "doğru"], ["bad", "yanlış"], ["blank", "boş"]], lv = ["kolay", "orta", "zor"].map((x, i) => r.lv[i] ? `${r.lv[i]} ${x}` : "").filter(Boolean)
  return `<div class="a"><span>${dt(r.t)} · ${r.n} ${r.card ? "kart" : "soru"}</span><b class="num">${r.pct == null ? "boş" : `%${r.pct}`}</b></div><div class="e">${e.filter(([k]) => r[k]).map(([k, l]) => `<span><i class="dt" style="--c:${RES[k][0]}"></i>${r[k]} ${l}</span>`).join("")}</div>${lv.length ? `<div class="e" style="margin-top:3px;color:#B7BBC6">${lv.join(", ")}</div>` : ""}
    ${list("Zorlandığın konular", tp.filter((x) => x.ok / x.n < .5).sort((a, b) => a.ok / a.n - b.ok / b.n || b.n - a.n))}${list("İyi olduğun konular", tp.filter((x) => x.ok / x.n >= .8).sort((a, b) => b.n - a.n))}`
}
const tipOf = (S, c, r) => S.tips.push(tipHtml(S, c, r)) - 1
function examPlot(S, c, rows, W) {
  const H = 250, L = 40, R = 40, T = 22, B = 32, n = rows.length, x = (i) => n === 1 ? (L + W - R) / 2 : L + 12 + (W - L - R - 12) * i / (n - 1), y = (p) => T + (H - T - B) * (1 - p / 100), step = n === 1 ? W - L - R : (W - L - R - 12) / (n - 1)
  const full = rows.map((r, i) => [r, i]).filter(([r]) => !r.half), line = full.map(([r, i], k) => `${k ? "L" : "M"}${rnd(x(i))} ${rnd(y(r.pct))}`).join(""), last = full[full.length - 1]
  return `<svg class="plot" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Sınav başarın, ${n} sınav; ayrıntı aşağıdaki listede">${[0, 50, 100].map((p) => `<path d="M${L} ${y(p)}H${W - 6}" stroke="#ECE5D7"/><text x="${L - 10}" y="${y(p) + 4}" text-anchor="end">%${p}</text>`).join("")}
    ${full.length > 1 ? `<path d="${line}L${rnd(x(last[1]))} ${y(0)}L${rnd(x(full[0][1]))} ${y(0)}Z" fill="var(--b)" opacity=".08"/><path class="ln" pathLength="1" d="${line}" fill="none" stroke="var(--b)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>` : ""}
    ${ticks(rows, W).map((i) => `<text x="${rnd(x(i))}" y="${H - 8}" text-anchor="middle">${dts(rows[i].t)}</text>`).join("")}
    ${rows.map((r, i) => `<g><path class="hz" d="M${rnd(x(i))} ${T}V${y(0)}" stroke="#B9B2A3"/>${r.half ? `<circle cx="${rnd(x(i))}" cy="${rnd(y(r.pct))}" r="4" fill="#FFFDF8" stroke="#B9B2A3" stroke-width="1.8"/>` : `<circle cx="${rnd(x(i))}" cy="${rnd(y(r.pct))}" r="${n > 30 ? 4 : 5}" fill="var(--b)" stroke="#FFFDF8" stroke-width="2"/>`}<circle class="hz" cx="${rnd(x(i))}" cy="${rnd(y(r.pct))}" r="8" fill="#F4C84B" stroke="#FFFDF8" stroke-width="2.5"/><rect class="hit" tabindex="0" data-tip="${tipOf(S, c, r)}" data-y="${rnd(y(r.pct))}" aria-label="${dt(r.t)}, yüzde ${r.pct}" x="${rnd(x(i) - Math.max(step, 14) / 2)}" y="0" width="${rnd(Math.max(step, 14))}" height="${H - B}"/></g>`).join("")}
    ${last ? `<text class="v" x="${rnd(x(last[1]) + (last[1] === n - 1 ? 11 : 0))}" y="${rnd(y(last[0].pct) + (last[1] === n - 1 ? 4 : 22))}"${last[1] === n - 1 ? "" : ' text-anchor="middle"'}>%${last[0].pct}</text>` : ""}</svg>`
}
function cardPlot(S, c, rows, W) {
  const H = 250, L = 40, T = 16, B = 32, n = rows.length, max = Math.max(...rows.map((r) => Math.max(r.ok, r.bad))), mid = T + (H - T - B) / 2, half = (H - T - B) / 2 - 2, step = (W - L - 6) / n, bw = Math.min(24, step * .6), h = (v) => half * v / max, x = (i) => L + step * (i + .5)
  const bar = (i, v, up) => { if (!v) return ""; const l = rnd(x(i) - bw / 2), r = rnd(x(i) + bw / 2), a = up ? mid - 1 : mid + 1, e = up ? a - h(v) : a + h(v), q = Math.min(4, h(v)) * (up ? 1 : -1)
    return `<path d="M${l} ${a}V${rnd(e + q)}Q${l} ${rnd(e)} ${rnd(l + 4)} ${rnd(e)}H${rnd(r - 4)}Q${r} ${rnd(e)} ${r} ${rnd(e + q)}V${a}Z" fill="${RES[up ? "ok" : "bad"][0]}"/>` }
  return `<svg class="plot" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Kart çalışman, ${n} gün; ayrıntı aşağıdaki listede"><path d="M${L} ${T}H${W - 6}M${L} ${H - B}H${W - 6}" stroke="#ECE5D7"/><path d="M${L} ${mid}H${W - 6}" stroke="#B9B2A3"/>
    ${[[T, max], [mid, 0], [H - B, max]].map(([y, v]) => `<text x="${L - 10}" y="${y + 4}" text-anchor="end">${v}</text>`).join("")}${ticks(rows, W).map((i) => `<text x="${rnd(x(i))}" y="${H - 8}" text-anchor="middle">${dts(rows[i].t)}</text>`).join("")}
    ${rows.map((r, i) => `<g><rect class="hz" x="${rnd(x(i) - Math.min(step, 44) / 2)}" y="${T - 8}" width="${rnd(Math.min(step, 44))}" height="${H - T - B + 16}" rx="10" fill="#F4EEE1"/>${bar(i, r.ok, true)}${bar(i, r.bad, false)}<rect class="hit" tabindex="0" data-tip="${tipOf(S, c, r)}" data-y="${rnd(mid - h(r.ok))}" aria-label="${dt(r.t)}, ${r.ok} bildin, ${r.bad} bilemedin" x="${rnd(x(i) - step / 2)}" y="0" width="${rnd(step)}" height="${H - B}"/></g>`).join("")}</svg>`
}
function growthView(S, c, width) {
  const h = history(S, c), W = Math.max(280, Math.floor(width < 900 ? width - 58 : (width - 22) / 2 - 57)), drawn = h.exams.filter((r) => r.ans >= 3)
  if (!S.picked.length) return `<div class="none">Yukarıdaki yoldan bir hafta ya da sınav seç.</div>`
  const legend = (a, keys, rows) => `<div class="sl">${rows.some((r) => r.half) ? `<span style="order:9;margin-left:auto" title="Sorularının yarısından çoğu boş; çizgiye ve karşılaştırmaya girmez"><i class="dt" style="background:#FFFDF8;box-shadow:inset 0 0 0 2px #B9B2A3"></i>yarım kalan sınav</span>` : ""}${keys.map(([k, l]) => `<span><i class="dt" style="--c:${RES[k][0]}"></i><b class="num">${fmt(a[k])}</b> ${l}</span>`).join("")}</div>`
  const box = (title, rows, a, keys, unit, tr, plot, empty) => `<section class="gr"><div class="gh"><div><h2>${title}</h2><p>${rows.length ? `${unit}, son çalışma ${agoText(rows[rows.length - 1].t)}` : "Henüz çalışma yok"}</p></div>${tr}</div>${rows.length ? split(a, keys.map((k) => k[0])) + legend(a, keys, rows) : ""}${plot || `<div class="ph0">${empty}</div>`}</section>`
  const ea = total(h.exams), ca = total(h.cards), log = [...h.exams, ...h.cards].sort((a, b) => b.t - a.t), cut = S.log ? log : log.slice(0, 8)
  return `<div class="duo">${box("Sınavlar", h.exams, ea, [["ok", "doğru"], ["bad", "yanlış"], ["blank", "boş"]], `${h.exams.length} sınavda ${fmt(ea.n)} soru`, trend(drawn.filter((r) => !r.half), "sınav"), drawn.length ? examPlot(S, c, drawn, W) : "", h.exams.length ? "Bu haftalardan en az 3 soru<br>cevaplayınca grafiğin çizilir." : "İlk sınavını çözünce<br>başarın burada çizilmeye başlar.")}
    ${box("Kartlar", h.cards, ca, [["ok", "bildin"], ["bad", "bilemedin"]], `${h.cards.length} günde ${fmt(ca.n)} kart`, trend(h.cards, "gün"), h.cards.length ? cardPlot(S, c, h.cards, W) : "", "Kart çalıştığın günler<br>burada görünür.")}</div>
    ${log.length ? `<div class="log"><h2>Çalışma günlüğün</h2>${cut.map((r) => { const ws = [...r.wk].sort((a, b) => a - b), bad = [...r.tp].filter(([, [n, ok]]) => ok / n < .5).sort((a, b) => b[1][0] - b[1][1] - a[1][0] + a[1][1])[0]
      return `<div class="lg" tabindex="0" data-tip="${tipOf(S, c, r)}"><span class="k${r.card ? " c" : ""}">${r.card ? I.cards : I.quiz}</span><span class="d">${dt(r.t)}</span><span class="w">${r.n} ${r.card ? "kart" : "soruluk sınav"}${ws.length ? `, ${c.where ? c.where(ws) : ws.length > 3 ? `${ws.length} hafta` : `${ws.join(", ")}. hafta`}` : ""}${r.half ? "<small>Çoğu boş bırakılmış</small>" : bad ? `<small>Zorlandığın: ${esc(c.progress.topics[bad[0]] === "Diğer" ? "öbür sorular" : c.progress.topics[bad[0]])}</small>` : ""}</span>${split(r, ["ok", "bad", "blank"])}<span class="y num">${r.pct == null ? "boş" : `%${r.pct}`}</span></div>` }).join("")}
      ${log.length > cut.length ? `<div class="more"><button class="gb" style="background:#ECE6DA;color:var(--ink)" data-log>${log.length - cut.length} çalışma daha</button></div>` : ""}</div>` : ""}`
}
// İpucu: [data-tip] taşıyan öğenin üstünde imleç, klavye odağı ya da dokunma aynı koyu kutuyu açar; tips(sıra) → HTML
function tipper(root, tips) {
  const tip = (ev) => {
    const box = root.querySelector(".tip"), t = ev.target.closest?.("[data-tip]")
    if (!box) return
    if (!t) return box.classList.remove("on")
    box.innerHTML = tips(+t.dataset.tip)
    box.classList.toggle("s", "small" in t.dataset)
    const o = box.offsetParent.getBoundingClientRect(), r = t.getBoundingClientRect(), wide = r.width > 400
    const x = (wide ? r.right - 380 : r.left + r.width / 2) - o.left, y = r.top - o.top + (+t.dataset.y || 0), w = box.offsetWidth, h = box.offsetHeight
    let left = wide ? x - w / 2 : x + 20
    if (left + w > o.width) left = wide ? o.width - w : x - w - 20
    box.style.left = `${Math.max(0, left)}px`
    box.style.top = `${wide ? y - h - 8 : Math.max(-20, y - h / 2)}px`
    box.classList.add("on")
  }
  root.onpointerover = root.onfocusin = tip
  root.onpointerleave = () => root.querySelector(".tip")?.classList.remove("on")
}
"""
