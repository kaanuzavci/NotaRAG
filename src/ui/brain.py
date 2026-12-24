"""Profil ve beyin analizi ekranı (Streamlit özel bileşeni, CCv2; sayfa src/ui/pages/profile.py, ortak parçalar src/ui/kit.py).

2026-12-22'de Derslerim'in diliyle yeniden çizildi. Önceki sürüm dört gösterge kutusu + beş panel + iki sekmeydi.
üst bölüm: kişi, üç büyük sayı (sınav başarısı, bildiğin soru, seri + son 14 gün), bugünkü tekrar; sağda noktalardan
beyin: her nokta bir konu, rengi durumu; öğrendikçe beyin aydınlanır. Üstüne gelince aynı notun konuları parlar,
tıklayınca o konudan sınav; alttaki adlar o durumdaki konuları öne çıkarır. Genel bakış: çalışma takvimi (nokta
büyüdükçe çok çalışılmış) + öncelikli konular; düzey halkaları + kart yığınları. Gelişim: Derslerim'deki grafiklerin
aynısı, bütün notlarla (kit.py growthView: sınav çizgisi, kart çubukları, günlük). Notların: solda not listesi (ara,
sırala), sağda notun konuları; iki yan sabit ve aynı boyda, uzun liste içinde kayar. Yan yana bölümler hep aynı
boyda. Durum rengi hiçbir yerde tek başına değil (ad, sayı ya da ipucu yanında). Tetikler (setTriggerValue "act"):
"exam|<belge>", "cards|<belge>", "topics|<JSON [[belge, konu], …]>", "due|", "edit|", "account|", "demo|1" (örnek
öğrencinin verisi, src/demo.py) / "demo|0".
"""

from __future__ import annotations

from src.ui import kit
from src.ui.shelf import Component

