"""Sınav Hazırla'nın seçim ekranı (Streamlit özel bileşeni, CCv2; sayfa src/ui/pages/exam.py, ortak parçalar kit.py).

Üstte kapsam: bütün notlar ya da bir ders (ders rengiyle), altında o kapsamın notları; istenirse konular. Solda cevap kâğıdı
canlı önizleme: kaç soru, hangi düzeyden kaç tane. Sağda düzey, soru sayısı ve anahtarlar (Derslerim'deki hazırlık ekranıyla
aynı parçalar). Hiçbir not seçili değilse kapsamın bütün notları. Seçim tarayıcıda; Python'a yalnızca "başla" gelir.
Tetik (setTriggerValue "act", JSON): {"do": "start", "docs", "topics": [[belge, konu]], "level", "n", "unseen", "figs", "grp"}.
"""

from __future__ import annotations

from src.ui import kit
from src.ui.shelf import Component

_CSS = """
:host { display: block; }
.ex { position: relative; container-type: inline-size; color: #1E2433; font-family: 'Instrument Sans', sans-serif; --a: #1F3A5F; --b: #16294A;
  --ink: #1E2433; --sub: #5B6070; --mute: #7D8290; --line: #E7E0D1; --soft: #F1ECE2; --navy: #1F3A5F; }
.hd { display: flex; align-items: center; margin: 10px 6px 20px; } .hd h1 { position: relative; isolation: isolate; font: 600 1.95rem/1.2 'Fraunces', serif; letter-spacing: -.015em; }
.hd h1::after { content: ""; position: absolute; z-index: -1; left: -3px; right: -3px; bottom: 1px; height: 13px; border-radius: 3px 8px 4px 7px; background: #F4C84B; opacity: .6; transform: rotate(-.6deg); }
/* kapsam: dersler renkli haplar; seçili dersin notları altında */
.grs { display: flex; flex-wrap: wrap; gap: 10px; margin: 0 2px 16px; }
.grs button { position: relative; overflow: hidden; display: inline-flex; align-items: center; gap: 11px; height: 48px; padding: 0 22px 0 18px; border-radius: 999px; background: #ECE6DA; font-size: .95rem; font-weight: 600; transition: background .15s; } .grs button:hover { background: #E1D9C9; }
.grs i { width: 12px; height: 12px; border-radius: 50%; background: var(--c); } .grs small { font-weight: 500; font-size: .84rem; color: var(--sub); } .grs .on { background: linear-gradient(120deg, var(--c), var(--d)); color: #FFFDF8; } .grs .on i { background: #F4C84B; } .grs .on small { color: rgba(255, 253, 248, .82); }
.nts { display: flex; flex-wrap: wrap; gap: 8px; max-height: 128px; overflow-y: auto; margin: 0 2px; padding: 2px; scrollbar-width: thin; scrollbar-color: #D8CDB8 transparent; }
.nts button { display: inline-flex; align-items: center; gap: 8px; max-width: 300px; height: 36px; padding: 0 15px; border-radius: 999px; font-size: .87rem; font-weight: 550; color: #4A4F5E; box-shadow: inset 0 0 0 1px #D9D0BE; transition: background .15s; } .nts button:not(.on):hover { background: #FFFDF8; }
.nts span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .nts .on { background: var(--ink); color: #FFFDF8; box-shadow: none; } .nts svg.i { width: 13px; height: 13px; stroke-width: 3; } .nts small { font-size: .8rem; opacity: .7; }
.tp1 { margin: 16px 2px 0; } .tp1 > button { display: inline-flex; align-items: center; gap: 9px; height: 36px; padding: 0 4px; font-size: .9rem; font-weight: 650; color: var(--navy); } .tp1 > button svg.i { transition: transform .15s; } .tp1 > button[aria-expanded="true"] svg.i { transform: rotate(90deg); } .tp1 .nts { margin: 6px 0 0; max-height: 172px; }
.prep { margin-top: 34px; } .sq.lv0 { --a: #5E93D6; } .sq.lv1 { --a: #2A6FC4; } .sq.lv2 { --a: #17427F; } .sq .wk { color: var(--a); }
.none1 { padding: 70px 20px; text-align: center; color: var(--sub); font-size: 1rem; line-height: 1.6; } .none1 .btn { margin-top: 18px; height: 46px; border-radius: 999px; }
@container (max-width: 900px) { .prep { grid-template-columns: minmax(0, 1fr); gap: 34px; } }
@container (max-width: 520px) { .nums { gap: 24px; } }
"""

