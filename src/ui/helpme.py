"""Bunu anlamadım penceresi: sonuç ekranı (quiz.results) ve yanlış defteri (pages/history.py) aynı pencereyi açar.

Üstte sorunun anlatımı (src/explain.py: notun sayfasına dayanır, cevabı bilmeden çözen modelin cevabı anahtarla aynıysa
gösterilir), altında havuzdan aynı bilgiyi (yoksa aynı konuyu) soran bir soru. Buradaki deneme kaydedilmez. Model kapalıysa soruyla hazır gelen
bilgiler (şık notu, çözüm adımları, kaynak cümle) aynı düzende gösterilir."""

from __future__ import annotations

import streamlit as st

from src import config, explain
from src.ui import components as C
from src.ui import data, style

CSS = """<style>
.xp { font-size: 1rem; line-height: 1.6; color: #1E2433; }
.xp .big { font: 600 1.28rem/1.42 'Fraunces', serif; letter-spacing: -.01em; margin: 0 0 1.3rem; }
.xp ol { list-style: none; margin: 0 0 1.4rem; padding: 0; counter-reset: s; }
.xp ol li { position: relative; counter-increment: s; padding: 0 0 1rem 2.9rem; margin: 0; }
.xp ol li::before { content: counter(s); position: absolute; left: 0; top: -.1rem; width: 1.9rem; height: 1.9rem; border-radius: 50%; display: grid; place-items: center;
  background: #1F3A5F; color: #FFFDF8; font: 600 .9rem/1 'Fraunces', serif; z-index: 1; }
.xp ol li:not(:last-child)::after { content: ""; position: absolute; left: .9rem; top: 1.7rem; bottom: .1rem; border-left: 2px dotted #B9C4D3; }
.xp ol li:last-child { padding-bottom: 0; }
.xp .mine { display: grid; grid-template-columns: 1.9rem 1fr; gap: 1rem; margin: 0 0 1.4rem; }
.xp .mine i { width: 1.9rem; height: 1.9rem; border-radius: 50%; display: grid; place-items: center; font: 600 .9rem/1 'Instrument Sans', sans-serif; color: #A5331F; border: 1.8px solid #C23B26; }
.xp .mine s { color: #6B6F7B; text-decoration-color: #C23B26; }
.xp .src { margin: 0 0 1.4rem; } .xp .src small, .xp .keep small { display: block; font-size: .84rem; color: #5B6070; margin-bottom: .15rem; }
.xp .keep { font-weight: 650; }
.xp-q { margin: .2rem 0 .5rem; font-size: 1rem; line-height: 1.55; color: #1E2433; } .xp-q h4 { font: 600 1.28rem/1.3 'Fraunces', serif; margin: 0 0 .7rem; padding: 0; }
.st-key-xp_opts { gap: .5rem; } .st-key-xp_opts button { justify-content: flex-start; text-align: left; min-height: 2.9rem; border-radius: 14px; }
.st-key-xp_opts button p { text-align: left; line-height: 1.4; }
.st-key-xp_opts button > div, .st-key-xp_opts button [data-testid="stMarkdownContainer"] { justify-content: flex-start; }
</style>"""


