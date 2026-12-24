"""Yönlendirme: bugünün planı (src/today.py) bütün ekranlarda aynı. LLM yok.

  jobs()   : plan + her işin yazıları (ad, açıklama, düğme); Bugün sayfası bunu çizer
  go(j)    : işi açar (hazırlık ekranı, kart destesi, yarım oturum, yanlışlardan sınav…)
  strip()  : "Sırada" şeridi; kart oturumu ve sınav sonunda planın ilk işi, tek düğmeyle
  remind() : kenar çubuğundaki hatırlatma; en yakın sınav ve bugün kalan kart, basınca Bugün
  daily()  : günün destesi; bütün düğmeler (Bugün, profil, şerit) aynı desteyi açar
Kart ya da sınav kaydedilince plan kendiliğinden yenilenir (önbellekler kısa ömürlü; oturum sonunda fresh() temizler).
"""

from __future__ import annotations

import json
import time
from datetime import date

import streamlit as st

from src import resume, today
from src import request as R
from src.ui import courseview, data, docview, kit
from src.ui.shelf import Component

GO = {"weak": "Eksiklerine çalış", "cards": "Kartlarla başla", "exam": "Sınav hazırla"}
REMIND_DAYS = 14  # kenar çubuğu: sınava en çok bu kadar gün kala


def left(days: int) -> str:
    return "bugün" if days == 0 else "yarın" if days == 1 else f"{days} gün sonra"


def halves() -> tuple[dict | None, dict | None]:
    """Yarım kalan sınav ve kart oturumu: {done, n} ya da None (hiç cevap verilmemişse yarım iş sayılmaz)."""
    ex, cs = resume.load(data.uid(), "exam"), resume.load(data.uid(), "cards")
    req = R.load(ex["id"]) if ex else None
    if req and set(req["params"]["docs"]) <= data.visible():
        ex = {"done": sum(v not in (None, "") for v in ex.get("answers", {}).values()), "n": max(1, len(R.items_of(req)))}
    else:
        ex = None
    cs = {"done": cs["pos"], "n": len(cs["queue"])} if cs and cs.get("queue") and 0 < cs["pos"] < len(cs["queue"]) else None
    return ex if ex and ex["done"] else None, cs


def pace(x: dict) -> str:
    """Günün kart payı tek cümlede (today.load): "Vize için günde 22 yeni kart"."""
    return f"{x['exam']} için hepsi yetişmiyor, günde {x['rate']} yeni kart" if x["short"] else f"{x['exam']} için günde {x['rate']} yeni kart"


def course_line(c: dict) -> str:
    """Ders sayfasının başlığındaki satır: sıradaki sınava göre günün kart payı ve başlanacak hafta ("" : söylenecek bir şey yok)."""
    x = None if c.get("demo") else today.load(c)
    if not x or not (x["left"] or x["opened"]):
        return ""
    return f"{pace(x)}. Önce {x['focus']}. hafta, {x['why']}." if x["new"] else f"{x['exam']} için bugünün yeni kartları tamam."


def _named(xs: list[dict]) -> list[dict]:
    """İki dersin de "Vize"si varsa sınavlar ders adıyla ayrılır."""
    return [{**x, "exam": x["title"]} for x in xs] if len({x["exam"] for x in xs}) < len(xs) else xs


def _share(j: dict) -> list[str]:
    """Günün destesi neden bu kadar: kaç yeni, kaç tekrar; hangi sınava yetişsin diye; hangi haftadan başlıyor."""
    xs = _named(j["loads"])
    count = ", ".join(f"{n} {ad}" for n, ad in ((j["new"], "yeni"), (j["due"], "tekrar")) if n)
    size = f"; bir oturumda {today.DECK}" if j["n"] > today.DECK else ""
    if len(xs) == 1:
        return [count + size, pace(xs[0]), f"önce {xs[0]['focus']}. hafta, {xs[0]['why']}"]
    return [count + size, ", ".join(f"{x['exam']} için {x['new']}" for x in xs[:3]) + " yeni kart", f"önce {xs[0]['title']} {xs[0]['focus']}. hafta, {xs[0]['why']}"]


def daily() -> list[str]:
    """Günün destesi: tekrar zamanı gelen kartlar + sınavlara yetişmek için bugün açılacak yeni kartlar."""
    return today.deck(data.course_boards(), data.due_cards()) if data.mine() else []


