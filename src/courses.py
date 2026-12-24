"""Dersler: ders → hafta → konu ve sınav tarihleri. LLM yok.

Ders = Notlarım'daki klasör (src/library.py, folders): bir not kişide en çok bir derstedir; klasörü olan herkesin dersi
hazırdır. Bu modül klasöre şunları ekler (data/app.sqlite, appdb 4. adım):
  - course_info: dönemin hafta sayısı (varsayılan 14);
  - course_notes: notun haftası; bir PDF birkaç haftayı kapsıyorsa haftaya sayfa aralığıyla birden çok satır;
  - course_exams: sınavın adı, tarihi ve kapsadığı haftalar (ör. Vize 1-7, Final 8-14).

Haftanın başarısı, profildeki beyin analiziyle aynı kayıtlardan (src/mastery.py): gördüğü soruların kaçını biliyor. Konu,
sayfalarının çoğunun düştüğü haftaya sayılır. MIN_SEEN'den az soru çözülmüş haftaya yüzde yazılmaz ("az veri"): iki
sorudan biri yanlış diye hafta "zayıf" görünmesin.
"""

from __future__ import annotations

import re
import secrets
import time
from collections.abc import Callable
from datetime import date

from src import appdb, library
from src.library import LibraryError
from src.mastery import kept_requests, result, topic_of

WEEKS, WEEKS_MAX = 14, 20
MIN_SEEN = 5               # haftaya yüzde ve durum için en az bu kadar farklı soru görülmüş olmalı
WEAK, GOOD = 50, 80        # başarı yüzdesi: < WEAK zayıf, ≥ GOOD iyi, arası orta
OTHER = "Diğer"            # konu haritasında yeri olmayan sorular (mastery.OTHER)

# Dosya adından hafta, güçlü ipucundan zayıfa. "Bölüm 3" ya da "ders 3" çoğu notta haftayla aynı sıradadır; öğrenci düzeltir.
_WEEK = [re.compile(p, re.I) for p in (
    r"(?<!\d)(\d{1,2})\s*[.\s_-]*\s*hafta", r"hafta[\s_.-]*0*(\d{1,2})(?!\d)", r"week[\s_.-]*0*(\d{1,2})(?!\d)",
    r"(?:ders|lec|lecture|lesson)[\s_.-]*0*(\d{1,2})(?!\d)", r"(?:b[oö]l[uü]m|konu|[uü]nite|chapter|ch)[\s_.-]*0*(\d{1,2})(?!\d)",
    r"^\s*0*(\d{1,2})[\s_.-]")]


def guess_week(name: str, weeks: int = WEEKS) -> int | None:
    for p in _WEEK:
        if (m := p.search(name or "")) and 1 <= int(m.group(1)) <= weeks:
            return int(m.group(1))
    return None


# ---------------------------------------------------------------- kayıt

def _exam_ok(e: dict, weeks: int) -> dict:
    name = " ".join(str(e.get("name") or "").split())[:40]
    if not name:
        raise LibraryError("Sınavın bir adı olmalı (ör. Vize).")
    day = str(e.get("date") or "").strip() or None
    if day:
        try:
            date.fromisoformat(day)
        except ValueError:
            raise LibraryError(f"“{name}” için tarih anlaşılmadı.") from None
    a, b = int(e.get("from") or 1), int(e.get("to") or weeks)
    if not 1 <= a <= b <= weeks:
        raise LibraryError(f"“{name}” için haftalar 1 ile {weeks} arasında olmalı, başlangıç bitişten büyük olamaz.")
    return {"name": name, "date": day, "from": a, "to": b}


def _note_ok(n: dict, weeks: int, pages: int | None) -> dict:
    out = {"doc": n["doc"], "parts": []}
    for p in n.get("parts") or []:
        w = int(p.get("week") or 0)
        if not 1 <= w <= weeks:
            raise LibraryError(f"“{library.display_name(n['doc'])}” için hafta 1 ile {weeks} arasında olmalı.")
        a, b = p.get("from") or None, p.get("to") or None
        if a is not None or b is not None:
            a, b = int(a or 1), int(b or pages or a or 1)
            if a > b or a < 1 or (pages and b > pages):
                raise LibraryError(f"“{library.display_name(n['doc'])}” için sayfa aralığı 1 ile {pages or b} arasında olmalı.")
        out["parts"].append({"week": w, "from": a, "to": b})
    if len({p["week"] for p in out["parts"]}) < len(out["parts"]):
        raise LibraryError(f"“{library.display_name(n['doc'])}” aynı haftaya iki kez eklenmiş.")
    if len(out["parts"]) > 1 and any(p["from"] is None for p in out["parts"]):
        raise LibraryError(f"“{library.display_name(n['doc'])}” birden çok haftada: her hafta için sayfa aralığı yaz.")
    return out


