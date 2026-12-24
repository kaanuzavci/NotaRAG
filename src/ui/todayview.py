"""Bugün ekranı (Streamlit özel bileşeni, CCv2; sayfa src/ui/pages/today.py, plan src/today.py, ortak parçalar kit.py).

  üstte  : günün göğü (sabah / gündüz / akşam rengi) ve "günlerin yolu": geçen altı gün (çalışılan gün dolu), bugün güneş
           ya da ay, önündeki sınavlar ders kapağının renginde bayrak. Bayrağa basınca o ders açılır.
  altta  : bugünün en çok üç işi, her biri kendi biçiminde: günün kartları = kart yelpazesi, hafta = ders defteri, prova / yarım
           sınav = cevap kâğıdı, zayıf konular = konu listesi, tarihi eksik sınav = takvim yaprağı. Bayraktaki çizgiler: hazır hafta. Üçü hep aynı boyda ve aynı hizada; her birinde tek düğme.
Tetik (setTriggerValue "act", JSON): {"do": "task", "i"} | {"do": "course", "id"}.
"""

from __future__ import annotations

from src.ui import kit
from src.ui.shelf import Component

_CSS = """
:host { display: block; }
.td { position: relative; container-type: inline-size; color: #1E2433; font-family: 'Instrument Sans', sans-serif;
  --ink: #1E2433; --sub: #5B6070; --mute: #7D8290; --line: #E7E0D1; --soft: #F1ECE2; --navy: #1F3A5F; }
.hero { position: relative; border-radius: 30px; color: #FFFDF8; overflow: hidden; background: linear-gradient(170deg, var(--s1), var(--s2) 58%, var(--s3)); }
.hh { position: relative; z-index: 2; display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; padding: 28px 36px 0; }
.hh h1 { font: 600 2.7rem/1.08 'Fraunces', serif; letter-spacing: -.025em; } .hh p { margin-top: 7px; font-size: .98rem; color: rgba(255, 253, 248, .84); }
.scroll { overflow-x: auto; overflow-y: hidden; scrollbar-width: none; } .road { position: relative; height: 252px; min-width: 760px; }
.road svg.way { position: absolute; inset: 0; width: 100%; height: 100%; }
.dy { position: absolute; width: 34px; height: 34px; margin: -17px 0 0 -17px; display: grid; place-items: center; } .dy::before { content: ""; width: 9px; height: 9px; border-radius: 50%; background: rgba(255, 253, 248, .5); }
.dy.off::before { width: 10px; height: 10px; background: transparent; box-shadow: inset 0 0 0 1.7px rgba(255, 253, 248, .55); } .dy.done::before { width: 15px; height: 15px; background: #F4C84B; }
.dy small { position: absolute; top: 31px; left: 50%; transform: translateX(-50%); font-size: .76rem; color: rgba(255, 253, 248, .85); white-space: nowrap; }
.sun { position: absolute; width: 74px; height: 74px; margin: -37px 0 0 -37px; z-index: 2; } .sun svg { width: 74px; height: 74px; overflow: visible; }
.sun b { position: absolute; left: 50%; top: 76px; transform: translateX(-50%); font-size: .86rem; font-weight: 650; white-space: nowrap; }
.fl { position: absolute; width: 0; z-index: 3; } .fl::before { content: ""; position: absolute; left: -1px; top: 0; bottom: 0; width: 2.5px; border-radius: 2px; background: #FFFDF8; }
.fl button { position: absolute; left: 1px; top: 0; padding: 8px 27px 9px 13px; white-space: nowrap; color: #FFFDF8; background: linear-gradient(120deg, var(--a), var(--b)); clip-path: polygon(0 0, 100% 0, calc(100% - 13px) 50%, 100% 100%, 0 100%); transition: filter .15s; }
.fl.lf button { left: auto; right: 1px; padding: 8px 13px 9px 27px; clip-path: polygon(0 0, 100% 0, 100% 100%, 0 100%, 13px 50%); } .fl button:hover { filter: brightness(1.18); }
.fl b { display: block; font-size: .95rem; font-weight: 650; line-height: 1.25; } .fl small { font-size: .8rem; }
.fl .rd { display: flex; gap: 4px; margin-top: 6px; } .fl .rd i { width: 13px; height: 5px; border-radius: 3px; background: rgba(255, 253, 248, .3); } .fl .rd i.on { background: #F4C84B; }
.t2 { font: 600 1.9rem/1.15 'Fraunces', serif; letter-spacing: -.02em; margin: 40px 6px 26px; }
.jobs { display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); grid-template-rows: 304px auto auto; column-gap: 34px; }
.job { display: grid; grid-row: span 3; grid-template-rows: subgrid; justify-items: center; text-align: center; width: 100%; min-width: 0; border-radius: 26px; }
.job .art { position: relative; width: 100%; height: 304px; display: grid; place-items: center; } .job .art > * { transition: transform .35s cubic-bezier(.2, .9, .3, 1.15); } .job:hover .art > * { transform: translateY(-7px); }
.job .nm { margin-top: 18px; font: 600 1.38rem/1.2 'Fraunces', serif; letter-spacing: -.01em; } .job .nm small { display: block; min-height: 2.7em; margin-top: 5px; font: 400 .92rem/1.35 'Instrument Sans', sans-serif; letter-spacing: 0; color: var(--sub); }
.job .go2 { margin-top: 16px; display: inline-flex; align-items: center; gap: 9px; height: 48px; padding: 0 24px; border-radius: 999px; background: #ECE6DA; font-size: .95rem; font-weight: 650; transition: background .15s, color .15s; }
.job:first-child .go2 { background: #F4C84B; color: #3A2B05; } .job:hover .go2 { background: var(--navy); color: #FFFFFF; } .job[disabled] { opacity: .6; cursor: default; }
.fan { width: 180px; height: 252px; position: relative; } .fan span { position: absolute; inset: 0; border-radius: 17px; background: linear-gradient(150deg, #24456F, #141F36); box-shadow: 0 0 0 3px #FFFDF8, 0 18px 26px -18px rgba(30, 36, 51, .6); transform-origin: 50% 118%; transform: rotate(var(--r)); overflow: hidden; }
.fan .f { display: flex; flex-direction: column; align-items: center; justify-content: center; background: #FFFDF8; color: var(--ink); box-shadow: 0 0 0 1px #E7E0D1, 0 22px 30px -18px rgba(30, 36, 51, .6); } .fan .f::before { content: ""; position: absolute; inset: 10px; border: 1.6px solid var(--navy); opacity: .35; border-radius: 10px; }
.fan .f b { font: 600 4.4rem/1 'Fraunces', serif; letter-spacing: -.04em; } .fan .f i { font-style: normal; font-size: .95rem; color: var(--sub); }
.bk { position: relative; width: 196px; height: 262px; } .bk::before { content: ""; position: absolute; inset: 4px -5px -5px 7px; border-radius: 6px 15px 15px 6px; background: #F6F0E3; box-shadow: 0 1px 0 #DDD3BF, 0 24px 30px -22px rgba(30, 36, 51, .6); }
.cv2 { position: absolute; inset: 0; border-radius: 6px 16px 16px 6px; overflow: hidden; color: #FFFDF8; background: linear-gradient(150deg, var(--a), var(--b)); display: grid; place-items: center; }
.motif { position: absolute; inset: 0; width: 100%; height: 100%; fill: none; stroke: #FFFFFF; stroke-width: 1.3; opacity: .17; }
.wr { position: relative; width: 128px; height: 128px; display: grid; place-items: center; margin-left: 12px; } .wr svg { position: absolute; inset: 0; transform: rotate(-90deg); } .wr b { font: 600 3.5rem/1 'Fraunces', serif; letter-spacing: -.03em; }
.wire { position: absolute; left: -8px; top: 14px; bottom: 14px; display: flex; flex-direction: column; justify-content: space-between; } .wire i { width: 22px; height: 5px; border-radius: 5px; background: linear-gradient(#F7F3EA, #A9A390 60%, #D8D1C0); box-shadow: 0 1px 1px rgba(0, 0, 0, .25); }
.paper { position: relative; width: 206px; height: 262px; padding: 20px 18px 16px 34px; background: #FFFFFF; border-radius: 5px; box-shadow: 0 26px 36px -28px rgba(30, 36, 51, .7), 0 1px 3px rgba(30, 36, 51, .12); display: flex; flex-direction: column; justify-content: space-between; text-align: left; }
.paper::before { content: ""; position: absolute; left: 12px; top: 20px; bottom: 18px; width: 10px; background: repeating-linear-gradient(#1E2433 0 4px, transparent 4px 13px); } .paper::after { content: ""; position: absolute; right: 0; top: 0; border: 13px solid; border-color: #F6F1E7 #F6F1E7 #E4DCCB #E4DCCB; border-radius: 0 0 0 4px; }
.paper .rw { display: flex; align-items: center; gap: 9px; font-size: .74rem; font-weight: 650; } .paper .rw em { width: 15px; font-style: normal; text-align: right; } .paper .rw i { width: 18px; height: 18px; border-radius: 50%; border: 1.5px solid var(--a); } .paper .rw i.x { background: var(--ink); border-color: var(--ink); }
.paper .tp { font: 600 .9rem/1.28 'Fraunces', serif; padding-bottom: 7px; border-bottom: 1.4px solid #E7E0D1; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; } .paper .tp:last-child { border: 0; padding: 0; }
.ghost { width: 196px; height: 262px; border-radius: 6px 16px 16px 6px; border: 2px dashed #CDC3AF; display: grid; place-items: center; } .ghost span { width: 58px; height: 58px; border-radius: 50%; display: grid; place-items: center; background: var(--navy); color: #FFFFFF; } .ghost svg { width: 24px; height: 24px; }
.leaf { position: relative; width: 196px; height: 262px; border-radius: 14px; background: #FFFFFF; display: grid; place-items: center; padding-top: 62px; box-shadow: 0 26px 36px -28px rgba(30, 36, 51, .7), 0 1px 3px rgba(30, 36, 51, .12); overflow: hidden; }
.leaf i { position: absolute; left: 0; right: 0; top: 0; height: 62px; background: linear-gradient(120deg, var(--a), var(--b)); } .leaf i::after { content: ""; position: absolute; left: 44px; right: 44px; top: 24px; height: 13px; border-radius: 50%; background: radial-gradient(circle at 7px, #FFFDF8 6px, transparent 6.5px), radial-gradient(circle at calc(100% - 7px), #FFFDF8 6px, transparent 6.5px); }
.leaf b { font: 600 6rem/1 'Fraunces', serif; color: var(--a); }
.enter .job { animation: up .55s cubic-bezier(.2, .8, .2, 1) both; animation-delay: calc(var(--k) * 80ms); } @keyframes up { from { opacity: 0; transform: translateY(18px); } }
.enter .way .ln { stroke-dasharray: 1; animation: draw 1s ease-out both; }
@container (max-width: 820px) { .jobs { grid-template-columns: minmax(0, 1fr); grid-template-rows: none; row-gap: 44px; } .job { grid-row: auto; grid-template-rows: 304px auto auto; } .hh { padding: 24px 24px 0; } .hh h1 { font-size: 2.1rem; } }
"""

