"""Sınavlarım: geçmiş sınavlar ve yanlış defteri. LLM yok.

Geçmiş sınav, kayıtlı cevaplarla Sınav sayfasının sonuç ekranında yeniden açılır ("past": yeniden kaydedilmez, yarım kalan
sınava dokunmaz). Yanlışlardan sınav: havuzdaki aynı sorular (request.fixed), yeni soru üretilmez.
"""

import datetime
import hashlib
import json

import streamlit as st

from src import confusions, explain, past, reviewsheet
from src import request as R
from src.cards import card_ok
from src.ui import components as C
from src.ui import courseview, data, helpme, historyview, reader, style
from src.ui.shelf import palette

_CSS = """<style>
.block-container { max-width: none; width: min(1240px, calc(100vw - 300px)); margin: 0 auto; padding-left: 2.5rem; padding-right: 2.5rem; }
@media (max-width: 768px) { .block-container { width: 100%; padding-left: 1rem; padding-right: 1rem; } }
</style>"""


def _mark(res: str, ans, it: dict | None) -> list:
    """Kâğıttaki bir satır: [sonuç, verilen şık, doğru şık, şık sayısı]; şıksız soruda şık sayısı 0."""
    q = (it or {}).get("q", {})
    if q.get("type") == "multiple_choice" and q.get("options"):
        return [res, ans if isinstance(ans, int) else None, q["answer_index"], len(q["options"])]
    if q.get("type") == "true_false":
        side = {"true": 0, "false": 1}
        return [res, side.get(ans), side.get(q.get("answer")), 2]
    return [res, None, None, 0]


@st.cache_data(ttl=120, show_spinner=False)
def _exams(user: str, docs: tuple[str, ...], n_rows: int) -> list[dict]:
    """Görülebilen notlardan yapılmış biten sınavlar (n_rows: yeni kayıt gelince önbellek yenilenir)."""
    from src import courses as CO
    from src.mastery import user_rows
    items, meta, seen = R.all_items(), data.doc_meta(), set(docs)
    courses, out = CO.all_courses(user), []
    for e in past.exams(user_rows(user)[0]):
        req = R.load(e["req"])
        if not req or not set(req["params"]["docs"]) <= seen:
            continue
        own = req["params"]["docs"]
        k = next((i for i, c in enumerate(courses) if set(own) <= {n["doc"] for n in c["notes"]}), None)
        if k is not None:
            title, color, group = courses[k]["name"], courseview.COVERS[k % len(courseview.COVERS)][0], courses[k]["id"]
        else:
            title = data.short(own[0]) if len(own) == 1 else f"{len(own)} not"
            color = palette(own[0], meta.get(own[0], {}).get("order"))[3] if len(own) == 1 else "#3E4A5E"
            group = "diger"
        weeks = (req["params"].get("course") or {}).get("weeks") or []
        sub = (f"{weeks[0]}. hafta" if len(weeks) == 1 else f"{len(weeks)} hafta" if weeks else
               data.short(own[0]) if k is not None and len(own) == 1 else "")
        out.append({**e, "title": title, "sub": sub, "color": color, "group": group,
                    "sheet": [_mark(res, ans, items.get(q)) for q, res, ans in e["marks"]]})
    return out


@st.cache_data(ttl=120, show_spinner=False)
def _wrongs(user: str, docs: tuple[str, ...], n_rows: int, n_cards: int) -> tuple[list[dict], int]:
    """Defterdeki sorular, ekrana hazır (soru metni ve şıklar HTML). İncelemede olan / çıkarılan sorular girmez."""
    from src import cards as K
    from src.mastery import question_states, topic_of, user_rows
    rows, items, blocked = user_rows(user)[0], R.all_items(), R.blocked_ids()
    left, fixed = past.wrongs(rows, question_states(rows, K.history(user=user)))
    out = []
    for w in left:
        it = items.get(w["id"])
        if not it or it["doc"] not in docs or w["id"] in blocked:
            continue
        q, page = it["q"], it.get("check", {}).get("evidence_page")
        topic, pick, notes = topic_of(page, data.topics(it["doc"])), w["answer"], q.get("option_notes") or []
        row = {"id": w["id"], "kind": w["kind"], "t": w["t"], "doc": it["doc"], "key": f"{it['doc']}|{topic}", "topic": topic,
               "page": page, "level": (C.DIFF_TR.get(q.get("difficulty")) or "").lower(), "q": C.q_html(q["question"]),
               "fig": C.figure_html(it), "opts": None, "right": None, "pick": None, "mine": "", "answer": "", "why": "",
               "steps": [C.t(s) for s in q.get("solution") or []], "src": [C.t(x) for x, _ in data.sources(it)], "help": helpme.can(it)}
        if q["type"] == "multiple_choice":
            row.update(opts=[C._fmt(o) for o in q["options"]], right=q["answer_index"], pick=pick if isinstance(pick, int) else None)
            if isinstance(pick, int) and pick != q["answer_index"] and pick < len(notes) and notes[pick]:
                row["why"] = C.t(notes[pick])
        elif q["type"] == "true_false":
            row.update(opts=["Doğru", "Yanlış"], right=0 if q["answer"] == "true" else 1, pick={"true": 0, "false": 1}.get(pick))
        else:
            row.update(mine=C.t(pick) if pick else "", answer=C.expected(q))
        out.append(row)
    return out, fixed