def _said(it: dict, picked: int | None, rec: dict | None) -> tuple[str, str]:
    """(anlatımın HTML'i, altındaki uyarı). rec yoksa ya da denetimden geçmediyse sorunun hazır bilgileri."""
    q, srcs = it["q"], data.sources(it)
    mine = f'<s>{C.t(q["options"][picked])}</s><br>' if picked is not None else ""
    if rec and rec["ok"]:
        quotes, warn = [(rec["quote"], rec["page"])] if rec["quote"] else srcs[:1], ""
        idea, steps, why, keep = rec["idea"], rec["steps"], rec["why_not"], rec["remember"]
    else:
        notes = q.get("option_notes") or []
        idea, steps, keep, quotes = f'Doğrusu: {q["options"][q["answer_index"]]}', q.get("solution") or [], "", srcs
        why = notes[picked] if picked is not None and picked < len(notes) else ""
        warn = ("Anlatımı yazan model bu soruda başka bir cevaba ulaştı, o yüzden anlatımı göstermiyoruz. Soru hatalı "
                "olabilir; “Hatalı bildir” ile incelemeye gönderebilirsin." if rec else
                "Bu kurulumda yapay zekâ anahtarı yok; sorunun kendi notları gösteriliyor." if config.offline() else
                "Ayrıntılı anlatım şu an yazılamadı; sorunun kendi notları gösteriliyor. Biraz sonra yeniden deneyebilirsin.")
    out = [f'<p class="big">{C.t(idea)}</p>']
    if steps:
        out.append("<ol>" + "".join(f"<li>{C.t(s)}</li>" for s in steps) + "</ol>")
    if why:
        out.append(f'<div class="mine"><i>{C.LETTERS[picked]}</i><div>{mine}{C.t(why)}</div></div>')
    if quotes:
        out.append('<div class="src">' + "".join(f'<small>Notunda{f", {p}. sayfa" if p else ""}</small><span class="nr-hl">{C.t(x)}</span>'
                                                 for x, p in quotes[:2]) + "</div>")
    if keep:
        out.append(f'<div class="keep"><small>Aklında kalsın</small>{C.t(keep)}</div>')
    return '<div class="xp">' + "".join(out) + "</div>", warn


def _twin(it: dict, skip: set[str]) -> None:
    """Benzer soru: şıkka basınca doğrusu görünür (kayıt yok)."""
    if "xp_twin" not in st.session_state:
        st.session_state.xp_twin = (explain.similar(it, skip, {r["id"] for r in data.study()[0]}) or {}).get("id")
    from src.request import all_items
    o = all_items().get(st.session_state.xp_twin)
    if not o:
        st.caption("Bu konudan başka hazır soru yok.")
        return
    q, tried = o["q"], st.session_state.get("xp_tried")
    st.space("small")
    head = "Şimdi benzerini dene" if explain.close(it, o) else "Aynı konudan bir soru dene"
    style.html(f'<div class="xp-q"><h4>{head}</h4>{C.q_html(q["question"])}{C.figure_html(o)}</div>')
    if tried is None:
        with st.container(key="xp_opts"):
            for j, x in enumerate(q["options"]):
                st.button(f"**{C.LETTERS[j]}**  {C.opt_md(x)}", key=f"xp_{o['id']}_{j}", width="stretch",
                          on_click=lambda j=j: st.session_state.update(xp_tried=j))
        return
    style.html(C._options(q, True, tried))
    src = data.sources(o)
    if src and tried != q["answer_index"]:
        style.html(f'<div class="xp" style="margin-top:.9rem"><div class="src" style="margin:0"><small>Notunda{f", {src[0][1]}. sayfa" if src[0][1] else ""}'
                   f'</small><span class="nr-hl">{C.t(src[0][0])}</span></div></div>')
    st.caption("Bu deneme sınav sonuçlarına yazılmaz.")


@st.dialog("Bunu anlamadım", width="medium")
def _window(it: dict, picked: int | None, skip: set[str]) -> None:
    style.html(CSS)
    if "xp_rec" not in st.session_state:
        with st.spinner("Notuna bakılıyor, anlatım yazılıyor (yaklaşık 10 saniye)"):
            st.session_state.xp_rec = explain.make(it, picked)
    body, warn = _said(it, picked, st.session_state.xp_rec)
    style.html(body)
    if warn:
        st.caption(warn)
    _twin(it, skip)


def show(it: dict, picked, skip: set[str] = frozenset()) -> None:
    """Pencereyi açar. picked: öğrencinin şıkkı (boşsa None); skip: benzer soru olarak gelmeyecekler (açık sınav)."""
    for k in ("xp_rec", "xp_twin", "xp_tried"):
        st.session_state.pop(k, None)
    _window(it, picked if isinstance(picked, int) and picked != it["q"]["answer_index"] else None, set(skip))


def can(it: dict) -> bool:
    return explain.can(it) and not C.figure_html(it)
