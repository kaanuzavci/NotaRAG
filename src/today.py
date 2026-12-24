"""Bugünün planı: ne çalışmalı (en çok üç iş), neden ve önündeki sınavlara ne kadar hazır. LLM yok; hesap derslerin haftalık
durumundan (src/courses.py board + progress), günün kart payından, zamanı gelen kartlardan, yarım kalan çalışmadan ve yanlış defterinden.
Bütün ekranlar bu tek planı kullanır (src/ui/guide.py): Bugün, kart ve sınav sonundaki "Sırada", kenar çubuğundaki hatırlatma.

Bir haftanın yolu (step): kartlarla tanış → sınavla dene → eksiklerini kapat → hazır. Kartta bilmek tek başına "hazır" demek
değildir: sınavda en az TESTED soru cevaplanmış ve başarı GOOD'a varmış olmalı.
Sıra: yarım kalan sınav → kart (yarım oturum ya da tekrar zamanı gelenler; FEW_CARDS'tan azsa ilk dersten sonra) → dersler, sınavı yakın olandan başlayarak birer iş,
sonra ikinciler. Sınava REHEARSAL gün kala dersin ilk işi bütün sınav haftalarından provadır (günde bir). Bugün yeterince
çalışılan hafta (DAY_ENOUGH cevap) o gün yeniden önerilmez. Hazır olmayan hafta sayısı kalan güne yetişmiyorsa önce hiç
başlanmamış haftalar gelir, yetişiyorsa önce zayıflar. Yer kalırsa: yanlış defteri, sınav tarihi eksik ders, zayıf konular.

Günün kart payı: sınav tarihi belli derste açılmamış kartlar kalan güne bölünür. Doğru ve yanlışlar payı değiştirir:
sınavda doğru yapılan sorunun kartı ve hazır haftanın kartları istenmez, yanlış yapılanlar öne geçer, bilinmeyen
kart aynı gün yeniden gelir. Bu derste kart işi günün destesidir (deck); hafta için ayrıca "kartlarla başla"
önerilmez.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import ceil

from src.cards import FINAL_DAYS
from src.courses import GOOD, WEAK, next_exam

TASKS = 3
REHEARSAL = 3     # sınava en çok bu kadar gün kala: sınavın bütün haftalarından prova
TESTED = 5        # hafta "sınavla denendi" sayılsın diye sınavlarda cevaplanmış en az soru
DAY_ENOUGH = 10   # bir haftadan bugün bu kadar soru / kart cevaplandıysa o hafta bugünlük tamam
FEW_CARDS = 5     # bu kadardan az kart bekliyorsa ilk iş ders olur, kartlar ikinci (biraz önce bilinmeyen 2 kart günün işi değil)
DECK = 30         # bir oturumluk kart destesi
NEW_MAX = 30      # bir ders için bir günde en çok bu kadar yeni kart (tekrarlarla 20-25 dakika); aşan pay "yetişmiyor" der
WRONGS = 5        # yanlış defteri bu kadar dolunca işe dönüşür
ORDER = {False: {"weak": 0, "exam": 1, "cards": 2}, True: {"cards": 0, "exam": 1, "weak": 2}}  # anahtar: süre dar mı


def work(c: dict, today: date) -> dict:
    """Dersin kayıtlarından: tested {hafta: sınavda cevaplanan soru}, now {hafta: bugün cevaplanan soru ve kart},
    rehearsed: bugün birden çok haftadan sınav çözüldü mü. Boş bırakılan soru sayılmaz."""
    tested, now, rehearsed = Counter(), Counter(), False
    p = c.get("progress") or {}
    for e in p.get("exams", []):
        weeks = Counter(q[0] for q in e["q"] if q[2] != 2)
        tested.update(weeks)
        if date.fromtimestamp(e["t"]) == today:
            now.update(weeks)
            rehearsed |= len(weeks) > 1
    for d in p.get("cards", []):
        if date.fromtimestamp(d["t"]) == today:
            now.update(q[0] for q in d["q"])
    return {"tested": tested, "now": now, "rehearsed": rehearsed}


def step(w: dict, tested: int) -> str | None:
    """Haftanın sıradaki adımı: cards | exam | weak; None: hazır (ya da çalışılacak sorusu yok)."""
    if not w["notes"] or not w["n"]:
        return None
    if (w.get("seen") or 0) < TESTED and w.get("cards", [0, 1, 0])[1]:  # tanışmak için birkaç kart yetmez
        return "cards"
    if tested < TESTED:
        return "exam"
    return "weak" if w["pct"] is None or w["pct"] < GOOD else None


def stage(w: dict, tested: int) -> int:
    """Haftanın yolda geldiği yer: 0 başlanmadı, 1 kartla tanıştı, 2 sınavla denendi, 3 hazır (Bugün ve Derslerim halkaları)."""
    s = step(w, tested)
    return 3 if s is None else 2 if s == "weak" else 1 if w.get("seen") else 0


def mark(c: dict, today: date | None = None) -> dict:
    """Derse ve haftalarına görünen durumu yazar: hafta stage ve show (renk ve ad), ders ready [hazır, toplam] ve way (yolun
    yüzdesi). Kartla %90 bilinen ama sınavla denenmemiş hafta "iyi" görünmez; hatırlatmadaki "0 / 3 hazır" ile aynı ölçü."""
    today = today or date.today()
    tested = work(c, today)["tested"]
    for w in c["weeks"]:
        w["stage"] = stage(w, tested[w["week"]]) if w["n"] and w["notes"] else 0
        w["show"] = {3: "hazır", 1: "zayıf" if w["state"] == "zayıf" else "denenmedi"}.get(w["stage"], w["state"])
    own = [w for w in scope(c, today)[1] if w["n"]]
    c["ready"] = readiness(c, own, today)
    c["way"] = round(100 * sum(w["stage"] for w in own) / (3 * len(own))) if own else 0
    return c


def scope(c: dict, today: date) -> tuple[dict | None, list[dict]]:
    """(sıradaki sınav, çalışılacak haftalar): sınav varsa kapsadığı haftalar, yoksa notu olan bütün haftalar."""
    e = next_exam(c["exams"], today)
    noted = [w for w in c["weeks"] if w["notes"]]
    return e, [w for w in noted if e and e["from"] <= w["week"] <= e["to"]] or noted


def readiness(c: dict, weeks: list[dict], today: date) -> list[int]:
    """[hazır hafta, sorusu olan hafta]: sınav bayrağında ve hatırlatmada."""
    k, own = work(c, today), [w for w in weeks if w["n"]]
    return [sum(step(w, k["tested"][w["week"]]) is None for w in own), len(own)]


def exams(courses: list[dict], today: date | None = None, horizon: int = 42) -> list[dict]:
    """Önündeki sınavlar, yakından uzağa: [{course, cover, name, days, title, ready: [hazır, toplam]}] (en çok horizon gün)."""
    today = today or date.today()
    out = [{"course": c["id"], "cover": k, "title": c["name"], "name": e["name"], "days": (date.fromisoformat(e["date"]) - today).days,
            "ready": readiness(c, [w for w in c["weeks"] if w["notes"] and e["from"] <= w["week"] <= e["to"]], today)}
           for k, c in enumerate(courses) for e in c["exams"] if e.get("date")]
    return sorted((e for e in out if 0 <= e["days"] <= horizon), key=lambda e: e["days"])


def _why(w: dict, mode: str) -> str:
    if mode == "cards":
        return "hiç başlamadın"
    if mode == "exam":
        return "sınavla denemedin"
    return f"başarın %{w['pct']}" if w["pct"] is not None else "eksiklerin var"


def _steps(c: dict, today: date) -> list[tuple[dict, str]]:
    """Hazır olmayan haftalar ve adımları, çalışılacak sırayla."""
    e, weeks = scope(c, today)
    tested = work(c, today)["tested"]
    steps = [(w, m) for w in weeks if (m := step(w, tested[w["week"]]))]
    order = ORDER[bool(e) and len(steps) > e["days"]]
    return sorted(steps, key=lambda s: (order[s[1]], s[0]["pct"] if s[0]["pct"] is not None else WEAK, s[0]["week"]))


def load(c: dict, today: date | None = None) -> dict | None:
    """Sıradaki sınava kadar günün yeni kart payı: {exam, days, left: açılmamış kart, rate: günde kaç, short: hepsi yetişmiyor mu,
    opened: bugün açılan, new: [bugün açılacak kartlar, sırayla], focus: ilk hafta, why}. Tarihli sınav yoksa ya da sınav
    bugünse None. c["deck"] {hafta: {new: [yanlışlar önce], wrong, opened}}: data._board. Son FINAL_DAYS gün tekrara kalır."""
    today = today or date.today()
    (e, weeks), deck = scope(c, today), c.get("deck")
    if not e or not e["days"] or not deck:
        return None
    steps, empty = _steps(c, today), {"new": [], "wrong": 0, "opened": 0}
    busy = {w["week"] for w, _ in steps}
    rows = [(w, m, deck.get(w["week"], empty)["new"]) for w, m in steps]
    rows += [(w, None, d["new"][:d["wrong"]]) for w in weeks if w["week"] not in busy and (d := deck.get(w["week"], empty))]  # hazır hafta: yalnızca yanlışları
    left = [q for _, _, ids in rows for q in ids]
    opened = sum(deck.get(w["week"], empty)["opened"] for w in weeks)
    rate = ceil((len(left) + opened) / max(ceil(e["days"] / 2), e["days"] - FINAL_DAYS))
    new, first = left[:max(0, min(rate, NEW_MAX) - opened)], next(((w, m) for w, m, ids in rows if ids), None)
    return {"exam": e["name"], "days": e["days"], "left": len(left), "rate": min(rate, NEW_MAX), "short": rate > NEW_MAX, "opened": opened, "new": new,
            "focus": first[0]["week"] if new else None, "why": (_why(*first) if first[1] else "yanlış yaptıkların") if new else ""}


def loads(courses: list[dict], today: date | None = None) -> list[dict]:
    """Derslerin kart payları, sınavı yakın olan önce."""
    out = [{**x, "course": c["id"], "title": c["name"]} for c in courses if (x := load(c, today))]
    return sorted(out, key=lambda x: x["days"])


def deck(courses: list[dict], due: list[str], today: date | None = None) -> list[str]:
    """Günün destesi: zamanı gelen tekrarlar, sonra her dersin yeni kart payı."""
    return list(dict.fromkeys([*due, *(q for x in loads(courses, today) for q in x["new"])]))


def _course_tasks(c: dict, cover: int, today: date) -> list[dict]:
    e, weeks = scope(c, today)
    base = {"course": c["id"], "cover": cover, "title": c["name"], "exam": e["name"] if e else None, "days": e["days"] if e else None}
    k, out = work(c, today), []
    asked = [w for w in weeks if w["n"]]
    if e and e["days"] <= REHEARSAL and len(asked) > 1 and not k["rehearsed"]:
        out.append({**base, "kind": "rehearsal", "weeks": [w["week"] for w in asked], "mode": "exam", "pct": None, "stage": 0,
                    "why": "bütün haftalardan"})
    daily = load(c, today)
    for w, m in _steps(c, today):
        if k["now"][w["week"]] < DAY_ENOUGH and not (daily and m == "cards"):  # o haftanın kartları günün destesinde
            out.append({**base, "kind": "week", "weeks": [w["week"]], "mode": m, "pct": w["pct"], "stage": stage(w, k["tested"][w["week"]]), "why": _why(w, m)})
    return out


def plan(courses: list[dict], due: int = 0, half_exam: dict | None = None, half_cards: dict | None = None,
         weak: list[dict] | None = None, wrongs: int = 0, today: date | None = None) -> list[dict]:
    """Bugünün işleri. courses: course_boards (örnek ders hariç); half_*: {done, n}; weak: mastery weak satırları;
    wrongs: yanlış defterinde bugünden önce yapılmış yanlışlar."""
    today = today or date.today()
    out, share = [], loads(courses, today)
    if half_exam:
        out.append({"kind": "half_exam", **half_exam})
    if half_cards:
        out.append({"kind": "half_cards", **half_cards})
    elif n := due + sum(len(x["new"]) for x in share):
        out.append({"kind": "due", "n": n, "due": due, "new": n - due, "loads": [{**x, "new": len(x["new"])} for x in share if x["new"]]})
    far = 10 ** 6
    queues = sorted((q for k, c in enumerate(courses) if (q := _course_tasks(c, k, today))),
                    key=lambda q: far if q[0]["days"] is None else q[0]["days"])
    lessons = [q[k] for k in range(TASKS) for q in queues if k < len(q)]
    if lessons and out and out[-1]["kind"] == "due" and out[-1]["n"] < FEW_CARDS:
        out.insert(len(out) - 1, lessons.pop(0))
    out += lessons
    if wrongs >= WRONGS:
        out.append({"kind": "wrongs", "n": wrongs})
    undated = next(((k, c) for k, c in enumerate(courses) if any(w["notes"] for w in c["weeks"]) and not next_exam(c["exams"], today)), None)
    if undated:
        out.append({"kind": "date", "course": undated[1]["id"], "cover": undated[0], "title": undated[1]["name"]})
    if len(out) < TASKS and weak and not courses:
        out.append({"kind": "topics", "topics": [[t["doc"], t["title"]] for t in weak[:5]]})
    return out[:TASKS]