@st.cache_data(ttl=120, show_spinner=False)
def _mix(user: str, docs: tuple[str, ...], n_rows: int, n_cards: int) -> list[dict]:
    """Karıştırdıkları (src/confusions.py), düz metin: çiftte iki kavramın notundaki cümlesi, yargıda kaynak cümle. Notta
    cümlesi bulunmayan kavramda sorunun o şıkka yazdığı not (mine_note); o da yoksa çift gösterilmez."""
    from src import cards as K
    from src.mastery import question_states, user_rows
    from src.review_store import load_chunks
    rows, items, blocked, chunks = user_rows(user)[0], R.all_items(), R.blocked_ids(), list(load_chunks().values())
    out = []
    for e in confusions.collect(rows, question_states(rows, K.history(user=user)), items, lambda it: it["doc"] in docs and it["id"] not in blocked):
        page = dict(data.sources(items[e["ids"][0]])).get(e["quote"], items[e["ids"][0]].get("check", {}).get("evidence_page"))
        row = {"kind": e["kind"], "doc": e["doc"], "ids": e["ids"], "n": e["n"], "t": e["t"], "note": e["note"], "play": confusions.questions(e, items, blocked)}
        if e["kind"] == "pair":
            text, where = confusions.about(e["mine"], e["doc"], items, [c for c in chunks if c["doc"] == e["doc"]])
            if not text and not e["note"]:
                continue
            row.update(right=e["right"], right_text=e["quote"], right_page=page, mine=e["mine"], mine_text=text or e["note"], mine_page=where, mine_note=not text)
        else:
            row.update(text=e["text"], true=e["true"], quote=e["quote"], page=page)
        out.append(row)
    return out


@st.cache_data(ttl=300, show_spinner="Kâğıt hazırlanıyor…")
def _sheet_pdf(user: str, docs: tuple[str, ...], title: str, day: str, n_rows: int, n_cards: int) -> tuple[bytes, dict, bytes] | None:
    """Seçilen notların son tekrar kâğıdı → (pdf, bilgi, sayfanın küçük resmi)."""
    import pymupdf

    from src import cards as K
    from src.mastery import kept_requests, question_states, result, topic_of, user_rows
    rows, items, blocked, told = user_rows(user)[0], R.all_items(), R.blocked_ids(), explain.saved()
    kept, missed, facts = kept_requests(rows), {}, []
    for r in rows:
        if result(r, kept) == "bad":
            missed[r["id"]] = missed.get(r["id"], 0) + 1
    for w in past.wrongs(rows, question_states(rows, K.history(user=user)))[0]:
        it = items.get(w["id"])
        if not it or it["doc"] not in docs or w["id"] in blocked:
            continue
        notes, a = it["q"].get("option_notes") or [], w["answer"]
        rec = told.get((w["id"], a if isinstance(a, int) else None)) or {}
        trap = rec["remember"] if rec.get("ok") else notes[a] if isinstance(a, int) and a < len(notes) and not confusions.combo_note(notes[a]) else ""
        for quote, page in data.sources(it)[:2]:
            if not (text := reviewsheet.sentence(quote, it["q"])):
                continue
            facts.append({"doc": data.short(it["doc"]), "topic": topic_of(page, data.topics(it["doc"])), "text": text, "page": page,
                          "trap": trap, "kind": w["kind"], "n": missed.get(w["id"], 0), "t": w["t"]})
            trap = ""
    pairs = [m for m in _mix(user, docs, n_rows, n_cards) if m["kind"] == "pair"]
    if not facts:
        return None
    pdf, info = reviewsheet.build(title, day, facts, pairs)
    return pdf, info, pymupdf.open(stream=pdf)[0].get_pixmap(dpi=110).tobytes("png")


