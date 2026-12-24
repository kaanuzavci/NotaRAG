"""Sınavlarım ekranı (Streamlit özel bileşeni, CCv2; sayfa src/ui/pages/history.py, hesap src/past.py, ortak parçalar kit.py).

  Sınavlar       : biten her sınav, okunmuş bir optik cevap kâğıdı. Yuvarlaklar gerçek cevaplar (yeşil doğru, kırmızı
                   yanlış ve yanında doğrusu halka, boş satır boş); not kırmızı kalemle. Hiç cevap verilmeden bitirilen sınav soluk, notu "boş". Kâğıda basınca sonuç ekranı açılır.
  Yanlış defteri : açık bir defter. Solda konular ve çentikleri, sağda soru: önce yeniden dene (şıkka bas), sonra doğrusu,
                   o gün verdiğin cevap ve notundaki cümle. Buradaki deneme kaydedilmez; kayıt için aynı sorularla sınav.
                   Üçüncü kulak "Karıştırdıklarım": birbirine karışan iki kavram yan yana, ya da ters bildiği yargı.
Tetik (setTriggerValue "act", JSON): {"do": "open", "i"} | {"do": "source" | "exam" | "cards" | "explain", "ids", "at"} | {"do": "sheet"}.
"at" (sekme, tür, konu, sıra) okuyucudan dönünce aynı yerin açılması için saklanır.
"""

from __future__ import annotations

from src.ui import kit
from src.ui.shelf import Component