def save(user_id: str, name: str, notes: list[dict], exams: list[dict], weeks: int = WEEKS,
         course_id: str | None = None) -> str:
    """Dersi bütünüyle yazar (düzenleme ekranının tek "Kaydet"i): ad, notlar ve haftaları, sınavlar. course_id yoksa yeni
    ders. notes: [{doc, parts: [{week, from, to}]}] (parts boş: not derste ama haftası yok). Hatalı bilgide hiçbir şey
    yazılmaz. → ders kimliği."""
    weeks = int(weeks)
    if not 1 <= weeks <= WEEKS_MAX:
        raise LibraryError(f"Hafta sayısı 1 ile {WEEKS_MAX} arasında olmalı.")
    allowed, meta = library.visible(user_id), library.all_docs()
    notes = [_note_ok(n, weeks, (meta.get(n["doc"]) or {}).get("pages")) for n in notes if n.get("doc") in allowed]
    exams = [_exam_ok(e, weeks) for e in exams]
    docs = [n["doc"] for n in notes]
    if course_id:
        cur = next((f for f in library.folders(user_id) if f["id"] == course_id), None)
        if cur is None:
            raise LibraryError("Böyle bir dersin yok.")
        if " ".join(name.split()) != cur["name"]:
            library.rename_folder(user_id, course_id, name)
        library.move_to_folder(user_id, [d for d in cur["docs"] if d not in docs], None)
        library.move_to_folder(user_id, docs, course_id)
    else:
        course_id = library.create_folder(user_id, name, docs)
    with appdb.connect() as con:
        con.execute("INSERT INTO course_info (folder_id, weeks) VALUES (?, ?) "
                    "ON CONFLICT (folder_id) DO UPDATE SET weeks = excluded.weeks", (course_id, weeks))
        con.execute("DELETE FROM course_notes WHERE folder_id = ?", (course_id,))
        con.executemany("INSERT INTO course_notes (folder_id, doc, week, page_from, page_to) VALUES (?, ?, ?, ?, ?)",
                        [(course_id, n["doc"], p["week"], p["from"], p["to"]) for n in notes for p in n["parts"]])
        con.execute("DELETE FROM course_exams WHERE folder_id = ?", (course_id,))
        con.executemany("INSERT INTO course_exams (id, folder_id, name, day, week_from, week_to) VALUES (?, ?, ?, ?, ?, ?)",
                        [(secrets.token_hex(6), course_id, e["name"], e["date"], e["from"], e["to"]) for e in exams])
    return course_id


def delete(user_id: str, course_id: str) -> None:
    """Ders silinir, notları silinmez (library.delete_folder; haftalar ve sınavlar ders satırıyla birlikte gider)."""
    library.delete_folder(user_id, course_id)


def all_courses(user_id: str) -> list[dict]:
    """[{id, name, weeks, notes: [{doc, parts: [{week, from, to}]}], exams: [{name, date, from, to}]}]. Klasöre sonradan
    eklenen notun haftası yoktur (parts boş); klasörden çıkan notun eski haftası görünmez. Notlar hafta sırasındadır."""
    seen = library.visible(user_id)
    folders = library.folders(user_id)
    with appdb.connect() as con:
        info = {r["folder_id"]: r["weeks"] for r in con.execute("SELECT * FROM course_info")}
        rows = con.execute("SELECT * FROM course_notes ORDER BY week").fetchall()
        exams = con.execute("SELECT * FROM course_exams ORDER BY day IS NULL, day, week_from").fetchall()
    out = []
    for f in folders:
        parts: dict[str, list[dict]] = {d: [] for d in f["docs"] if d in seen}
        for r in rows:
            if r["folder_id"] == f["id"] and r["doc"] in parts:
                parts[r["doc"]].append({"week": r["week"], "from": r["page_from"], "to": r["page_to"]})
        out.append({"id": f["id"], "name": f["name"], "weeks": info.get(f["id"], WEEKS),
                    "notes": [{"doc": d, "parts": p} for d, p in sorted(parts.items(), key=lambda x: (
                        min((r["week"] for r in x[1]), default=10 ** 6), library.natural(library.display_name(x[0]))))],
                    "exams": [{"name": e["name"], "date": e["day"], "from": e["week_from"], "to": e["week_to"]}
                              for e in exams if e["folder_id"] == f["id"]]})
    return out


# ---------------------------------------------------------------- haftaların durumu