_HTML = '<div class="ex" role="region" aria-label="Sınav hazırla"></div>'

_JS = r"""
const LVN = [["easy", "Kolay"], ["medium", "Orta"], ["hard", "Zor"]]
const inGroup = (S) => S.grp ? S.docs.filter((d) => d.group === S.grp) : S.docs
const scoped = (S) => { const ds = inGroup(S), on = ds.filter((d) => S.sel.includes(d.id)); return on.length ? on : ds }
const isT = (S, d, t) => S.topics.some(([a, b]) => a === d && b === t)
function ready(S) {  // seçimdeki hazır soru: düzey düzey (konu seçiliyse o konuların)
  const ds = scoped(S), picked = ds.flatMap((d) => d.topics.filter((t) => isT(S, d.id, t.t)))
  const both = (S.joint || []).filter((j) => j.docs.every((x) => ds.some((d) => d.id === x)))  // notları birlikte isteyenler: hepsi seçiliyse
  return [0, 1, 2].map((i) => picked.length ? picked.reduce((a, t) => a + t.lv[i], 0) : [...ds, ...both].reduce((a, d) => a + (S.unseen ? d.un : d.lv)[i], 0))
}
function view(S) {
  if (!S.docs.length) return `<div class="hd"><h1>Sınav hazırla</h1></div><div class="none1">Sınav için önce bir ders notu gerekiyor.<br><button class="btn pri" data-notes>${I.plus}Not ekle</button></div>`
  const g = S.groups.find((x) => x.key === S.grp), ds = scoped(S), all = inGroup(S), rd = ready(S), tot = rd[0] + rd[1] + rd[2]
  const topicN = ds.reduce((a, d) => a + d.topics.filter((t) => isT(S, d.id, t.t)).length, 0), some = ds.length < all.length
  const need = S.level ? LVN.map(([k]) => k === S.level ? S.n : 0) : S.mix[S.n], lack = need.reduce((a, x, i) => a + Math.max(0, x - rd[i]), 0)
  const who = need.flatMap((k, i) => Array(k).fill(i))
  const slots = Array.from({ length: 20 }, (_, i) => `<div class="sq${i < S.n ? ` lv${who[i]}${i >= (S.drawn || 0) ? " nw" : ""}` : " off"}" style="--k:${i - (S.drawn || 0)}"><span class="wk">${i < S.n && (who[i] !== who[i - 1] || i === 10) ? LVN[who[i]][1] : ""}</span><span class="no num">${i + 1}</span><i>A</i><i>B</i><i>C</i><i>D</i></div>`).join("")
  S.drawn = S.n
  const title = g ? g.name : "Bütün notlar", what = topicN ? `${topicN} konu` : some ? (ds.length === 1 ? ds[0].name : `${ds.length} not`) : `${all.length} not, hepsi`
  const many = !S.grp && S.groups.length > 0  // bütün notlar: liste uzun, istenince açılır
  const chips = many && !S.list ? `<div class="tp1" style="margin-top:0"><button data-list aria-expanded="false">${I.open}Not seç</button></div>` : all.length > 1 || S.grp ? `<div class="nts" role="group" aria-label="Notlar">${all.map((d) => { const on = S.sel.includes(d.id); return `<button class="${on ? "on" : ""}" data-doc="${esc(d.id)}" aria-pressed="${on}" title="${esc(d.name)}">${on ? I.tick : ""}<span>${esc(d.name)}</span></button>` }).join("")}</div>` : ""
  const canT = ds.length <= 6 && (S.grp || S.list || !many)
  const topics = canT ? `<div class="tp1"><button data-topics aria-expanded="${!!S.open}">${I.open}${topicN ? `${topicN} konu seçili` : "Konu seç"}</button>${S.open ? `<div class="nts" role="group" aria-label="Konular">${ds.flatMap((d) => d.topics.map((t) => { const on = isT(S, d.id, t.t); return `<button class="${on ? "on" : ""}" data-td="${esc(d.id)}" data-t="${esc(t.t)}" aria-pressed="${on}" title="${esc(t.t)}${ds.length > 1 ? ` (${esc(d.name)})` : ""}">${on ? I.tick : ""}<span>${esc(t.t)}</span><small class="num">${t.lv[0] + t.lv[1] + t.lv[2]}</small></button>` })).join("")}</div>` : ""}</div>` : ""
  const lv = [["", "Karışık", tot, bars([13, 21, 9])], ...LVN.map(([k, l], i) => [k, l, rd[i], bars([9, 15, 21], i + 1)])]
  const hint = lack ? `${lack === S.n ? "Bu seçimde hazır soru yok" : `${lack} hazır soru eksik`}. ${S.level ? (S.off ? lack === S.n ? "Başka bir düzey ya da not seç." : "Sınavı açınca hazır olanlarla başlayabilirsin." : "Sınavı açınca yeni soru yazılabilir; birkaç dakika sürer.") : "Yerlerine en yakın düzeyden soru konur" + (S.off ? "." : "; o da yetmezse yeni soru yazılabilir.")}` : ""
  return `<div class="hd"><h1>Sınav hazırla</h1></div>
    ${S.groups.length ? `<div class="grs" role="group" aria-label="Kapsam">${[{ key: "", name: "Bütün notlar", c: ["#1F3A5F", "#16294A"] }, ...S.groups].map((x) => `<button class="${S.grp === x.key ? "on" : ""}" style="--c:${x.c[0]};--d:${x.c[1]}" data-grp="${esc(x.key)}" aria-pressed="${S.grp === x.key}"><i></i>${esc(x.name)}${x.when ? `<small>${esc(x.when)}</small>` : ""}</button>`).join("")}</div>` : ""}
    ${chips}${topics}
    <div class="prep" style="--a:${g ? g.c[0] : "#1F3A5F"}"><div class="sheet" role="img" aria-label="Önizleme: ${S.n} soru, ${need.map((k, i) => k ? `${k} ${LVN[i][1].toLocaleLowerCase("tr")}` : "").filter(Boolean).join(", ")}"><div class="sh"><div><small>${g && g.key !== "diger" ? "Ders" : "Notlar"}</small><b title="${esc(title)}">${esc(title)}</b></div><div><small>Kapsam</small><b title="${esc(what)}">${esc(what)}</b></div><div><small>Soru</small><b class="num">${S.n}</b></div></div><div class="slots">${slots}</div></div>
      <div class="opts"><div><h3>Zorluk</h3><div class="lvl" role="group">${lv.map(([k, l, c, b]) => `<button class="${S.level === k ? "on" : ""}" data-level="${k}" aria-pressed="${S.level === k}"><span class="c">${b}</span>${l}<small class="num">${fmt(c)} hazır</small></button>`).join("")}</div></div>
        ${numbers({ n: S.n }, S.sizes)}
        <div style="display:grid;gap:14px"><button class="sw" role="switch" aria-checked="${!!S.unseen}" data-sw="unseen"><i></i>Yalnızca görmediğim sorular</button>
        ${ds.some((d) => d.figs) ? `<button class="sw" role="switch" aria-checked="${!!S.figs}" data-sw="figs"><i></i>Görselli sorular da olsun</button>` : ""}</div>
        <div>${hint ? `<p class="hint" style="margin-bottom:14px">${hint}</p>` : ""}<button class="go1" data-start ${S.busy ? "disabled" : ""}>${S.busy ? '<span class="busy"></span>Hazırlanıyor…' : `${I.quiz}Sınavı hazırla`}</button></div></div></div>`
}
export default function (component) {
  const { data, parentElement, setTriggerValue } = component, root = parentElement.querySelector(".ex")
  if (!root || !data) return
  if (root._s && root._tok === data.tok) { root._s.fire = setTriggerValue; return }
  const P = data.pick || {}
  const S = root._s = { grp: "", sel: [], topics: [], level: "", n: 10, unseen: false, figs: false, k: 0, ...data, ...P, busy: false, fire: setTriggerValue }
  root._tok = data.tok
  if (S.grp && !S.groups.some((g) => g.key === S.grp)) S.grp = ""
  S.open = S.topics.length > 0; S.list = S.sel.length > 0
  S.docs.sort((a, b) => a.name.localeCompare(b.name, "tr", { numeric: true }))
  const draw = () => {
    const keep = [...root.querySelectorAll(".nts")].map((e) => e.scrollTop)
    root.innerHTML = view(S); root.querySelectorAll(".nts").forEach((e, i) => { e.scrollTop = keep[i] || 0 })
  }
  draw()
  const flip = (xs, x) => xs.includes(x) ? xs.filter((y) => y !== x) : [...xs, x]
  const trim = () => { const ids = new Set(scoped(S).map((d) => d.id)); S.topics = S.topics.filter(([d]) => ids.has(d)) }
  root.onclick = (ev) => {
    const t = ev.target.closest("button"); if (!t || S.busy) return
    const d = t.dataset, has = (k) => k in d
    if (has("grp")) { S.grp = d.grp; S.sel = []; S.topics = []; S.open = S.list = false }
    else if (has("doc")) { S.sel = flip(S.sel, d.doc); trim() }
    else if (has("list")) S.list = true
    else if (has("topics")) S.open = !S.open
    else if (has("t")) S.topics = isT(S, d.td, d.t) ? S.topics.filter(([a, b]) => a !== d.td || b !== d.t) : [...S.topics, [d.td, d.t]]
    else if (has("level")) S.level = d.level
    else if (has("set")) S.n = +d.v
    else if (has("sw")) S[d.sw] = !S[d.sw]
    else if (has("notes")) return S.fire("act", JSON.stringify({ do: "notes", k: Date.now() }))
    else if (has("start")) { S.busy = true; draw(); return S.fire("act", JSON.stringify({ do: "start", k: Date.now(), grp: S.grp, sel: S.sel, docs: scoped(S).map((x) => x.id), topics: S.topics, level: S.level, n: S.n, unseen: S.unseen, figs: S.figs })) }
    const at = JSON.stringify([d.grp, d.doc, d.td, d.t, d.level, d.v, d.sw, "topics" in d])
    draw()
    ;[...root.querySelectorAll("button")].find((b) => { const e = b.dataset; return JSON.stringify([e.grp, e.doc, e.td, e.t, e.level, e.v, e.sw, "topics" in e]) === at })?.focus({ preventScroll: true })
  }
}
"""

_VIEW = Component("nr_examset", html=_HTML, css=kit.CSS + _CSS, js=kit.JS + _JS)


def view(key: str, data: dict) -> str | None:
    """Ekranı çizer; "başla" JSON'u ya da None. data: tok, groups [{key, name, c: [açık, koyu], when}], docs [{id, name, group,
    lv, un: [kolay, orta, zor], figs, topics: [{t, lv}]}], joint [{docs, lv, un}] (notları birlikte isteyen sorular), sizes, mix {soru sayısı: [kolay, orta, zor]}, pick (önceki seçim)."""
    return getattr(_VIEW(key=key, data=data, on_act_change=lambda: None), "act", None) or None