def _text(j: dict) -> dict:
    """İşin adı, açıklama satırları ve düğmesi."""
    when = f"{j['exam']} {left(j['days'])}" if j.get("exam") else ""
    name, sub, go = {
        "half_exam": lambda: ("Yarım kalan sınav", [f"{j['done']} / {j['n']} cevap"], "Devam et"),
        "half_cards": lambda: ("Yarım kalan kartlar", [f"{j['done']} / {j['n']} kart"], "Devam et"),
        "due": lambda: ("Bugünün kartları", _share(j), "Kartlara başla") if j["new"] else (
            "Bugünün tekrarı", [f"unutmadan önce; bir oturumda {today.DECK} kart" if j["n"] > today.DECK else "unutmadan önce"], "Tekrar et"),
        "week": lambda: (f"{j['weeks'][0]}. hafta", [j["title"], ", ".join(x for x in (j["why"], when) if x)], GO[j["mode"]]),
        "rehearsal": lambda: (f"{j['exam']} provası", [j["title"], f"{j['why']}, sınav {left(j['days'])}"], GO["exam"]),
        "wrongs": lambda: ("Yanlış defterin", [f"{j['n']} yanlışın düzelmeyi bekliyor"], "Yeniden çöz"),
        "date": lambda: ("Sınavın ne zaman?", [j["title"], "tarihi yaz, planın ona göre kurulsun"], "Tarih ekle"),
        "topics": lambda: ("Zayıf konuların", [f"{len(j['topics'])} konudan"], GO["exam"]),
        "course": lambda: ("Dersini kur", ["notlarını haftalara, sınavlarını takvime koy"], "Yeni ders"),
        "notes": lambda: ("İlk notunu ekle", ["PDF yükle, sorular hazırlansın"], "Notlarım"),
        "wait": lambda: ("Notun hazırlanıyor", [j["name"], "bitince soruların burada olacak"], "Notlarım"),
        "rest": lambda: ("Bugünlük tamam", [j["line"]], "Kartlara göz at"),
    }[j["kind"]]()
    return {**j, "name": name, "sub": [s for s in sub if s], "go": go}


def _wrongs(before: float) -> list[str]:
    """Yanlış defterinde bugünden önce yapılmış yanlışlar (bugünkünü hemen sormak ezberi ölçer), eskiden yeniye."""
    from src import cards as K
    from src import past
    from src.mastery import question_states
    rows, _, places = data.study()
    left_, _ = past.wrongs(rows, question_states(rows, K.history(user=data.uid())))
    ok, blocked = data.visible(), R.blocked_ids()
    return [w["id"] for w in sorted(left_, key=lambda w: w["t"])
            if w["kind"] == "bad" and w["t"] < before and w["id"] not in blocked and places.get(w["id"], {}).get("doc") in ok]


def _midnight() -> float:
    return time.mktime(date.today().timetuple())


def jobs(courses: list[dict] | None = None) -> list[dict]:
    """Bugünün işleri, yazılarıyla. Not ya da ders yoksa kurulum adımları; her şey bittiyse "Bugünlük tamam"."""
    courses = data.course_boards() if courses is None else courses
    if not data.mine():
        return [_text({"kind": "notes"})]
    half_exam, half_cards = halves()
    weak = [t for t in data.mastery()["weak"] if t["title"] != "Diğer"]
    out = today.plan(courses, len(data.due_cards()), half_exam, half_cards, weak, len(_wrongs(_midnight())))
    ready, running = data.ready(), [d for d, j in data.jobs() if d in data.mine() and not j["done"] and not j["failed"]]
    if len(out) < today.TASKS and not courses:
        out.append({"kind": "course"} if any(ready.get(d) for d in data.mine()) or not running
                   else {"kind": "wait", "name": data.short(running[0])})
    if not out:
        nxt = next(iter(today.exams(courses)), None)
        out.append({"kind": "rest", "line": f"{nxt['title']} {nxt['name']} {left(nxt['days'])}, {nxt['ready'][0]} / {nxt['ready'][1]} hafta hazır"
                    if nxt else "yarın yeni işlerin burada olacak"})
    return [_text(j) for j in out]


def fresh() -> None:
    """Oturum bitti: plan yeni kayıtla hesaplansın (önbelleklerin süresi dolmadan)."""
    for f in (data._study, data._mastery, data._home, data._card_state):
        f.clear()


def open_course(course_id: str | None, prep: dict | None = None, edit: bool = False) -> None:
    """Derslerim'i açar: bir ders, bir dersin hazırlık ekranı ({weeks, kind}), düzenlemesi ya da yeni ders."""
    st.session_state.course_open = course_id
    st.session_state.course_start = {"new": course_id is None, "prep": prep, "edit": edit, "t": time.time()}
    st.switch_page("ui/pages/courses.py")


def go(j: dict) -> None:
    kind = j["kind"]
    for k in ("cards", "exam"):  # bitmiş oturumun sonuç ekranı yeni işin önüne geçmesin (yarım olan resume'da kayıtlı)
        st.session_state.pop(k, None)
    if kind in ("week", "rehearsal"):
        open_course(j["course"], {"weeks": j["weeks"], "kind": j["mode"]})
    if kind == "date":
        open_course(j["course"], edit=True)
    if kind == "course":
        open_course(None)
    if kind == "topics":
        docview.topics_exam(j["topics"])
    if kind == "due":
        docview.review_due(daily())
    if kind == "wrongs":
        req = R.fixed(_wrongs(_midnight())[:20], "Yanlış defterinden", user=data.uid())
        st.session_state.exam = {"id": req["id"], "answers": {}, "submitted": False, "recorded": False, "phase": "start"}
        st.switch_page("ui/pages/exam.py")
    if kind in ("half_exam", "half_cards"):
        docview.resume_session("exam" if kind == "half_exam" else "cards")
    st.switch_page("ui/pages/cards.py" if kind == "rest" else "ui/pages/documents.py")