_HTML = '<div class="td" role="region" aria-label="Bugün"></div>'

_JS = r"""
const SKY = { morning: ["#2B5C7E", "#5B7F93", "#B98A5A"], day: ["#1F5C80", "#2F7391", "#4B8794"], evening: ["#141B36", "#33305C", "#7A4A63"] }
const WDS = ["Paz", "Pzt", "Sal", "Çar", "Per", "Cum", "Cmt"], WDL = ["Pazar", "Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi"]
const cover = (S, k) => { const [a, b] = S.covers[k % S.covers.length]; return `--a:${a};--b:${b}` }
const plus = (n) => { const t = new Date(); return new Date(t.getFullYear(), t.getMonth(), t.getDate() + n) }
const left = (n) => n === 0 ? "bugün" : n === 1 ? "yarın" : `${n} gün`
function hello() { const h = new Date().getHours(); return h < 5 ? "İyi geceler" : h < 12 ? "Günaydın" : h < 18 ? "İyi günler" : "İyi akşamlar" }

// Günlerin yolu: altı gün öncesinden son görünen sınava (en az iki, en çok altı hafta)
function road(S) {
  const last = S.exams.length ? S.exams[S.exams.length - 1].days : 0, ahead = Math.max(14, Math.min(42, last + 2)), n = ahead + 7
  const X = (d) => 40 + (d + 6) / (n - 1) * 920, Y = (d) => 168 + 20 * Math.sin(d * .42 + .5), step = Math.max(1, Math.round(ahead / 7))
  let line = `M-20 ${rnd(Y(-8))}`
  for (let d = -7; d <= ahead + 2; d += .5) line += `L${rnd(X(d))} ${rnd(Y(d))}`
  const evening = S.sky === "evening", at = (d) => `left:${rnd(X(d) / 10)}%;top:${rnd(Y(d))}px`
  const days = Array.from({ length: n }, (_, i) => i - 6).filter((d) => d).map((d) => { const D = plus(d), past = d < 0, w = past ? S.past[d + 6] : 0
    const say = past ? (w ? `${w} soru ve kart` : "çalışma yok") : "", lab = d > 0 && d % step === 0 && !S.exams.some((e) => Math.abs(e.days - d) < step * .6) ? `${D.getDate()} ${MON[D.getMonth()].slice(0, 3)}` : past && n < 32 ? WDS[D.getDay()] : ""
    return `<span class="dy ${past ? (w ? "done" : "off") : ""}" style="${at(d)}" title="${D.getDate()} ${MON[D.getMonth()]} ${WDL[D.getDay()]}${say ? `: ${say}` : ""}">${lab ? `<small>${lab}</small>` : ""}</span>` }).join("")
  const orb = evening ? `<circle cx="37" cy="37" r="21" fill="#F6EFD9"/><circle cx="30" cy="31" r="3.6" fill="#DDD3B8"/><circle cx="43" cy="40" r="5" fill="#DDD3B8"/><circle cx="35" cy="47" r="2.4" fill="#DDD3B8"/><circle cx="37" cy="37" r="30" fill="none" stroke="#F6EFD9" stroke-opacity=".28" stroke-width="5"/>`
    : `<circle cx="37" cy="37" r="19" fill="#F4C84B"/>${Array.from({ length: 12 }, (_, i) => { const a = i * Math.PI / 6; return `<path d="M${rnd(37 + 26 * Math.cos(a))} ${rnd(37 + 26 * Math.sin(a))}L${rnd(37 + 33 * Math.cos(a))} ${rnd(37 + 33 * Math.sin(a))}" stroke="#F4C84B" stroke-width="3.4" stroke-linecap="round"/>` }).join("")}`
  // aynı güne ya da yan yana düşen bayraklar iki kata ayrılır
  let prev = -99, up = 0
  const flags = S.exams.map((e) => { up = X(e.days) - prev < 150 ? (up + 1) % 2 : 0; prev = X(e.days); const top = 14 + up * 60
    return `<div class="fl${e.days > ahead * .72 ? " lf" : ""}" style="left:${rnd(X(e.days) / 10)}%;top:${top}px;height:${rnd(Y(e.days) - top)}px;${cover(S, e.cover)}"><button data-course="${esc(e.course)}" title="${e.ready[1] ? `${e.ready[0]} / ${e.ready[1]} hafta hazır. ` : ""}Dersi aç"><b>${esc(e.title)}</b><small>${esc(e.name)}, ${left(e.days)}</small>${e.ready[1] ? `<span class="rd" role="img" aria-label="${e.ready[0]} / ${e.ready[1]} hafta hazır">${Array.from({ length: e.ready[1] }, (_, k) => `<i class="${k < e.ready[0] ? "on" : ""}"></i>`).join("")}</span>` : ""}</button></div>` }).join("")
  return `<div class="scroll"><div class="road"><svg class="way" viewBox="0 0 1000 252" preserveAspectRatio="none" aria-hidden="true"><path d="${line}L1020 256L-20 256Z" fill="#FFFFFF" opacity=".08"/><path d="M-20 226C160 188 330 246 520 214S840 190 1020 224L1020 256L-20 256Z" fill="#FFFFFF" opacity=".07"/><path class="ln" pathLength="1" d="${line}" fill="none" stroke="#FFFDF8" stroke-opacity=".5" stroke-width="2.5" vector-effect="non-scaling-stroke"/></svg>
    ${days}<span class="sun" style="${at(0)}"><svg viewBox="0 0 74 74" aria-hidden="true">${orb}</svg><b>Bugün</b></span>${flags}</div></div>`
}

const LETTERS = [0, 2, 1, 3, 2, 0, 1, 3, 2]
const sheet = (style, filled) => `<span class="paper" style="${style}">${Array.from({ length: 9 }, (_, i) => `<span class="rw"><em>${i + 1}</em>${[0, 1, 2, 3].map((k) => `<i class="${i < filled && LETTERS[i] === k ? "x" : ""}"></i>`).join("")}</span>`).join("")}</span>`
function fan(n) {
  return `<span class="fan">${[-15, -10, -5, 15, 10, 5].map((r) => `<span style="--r:${r}deg"></span>`).join("")}<span class="f" style="--r:0deg"><b class="num">${n}</b><i>kart</i></span></span>`
}
// Tarihi yazılmamış sınav: ders renginde takvim yaprağı
const leaf = (S, t) => `<span class="leaf" style="${cover(S, t.cover)}"><i></i><b>?</b></span>`
function book(S, t) {
  return `<span class="bk" style="${cover(S, t.cover)}"><span class="cv2"><svg class="motif" viewBox="0 0 250 330" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${MOTIF[t.cover % MOTIF.length]().join("")}</svg><span class="wr">${ring(128, 9, (t.stage || 0) / 3, "rgba(255,253,248,.25)", "#FFFDF8")}<b>${t.weeks[0]}</b></span></span><span class="wire">${"<i></i>".repeat(11)}</span></span>`
}
function job(S, t, i) {
  const icon = { weak: I.target, cards: I.cards, exam: I.quiz }[t.mode] || { due: I.cards, half_cards: I.cards, course: I.plus, date: I.edit, notes: I.doc, wait: I.doc, rest: I.cards }[t.kind] || I.quiz
  const ghost = (ic) => `<span class="ghost"><span>${ic}</span></span>`
  const art = {
    half_exam: () => sheet("--a:#1F3A5F", Math.max(1, Math.round(9 * t.done / t.n))), half_cards: () => fan(t.n - t.done), due: () => fan(t.n),
    week: () => book(S, t), rehearsal: () => sheet(cover(S, t.cover), 0), wrongs: () => sheet("--a:#D0553A", 9), date: () => leaf(S, t), rest: () => ghost(I.tick),
    topics: () => `<span class="paper">${t.topics.slice(0, 5).map((x) => `<span class="tp">${esc(x[1])}</span>`).join("")}</span>`,
  }[t.kind]
  return `<button class="job" style="--k:${i}" data-job="${i}" ${S.busy ? "disabled" : ""}><span class="art">${art ? art() : ghost(I.plus)}</span><span class="nm">${esc(t.name)}<small>${t.sub.map(esc).join("<br>")}</small></span><span class="go2">${icon}${esc(t.go)}</span></button>`
}
function render(root) {
  const S = root._s, D = new Date(), a = [S.now[0] ? `${fmt(S.now[0])} soru` : "", S.now[1] ? `${fmt(S.now[1])} kart` : ""].filter(Boolean).join(", "), [s1, s2, s3] = SKY[S.sky]
  root.classList.toggle("enter", !root._drawn); root._drawn = true
  root.innerHTML = `<div class="hero" style="--s1:${s1};--s2:${s2};--s3:${s3}"><div class="hh"><div><h1>${hello()}, ${esc(S.name)}</h1><p>${D.getDate()} ${MON[D.getMonth()]} ${WDL[D.getDay()]}${a ? `, bugün ${a} çalıştın` : ""}</p></div></div>${road(S)}</div>
    <h2 class="t2">${S.jobs[0].kind === "rest" ? "Bugünün işleri bitti" : S.jobs.some((t) => !["course", "notes", "wait", "date"].includes(t.kind)) ? "Bugün bunlara çalış" : "Buradan başla"}</h2><div class="jobs" style="--n:${S.jobs.length}">${S.jobs.map((t, i) => job(S, t, i)).join("")}</div>`
  const sc = root.querySelector(".scroll"); if (sc) sc.scrollLeft = 0
}
export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const root = parentElement.querySelector(".td")
  if (!root || !data) return
  const h = new Date().getHours(), sky = h >= 5 && h < 11 ? "morning" : h >= 11 && h < 17 ? "day" : "evening"
  if (root._s && root._tok === data.tok) { root._s.fire = setTriggerValue; return }
  root._s = { ...data, sky, busy: false, fire: setTriggerValue }; root._tok = data.tok
  render(root)
  root.onclick = (ev) => { const S = root._s, t = ev.target.closest("[data-job],[data-course]")
    if (!t || S.busy) return
    const k = String(Date.now())
    if ("course" in t.dataset) return S.fire("act", JSON.stringify({ do: "course", id: t.dataset.course, k }))
    S.fire("act", JSON.stringify({ do: "task", i: +t.dataset.job, k })) }
}
"""

_VIEW = Component("nr_today", html=_HTML, css=kit.CSS + _CSS, js=kit.JS + _JS)


def view(key: str, data: dict) -> str | None:
    """Ekranı çizer; tıklanan eylemin JSON'u ya da None. data: tok, name, covers, exams (today.exams), past (son altı günün
    çalışma sayısı, eskiden yeniye), now [soru, kart] (bugün), jobs (guide.jobs: plan + yazıları)."""
    res = _VIEW(key=key, data=data, on_act_change=lambda: None)
    return getattr(res, "act", None) or None