@st.dialog("Son tekrar kâğıdı", width="large")
def _sheet(wrongs: list[dict]) -> None:
    """Hangi dersin kâğıdı? Ders (yanlışı olan notlarıyla), derse bağlı olmayan not tek başına."""
    have, choices = {w["doc"] for w in wrongs}, {}
    for c in data.course_boards():
        if own := tuple(n["doc"] for n in c["notes"] if n["doc"] in have):
            choices[c["name"]] = own
    used = {d for own in choices.values() for d in own}
    choices.update({data.short(d): (d,) for d in sorted(have - used)})
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        name = st.selectbox("Hangi ders?", list(choices), key="sheet_of")
        (rows, card_rows, _), day = data.study(), datetime.date.today()
        got = _sheet_pdf(data.uid(), choices[name], name, day.strftime("%d.%m.%Y"), len(rows), len(card_rows))
        if not got:
            st.caption("Bu derste kâğıda konacak yanlış yok.")
            return
        pdf, info, png = got
        parts = ([f"{info['pairs']} karıştırdığın çift"] if info["pairs"] else []) + [f"yanlışlarından {info['facts']} bilgi"]
        st.markdown(f"Tek sayfada {' ve '.join(parts)}. Her cümle kendi notundan, yanında sayfa numarası var." +
                    (f" {info['left']} bilgi sığmadı; onlar yanlış defterinde." if info["left"] else ""))
        st.download_button("PDF indir", pdf, file_name="son_tekrar.pdf", mime="application/pdf", icon=":material/download:",
                           type="primary", width="stretch", on_click="ignore", key="sheet_dl")
    right.image(png, width="stretch")


def _payload() -> tuple[dict, list[dict]]:
    docs, (rows, card_rows, _) = tuple(sorted(data.visible())), data.study()
    exams = _exams(data.uid(), docs, len(rows))
    wrongs, fixed = _wrongs(data.uid(), docs, len(rows), len(card_rows))
    mix, groups = _mix(data.uid(), docs, len(rows), len(card_rows)), {}
    for e in exams:
        groups.setdefault(e["group"], {"key": e["group"], "name": e["title"] if e["group"] != "diger" else "Dersi olmayanlar",
                                       "color": e["color"] if e["group"] != "diger" else "#A49E8F"})
    out = {"exams": [{"i": i, "marks": e["sheet"], **{k: e[k] for k in ("title", "sub", "color", "group", "t", "n", "ok", "bad", "blank", "retry")}}
                     for i, e in enumerate(exams)],
           "groups": list(groups.values()), "wrongs": wrongs, "fixed": fixed,
           "docs": {d: data.short(d) for d in {w["doc"] for w in wrongs}},
           "mix": [{**m, **{k: C.t(m[k]) for k in ("right", "right_text", "mine", "mine_text", "text", "note", "quote") if m.get(k)}} for m in mix]}
    out["tok"] = hashlib.sha1(json.dumps(out, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    out["at"] = st.session_state.get("history_at")
    return out, exams


def _act(raw: str, exams: list[dict], wrongs: list[dict]) -> None:
    a = json.loads(raw)
    st.session_state.history_at = a.get("at")  # okuyucudan ya da sınavdan dönünce aynı yer
    if a["do"] == "open" and a["i"] < len(exams):
        e = exams[a["i"]]
        st.session_state.exam = {"id": e["req"], "answers": past.answers(e["marks"], R.all_items()), "submitted": True,
                                 "recorded": True, "phase": "results", "past": True,
                                 "retry": [m[0] for m in e["marks"]] if e["retry"] else None}
        st.switch_page("ui/pages/exam.py")
    if a["do"] == "sheet":
        _sheet(wrongs)
        return
    items = R.all_items()
    ids = [i for i in a.get("ids", []) if i in items]
    if not ids:
        return
    if a["do"] == "explain":
        helpme.show(items[ids[0]], next((w["pick"] for w in wrongs if w["id"] == ids[0]), None))
        return
    if a["do"] == "source":
        reader.open_source(items[ids[0]], "history")
        st.rerun()
    if a["do"] == "cards":
        ids = [i for i in ids if card_ok(items[i]["q"])][:30]  # karta uygun olanlar (şıksız anlaşılan sorular)
        if not ids:
            st.toast("Bu sorular şıkları olmadan anlaşılmıyor; karta dönüşmüyor.", icon=":material/info:")
            return
        st.session_state.pop("cards", None)
        st.session_state.cards_preset = ids
        st.switch_page("ui/pages/cards.py")
    if a["do"] == "exam":
        req = R.fixed(ids, "Yanlış defterinden", user=data.uid())
        st.session_state.exam = {"id": req["id"], "answers": {}, "submitted": False, "recorded": False, "phase": "start"}
        st.switch_page("ui/pages/exam.py")


def render() -> None:
    if reader.active():
        reader.show(on_close=lambda r, page: None)
        return
    style.html(_CSS)
    out, exams = _payload()
    if raw := historyview.view(key="history", data=out):
        _act(raw, exams, out["wrongs"])


render()
