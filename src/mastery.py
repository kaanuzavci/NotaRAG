"""Beyin analizi: kişinin notlarındaki konulara ne kadar hâkim olduğu (LLM yok; yalnızca kendi kayıtları).

Soru → konu bağı kalıcıdır: sorunun kanıt sayfası, belgenin konu haritasında hangi konunun sayfalarındaysa o konu
(haritası olmayan belgede bölüm başlıkları; hiçbirine düşmeyen soru "Diğer"). Sınav ekranındaki konu ise o sınavın
arama sonucuna göre değişebiliyordu; ustalık için sabit bir bağ gerekir.

Bir sorunun kişi için durumu, o soruya dair EN SON kanıttan gelir:
  - sınavdaki son cevabı (doğru / yanlış; ikinci denemeler dahil — öğrenmeyi gösterir),
  - boş bırakılan soru kanıt değildir: konuyu zayıf göstermez, yüzdelere girmez; ayrıca "boş" diye sayılır ki eksik
    görünmesin,
  - kartın kutusu (Leitner: 2-3. kutu bildi, 1. kutu bilemedi, 4-5. kutu uzun süreli bellekte).
Konu durumu (başlanmadı / zayıf / çalışılıyor / öğrenildi) bu soruların sayılarıyla, açıklanabilir kurallarla verilir.
Küçük sayılarda yüzde yanıltır; arayüz "5 sorudan 4" diye gösterir.

Bellek özeti (kart kutuları): 1-2. kutu kısa süreli, 3. kutu pekişiyor, 4-5. kutu uzun süreli bellek.
Ölçüm (madde güçlüğü, Elo) bundan ayrıdır: orada yalnızca kişinin soruyu ilk görüşü sayılır (difficulty.py).
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict

STATUS = ("başlanmadı", "zayıf", "çalışılıyor", "öğrenildi")
MIN_LEARNED = 4         # "öğrenildi" için en az bu kadar farklı soru (konuda daha az soru varsa hepsi)
LEARNED_SHARE = 0.8
WEAK_SHARE = 0.5
OTHER = "Diğer"


def topic_of(page: int | None, topics: list[dict]) -> str:
    for t in topics:
        if page in t["pages"]:
            return t["title"]
    return OTHER


def kept_requests(rows: list[dict]) -> set[str]:
    """Verilen cevabın da saklandığı sınavlar. Boş soruda "answer" alanı yoktur; ilk günlerin satırlarında ise cevap hiç
    saklanmıyordu: o sınavlarda cevapsız satır "boş" değil "yanlış" sayılır."""
    return {r.get("request") for r in rows if r.get("user") or r.get("answer") is not None}


def result(r: dict, kept: set[str]) -> str:
    """Bir sınav satırının sonucu: ok | bad | blank (kept: kept_requests)."""
    if r.get("correct"):
        return "ok"
    return "blank" if r.get("answer") is None and r.get("request") in kept else "bad"


def question_states(attempts: list[dict], card_hist: dict[str, dict]) -> dict[str, dict]:
    """soru → {state: 'known' | 'strong' | 'weak' | 'blank', t}. attempts: kişinin sınav satırları (sırayla);
    card_hist: cards.history(user=…). Boş bırakmak önceki kanıtı değiştirmez; 'blank': yalnızca boş bırakılmış soru."""
    out: dict[str, dict] = {}
    kept = kept_requests(attempts)
    for a in attempts:
        t, res = a.get("t") or 0.0, result(a, kept)
        if res != "blank":
            out[a["id"]] = {"state": "known" if res == "ok" else "weak", "t": t}
        elif out.get(a["id"], {}).get("state", "blank") == "blank":
            out[a["id"]] = {"state": "blank", "t": t}
    for qid, s in card_hist.items():
        if not s.get("seen"):
            continue
        state = "strong" if s["box"] >= 4 else ("known" if s["box"] >= 2 else "weak")
        prev = out.get(qid)
        if prev is None or prev["state"] == "blank" or s["last"] >= prev["t"]:
            out[qid] = {"state": state, "t": s["last"]}
    return out


def topic_status(n: int, seen: int, known: int) -> str:
    if seen == 0:
        return "başlanmadı"
    share = known / seen
    if seen >= 2 and share < WEAK_SHARE:
        return "zayıf"
    if share >= LEARNED_SHARE and seen >= min(MIN_LEARNED, n):
        return "öğrenildi"
    return "çalışılıyor"


def analyze(items: list[dict], topic_maps: dict[str, list[dict]], states: dict[str, dict]) -> dict:
    """items: kişinin görebildiği belgelerin kullanılabilir soruları; topic_maps: belge → konu haritası.
    → {docs: [{doc, n, seen, known, topics: [{title, n, seen, known, weak, strong, blank, status, lv: [kolay, orta, zor]}]}],
    weak: [...]}; blank: yalnızca boş bırakılmış sorular (seen'e girmez)"""
    groups: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for it in items:
        page = it.get("check", {}).get("evidence_page")
        groups[it["doc"]][topic_of(page, topic_maps.get(it["doc"], []))].append(it["id"])
    level = {it["id"]: (it.get("q") or {}).get("difficulty") for it in items  # lv: sınava giren biçim (dört şıklı);
             if (it.get("q") or {}).get("type") == "multiple_choice" and not it.get("docs")}  # tek konudan sınava ortak soru girmez
    docs, weak = [], []
    for doc, by_topic in groups.items():
        levels: dict[str, Counter] = {title: Counter(level.get(q) for q in ids) for title, ids in by_topic.items()}
        order = [t["title"] for t in topic_maps.get(doc, [])] + [OTHER]  # haritadaki sırayla
        rows = []
        for title in sorted(by_topic, key=lambda x: order.index(x) if x in order else len(order)):
            ids = by_topic[title]
            c = Counter(states[q]["state"] for q in ids if q in states)
            seen, known = c["weak"] + c["known"] + c["strong"], c["known"] + c["strong"]
            row = {"title": title, "n": len(ids), "seen": seen, "known": known, "weak": c["weak"],
                   "strong": c["strong"], "blank": c["blank"], "status": topic_status(len(ids), seen, known),
                   "lv": [levels[title][k] for k in ("easy", "medium", "hard")]}
            rows.append(row)
            if row["status"] == "zayıf":
                weak.append({"doc": doc, **row})
        docs.append({"doc": doc, "n": sum(r["n"] for r in rows), "seen": sum(r["seen"] for r in rows),
                     "known": sum(r["known"] for r in rows), "blank": sum(r["blank"] for r in rows), "topics": rows,
                     "status": Counter(r["status"] for r in rows)})
    weak.sort(key=lambda r: (r["known"] / r["seen"], -r["seen"]))
    return {"docs": docs, "weak": weak}


def memory(card_hist: dict[str, dict], alive: set[str] | None = None) -> dict[str, int]:
    """Kart kutularından bellek özeti (havuzdan çıkmış sorular sayılmaz)."""
    out = {"kısa": 0, "pekişiyor": 0, "uzun": 0}
    for qid, s in card_hist.items():
        if not s.get("seen") or (alive is not None and qid not in alive):
            continue
        out["kısa" if s["box"] <= 2 else ("pekişiyor" if s["box"] == 3 else "uzun")] += 1
    return out


def activity(attempts: list[dict], card_rows: list[dict], days: int = 14, now: float | None = None) -> list[int]:
    """Son `days` günün her biri için çalışma sayısı (sınav cevabı + kart değerlendirmesi), eskiden yeniye."""
    now = now or time.time()
    today = time.localtime(now)
    start = time.mktime((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1)) - (days - 1) * 86400
    out = [0] * days
    for t in [a.get("t") for a in attempts] + [c.get("t") for c in card_rows if c.get("result") != "skip"]:
        if t and t >= start:
            out[min(days - 1, int((t - start) // 86400))] += 1
    return out


def _midnight(t: float) -> float:
    d = time.localtime(t)
    return time.mktime((d.tm_year, d.tm_mon, d.tm_mday, 0, 0, 0, 0, 0, -1))


def calendar(attempts: list[dict], card_rows: list[dict], weeks: int = 20, now: float | None = None) -> list[dict]:
    """Çalışma takvimi: son `weeks` haftanın günleri, pazartesiden başlayarak bugüne kadar. → [{t: günün başı, exam: sınav
    cevabı, cards: kart değerlendirmesi (Atla sayılmaz)}], eskiden yeniye."""
    now = now or time.time()
    today = _midnight(now)
    start = today - (time.localtime(today).tm_wday + 7 * (weeks - 1)) * 86400
    days: list[dict] = []
    t = start
    while t <= today + 3600:  # yaz saati geçişinde gün 23 / 25 saat: günün başı her adımda yeniden bulunur
        days.append({"t": t, "exam": 0, "cards": 0})
        t = _midnight(t + 36 * 3600)
    index = {d["t"]: d for d in days}
    for kind, ts in (("exam", [a.get("t") for a in attempts]),
                     ("cards", [c.get("t") for c in card_rows if c.get("result") != "skip"])):
        for x in ts:
            if x and (d := index.get(_midnight(x))):
                d[kind] += 1
    return days


def streak(days: list[dict]) -> tuple[int, int]:
    """(bugünkü seri, en uzun seri) gün olarak. Bugün henüz çalışılmadıysa seri dünden sayılır (gün bitmedi)."""
    active = [d["exam"] + d["cards"] > 0 for d in days]
    best = run = 0
    for a in active:
        run = run + 1 if a else 0
        best = max(best, run)
    cur, i = 0, len(active) - 1
    if active and not active[-1]:
        i -= 1
    while i >= 0 and active[i]:
        cur, i = cur + 1, i - 1
    return cur, best


def weekly(attempts: list[dict], weeks: int = 10, now: float | None = None) -> list[dict]:
    """Haftalık sınav başarısı (pazartesi başlar): [{t: haftanın başı, n: cevap, ok: doğru}], eskiden yeniye."""
    now = now or time.time()
    today = _midnight(now)
    monday = today - time.localtime(today).tm_wday * 86400
    starts = [_midnight(monday - 7 * k * 86400 + 3 * 3600) for k in reversed(range(weeks))]
    out = [{"t": s, "n": 0, "ok": 0} for s in starts]
    for a in attempts:
        t = a.get("t") or 0
        if t < starts[0]:
            continue
        k = max(i for i, s in enumerate(starts) if t >= s)
        out[k]["n"] += 1
        out[k]["ok"] += bool(a.get("correct"))
    return out


def by_level(attempts: list[dict], level_of: dict[str, str]) -> dict[str, dict]:
    """Düzeye göre sınav başarısı: yalnızca ilk denemeler (retry yok); düzey sorunun bugünkü etkin düzeyi.
    → {easy|medium|hard: {n, ok}}"""
    out = {lv: {"n": 0, "ok": 0} for lv in ("easy", "medium", "hard")}
    for a in attempts:
        lv = level_of.get(a.get("id"))
        if a.get("retry") or lv not in out:
            continue
        out[lv]["n"] += 1
        out[lv]["ok"] += bool(a.get("correct"))
    return out


def doc_activity(attempts: list[dict], card_rows: list[dict], doc_of: dict[str, str]) -> dict[str, dict]:
    """Not başına son çalışma anı ve sınav başarısı: {belge: {last, n, ok}} (kart da son çalışma sayılır)."""
    out: dict[str, dict] = defaultdict(lambda: {"last": 0.0, "n": 0, "ok": 0})
    for a in attempts:
        if (d := doc_of.get(a.get("id"))):
            r = out[d]
            r["last"], r["n"], r["ok"] = max(r["last"], a.get("t") or 0), r["n"] + 1, r["ok"] + bool(a.get("correct"))
    for c in card_rows:
        if c.get("result") != "skip" and (d := doc_of.get(c.get("id"))):
            out[d]["last"] = max(out[d]["last"], c.get("t") or 0)
    return dict(out)


def user_rows(user_id: str) -> tuple[list[dict], list[dict]]:
    """Kişinin bütün çalışma kaydı: (sınav cevapları, kart değerlendirmeleri); her satırda "t" var."""
    from src import cards, jsonl
    from src.accounts import legacy_owner
    from src.difficulty import ATTEMPTS

    legacy = legacy_owner()
    rows = [a for a in jsonl.read(ATTEMPTS) if (a.get("user") or legacy) == user_id]
    for a in rows:
        if not a.get("t"):  # eski satırlar: zaman yalnızca metin olarak
            try:
                a["t"] = time.mktime(time.strptime(a["time"], "%Y-%m-%d %H:%M:%S"))
            except (KeyError, ValueError):
                a["t"] = 0.0
    return rows, [c for c in jsonl.read(cards.LOG) if (c.get("user") or legacy) == user_id]


def for_user(user_id: str, visible: set[str]) -> dict:
    """Profil sayfasının bütün verisi (kayıtlar diskte; LLM yok)."""
    from src import cards

    from src.request import course_sets
    return summarize(*user_rows(user_id), cards.history(user=user_id), visible, course_sets(user_id))


def summarize(rows: list[dict], card_rows: list[dict], hist: dict[str, dict], visible: set[str],
              courses: list[set[str]] | None = None) -> dict:
    """Kayıtlardan profilin bütün sayıları. hist: kart durumları (cards.history). Örnek ders de buradan (src/demo.py).
    courses: kişinin ders klasörleri; iki notu birlikte isteyen soru yalnızca notları aynı derstense sayılır, ilk
    kanıtının konusuna yazılır (request.joint_ok)."""
    from src import cards
    from src import request as R
    from src.topics import topic_map

    blocked = R.blocked_ids()
    items = [it for it in R.all_items().values() if it["doc"] in visible and R.usable(it) and it["id"] not in blocked
             and R.joint_ok(it, visible, courses or [])]
    maps = {d: topic_map(d, build_missing=False) for d in {it["doc"] for it in items}}
    out = analyze(items, maps, question_states(rows, hist))
    alive = {it["id"] for it in items} | {q for q, it in cards.card_items().items()  # kart havuzu da (data/cards)
                                          if it["doc"] in visible and R.usable(it) and q not in blocked}
    every = {**cards.card_items(), **R.all_items()}
    kept = kept_requests(rows)
    given = [a for a in rows if result(a, kept) != "blank"]  # başarı yalnızca verilen cevaplardan; takvim bütün sorulardan
    days = calendar(rows, card_rows)
    out.update(memory=memory(hist, alive), activity=activity(rows, card_rows),
                  answered=len(given), blank=len(rows) - len(given), reviewed=sum(c["result"] != "skip" for c in card_rows),
                  correct=sum(bool(a.get("correct")) for a in rows),
                  calendar=days, streak=streak(days), weekly=weekly(given),
                  levels=by_level(given, {q: it["q"].get("difficulty") for q, it in every.items()}),
                  doc_activity=doc_activity(given, card_rows, {q: it["doc"] for q, it in every.items()}))
    return out