_CSS = """
:host { display: block; }
.bx { position: relative; container-type: inline-size; color: #1E2433; font-family: 'Instrument Sans', sans-serif;
  --ink: #1E2433; --sub: #5B6070; --mute: #7D8290; --line: #E7E0D1; --soft: #F1ECE2; --navy: #1F3A5F; --b: #1F3A5F; }

/* ---- üst bölüm: kişi, sayılar ve noktalardan beyin ---- */
.hero { position: relative; border-radius: 30px; color: #FFFDF8; background: linear-gradient(135deg, #24456F, #141F36); overflow: hidden; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 560px); gap: 10px; min-height: 452px; }
.hero > .motif { position: absolute; inset: 0; width: 100%; height: 100%; fill: none; stroke: #FFFFFF; stroke-width: 1.3; opacity: .05; }
.hero button:focus-visible { outline-color: #F4C84B; }
.who { position: relative; z-index: 2; display: flex; flex-direction: column; justify-content: space-between; gap: 26px; padding: 30px 0 32px 34px; min-width: 0; }
.me { display: flex; align-items: center; gap: 20px; } .nr-avatar { flex: none; border-radius: 50%; object-fit: cover; display: inline-grid; place-items: center; font-weight: 700; box-shadow: 0 0 0 4px rgba(255, 253, 248, .16); }
.me h1 { font: 600 2.3rem/1.08 'Fraunces', serif; letter-spacing: -.025em; overflow-wrap: anywhere; } .me p { margin-top: 5px; font-size: .92rem; color: rgba(255, 253, 248, .74); }
.acts { display: flex; flex-wrap: wrap; gap: 8px; } .gb.on { background: #F4C84B; color: #3A2B05; }
.figs { display: flex; flex-wrap: wrap; gap: 20px 36px; } .figs > div { min-width: 0; }
.figs b { display: block; font: 600 3.1rem/1 'Fraunces', serif; letter-spacing: -.035em; } .figs span { display: block; margin-top: 7px; font-size: .9rem; color: rgba(255, 253, 248, .78); }
.beads { display: flex; gap: 4px; margin-top: 10px; } .beads i { width: 7px; height: 7px; border-radius: 50%; background: rgba(255, 253, 248, .2); } .beads i.on { background: #F4C84B; } .beads i:last-child { box-shadow: 0 0 0 2px rgba(255, 253, 248, .5); }
.due { display: inline-flex; align-items: center; gap: 10px; width: fit-content; height: 52px; padding: 0 24px 0 20px; border-radius: 999px; background: #F4C84B; color: #3A2B05; font-size: .98rem; font-weight: 650; transition: background .15s; } .due:hover { background: #FFD766; }
.calm { font-size: .92rem; color: rgba(255, 253, 248, .74); }
.brain { position: relative; z-index: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 18px 26px 22px 0; }
.brain svg { width: 100%; max-height: 372px; overflow: visible; } .brain circle.d { cursor: pointer; transition: opacity .18s; }
.brain .fold { fill: none; stroke: #FFFFFF; stroke-width: 2; stroke-linecap: round; opacity: .1; }
.brain svg.dim circle.d { opacity: .13; } .brain svg.dim circle.d.hi { opacity: 1; } .brain circle.d:hover { stroke: #FFFFFF; stroke-width: 3; }
.enter .brain circle.d { animation: lit .5s ease-out both; animation-delay: calc(var(--k) * 1ms); } @keyframes lit { from { opacity: 0; } }
.keys { display: flex; flex-wrap: wrap; justify-content: center; gap: 4px; margin-top: 8px; } .keys button { display: inline-flex; align-items: center; gap: 8px; height: 32px; padding: 0 13px; border-radius: 999px; font-size: .84rem; color: rgba(255, 253, 248, .86); } .keys button:hover { background: rgba(255, 255, 255, .1); }
.keys button.on { background: rgba(255, 255, 255, .2); color: #FFFFFF; } .keys i { width: 10px; height: 10px; border-radius: 50%; background: var(--c); } .keys i.o { background: transparent; box-shadow: inset 0 0 0 1.6px rgba(255, 253, 248, .55); } .keys b { font-weight: 650; }

/* ---- genel bakış ---- */
.ov { display: grid; grid-template-columns: minmax(0, 1.28fr) minmax(0, 1fr); gap: 22px; } .ov .gr { display: flex; flex-direction: column; } .ov .gh { min-height: 0; margin-bottom: 18px; }
.gh .btn { border-radius: 999px; background: #F1ECE2; border-color: transparent; } .gh .btn:hover { background: #E7E0D1; }
.heat { flex: 1; display: grid; grid-template-columns: 30px repeat(var(--w), minmax(0, 1fr)); grid-template-rows: 18px repeat(7, minmax(26px, 1fr)); align-items: center; justify-items: center; }
.heat .mo, .heat .wd { font-size: .76rem; color: var(--sub); } .heat .mo { grid-row: 1; justify-self: start; white-space: nowrap; } .heat .wd { grid-column: 1; justify-self: start; }
.heat u { display: grid; place-items: center; width: 100%; height: 100%; } .heat u::before { content: ""; width: var(--s); height: var(--s); border-radius: 50%; background: var(--c); transition: transform .15s; } .heat u:hover::before { transform: scale(1.25); } .heat u.now::before { box-shadow: 0 0 0 2.5px #FFFDF8, 0 0 0 4.5px #F4C84B; }
.sums { display: flex; flex-wrap: wrap; gap: 6px 26px; margin-top: 16px; font-size: .88rem; color: var(--sub); } .sums b { color: var(--ink); font-weight: 650; }
.ov .tpc { min-height: 0; flex: 1; padding: 6px 10px; margin: 0 -10px; width: calc(100% + 20px); max-height: 84px; } .ov .tpc:hover { background: #F4EEE1; box-shadow: none; } .ov .tpc .n { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rings { flex: 1; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); align-items: center; padding: 8px 0 14px; } .rings > div { text-align: center; } .rings .o { position: relative; width: 132px; height: 132px; margin: 0 auto 13px; display: grid; place-items: center; } .rings .o svg { position: absolute; inset: 0; transform: rotate(-90deg); }
.rings .o b { font: 600 1.85rem/1 'Fraunces', serif; letter-spacing: -.02em; } .rings strong, .piles strong { display: block; font-size: .98rem; font-weight: 600; } .rings small, .piles small { font-size: .84rem; color: var(--sub); }
.piles { flex: 1; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); align-items: end; padding: 8px 0 14px; text-align: center; } .piles svg { width: 100%; max-width: 128px; overflow: visible; margin-bottom: 8px; } .piles svg text { font: 600 25px 'Fraunces', serif; fill: #1E2433; }

/* ---- notlar ---- */
.nt { display: grid; grid-template-columns: 336px minmax(0, 1fr); gap: 30px; height: 720px; } .nl { display: flex; flex-direction: column; min-height: 0; } .nl .tools { display: flex; flex-direction: column; gap: 12px; margin-bottom: 12px; }
.search { width: 100%; height: 44px; border-radius: 999px; border: 0; background: #ECE6DA; padding: 0 18px; font: inherit; font-size: .92rem; color: var(--ink); } .search:focus { outline: 2px solid var(--navy); background: #FFFFFF; }
.nl .chips { margin: 0; gap: 2px; } .nl .chips button { padding: 0 13px; }
.docs, .tl { flex: 1; min-height: 0; overflow-y: auto; scrollbar-width: thin; scrollbar-color: #D5CCBA transparent; }
.dn { display: grid; grid-template-columns: 44px minmax(0, 1fr); align-items: center; gap: 13px; width: calc(100% - 6px); padding: 9px 14px 9px 10px; border-radius: 18px; } .dn:hover { background: #ECE6DA; } .dn.on { background: #FFFDF8; box-shadow: 0 16px 28px -22px rgba(30, 36, 51, .6); }
.o44 { position: relative; width: 44px; height: 44px; display: grid; place-items: center; } .o44 svg { position: absolute; inset: 0; transform: rotate(-90deg); } .o44 b { font-size: .74rem; font-weight: 650; }
.dn .n { display: block; font-size: .92rem; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .dn small { font-size: .79rem; color: var(--sub); }
.nd { display: flex; flex-direction: column; min-height: 0; padding: 28px 24px 14px 30px; border-radius: 28px; background: #FFFDF8; box-shadow: 0 24px 46px -38px rgba(30, 36, 51, .55); }
.dh { display: flex; align-items: center; gap: 22px; margin-bottom: 22px; } .dh .o { position: relative; width: 92px; height: 92px; flex: none; display: grid; place-items: center; } .dh .o svg { position: absolute; inset: 0; transform: rotate(-90deg); } .dh .o b { font: 600 1.35rem/1 'Fraunces', serif; }
.dh h2 { font: 600 1.7rem/1.15 'Fraunces', serif; letter-spacing: -.02em; overflow-wrap: anywhere; } .dh p { margin-top: 6px; font-size: .88rem; color: var(--sub); } .dh .bt { margin-left: auto; display: flex; gap: 8px; flex: none; } .dh .btn { border-radius: 999px; height: 44px; padding: 0 18px; } .dh .btn:not(.pri) { background: #F1ECE2; border-color: transparent; }
.nd .chips { margin-left: -6px; } .nd .tpc { width: calc(100% - 8px); min-height: 66px; } .nd .tpc:hover { background: #F4EEE1; box-shadow: none; }
.sample { display: flex; align-items: center; justify-content: center; gap: 14px; margin-bottom: 14px; font-size: .92rem; color: #3A2B05; background: #F4C84B; border-radius: 999px; padding: 9px 20px; } .sample button { font-weight: 650; text-decoration: underline; text-underline-offset: 3px; }

@container (max-width: 1000px) {
  .hero { grid-template-columns: minmax(0, 1fr); } .who { padding: 26px 26px 0; } .brain { padding: 0 18px 20px; } .ov { grid-template-columns: minmax(0, 1fr); }
  .nt { grid-template-columns: minmax(0, 1fr); height: auto; } .docs { max-height: 300px; } .tl { max-height: 560px; } .dh { flex-wrap: wrap; } .dh .bt { margin-left: 0; width: 100%; }
}
@container (max-width: 520px) { .rings .o { width: 92px; height: 92px; } .rings .o svg { width: 92px; height: 92px; } .rings .o b { font-size: 1.3rem; } .figs { gap: 18px 30px; } .figs b { font-size: 2.4rem; } .gr { padding: 22px 18px 16px; } .me h1 { font-size: 1.7rem; } .tabs { overflow-x: auto; } .tabs .t { gap: 20px; } .tabs .t button { font-size: 1.2rem; white-space: nowrap; } }
"""