# ---------------------------------------------------------------- "Sırada" şeridi

_CSS = """
:host { display: block; }
.nx { --ink: #1E2433; --sub: #5B6070; --navy: #1F3A5F; --line: #E7E0D1; --soft: #F1ECE2; --mute: #7D8290; container-type: inline-size;
  font-family: 'Instrument Sans', sans-serif; color: #FFFDF8; }
.nb1 { position: relative; display: grid; grid-template-columns: 52px minmax(0, 1fr) auto; align-items: center; gap: 20px; width: 100%; min-height: 96px;
  padding: 18px 26px 18px 24px; border-radius: 26px; overflow: hidden; background: linear-gradient(110deg, var(--a), var(--b)); }
.nb1 .motif { position: absolute; inset: 0; width: 100%; height: 100%; fill: none; stroke: #FFFFFF; stroke-width: 1; opacity: .12; }
.nb1 .ic { position: relative; width: 52px; height: 52px; border-radius: 50%; display: grid; place-items: center; background: rgba(255, 253, 248, .16); } .nb1 .ic svg { width: 23px; height: 23px; }
.nb1 .tx { position: relative; min-width: 0; } .nb1 .tx b { display: block; font: 600 1.32rem/1.2 'Fraunces', serif; letter-spacing: -.01em; }
.nb1 .tx span { display: block; margin-top: 4px; font-size: .92rem; color: rgba(255, 253, 248, .86); }
.nb1 .gg { position: relative; display: inline-flex; align-items: center; height: 46px; padding: 0 22px; border-radius: 999px; background: #F4C84B; color: #3A2B05; font-size: .95rem; font-weight: 650; white-space: nowrap; transition: background .15s; }
.nb1:hover .gg { background: #FFD766; } .nb1[disabled] { opacity: .7; }
@container (max-width: 620px) { .nb1 { grid-template-columns: 44px minmax(0, 1fr); } .nb1 .gg { grid-column: 1 / -1; justify-content: center; } .nb1 .ic { width: 44px; height: 44px; } }
"""
_JS = r"""
export default function (component) {
  const { data: j, parentElement, setTriggerValue } = component, root = parentElement.querySelector(".nx")
  if (!root || !j) return
  const icon = { cards: I.cards, exam: I.quiz, weak: I.target }[j.mode] || { due: I.cards, half_cards: I.cards, date: I.edit, course: I.plus, rest: I.tick }[j.kind] || I.quiz
  root.innerHTML = `<button class="nb1" style="--a:${j.a};--b:${j.b}">${motif({ cover: j.cover || 0 })}<span class="ic">${icon}</span><span class="tx"><b>Sırada: ${esc(j.name)}</b><span>${j.sub.map(esc).join(", ")}</span></span><span class="gg">${esc(j.go)}</span></button>`
  root.querySelector("button").onclick = (ev) => { ev.currentTarget.disabled = true; setTriggerValue("go", String(Date.now())) }
}
"""
_VIEW = Component("nr_next", html='<div class="nx"></div>', css=kit.CSS + _CSS, js=kit.JS + _JS)


def strip(key: str) -> None:
    """Oturum sonunda sıradaki iş (planın ilki). Basılınca açılır."""
    j = jobs()[0]
    a, b = courseview.COVERS[j.get("cover", 0) % len(courseview.COVERS)]
    if getattr(_VIEW(key=key, data={**j, "a": a, "b": b}, on_go_change=lambda: None), "go", None):
        go(j)


def remind() -> None:
    """Kenar çubuğu: en yakın sınav (iki hafta içindeyse) ve bugün kalan kart. Yoksa hiçbir şey yazılmaz."""
    if not data.mine():
        return
    courses = data.course_boards()
    nxt = next((e for e in today.exams(courses) if e["days"] <= REMIND_DAYS), None)
    share, cards = today.loads(courses), len(daily())
    rows = [(nxt["title"], f"{nxt['name']} {left(nxt['days'])}, {nxt['ready'][0]} / {nxt['ready'][1]} hazır")] if nxt else []
    if cards:
        split = [(x["exam"], len(x["new"])) for x in _named([x for x in share if x["new"]])]
        again = cards - sum(n for _, n in split)
        rows.append((f"Bugün {cards} kart" + (" daha" if any(x["opened"] for x in share) else ""),
                     ", ".join(f"{name} {n}" for name, n in [*split, ("tekrar", again)] if n)))
    elif any(x["opened"] for x in share):
        rows.append(("Bugünün kartları tamam", ""))
    if not rows:
        return
    with st.sidebar, st.container(key="nr_remind"):
        for i, (label, sub) in enumerate(rows):
            st.page_link("ui/pages/today.py", label=label + (f"  \n:small[{sub}]" if sub else ""),
                         icon=":material/event:" if nxt and i == 0 else ":material/style:" if cards else ":material/check_circle:")