def topic_week(pages: list[int], parts: list[dict]) -> int | None:
    """Konunun haftası: sayfalarının en çoğu hangi haftanın aralığında (eşitlikte önceki hafta)."""
    best = max(((sum((p["from"] or 1) <= x <= (p["to"] or 10 ** 6) for x in pages), -p["week"]) for p in parts), default=None)
    return -best[1] if best and best[0] else None


def _state(seen: int, pct: int | None, n: int) -> str:
    if not n:
        return "soru yok"
    if not seen:
        return "başlanmadı"
    if pct is None:
        return "az veri"
    return "zayıf" if pct < WEAK else "iyi" if pct >= GOOD else "orta"


def percent(seen: int, known: int) -> int | None:
    return round(100 * known / seen) if seen >= MIN_SEEN else None


def board(course: dict, mastery_docs: list[dict], topic_maps: dict[str, list[dict]]) -> dict:
    """Dersin haftaları: {weeks: [{week, notes, topics, n, seen, known, blank, pct, state}], loose: haftası olmayan notlar}.
    mastery_docs: mastery.for_user(...)["docs"]. Konusu belli olmayan sorular ("Diğer") yalnızca tek haftalık notta
    haftaya sayılır (çok haftalıkta hangi haftadan oldukları bilinmez)."""
    by_doc = {d["doc"]: d for d in mastery_docs}
    weeks = {w: {"week": w, "notes": [], "topics": []} for w in range(1, course["weeks"] + 1)}
    loose = []
    for note in course["notes"]:
        doc, parts = note["doc"], [p for p in note["parts"] if p["week"] in weeks]
        if not parts:
            loose.append(doc)
            continue
        pages = {t["title"]: t["pages"] for t in topic_maps.get(doc, [])}
        for p in parts:
            weeks[p["week"]]["notes"].append({"doc": doc, "from": p["from"], "to": p["to"]})
        for t in (by_doc.get(doc) or {}).get("topics", []):
            w = (parts[0]["week"] if len(parts) == 1 and parts[0]["from"] is None
                 else topic_week(pages.get(t["title"], []), parts))
            if w:
                weeks[w]["topics"].append({"doc": doc, **{k: t.get(k) for k in ("title", "n", "seen", "known", "status", "lv")}, "blank": t.get("blank", 0)})
    out = []
    for w in weeks.values():
        n, seen, known, blank = (sum(t[k] for t in w["topics"]) for k in ("n", "seen", "known", "blank"))
        pct = percent(seen, known)
        out.append({**w, "n": n, "seen": seen, "known": known, "blank": blank, "pct": pct,
                    "state": "not yok" if not w["notes"] else _state(seen, pct, n)})
    return {"weeks": out, "loose": loose}


def summary(weeks: list[dict]) -> dict:
    """Seçili haftaların toplamı (ders kartı, sınav kapsamı)."""
    n, seen, known = (sum(w[k] for w in weeks) for k in ("n", "seen", "known"))
    return {"n": n, "seen": seen, "known": known, "pct": percent(seen, known)}


def next_exam(exams: list[dict], today: date | None = None) -> dict | None:
    """Tarihi geçmemiş en yakın sınav + kalan gün."""
    today = today or date.today()
    left = [(date.fromisoformat(e["date"]) - today).days for e in exams if e["date"]]
    rows = sorted((d, i) for i, d in enumerate(left) if d >= 0)
    dated = [e for e in exams if e["date"]]
    return {**dated[rows[0][1]], "days": rows[0][0]} if rows else None


# ---------------------------------------------------------------- gelişim (sınav ve kart geçmişi)

LEVEL_NO = {"easy": 0, "medium": 1, "hard": 2}