_CSS = """
:host { display: block; }
.hv { position: relative; container-type: inline-size; color: #1E2433; font-family: 'Instrument Sans', sans-serif;
  --ink: #1E2433; --sub: #5B6070; --mute: #7D8290; --line: #E7E0D1; --soft: #F1ECE2; --navy: #1F3A5F; --red: #C23B26; --ok: #1F8A5B; }
.tabs { margin: 10px 6px 26px; } .tabs .t button { font-size: 1.95rem; white-space: nowrap; } .hv > .chips { margin: -6px 0 30px; }
.hv > .chips .on:first-child { margin-left: 6px; }
.shs { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 34px 26px; }
.sh { position: relative; display: block; width: 100%; min-width: 0; border-radius: 6px; } .sh .pp { position: relative; display: grid; grid-template-rows: 44px 1fr 66px; grid-template-columns: minmax(0, 1fr); height: 334px; padding: 0 16px 0 32px; background: #FFFFFF; border-radius: 5px; overflow: hidden; box-shadow: 0 26px 36px -28px rgba(30, 36, 51, .7), 0 1px 3px rgba(30, 36, 51, .12); transition: transform .3s cubic-bezier(.2, .9, .3, 1.15), box-shadow .3s; }
.sh:hover .pp { transform: translateY(-7px) rotate(-.7deg); box-shadow: 0 36px 44px -28px rgba(30, 36, 51, .75), 0 1px 3px rgba(30, 36, 51, .12); } .sh[disabled] { opacity: .6; cursor: default; }
.pp::before { content: ""; position: absolute; left: 11px; top: 58px; bottom: 80px; width: 9px; background: repeating-linear-gradient(#1E2433 0 4px, transparent 4px 13px); }
.pp .hd { margin: 0 -16px 0 -32px; padding: 0 30px 0 14px; display: flex; align-items: center; background: var(--a); color: #FFFFFF; font-size: .84rem; font-weight: 650; white-space: nowrap; overflow: hidden; } .pp .hd span { overflow: hidden; text-overflow: ellipsis; }
.pp .hd::after { content: ""; position: absolute; right: 0; top: 0; border: 11px solid; border-color: #F6F1E7 #F6F1E7 #E4DCCB #E4DCCB; border-radius: 0 0 0 4px; }
.rws { display: grid; grid-auto-flow: column; grid-template-rows: repeat(10, 1fr); gap: 0 14px; padding: 12px 0 2px; justify-content: start; }
.rws.one { gap: 0 0; } .rw { display: flex; align-items: center; gap: 6px; font-size: .68rem; font-weight: 650; color: #6B6F7B; } .rw em { width: 14px; font-style: normal; text-align: right; } .rw i { width: 12px; height: 12px; border-radius: 50%; border: 1.3px solid #C9C6BE; flex: none; }
.rws.one .rw { gap: 19px; font-size: .76rem; } .rws.one .rw i { width: 16px; height: 16px; } .rws.one .rw u { width: 124px; }
.rw i.g { background: var(--ok); border-color: var(--ok); } .rw i.r { background: var(--red); border-color: var(--red); } .rw i.k { border-color: var(--ok); border-width: 2.4px; }
.rw u { display: block; text-decoration: none; width: 62px; border-bottom: 1.4px solid #C9C6BE; height: 11px; font-size: .7rem; line-height: 9px; color: var(--ok); } .rw u.r { color: var(--red); }
.ft { display: flex; align-items: center; justify-content: space-between; border-top: 1.4px solid #EDE8DC; margin-left: 0; } .ft .d { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: .82rem; color: var(--sub); line-height: 1.35; } .ft .d b { display: block; font-weight: 650; color: var(--ink); }
.mk { position: relative; flex: none; width: 74px; height: 54px; display: grid; place-items: center; color: var(--red); transform: rotate(-7deg); font: italic 600 1.45rem/1 'Fraunces', serif; white-space: nowrap; } .mk svg { position: absolute; inset: 0; width: 74px; height: 54px; fill: none; stroke: var(--red); stroke-width: 2.1; stroke-linecap: round; } .mk small { font-size: .95rem; } .sh.no .pp { background: #FBF7EE; box-shadow: 0 0 0 1.5px #DDD3BF; } .sh.no .hd { background: #C9C1AF; color: #4A4538; } .sh.no .mk { color: #8E94A3; font-size: 1.1rem; } .sh.no .mk svg { stroke: #B4B8C2; }
.enter .sh { animation: up .5s cubic-bezier(.2, .8, .2, 1) both; animation-delay: calc(min(var(--k), 8) * 45ms); } @keyframes up { from { opacity: 0; transform: translateY(16px); } }
/* yanlış defteri */
.nb { position: relative; margin-top: 62px; padding: 14px; border-radius: 20px; background: linear-gradient(150deg, #7A2F3A, #4B1A26); box-shadow: 0 46px 60px -44px rgba(30, 36, 51, .8); }
.ear { position: absolute; top: -40px; left: 46px; display: flex; gap: 8px; z-index: 0; } .ear button { height: 54px; padding: 0 20px 13px; border-radius: 13px 13px 0 0; font-size: .92rem; font-weight: 650; background: #D9CFBB; color: #5D5646; transition: transform .2s; transform: translateY(8px); } .ear button.on { transform: none; background: #F4C84B; color: #3A2B05; } .ear button[data-kind="blank"].on { background: #BFD3E6; color: #17324F; } .ear button[data-kind="mix"].on { background: #F0B9A6; color: #571A0C; } .ear .num { margin-left: 7px; opacity: .8; }
.pgs { position: relative; z-index: 1; display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); grid-template-rows: minmax(0, 1fr); height: 660px; }
.pg { position: relative; min-width: 0; min-height: 0; display: grid; grid-template-rows: auto minmax(0, 1fr) 76px; background: #FFFDF6; } .pg.l { border-radius: 9px 3px 3px 9px; box-shadow: inset -26px 0 26px -26px rgba(60, 40, 20, .45), -4px 4px 0 -1px #EFE7D6; } .pg.r { border-radius: 3px 9px 9px 3px; box-shadow: inset 26px 0 26px -26px rgba(60, 40, 20, .45), 4px 4px 0 -1px #EFE7D6; background: linear-gradient(90deg, transparent 0 55px, rgba(194, 59, 38, .28) 55px 56.5px, transparent 56.5px), repeating-linear-gradient(#FFFDF6 0 35px, #DCE5EC 35px 36px); }
.wire { position: absolute; z-index: 3; left: calc(100% * 5 / 12 - 17px); top: 24px; bottom: 24px; display: flex; flex-direction: column; justify-content: space-between; pointer-events: none; } .wire i { width: 34px; height: 7px; border-radius: 7px; background: linear-gradient(#F7F3EA, #A9A390 60%, #D8D1C0); box-shadow: 0 2px 2px rgba(0, 0, 0, .22); }
.pg.l > .hx { padding: 28px 40px 12px 32px; } .hx h2 { font: 600 1.7rem/1.1 'Fraunces', serif; letter-spacing: -.02em; } .hx p { margin-top: 7px; font-size: .9rem; color: var(--ok); font-weight: 600; min-height: 1.3em; }
.ix { overflow-y: auto; padding: 0 34px 12px 20px; scrollbar-width: thin; scrollbar-color: #D8CDB8 transparent; } .ix h3 { margin: 18px 12px 4px; font-size: .8rem; font-weight: 600; color: var(--mute); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tp { position: relative; isolation: isolate; display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 14px; width: 100%; min-height: 40px; padding: 7px 12px; border-bottom: 1px solid #E9E2D2; font-size: .94rem; line-height: 1.3; font-weight: 550; } .tp:hover { color: #7A2F3A; } .tp.on { font-weight: 700; } .tp.on::before { content: ""; position: absolute; z-index: -1; inset: 5px 4px 5px 5px; background: #F4C84B; opacity: .5; border-radius: 4px 10px 5px 9px; transform: rotate(-.35deg); }
.cz { display: inline-flex; align-items: center; gap: 6px; color: var(--red); font-weight: 650; font-size: .86rem; } .cz svg { height: 19px; fill: none; stroke: currentColor; stroke-width: 1.9; stroke-linecap: round; } .blank .cz { color: #3D6489; }
.bar { display: flex; align-items: center; gap: 10px; padding: 0 30px; } .pg.r .bar { padding: 0 28px 0 78px; justify-content: space-between; background: #FFFDF6; border-radius: 0 0 9px 0; } .pg.l .bar { border-top: 1px solid #EFE7D6; } .bar .btn { height: 42px; border-radius: 999px; }
.arr { width: 42px; height: 42px; border-radius: 50%; display: grid; place-items: center; background: #F1ECE2; } .arr:hover { background: #E5DDCD; } .arr[disabled] { opacity: .35; pointer-events: none; }
.pg.r > .hx { display: flex; align-items: baseline; justify-content: space-between; gap: 16px; padding: 22px 30px 6px 78px; font-size: .86rem; color: var(--sub); } .pg.r .hx b { font: 600 1.15rem/1 'Fraunces', serif; color: var(--ink); }
.sc { overflow-y: auto; padding: 16px 30px 16px 78px; scrollbar-width: thin; scrollbar-color: #C9BFA9 transparent; }
.slip { position: relative; padding: 26px 26px 22px; background: #FFFFFF; box-shadow: 0 16px 26px -20px rgba(30, 36, 51, .6), 0 0 0 1px rgba(30, 36, 51, .06); font-size: 1rem; line-height: 1.52; } .slip::before, .slip::after { content: ""; position: absolute; top: -11px; width: 84px; height: 24px; background: rgba(244, 200, 75, .42); box-shadow: 0 1px 2px rgba(0, 0, 0, .06); } .slip::before { left: -16px; transform: rotate(-9deg); } .slip::after { right: -12px; transform: rotate(7deg); }
.turn .slip { animation: pasted .32s cubic-bezier(.2, .8, .2, 1) both; } @keyframes pasted { from { opacity: 0; transform: translateX(22px) rotate(.8deg); } }
.slip p { margin: 0 0 .55rem; } .slip .nr-ask { font-weight: 700; } .slip .nr-stmts { display: grid; gap: .3rem; margin: .15rem 0 .7rem .2rem; } .slip .nr-stmts > div { display: grid; grid-template-columns: 2.4rem 1fr; }
.nr-frac { display: inline-flex; flex-direction: column; vertical-align: middle; text-align: center; font-size: .95em; line-height: 1.12; margin: 0 .15em; } .nr-frac > span:first-child { border-bottom: 1.2px solid currentColor; padding: 0 .18em; } .slip sub { font-size: .72em; line-height: 0; vertical-align: -.25em; }
.slip .nr-fig { margin: .6rem 0; text-align: center; } .slip .nr-fig img { max-width: 100%; max-height: 240px; }
.ops { display: grid; gap: 4px; margin: 12px -10px 0; } .op { position: relative; display: grid; grid-template-columns: 30px minmax(0, 1fr) auto; align-items: center; gap: 11px; width: 100%; padding: 6px 10px; border-radius: 12px; font-size: .97rem; line-height: 1.4; } button.op:hover { background: #F5F0E4; }
.op .l { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; border: 1.6px solid #BDB6A6; font-size: .82rem; font-weight: 700; } .op small { font-size: .78rem; font-weight: 600; color: var(--red); white-space: nowrap; }
.op.good { font-weight: 650; } .op.good .l { background: var(--ok); border-color: var(--ok); color: #FFFFFF; } .op.good small { color: var(--ok); } .op.miss .x { text-decoration: line-through; text-decoration-color: var(--red); text-decoration-thickness: 1.6px; } .op.miss .l { border-color: var(--red); color: var(--red); }
.ans { margin-top: 12px; font-size: .97rem; } .ans span { display: inline-block; min-width: 104px; color: var(--sub); font-size: .86rem; } .ans div { margin-top: 5px; } .ans b.good { color: var(--ok); } .ans s { text-decoration-color: var(--red); }
.nt { margin-top: 18px; padding-left: 4px; font-size: .95rem; line-height: 1.55; } .nt p { margin-bottom: 9px; } .nt mark { background: linear-gradient(transparent 12%, rgba(244, 200, 75, .55) 12% 88%, transparent 88%); color: inherit; padding: 0 2px; } .nt ol { margin: 0 0 10px; padding-left: 20px; } .nt .btn { background: #FFFDF6; }
/* karıştırdıklarım */
.tp .pr { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; } .tp .pr i { font-style: normal; color: var(--red); font-weight: 700; } .tp .cut { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.duel { display: grid; gap: 26px; } .duel .slip b.nm { display: block; font: 600 1.3rem/1.25 'Fraunces', serif; margin-bottom: 7px; } .duel .slip small { display: block; margin-top: 8px; font-size: .82rem; color: var(--sub); }
.duel .slip:nth-child(2) { margin-left: 34px; margin-right: -8px; } .duel .slip:nth-child(2)::before { left: auto; right: 40%; transform: rotate(3deg); } .duel .slip:nth-child(2)::after { display: none; }
.stamp { position: absolute; right: 18px; bottom: -14px; padding: 5px 13px 6px; border: 2.4px solid var(--red); border-radius: 7px; color: var(--red); background: #FFFFFF; font: 700 .95rem/1 'Instrument Sans', sans-serif; letter-spacing: .02em; transform: rotate(-5deg); } .stamp.y { color: var(--ok); border-color: var(--ok); } .fact { font-size: 1.06rem; }
.zero { display: grid; place-items: center; align-content: center; gap: 12px; text-align: center; color: var(--sub); padding: 30px; line-height: 1.5; grid-row: 1 / -1; } .zero b { font: 600 1.4rem/1.2 'Fraunces', serif; color: var(--ink); }
@container (max-width: 1040px) { .shs { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@container (max-width: 780px) { .shs { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 26px 16px; } .pgs { grid-template-columns: minmax(0, 1fr); grid-template-rows: none; height: auto; gap: 8px; } .pg.l { grid-template-rows: auto auto 76px; } .ix { max-height: 260px; } .wire { display: none; } .pg.r { min-height: 520px; } .sc { overflow: visible; } .ear { left: 22px; } }
@container (max-width: 480px) { .shs { grid-template-columns: minmax(0, 1fr); } }
"""

