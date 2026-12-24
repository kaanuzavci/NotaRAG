"""Derslerim: ders → hafta → konu, sınav tarihleri (veri src/courses.py, ekran src/ui/courseview.py). LLM çağrısı yok.

Öğrenci dersini kurar (notlar haftalara, sınavlar tarihe), sınavını seçer; hangi haftada ve konuda eksik olduğunu görür
ve seçtiği haftalardan sınav ya da kart çalışır. Sorular haftalara eşit dağılır (request.prepare groups); istenirse zayıf
haftalar iki pay alır. Sınav ve kart ekranları aynı (pages/exam.py, pages/cards.py); buradan yalnızca hazır gelir.
"""

import hashlib
import json
import secrets
import time

import streamlit as st

from src import cards as K
from src import courses as CO
from src import config, demo, library, typed
from src import request as R
from src.ui import courseview, data, guide, reader, style
from src.ui.shelf import palette

_CSS = """<style>
.block-container { max-width: none; width: min(1240px, calc(100vw - 300px)); margin: 0 auto; padding-left: 2.5rem; padding-right: 2.5rem; }
@media (max-width: 768px) { .block-container { width: 100%; padding-left: 1rem; padding-right: 1rem; } }
</style>"""
SIZES, DECKS = [5, 10, 15, 20], [10, 20, 30]  # soru ve kart sayısı seçenekleri
KINDS = ["multiple_choice", "computed"]