_HTML = '<div class="bx" role="region" aria-label="Beyin analizi"></div>'

_JS = r"""
const WD = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
const HEAT = [["#DED6C6", 6], ["#9FB4D6", 11], ["#7591C0", 15], ["#4A6898", 19], ["#1F3A5F", 24]]  // renk ve boy birlikte büyür
const GLOW = { "öğrenildi": "#4CBF85", "çalışılıyor": "#F0BA3C", "zayıf": "#EF6D50", "başlanmadı": "" }  // lacivert zemindeki tonlar
const NAME = { "öğrenildi": "Öğrenildi", "çalışılıyor": "Çalışılıyor", "zayıf": "Zayıf", "başlanmadı": "Yeni" }
const share = (ok, n) => n ? Math.round(100 * ok / n) : null
const act = (kind, v) => `data-act="${esc(kind + "|" + (typeof v === "string" ? v : JSON.stringify(v)))}"`
const tipOn = (S, html) => `data-small data-tip="${S.tips.push(html) - 1}"`

// ---------------------------------------------------------------- noktalardan beyin: her nokta bir konu
const LOBE = "M70 236C38 190 52 122 110 86C150 42 228 22 300 34C382 40 450 84 476 150C498 206 484 262 440 284C402 296 362 286 330 291C290 300 262 319 226 313C190 312 176 287 150 281C110 283 84 263 70 236Z"
const CEREB = "M338 306C372 292 424 292 452 304C462 326 440 352 398 354C362 356 338 338 338 306Z", STEM = "M286 304C300 330 304 356 312 388L346 384C338 354 336 330 334 300Z"
const FOLDS = ["M112 246C188 252 262 222 336 172", "M292 40C274 92 306 130 284 184", "M150 78C168 118 140 150 168 196", "M394 72C376 112 408 142 388 190", "M210 52C200 88 226 112 212 150", "M470 176C430 186 404 214 398 254", "M86 176C122 168 140 186 150 214", "M352 318C388 312 420 314 446 322"]
function grid(count) {
  const ctx = document.createElement("canvas").getContext("2d"), ps = [LOBE, CEREB, STEM].map((d) => new Path2D(d))
  const fill = (s) => { const out = []; for (let j = 0, y = 26; y < 392; y += s * .866, j++) for (let x = 40 + (j % 2 ? s / 2 : 0); x < 494; x += s) if (ps.some((p) => ctx.isPointInPath(p, x, y))) out.push([x, y]); return out }
  let lo = 8, hi = 60
  for (let k = 0; k < 14; k++) { const m = (lo + hi) / 2; if (fill(m).length >= count) lo = m; else hi = m }
  // aynı notun konuları yan yana düşsün: dikey şeritler, sırayla yukarı ve aşağı
  const s = lo, band = (p) => Math.floor((p[0] - 40) / (s * 3))
  return [s, fill(s).sort((a, b) => band(a) - band(b) || (band(a) % 2 ? b[1] - a[1] : a[1] - b[1]) || a[0] - b[0])]
}
function brainView(S) {
  const all = S.docs.flatMap((d, k) => d.topics.filter((t) => t[0] !== "Diğer").map((t) => ({ d, k, title: t[0], seen: t[2], known: t[3], st: t[4] })))
  if (!all.length) return `<div class="brain"><p class="calm">Not ekledikçe konuların burada belirir.</p></div>`
  const [s, pts] = grid(all.length), rad = Math.min(12, s * .4), skip = pts.length / all.length, used = new Set()
  const dots = all.map((t, i) => { const j = Math.floor(i * skip), [x, y] = pts[j]; used.add(j)
    const c = GLOW[t.st], hi = S.lit && S.lit === t.st, tip = `<b>${esc(t.title)}</b><br><span style="color:#B7BBC6">${esc(t.d.name)}</span><br>${NAME[t.st]}${t.seen ? `, ${t.seen} sorudan ${t.known} doğru` : ""}`
    return `<circle class="d${hi ? " hi" : ""}" data-n="${t.k}" ${act("topics", [[t.d.doc, t.title]])} ${tipOn(S, tip)} cx="${rnd(x)}" cy="${rnd(y)}" r="${rnd(c ? rad : rad * .8)}" style="--k:${Math.round(x * 1.4)}" ${c ? `fill="${c}"` : 'fill="#FFFFFF" fill-opacity=".07" stroke="#FFFFFF" stroke-opacity=".42" stroke-width="1.4"'}/>` }).join("")
  const rest = pts.map(([x, y], j) => used.has(j) ? "" : `<circle cx="${rnd(x)}" cy="${rnd(y)}" r="1.6" fill="#FFFFFF" opacity=".2"/>`).join("")
  const n = (k) => all.filter((t) => t.st === k).length
  return `<div class="brain"><svg viewBox="30 14 468 384" class="${S.lit ? "dim" : ""}" role="img" aria-label="Konuların: ${Object.keys(GLOW).map((k) => `${n(k)} ${NAME[k].toLocaleLowerCase("tr")}`).join(", ")}. Ayrıntı Notlar sekmesinde.">
      <path d="${STEM}" fill="#FFFFFF" opacity=".05"/><path d="${CEREB}" fill="#FFFFFF" opacity=".07"/><path d="${LOBE}" fill="#FFFFFF" opacity=".06"/>${FOLDS.map((d) => `<path class="fold" d="${d}"/>`).join("")}${rest}${dots}</svg>
    <div class="keys" role="group" aria-label="Beyindeki konular">${Object.keys(GLOW).filter(n).map((k) => `<button class="${S.lit === k ? "on" : ""}" data-lit="${k}" aria-pressed="${S.lit === k}"><i class="${GLOW[k] ? "" : "o"}" style="--c:${GLOW[k]}"></i><b class="num">${n(k)}</b>${NAME[k]}</button>`).join("")}</div></div>`
}
function heroView(S) {
  const K = S.kpi, U = S.user
  const wave = Array.from({ length: 16 }, (_, i) => `<path d="M-20 ${i * 32}C 180 ${i * 32 - 60}, 340 ${i * 32 + 70}, 560 ${i * 32} S 900 ${i * 32 - 40}, 1120 ${i * 32 + 20}"/>`).join("")
  return `${S.sample ? '<div class="sample">Örnek öğrencinin verisini görüyorsun; kendi kayıtların değişmedi. <button data-act="demo|0">Kendi verime dön</button></div>' : ""}
  <div class="hero"><svg class="motif" viewBox="0 0 1100 460" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${wave}</svg><div class="who">
    <div><div class="me">${U.avatar}<div style="min-width:0"><h1>${esc(U.name)}</h1><p>${esc(U.about || `${U.since} tarihinden beri burada`)}</p></div></div>
      <div class="acts" style="margin-top:20px"><button class="gb" data-act="edit|">${I.edit}Profili düzenle</button><button class="gb" data-act="account|">Hesap</button>${S.demo && !S.sample ? '<button class="gb" data-act="demo|1">Örnek veriyle gör</button>' : ""}</div></div>
    <div class="figs"><div title="Sınavlarda verdiğin ${fmt(K.answered)} cevaba göre; boş bıraktıkların ayrı"><b class="num">${K.acc == null ? "–" : `%${K.acc}`}</b><span>sınav başarısı${K.blank ? `<br>${fmt(K.blank)} boş` : ""}</span></div>
      <div title="Gördüğün ${fmt(K.seen)} soru içinde"><b class="num">${fmt(K.known)}</b><span>bildiğin soru</span></div>
      <div title="En uzun serin ${K.best} gün"><b class="num">${K.streak}</b><span>gün üst üste</span><div class="beads" title="Son 14 gün" role="img" aria-label="Son 14 günün ${K.last14.filter(Boolean).length} gününde çalıştın">${K.last14.map((n) => `<i class="${n ? "on" : ""}"></i>`).join("")}</div></div></div>
    ${K.due && !S.sample ? `<button class="due" data-act="due|">${I.cards}Bugünün ${fmt(K.due)} kartını çalış</button>` : `<p class="calm">${K.due ? `Bugün ${fmt(K.due)} kartın tekrar zamanı.` : "Bugün tekrar zamanı gelen kart yok."}</p>`}
  </div>${brainView(S)}</div>`
}

// ---------------------------------------------------------------- genel bakış
function calendar(S) {
  const days = S.days, weeks = Math.ceil(days.length / 7), size = (n) => HEAT[n <= 0 ? 0 : n <= 5 ? 1 : n <= 15 ? 2 : n <= 30 ? 3 : 4]
  let cells = "", months = "", prev = -1
  days.forEach(([t, e, c], k) => { const col = Math.floor(k / 7) + 2, d = new Date(t * 1000), [color, s] = size(e + c)
    if (k % 7 === 0 && d.getMonth() !== prev) { if (days.length - k > 10) months += `<span class="mo" style="grid-column:${col} / span 3">${MON[d.getMonth()].slice(0, 3)}</span>`; prev = d.getMonth() }
    cells += `<u class="${k === days.length - 1 ? "now" : ""}" style="grid-column:${col};grid-row:${k % 7 + 2};--c:${color};--s:${s}px" ${tipOn(S, `<b>${dt(t)}, ${WD[k % 7]}</b><br>${e + c ? `${e} sınav sorusu, ${c} kart` : "çalışma yok"}`)}></u>` })
  const wd = ["Pzt", "", "Çar", "", "Cum", "", "Paz"].map((s, r) => s ? `<span class="wd" style="grid-row:${r + 2}">${s}</span>` : "").join(""), add = (i) => days.reduce((a, d) => a + d[i], 0)
  return `<section class="gr"><div class="gh"><h2>Çalışma takvimi</h2><p>son ${weeks} hafta</p></div><div class="heat" style="--w:${weeks}">${months}${wd}${cells}</div>
    <div class="sums"><span><b class="num">${days.filter((d) => d[1] + d[2]).length}</b> gün çalıştın</span><span><b class="num">${fmt(add(1))}</b> sınav sorusu</span><span><b class="num">${fmt(add(2))}</b> kart</span></div></section>`
}
const topicRow = (S, doc, title, seen, known, st, sub) => `<button class="tpc" ${title === "Diğer" ? "disabled" : act("topics", [[doc, title]])} title="${title === "Diğer" ? "Konusu belli olmayan sorular" : "Bu konudan sınav hazırla"}"><span class="o">${ring(48, 4.5, seen ? known / seen : 0, "#E6DECE", S.status[st][0])}${seen ? `<b class="num">${known}/${seen}</b>` : `<span style="color:#A49E8F;display:grid">${I.plus}</span>`}</span><span style="min-width:0"><span class="n">${esc(title === "Diğer" ? "Öbür sorular" : title)}</span><small>${sub}</small></span>${title === "Diğer" ? "<span></span>" : `<span class="go">${I.open}</span>`}</button>`
function focus(S) {
  const xs = S.focus.slice(0, 5)
  return `<section class="gr"><div class="gh"><h2>Önce bunlara çalış</h2>${xs.length > 1 ? `<button class="btn" ${act("topics", xs.map((f) => [f.doc, f.title]))}>${I.quiz}Hepsinden sınav</button>` : ""}</div>
    ${xs.map((f) => topicRow(S, f.doc, f.title, f.seen, f.known, f.status, esc(f.name))).join("") || `<div class="ph0">Zayıf konun yok.<br>Zorlandığın konular burada sıralanır.</div>`}</section>`
}
function levels(S) {
  return `<section class="gr"><div class="gh"><h2>Düzeylere göre başarın</h2><p>ilk denemeler</p></div><div class="rings">${S.levels.map(([name, color, n, ok]) => `<div><span class="o">${ring(132, 13, n ? ok / n : 0, "#EEE7DA", color).replace("<svg ", '<svg viewBox="0 0 132 132" ')}<b class="num">${n ? `%${share(ok, n)}` : "–"}</b></span><strong>${name}</strong><small>${n ? `${fmt(n)} soruda ${fmt(ok)} doğru` : "henüz soru yok"}</small></div>`).join("")}</div></section>`
}
// Kart yığınları: yükseklik kart sayısıyla orantılı (en yükseği 16 kat)
function piles(S) {
  const max = Math.max(1, ...S.memory.map((m) => m[3])), total = S.memory.reduce((a, m) => a + m[3], 0)
  const pile = ([name, color, , n], q) => { const k = n ? Math.max(1, Math.round(16 * n / max)) : 0, y = (i) => 150 - i * 6.4
    const card = (i) => `<path d="M8 ${rnd(y(i))}L56 ${rnd(y(i) - 21)}L120 ${rnd(y(i) - 3)}L72 ${rnd(y(i) + 18)}Z" fill="${color}" stroke="#FFFDF8" stroke-width="1.7" stroke-linejoin="round"/>`
    return `<div><svg viewBox="0 0 128 176" aria-hidden="true"><path d="M8 150L56 129L120 147L72 168Z" fill="none" stroke="#D5CCBA" stroke-width="1.5" stroke-dasharray="4 4"/>${Array.from({ length: k }, (_, i) => card(i)).join("")}<text x="64" y="${rnd(y(Math.max(0, k - 1)) - 31)}" text-anchor="middle">${fmt(n)}</text></svg><strong>${name}</strong><small>${["yeni öğrendin", "oturuyor", "kalıcı"][q]}</small></div>` }
  return `<section class="gr"><div class="gh"><h2>Kart belleğin</h2><p>${fmt(total)} kart</p></div><div class="piles">${S.memory.map(pile).join("")}</div></section>`
}

// ---------------------------------------------------------------- notlar
function docOrder(S) {
  const q = (S.q || "").toLocaleLowerCase("tr"), sh = (d) => d.n ? d.known / d.n : 0, ds = S.docs.filter((d) => !q || d.name.toLocaleLowerCase("tr").includes(q)), az = (a, b) => a.name.localeCompare(b.name, "tr", { numeric: true })
  return ds.sort(S.sort === "weak" ? (a, b) => (b.st["zayıf"] || 0) - (a.st["zayıf"] || 0) || sh(a) - sh(b) : S.sort === "az" ? az : (a, b) => b.last - a.last || az(a, b))
}
function docList(S) {
  return docOrder(S).map((d) => `<button class="dn${d.doc === S.sel ? " on" : ""}" data-doc="${esc(d.doc)}"><span class="o44">${ring(44, 4.5, d.seen ? d.known / d.seen : 0, "#E0D7C6", d.color)}<b class="num">${d.seen ? `%${share(d.known, d.seen)}` : "–"}</b></span><span style="min-width:0"><span class="n">${esc(d.name)}</span><small>${d.topics.length} konu${d.st["zayıf"] ? `, ${d.st["zayıf"]} zayıf` : ""}</small></span></button>`).join("") || '<div class="empty">Aramaya uyan not yok.</div>'
}
function detail(S) {
  const d = S.docs.find((x) => x.doc === S.sel)
  if (!d) return '<div class="empty">Soldan bir not seç.</div>'
  const keys = ["zayıf", "çalışılıyor", "başlanmadı", "öğrenildi"].filter((k) => d.st[k]), f = keys.includes(S.filter) ? S.filter : "", rank = ["zayıf", "çalışılıyor", "başlanmadı", "öğrenildi"]
  const rows = d.topics.filter((t) => !f || t[4] === f).sort((a, b) => rank.indexOf(a[4]) - rank.indexOf(b[4]) || a[3] / (a[2] || 1) - b[3] / (b[2] || 1))
  return `<div class="dh"><span class="o">${ring(92, 9, d.seen ? d.known / d.seen : 0, "#EEE7DA", d.color)}<b class="num">${d.seen ? `%${share(d.known, d.seen)}` : "–"}</b></span><div style="min-width:0"><h2>${esc(d.name)}</h2><p>${d.seen ? `${fmt(d.n)} sorudan ${fmt(d.seen)} tanesini gördün, ${fmt(d.known)} tanesini biliyorsun${d.blank ? `, ${fmt(d.blank)} tanesini boş bıraktın` : ""}` : `${fmt(d.n)} soru hazır`}${d.last ? `<br>son çalışma ${agoText(d.last)}` : ""}</p></div>
      <div class="bt"><button class="btn" ${act("cards", d.doc)}>${I.cards}Kart çalış</button><button class="btn pri" ${act("exam", d.doc)}>${I.quiz}Sınav hazırla</button></div></div>
    <div class="chips" role="group" aria-label="Konuları süz"><button class="${f ? "" : "on"}" data-filter="">Hepsi <span class="num">${d.topics.length}</span></button>${keys.map((k) => `<button class="${f === k ? "on" : ""}" data-filter="${k}"><i class="dt" style="--c:${S.status[k][0]}"></i>${NAME[k]} <span class="num">${d.st[k]}</span></button>`).join("")}</div>
    <div class="tl">${rows.map(([title, n, seen, known, st, blank]) => topicRow(S, d.doc, title, seen, known, st, `${NAME[st]} · ${fmt(n)} soru${blank ? ` · ${blank} boş` : ""}`)).join("")}</div>`
}
function notesView(S) {
  return `<div class="nt"><div class="nl"><div class="tools"><input class="search" type="search" placeholder="Not ara" value="${esc(S.q || "")}" aria-label="Not ara"><div class="chips" role="group" aria-label="Sıralama">${[["last", "Son çalışılan"], ["weak", "Zayıf"], ["az", "A-Z"]].map(([k, l]) => `<button class="${S.sort === k ? "on" : ""}" data-sort="${k}">${l}</button>`).join("")}</div></div><div class="docs">${docList(S)}</div></div><div class="nd">${detail(S)}</div></div>`
}

// ---------------------------------------------------------------- bileşen
function render(root) {
  const S = root._s, was = root.querySelector(".docs")?.scrollTop, width = root._w = root.clientWidth || 1100
  S.tips = []
  root.classList.toggle("enter", root._at !== `${S.tab}/${S.sample}`)
  const names = S.progress.docs, c = { progress: S.progress, weeks: names.map((_, i) => ({ week: i + 1, notes: [1] })), where: (ws) => ws.length > 2 ? `${ws.length} not` : ws.map((w) => names[w - 1]).join(", ") }
  S.picked = names.map((_, i) => i + 1)
  const body = !S.docs.length ? '<div class="none">Henüz notun yok. Notlarım sayfasından bir not ekle.</div>' : S.tab === "nt" ? notesView(S) : S.tab === "gr" ? (S.picked.length ? growthView(S, c, width) : '<div class="none">İlk sınavını ya da kart çalışmanı bitirince grafiklerin burada çizilir.</div>') : `<div class="ov">${calendar(S)}${focus(S)}${levels(S)}${piles(S)}</div>`
  root.innerHTML = `${heroView(S)}<div class="tabs"><div class="t" role="tablist">${[["ov", "Genel bakış"], ["gr", "Gelişim"], ["nt", "Notların"]].map(([k, l]) => `<button role="tab" aria-selected="${S.tab === k}" class="${S.tab === k ? "on" : ""}" data-tab="${k}">${l}</button>`).join("")}</div></div>${body}<div class="tip" role="status"></div>`
  if (was) { const d = root.querySelector(".docs"); if (d) d.scrollTop = was }
  root._at = `${S.tab}/${S.sample}`
}
export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const root = parentElement.querySelector(".bx")
  if (!root || !data) return
  const old = root._s
  if (old && root._tok === data.tok) { old.fire = setTriggerValue; return }
  // Sekme, seçili not, arama ve sıralama veri yenilense de kalır (bileşen her çalıştırmada yeniden çağrılır)
  const S = root._s = { tab: "ov", q: "", sort: "last", filter: "", lit: "", tips: [], log: false, ...(old || {}), ...data, fire: setTriggerValue }
  if (!S.docs.some((d) => d.doc === S.sel)) S.sel = (docOrder(S)[0] || {}).doc
  root._tok = data.tok
  render(root)
  root.onclick = (ev) => {
    const S = root._s, t = ev.target.closest("[data-tab],[data-doc],[data-sort],[data-filter],[data-lit],[data-log],[data-act]")
    if (!t) return
    const d = t.dataset
    if ("act" in d) return S.fire("act", d.act)
    if ("tab" in d) S.tab = d.tab
    else if ("doc" in d) { S.sel = d.doc; S.filter = "" }
    else if ("sort" in d) S.sort = d.sort
    else if ("filter" in d) S.filter = d.filter
    else if ("lit" in d) S.lit = S.lit === d.lit ? "" : d.lit
    else if ("log" in d) S.log = true
    render(root)
  }
  root.oninput = (ev) => { const t = ev.target; if (!t.classList.contains("search")) return
    root._s.q = t.value; root.querySelector(".docs").innerHTML = docList(root._s) }
  tipper(root, (k) => root._s.tips[k])
  // Beyinde bir noktanın üstünde: aynı notun konuları parlak kalır, öbürleri söner
  const over = root.onpointerover
  root.onpointerover = (ev) => { over(ev)
    const s = root.querySelector(".brain svg"), n = ev.target.dataset?.n, on = n != null && ev.target.classList.contains("d")
    if (!s || root._hov === (on ? n : null)) return
    root._hov = on ? n : null
    s.classList.toggle("dim", on || !!root._s.lit)
    s.querySelectorAll(".d").forEach((x) => x.classList.toggle("hi", on ? x.dataset.n === n : !!root._s.lit && x.getAttribute("fill") === GLOW[root._s.lit])) }
  if (!root._ro) (root._ro = new ResizeObserver(() => { if (Math.abs(root.clientWidth - (root._w || 0)) > 8 && root._s.tab === "gr") render(root) })).observe(root)
}
"""

_BOARD = Component("nr_brain", html=_HTML, css=kit.CSS + _CSS, js=kit.JS + _JS)


def board(key: str, data: dict) -> str | None:
    """Ekranı çizer; tıklanan eylem (bkz. modül açıklaması) ya da None. data: tok (veri değişince yeni), user {name, about,
    since, avatar}, kpi, days [[t, sınav, kart]], levels [[ad, renk, n, doğru]], memory [[ad, renk, yazı rengi, n]], focus,
    docs, progress (courses.progress + docs: not adları), status (style.MASTERY), demo, sample. Biçim: profile.py _payload."""
    res = _BOARD(key=key, data=data, on_act_change=lambda: None)
    return getattr(res, "act", None) or None