def progress(course: dict, weeks: list[dict], attempts: list[dict], card_rows: list[dict], items: dict[str, dict],
             topic_maps: dict[str, list[dict]]) -> dict:
    """Dersin notlarından çözülmüş sınavlar ve çalışılmış kart günleri, eskiden yeniye. Kayıt soru kimliğine bağlı olduğu
    için not derse sonradan eklense de önceki çalışmalar görünür. Bir sınavın yalnızca bu dersin soruları sayılır.
    attempts, card_rows: mastery.user_rows; items: {soru: {doc, page, level}}; weeks: board(...)["weeks"].
    → {topics: [ad], exams: [{id, t, q: [[hafta, konu, sonuç, düzey]]}], cards: [{t, q: [[hafta, konu, bildi mi]]}]}
    hafta 0 = haftası belli olmayan; sonuç 1 doğru, 0 yanlış, 2 boş; düzey 0-2 (bilinmiyorsa -1). İkinci denemeler
    (yalnızca yanlışların tekrarı) sınavın başarısını değiştirmesin diye alınmaz."""
    docs = {n["doc"] for n in course["notes"]}
    week_of = {(t["doc"], t["title"]): w["week"] for w in weeks for t in w["topics"]}
    topics: dict[str, int] = {}

    def place(qid: str) -> list[int] | None:
        it = items.get(qid)
        if not it or it["doc"] not in docs:
            return None
        title = topic_of(it["page"], topic_maps.get(it["doc"], []))
        week = week_of.get((it["doc"], title)) or note_week(course, it["doc"], it["page"]) or 0
        return [week, topics.setdefault(title, len(topics))]

    kept = kept_requests(attempts)
    exams: dict[str, dict] = {}
    for a in attempts:
        if a.get("retry") or not (p := place(a["id"])):
            continue
        res = {"ok": 1, "bad": 0, "blank": 2}[result(a, kept)]
        e = exams.setdefault(a.get("request") or str(a["t"]), {"id": a.get("request"), "t": a["t"], "q": []})
        e["q"].append([*p, res, LEVEL_NO.get(items[a["id"]]["level"], -1)])
    days: dict[str, dict] = {}
    for c in card_rows:
        if c.get("result") not in ("good", "bad") or not c.get("t") or not (p := place(c["id"])):
            continue
        day = date.fromtimestamp(c["t"]).isoformat()
        days.setdefault(day, {"t": c["t"], "q": []})["q"].append([*p, int(c["result"] == "good")])
    return {"topics": list(topics), "exams": sorted(exams.values(), key=lambda e: e["t"]),
            "cards": sorted(days.values(), key=lambda d: d["t"])}


# ---------------------------------------------------------------- haftalardan çalışma

def topic_groups(weeks: list[dict], weak_first: bool = False, only_weak: bool = False) -> list[list[tuple[str, str]]]:
    """Haftaların konuları, hafta hafta [(belge, konu), …] (request.prepare groups): her haftadan sırayla birer konu
    alınınca sorular haftalara eşit dağılır. weak_first: zayıf ve hiç başlanmamış haftalar iki pay alır. only_weak:
    yalnızca zayıf konular (hiç zayıf yoksa o haftanın çalışılıyor / başlanmamış konuları)."""
    out = []
    for w in weeks:
        ts = [t for t in w["topics"] if t["title"] != OTHER and t["n"]]
        if only_weak:
            ts = [t for t in ts if t["status"] == "zayıf"] or [t for t in ts if t["status"] != "öğrenildi"]
        if ts:
            pairs = [(t["doc"], t["title"]) for t in ts]
            out += [pairs] * (2 if weak_first and w["state"] in ("zayıf", "başlanmadı", "az veri") else 1)
    return out


def interleave(groups: list[list]) -> list:
    """[[a, b], [c]] → [a, c, b]: her turda her gruptan sıradaki öğe, tekrarsız."""
    out, seen, its = [], set(), [list(g) for g in groups]
    pos = {id(g): 0 for g in its}
    while True:
        moved = False
        for g in its:
            while pos[id(g)] < len(g) and g[pos[id(g)]] in seen:
                pos[id(g)] += 1
            if pos[id(g)] < len(g):
                x = g[pos[id(g)]]
                out.append(x)
                seen.add(x)
                moved = True
        if not moved:
            return out


def note_week(course: dict, doc: str, page: int | None) -> int | None:
    """Bir sorunun haftası (kanıt sayfasından): sınav sonucunun hafta hafta dökümü ve kart seçimi."""
    for n in course["notes"]:
        if n["doc"] == doc:
            if len(n["parts"]) == 1 and n["parts"][0]["from"] is None:
                return n["parts"][0]["week"]
            return topic_week([page], n["parts"]) if page else None
    return None


def exam_clock(user_id: str) -> Callable[[dict], float | None] | None:
    """Soru → önündeki sınavın gününün başı (epoch), yoksa None: sorunun haftasını (kanıt sayfasından) kapsayan, tarihi
    geçmemiş en yakın sınav. Tarihli sınavı olmayan kişide None döner (kart sırası sınavsız hesaplanır)."""
    today = date.today().isoformat()
    ahead = [(c, rows) for c in all_courses(user_id)
             if (rows := [(time.mktime(date.fromisoformat(e["date"]).timetuple()), e["from"], e["to"])
                          for e in c["exams"] if e["date"] and e["date"] >= today])]
    if not ahead:
        return None
    of = {n["doc"]: (c, rows) for c, rows in ahead for n in c["notes"]}

    def clock(it: dict) -> float | None:
        c, rows = of.get(it.get("doc"), (None, []))
        w = note_week(c, it["doc"], it.get("check", {}).get("evidence_page")) if c else None
        return min((t for t, a, b in rows if w and a <= w <= b), default=None)
    return clock