def _payload(courses: list[dict]) -> dict:
    meta, mine = data.doc_meta(), data.mine()
    used = {n["doc"] for c in courses if not c.get("demo") for n in c["notes"]}
    shown = mine | {n["doc"] for c in courses for n in c["notes"]}
    docs = [d["stem"] for d in data.my_documents() if d["stem"] in shown]
    notes = {d: {"name": data.short(d), "pages": (meta.get(d) or {}).get("pages"),
                 "color": palette(d, (meta.get(d) or {}).get("order"))[3], "mine": d in mine,
                 "guess": CO.guess_week(data.short(d), CO.WEEKS_MAX)} for d in docs}
    out = {"courses": [{"id": c["id"], "name": c["name"], "weeks": c["weeks"], "exams": c["exams"], "notes": c["notes"],
                        "loose": c["loose"], "progress": c["progress"], "ready": c["ready"], "way": c["way"], "line": guide.course_line(c), "cover": k % len(courseview.COVERS), "demo": bool(c.get("demo"))}
                       for k, c in enumerate(courses)],
           "covers": courseview.COVERS, "sizes": SIZES, "decks": DECKS, "demo_off": data.demo_ready() and not any(c.get("demo") for c in courses),
           "mix": {str(n): list(R.mix_counts(n).values()) for n in SIZES},
           "notes": notes, "free": [d for d in docs if d in mine and d not in used],
           "status": {k: list(v) for k, v in style.MASTERY.items()}, "state": courseview.STATE,
           "off": config.offline(), "min_seen": CO.MIN_SEEN, "weeks_max": CO.WEEKS_MAX, "open": st.session_state.get("course_open"),
           "start": _start(), **st.session_state.get("course_result", {})}
    out["tok"] = hashlib.sha1(json.dumps(out, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    return out


def _start() -> dict | None:
    """Bugün sayfasından gelindiyse açılacak yer: yeni ders ya da bir dersin hazırlık ekranı. Bir dakika geçerli ve ilk
    eylemde silinir (_act): menüden sonradan dönünce aynı ekran kendiliğinden açılmasın."""
    s = st.session_state.get("course_start")
    return {k: s.get(k) for k in ("new", "prep", "edit")} if s and time.time() - s["t"] < 60 else None


# ---------------------------------------------------------------- çalışma

def _exam(course: dict, weeks: list[dict], a: dict) -> None:
    """Seçilen haftalardan (a: hazırlık ekranının seçimi) sınavı kurar ve sınav sayfasını açar."""
    if a.get("title"):  # tek konudan sınav
        weeks = [{**w, "topics": ts} for w in course["weeks"]
                 if (ts := [t for t in w["topics"] if t["doc"] == a["doc"] and t["title"] == a["title"]])][:1]
    groups = CO.topic_groups(weeks, bool(a.get("spread")), a["kind"] == "weak")
    if not groups:
        st.toast("Bu seçimde hazır konu yok.", icon=":material/info:")
        return
    docs = list(dict.fromkeys(d for g in groups for d, _ in g))
    n = a["n"] if a["n"] in SIZES else 10
    req = R.prepare(docs, [], a.get("level") or None, KINDS, n, user=data.uid(), unseen_only=bool(a.get("unseen")),
                    groups=[[t for _, t in g] for g in groups],
                    course={"id": course["id"], "name": course["name"], "weeks": [w["week"] for w in weeks]})
    R.fill_mixed(req)  # karışıkta hazır soru yetmezse beklemeden en yakın düzeyle tamamlanır
    st.session_state.exam = {"id": req["id"], "answers": {}, "submitted": False, "recorded": False, "phase": "start"}
    st.switch_page("ui/pages/exam.py")


def _card_ids(course: dict, weeks: list[dict], n: int, write: bool) -> list[str]:
    """Haftalardan eşit sayıda kart: her haftanın kendi sırası (zamanı gelen tekrar, sonra görülmemiş; cards.pick).
    write: yalnızca cevabı yazılabilenler (src/typed.py)."""
    docs, want = list(dict.fromkeys(x["doc"] for w in weeks for x in w["notes"])), {w["week"] for w in weeks}
    hist, now, by_week = K.student(data.uid()), time.time(), {w: [] for w in want}
    for it in K.pool(docs):
        w = CO.note_week(course, it["doc"], it.get("check", {}).get("evidence_page"))
        if w in want and (not write or typed.spec(it["q"])):
            by_week[w].append(it)
    lists = [K.pick(v, hist, n, now) or K.pick(v, hist, n, now, only_due=False) for v in by_week.values() if v]
    return CO.interleave(lists)[:n]


def _cards(course: dict, weeks: list[dict], n: int, write: bool) -> None:
    ids = _card_ids(course, weeks, n if n in DECKS else 20, write)
    if not ids:
        st.toast("Bu haftalarda karta uygun soru yok.", icon=":material/info:")
        return
    st.session_state.pop("cards", None)
    st.session_state.cards_preset, st.session_state.cards_write = ids, write
    st.switch_page("ui/pages/cards.py")


# ---------------------------------------------------------------- sayfa

def _act(raw: str, courses: list[dict]) -> None:
    a = json.loads(raw)
    st.session_state.pop("course_start", None)
    if a["do"] in ("save", "delete"):
        res = {"saved": secrets.token_hex(4), "saved_id": None, "err": ""}
        try:
            if a["do"] == "delete":
                CO.delete(data.uid(), a["id"])
                st.toast("Ders silindi; notların Notlarım'da duruyor.", icon=":material/delete:")
            else:
                res["saved_id"] = CO.save(data.uid(), a["name"], a["notes"], a["exams"], a["weeks"], a["id"])
                st.toast(f"“{' '.join(a['name'].split())}” kaydedildi.", icon=":material/check_circle:")
        except library.LibraryError as e:
            res = {"err": str(e), "err_k": secrets.token_hex(4)}  # taslak ekranda kalır
        st.session_state.course_result = res
        st.rerun()
    if a["do"] == "demo":
        demo.set_enabled(data.uid(), a["on"])
        st.session_state.pop("course_open", None)
        st.rerun()
    course = next((c for c in courses if c["id"] == a.get("course")), None)
    if course is None:
        return
    st.session_state.course_open = course["id"]  # sınavdan ya da okuyucudan dönünce aynı ders açık
    if a["do"] == "read":
        reader.open_reader(a["doc"], a.get("page") or 1)
        st.rerun()
    if a["do"] != "start" or course.get("demo"):
        return
    weeks = [w for w in course["weeks"] if w["week"] in a.get("weeks", []) and w["notes"]]
    if a["kind"] == "cards":
        _cards(course, weeks, a["n"], bool(a.get("write")))
    else:
        _exam(course, weeks, a)


def render() -> None:
    if reader.active():
        reader.show(on_close=lambda r, page: None)
        return
    style.html(_CSS)
    courses = data.course_boards(sample=True)
    if raw := courseview.view(key="courses", data=_payload(courses)):
        _act(raw, courses)


render()