_HTML = '<div class="hv" role="region" aria-label="Sınavlarım"></div>'

_JS = r"""
const PAGE = 12, EXAM = 20, L = "ABCDEFGH"
const pen = `<svg viewBox="0 0 74 54" aria-hidden="true"><path d="M58 9C44 2 18 3 8 17-2 33 14 49 37 50c22 1 35-11 33-25C68 12 48 4 25 7"/></svg>`

// ---------------------------------------------------------------- sınav kâğıtları
function bubbles(m, i) {  // m: [sonuç, verilen, doğru, şık sayısı]
  const [r, a, c, k] = m
  const cells = k ? Array.from({ length: k }, (_, j) => `<i class="${j === a ? (r === "ok" ? "g" : "r") : j === c && r === "ok" ? "g" : j === c && r === "bad" ? "k" : ""}"></i>`).join("")
    : `<u class="${r === "ok" ? "" : "r"}">${r === "ok" ? "✓" : r === "bad" ? "✗" : ""}</u>`
  return `<span class="rw"><em>${i + 1}</em>${cells}</span>`
}
function sheet(e, k) {
  const say = `${e.title}, ${dt(e.t)}: ${e.n} sorunun ${e.ok} tanesi doğru, ${e.bad} yanlış, ${e.blank} boş`
  return `<button class="sh${e.blank === e.n ? " no" : ""}" style="--a:${e.color};--k:${k}" data-open="${e.i}" aria-label="${esc(say)}" title="${esc(e.title)}"><span class="pp"><span class="hd"><span>${esc(e.title)}</span></span>
    <span class="rws${e.n <= 10 ? " one" : ""}">${e.marks.slice(0, 20).map(bubbles).join("")}</span>
    <span class="ft"><span class="d"><b>${dts(e.t)}</b>${e.retry ? "ikinci deneme" : e.sub ? esc(e.sub) : new Date(e.t * 1000).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" })}</span><span class="mk">${pen}<span>${e.blank === e.n ? "boş" : `${e.ok}<small>/${e.n}</small>`}</span></span></span></span></button>`
}
function sheets(S) {
  const mine = S.exams.filter((e) => S.from === null || e.group === S.from), empty = mine.filter((e) => e.blank === e.n).length
  const rows = S.empties ? mine : mine.filter((e) => e.blank < e.n), shown = rows.slice(0, S.room)  // hiç cevaplanmamış sınav listeyi doldurmasın
  if (!mine.length) return `<div class="none">Bitirdiğin sınavlar burada birikir.</div>`
  return `<div class="shs">${shown.map(sheet).join("")}</div>${rows.length > shown.length ? `<div class="more"><button class="btn" data-more>Daha eskiler (${rows.length - shown.length})</button></div>` : ""}${empty ? `<div class="more"><button class="btn ghost" data-empties>${S.empties ? "Boş bırakılanları gizle" : `Hiç cevaplamadığın ${empty} sınavı göster`}</button></div>` : ""}`
}

// ---------------------------------------------------------------- yanlış defteri
const list = (S) => S.kind === "mix" ? S.mix : S.wrongs.filter((w) => w.kind === S.kind && (S.topic === null || w.key === S.topic))
function notches(n) {  // beşerli çentik, en çok üç grup
  const full = Math.min(3, Math.floor(n / 5)), rest = full < 3 ? n % 5 : 0, w = full * 25 + rest * 5 + 2
  let d = ""
  for (let g = 0; g < full; g++) { for (let i = 0; i < 4; i++) d += `M${g * 25 + 3 + i * 4.6} 2.5l-.6 14`; d += `M${g * 25} 14l19 -9` }
  for (let i = 0; i < rest; i++) d += `M${full * 25 + 3 + i * 4.6} 2.5l-.6 14`
  return `<svg width="${w}" height="19" viewBox="0 0 ${w} 19" aria-hidden="true"><path d="${d}"/></svg>`
}
function index(S) {
  const all = S.wrongs.filter((w) => w.kind === S.kind), docs = new Map()
  all.forEach((w) => { const d = docs.get(w.doc) || docs.set(w.doc, new Map()).get(w.doc); d.set(w.key, [w.topic, (d.get(w.key)?.[1] || 0) + 1]) })
  const sum = (m) => [...m.values()].reduce((a, x) => a + x[1], 0)
  const row = (key, name, n, mark) => `<button class="tp${S.topic === key ? " on" : ""}" data-topic="${key === null ? "" : esc(key)}" aria-pressed="${S.topic === key}"><span>${esc(name)}</span><span class="cz">${mark ? notches(n) : ""}<span class="num">${n}</span></span></button>`
  return `<div class="ix">${row(null, "Hepsi", all.length, false)}${[...docs].sort((a, b) => sum(b[1]) - sum(a[1])).map(([d, m]) => `<h3>${esc(S.docs[d])}</h3>${[...m].sort((a, b) => b[1][1] - a[1][1]).map(([k, [t, n]]) => row(k, t, n, true)).join("")}`).join("")}</div>`
}
function question(S, w) {
  const open = S.shown
  let body
  if (w.opts) body = `<div class="ops">${w.opts.map((o, j) => { const good = open && j === w.right, now = open && j === S.tried && j !== w.right, then = open && j === w.pick && j !== w.right
    const tag = good ? (S.tried === j ? "Bu kez doğru" : "Doğrusu") : now ? "Şimdi bunu seçtin" : then ? "O gün bunu seçmiştin" : ""
    const tagName = open ? "div" : "button"
    return `<${tagName} class="op${good ? " good" : now || then ? " miss" : ""}" ${open ? "" : `data-try="${j}"`}><span class="l">${good ? I.tick : L[j]}</span><span class="x">${o}</span><small>${tag}</small></${tagName}>` }).join("")}</div>`
  else body = open ? `<div class="ans">${w.mine ? `<div><span>O gün yazdığın</span><s>${w.mine}</s></div>` : ""}<div><span>Doğrusu</span><b class="good">${w.answer}</b></div></div>` : ""
  const why = open ? `<div class="nt">${w.why ? `<p>${w.why}</p>` : ""}${w.steps.length ? `<ol>${w.steps.map((s) => `<li>${s}</li>`).join("")}</ol>` : ""}${w.src.map((s) => `<p><mark>${s}</mark></p>`).join("")}${w.help ? `<button class="btn sm" data-explain="${esc(w.id)}">${I.bulb}Bunu anlamadım</button> ` : ""}<button class="btn sm" data-source="${esc(w.id)}">${I.doc}Notumda göster${w.page ? `, s. ${w.page}` : ""}</button></div>` : ""
  return `<div class="slip">${w.q}${w.fig}${body}</div>${why}`
}
const page = (S, m, p) => `<small>${esc(S.docs[m.doc])}${p ? `, ${p}. sayfa` : ""}</small>`
function mixIndex(S) {
  const row = (m, i) => `<button class="tp${S.at === i ? " on" : ""}" data-mix="${i}" aria-pressed="${S.at === i}">${m.kind === "pair" ? `<span class="pr"><span>${m.right}</span><i>≠</i><span>${m.mine}</span></span>` : `<span class="cut">${m.text}</span>`}${m.n > 1 ? `<span class="cz">${notches(m.n)}</span>` : ""}</button>`
  const part = (kind, title) => { const rows = S.mix.map((m, i) => [m, i]).filter(([m]) => m.kind === kind); return rows.length ? `<h3>${title}</h3>${rows.map(([m, i]) => row(m, i)).join("")}` : "" }
  return `<div class="ix">${part("pair", "Birbirine karışan kavramlar")}${part("statement", "Ters bildiğin yargılar")}</div>`
}
function mixCard(S, m) {
  if (m.kind === "pair") return `<div class="duel"><div class="slip"><b class="nm">${m.right}</b>${m.right_text}${page(S, m, m.right_page)}</div><div class="slip"><b class="nm">${m.mine}</b>${m.mine_text}${m.mine_note ? "" : page(S, m, m.mine_page)}</div></div>
    <div class="nt"><p>Doğru cevap ${m.right} iken ${m.mine} şıkkını seçmiştin${m.n > 1 ? ` (${m.n} soruda)` : ""}.</p><button class="btn sm" data-source="${esc(m.ids[0])}">${I.doc}Notumda göster</button></div>`
  return `<div class="slip"><div class="fact">${m.text}</div><span class="stamp${m.true ? " y" : ""}">${m.true ? "DOĞRU" : "YANLIŞ"}</span></div>
    <div class="nt"><p>Sen ${m.true ? "yanlış" : "doğru"} saymıştın.${m.note ? ` ${m.note}` : ""}</p>${m.quote ? `<p><mark>${m.quote}</mark></p>` : ""}<button class="btn sm" data-source="${esc(m.ids[0])}">${I.doc}Notumda göster${m.page ? `, s. ${m.page}` : ""}</button></div>`
}
function mixBook(S, ear) {
  const m = S.mix[S.at], all = [...new Set(S.mix.flatMap((x) => x.ids))].slice(0, EXAM), own = m.play.slice(0, 10)
  return `<div class="nb mix"><div class="ear">${ear}</div><div class="pgs"><div class="pg l"><div class="hx"><h2>Karıştırdıklarım</h2><p></p></div>${mixIndex(S)}
    <div class="bar"><button class="btn pri" data-play="${esc(all.join(","))}">${I.quiz}${all.length} soruyla sınav ol</button></div></div>
    <div class="pg r"><div class="hx"><b class="num">${S.at + 1} / ${S.mix.length}</b><span>${dt(m.t)}</span></div><div class="sc">${mixCard(S, m)}</div>
    <div class="bar"><button class="arr" data-step="-1" aria-label="Önceki" ${S.at ? "" : "disabled"}>${I.back}</button><button class="btn" data-play="${esc(own.join(","))}">${own.length > 1 ? `Bu ikisinden ${own.length} soru çöz` : "O soruyu yeniden çöz"}</button><button class="arr" data-step="1" aria-label="Sonraki" ${S.at < S.mix.length - 1 ? "" : "disabled"}>${I.open}</button></div></div><span class="wire">${"<i></i>".repeat(15)}</span></div></div>`
}
function book(S) {
  const rows = list(S), w = rows[S.at], count = (k) => S.wrongs.filter((x) => x.kind === k).length, n = Math.min(EXAM, rows.length)
  const ear = [["bad", "Yanlış"], ["blank", "Boş"], ...(S.mix.length ? [["mix", "Karıştırdıklarım"]] : [])].map(([k, t]) => `<button class="${S.kind === k ? "on" : ""}" data-kind="${k}" aria-pressed="${S.kind === k}">${t}<span class="num">${k === "mix" ? S.mix.length : count(k)}</span></button>`).join("")
  if (S.kind === "mix" && S.mix.length) return mixBook(S, ear)
  const left = rows.length || S.topic !== null ? `<div class="hx"><h2>${S.kind === "bad" ? "Yanlışlarım" : "Boş bıraktıklarım"}</h2><p>${S.kind === "bad" && S.fixed ? `${S.fixed} yanlışını düzelttin` : ""}</p></div>${index(S)}
    <div class="bar"><button class="btn pri" data-go="exam" ${S.busy ? "disabled" : ""}>${I.quiz}${n} soruyla sınav ol</button><button class="btn" data-go="cards" ${S.busy ? "disabled" : ""}>${I.cards}Kartla çalış</button></div>`
    : `<div class="zero"><b>${S.kind === "bad" ? "Yanlışın yok" : "Boş sorun yok"}</b></div>`
  const right = w ? `<div class="hx"><b class="num">${S.at + 1} / ${rows.length}</b><span>${dt(w.t)}${w.level ? `, ${w.level}` : ""}</span></div><div class="sc">${question(S, w)}</div>
    <div class="bar"><button class="arr" data-step="-1" aria-label="Önceki soru" ${S.at ? "" : "disabled"}>${I.back}</button><button class="btn" data-show ${S.shown ? "disabled" : ""}>Doğrusunu göster</button><button class="arr" data-step="1" aria-label="Sonraki soru" ${S.at < rows.length - 1 ? "" : "disabled"}>${I.open}</button></div>`
    : `<div class="zero">${S.wrongs.length ? "" : "Sınavda yanlış yaptığın sorular buraya yapışır."}</div>`
  return `<div class="nb ${S.kind}"><div class="ear">${ear}</div><div class="pgs"><div class="pg l">${left}</div><div class="pg r">${right}</div><span class="wire">${"<i></i>".repeat(15)}</span></div></div>`
}

// ---------------------------------------------------------------- çizim
function render(root, turn) {
  const S = root._s, top = root.querySelector(".ix")?.scrollTop || 0
  root.classList.toggle("enter", !root._drawn); root.classList.toggle("turn", !!turn); root._drawn = true
  const chips = S.tab === "exams" && S.groups.length > 1 ? `<div class="chips"><button class="${S.from === null ? "on" : ""}" data-from="">Hepsi</button>${S.groups.map((g) => `<button class="${S.from === g.key ? "on" : ""}" data-from="${esc(g.key)}"><i class="dt" style="--c:${g.color}"></i>${esc(g.name)}</button>`).join("")}</div>` : ""
  root.innerHTML = `<div class="tabs"><div class="t" role="tablist">${[["exams", "Sınavlarım"], ["book", "Yanlış defterim"]].map(([k, t]) => `<button role="tab" aria-selected="${S.tab === k}" class="${S.tab === k ? "on" : ""}" data-tab="${k}">${t}</button>`).join("")}</div>${S.tab === "book" && S.wrongs.length ? `<button class="btn" data-sheet>${I.doc}Son tekrar kâğıdı</button>` : ""}</div>${chips}${S.tab === "exams" ? sheets(S) : book(S)}`
  const ix = root.querySelector(".ix"); if (ix) ix.scrollTop = top
}
export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const root = parentElement.querySelector(".hv")
  if (!root || !data) return
  if (root._s && root._tok === data.tok) { root._s.fire = setTriggerValue; return }
  const old = root._s || data.at || {}
  root._s = { ...data, tab: old.tab || "exams", from: old.from ?? null, room: old.room || PAGE, empties: !!old.empties, kind: old.kind || (data.wrongs.some((w) => w.kind === "bad") ? "bad" : "blank"),
    topic: old.topic ?? null, at: old.at || 0, shown: !!old.shown, tried: old.tried ?? null, busy: false, fire: setTriggerValue }
  root._tok = data.tok
  if (root._s.kind === "mix" && !root._s.mix.length) root._s.kind = "bad"
  if (root._s.at >= list(root._s).length) Object.assign(root._s, { topic: null, at: 0, shown: false, tried: null })
  render(root)
  const go = (S, patch, turn) => { Object.assign(S, patch); render(root, turn) }
  const step = (S, d) => { const at = S.at + d; if (at >= 0 && at < list(S).length) go(S, { at, shown: false, tried: null }, true) }
  root.onclick = (ev) => { const S = root._s, t = ev.target.closest("button")
    if (!t || S.busy || t.disabled) return
    const D = t.dataset, k = String(Date.now()), at = { tab: S.tab, kind: S.kind, topic: S.topic, at: S.at, shown: S.shown, tried: S.tried, from: S.from, room: S.room, empties: S.empties }
    const send = (o) => { S.busy = true; S.fire("act", JSON.stringify({ ...o, at, k })); setTimeout(() => { S.busy = false }, 4000) }
    if ("tab" in D) return go(S, { tab: D.tab })
    if ("from" in D) return go(S, { from: D.from || null, room: PAGE })
    if ("empties" in D) return go(S, { empties: !S.empties })
    if ("more" in D) return go(S, { room: S.room + PAGE })
    if ("open" in D) return send({ do: "open", i: +D.open })
    if ("kind" in D) return go(S, { kind: D.kind, topic: null, at: 0, shown: false, tried: null }, true)
    if ("topic" in D) return go(S, { topic: D.topic || null, at: 0, shown: false, tried: null }, true)
    if ("try" in D) return go(S, { tried: +D.try, shown: true })
    if ("show" in D) return go(S, { shown: true })
    if ("step" in D) return step(S, +D.step)
    if ("mix" in D) return go(S, { at: +D.mix }, true)
    if ("sheet" in D) return send({ do: "sheet" })
    if ("play" in D) return send({ do: "exam", ids: D.play.split(",") })
    if ("explain" in D) return send({ do: "explain", ids: [D.explain] })
    if ("source" in D) return send({ do: "source", ids: [D.source] })
    if ("go" in D) return send({ do: D.go, ids: list(S).slice(0, D.go === "exam" ? EXAM : 200).map((w) => w.id) }) }
  root.onkeydown = (ev) => { const S = root._s; if (S.tab === "book" && (ev.key === "ArrowRight" || ev.key === "ArrowLeft")) { ev.preventDefault(); step(S, ev.key === "ArrowRight" ? 1 : -1) } }
}
"""

_VIEW = Component("nr_history", html=_HTML, css=kit.CSS + _CSS, js=kit.JS + _JS)


def view(key: str, data: dict) -> str | None:
    """Ekranı çizer; tıklanan eylemin JSON'u ya da None. data: tok, at (açılacak yer), exams [{i, title, sub, color, group, t,
    n, ok, bad, blank, retry, marks}], groups [{key, name, color}], docs {belge: ad}, wrongs, fixed,
    mix (karıştırdıkları: pages/history._mix)."""
    res = _VIEW(key=key, data=data, on_act_change=lambda: None)
    return getattr(res, "act", None) or None
