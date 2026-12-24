"""Bilgi Kartları — havuzdaki doğrulanmış sorulardan aralıklı tekrar (src/cards.py; LLM çağrısı yok).

NotebookLM'deki gibi: önde soru, arkada cevap ve notundaki kaynak cümle; şık yok (şıksız anlaşılmayan, uzun ya da
çok adımlı sorular karta dönüşmez: src/cards.card_ok). Kartlar sınav havuzunun karta uygun sorularından ve yalnızca
kart için üretilmiş kart havuzundan (data/cards, src/generation/card_gen.py) gelir (cards.all_cards). Akış: seçim →
oturum (kart ortada; tıklayınca döner, yine tıklayınca geri; Bilemedim / Atla / Bildim → kart ilgili yığına gider,
sıradaki desteden gelir) → oturum sonu. Seçim (kart kutusu) ve oturum sonu ekranları src/ui/cardsview.py. Klavye:
Boşluk çevir · ← bilemedim · ↓ atla · → bildim · K karıştır. Sınav sonucundan "Kartla çalış" buraya gelir.

Oturum ekranı: tam pencere açık sahne, solda "Bilemediklerin", sağda "Bildiklerin" yığını, ortada kart;
değerlendirme, çevirme ve karıştırma tarayıcıda anında olur. Bu sayfa yalnızca bileşenin gönderdiği durumu (sıra +
değerlendirme günlüğü) oturuma işler ve yeni değerlendirmeleri cards.jsonl'e yazar (_apply); bunu yalnızca oturum
parçası (st.fragment) yapar, sayfanın geri kalanı yeniden çalışmaz. Oturum durumu (st.session_state.cards): queue
(sıra; atlanan kart bir kez sona eklenir), pos (= değerlendirilen kart sayısı), log [[kimlik, sonuç]] (log[i] ↔
queue[i]), res, skipped, streak, best, miss, started, ended, tok (oturum belirteci: yeni oturumda değişir, bileşen
eski oturumun durumunu yok sayar), write (yazarak cevap açık mı), typed {kimlik: {a: yazılan, u: birim, v: sonuç, n:
not}} (sonucu src/typed.py verir).
"""

import hashlib
import json
import secrets
import time

import streamlit as st

from src import cards as K
from src import courses, library, resume, typed
from src.ui import cardsview, data, flashcards, guide, reader, style
from src.ui import components as C

# Kutu ve oturum sonu: Derslerim / Sınavlarım'la aynı sayfa genişliği
PAGE_CSS = """<style>
.block-container { max-width: none; width: min(1240px, calc(100vw - 300px)); margin: 0 auto; padding-left: 2.5rem; padding-right: 2.5rem; }
@media (max-width: 768px) { .block-container { width: 100%; padding-left: 1rem; padding-right: 1rem; } }
</style>"""
# Oturum sayfası: kenar çubuğu ve üst şerit gizli, zemin bileşenle aynı renk (bileşen yüklenirken renk sıçramasın)
SESSION_CSS = style.focus_css("100%", top="0", extra="""
.stApp { background: #F2F0EB !important; }
header[data-testid="stHeader"] { display: none !important; }
[data-testid="stMainBlockContainer"] { padding: 0 !important; }
[data-testid="stMain"] { overflow: clip !important; }""")
# Kart renkleri (açık, koyu, yazı, vurgu): yumuşak, az doygun pasteller. Yazı her iki tonda ≥ 7:1, vurgu (arka
# yüzdeki etiketler) beyazda ≥ 4,5:1
SOFT = [("#EEEBFA", "#DDD7F3", "#2A2160", "#5B4BB7"),   # lavanta
        ("#E7F2EC", "#CFE5D9", "#1E4636", "#2F7A5C"),   # adaçayı
        ("#FBEEE4", "#F2DAC8", "#552E15", "#A65A27"),   # şeftali
        ("#E7EFF8", "#D0E0F0", "#1A3A5A", "#33689E"),   # gök
        ("#F8EAEF", "#EED5DE", "#58213A", "#A2486A"),   # gül
        ("#F6F0DE", "#E9DDBD", "#4A3C12", "#85691A")]   # kum
# Kutudaki ayraçların renkleri: Derslerim'deki kapak sırasıyla aynı (courseview.COVERS), SOFT'un ayraçta seçilir tonu;
# (açık, koyu, yazı, nokta). LOOSE: dersi olmayan notlar
TABS = [("#D9E8F6", "#B4CFE8", "#1A3A5A", "#2A6275"), ("#FBE3D2", "#F0C3A2", "#552E15", "#B5523A"),
        ("#DAEDE2", "#B2D7C2", "#1E4636", "#37704F"), ("#F6DEE6", "#E6BCCB", "#58213A", "#7A4263"),
        ("#F7EBC6", "#E8D08C", "#4A3C12", "#A87A1C"), ("#E4DFF8", "#C8BEEE", "#2A2160", "#3A4C80")]
LOOSE = ("#EFE9DB", "#D9CFB9", "#4A4436", "#A49E8F")


@st.cache_data(ttl=30)
def _items() -> dict[str, dict]:
    """Sınav havuzu + yalnızca kart için üretilmiş sorular (cards.all_cards; data/cards)."""
    return K.all_cards()


@st.cache_resource(ttl=60)
def _clocks(user: str):
    return courses.exam_clock(user)


def _clock():
    """Soru → önündeki sınav (hiç görülmemiş kartın "kaç gün sonra" ipucu da sınavı bilsin)."""
    return _clocks(data.uid())


def _topic(it: dict) -> str:
    """Kartın konusu: bölüm adı; bölüm adı yalnızca numaraysa ('01') belge adıyla birlikte."""
    unit, doc = str(it.get("unit") or "").strip(), data.short(it.get("doc", ""))
    return unit if len(unit) > 3 and not unit.isdigit() else (f"{doc} · bölüm {unit}" if unit else doc)


# ---------------------------------------------------------------- durum değişiklikleri (düğme geri çağrıları)

def _remember() -> None:
    """Kaldığın yerden devam et (src/resume.py): yarım oturum kişiye kaydedilir, bitince silinir."""
    cs = st.session_state.get("cards")
    if cs and not cs["ended"] and cs["pos"] < len(cs["queue"]):
        resume.save(data.uid(), "cards", {k: v for k, v in cs.items() if k != "last"})
    else:
        resume.clear(data.uid(), "cards")


def _begin(ids: list[str], write: bool = False) -> None:
    st.session_state.cards = {"queue": list(ids), "pos": 0, "log": [], "res": {}, "skipped": [], "streak": 0, "best": 0,
                              "miss": 0, "started": time.time(), "ended": False, "tok": secrets.token_hex(4), "write": write, "typed": {}}
    _remember()


def _only_bad() -> None:
    bad = [q for q, r in st.session_state.cards["res"].items() if r == "bad"]
    if bad:
        _begin(bad, st.session_state.cards.get("write", False))


def _again() -> None:
    """Aynı desteyi baştan: ilk sıradaki düzenle, atlananların sona eklenmiş kopyaları olmadan."""
    _begin(list(dict.fromkeys(st.session_state.cards["queue"])), st.session_state.cards.get("write", False))


def _new() -> None:
    st.session_state.pop("cards", None)
    _remember()


def _norm(cs: dict, items: dict) -> None:
    """Kaydedilmiş (kaldığın yerden) ya da eski biçimli oturumu bu ekranın beklediği biçime getirir: belirteç yoksa verilir
    ve kalan sıradan havuzdan çıkmış sorular ayıklanır; günlük eski biçimdeyse sıradan ve sonuçlardan yeniden
    kurulur."""
    if "tok" not in cs:
        cs["tok"] = secrets.token_hex(4)
        cs["queue"] = cs["queue"][:cs["pos"]] + [q for q in cs["queue"][cs["pos"]:] if q in items]
    log = cs.get("log")
    if log is None or len(log) != cs["pos"] or any(e[0] != q for e, q in zip(log, cs["queue"])):
        cs["log"] = [[q, cs["res"].get(q, "skip")] for q in cs["queue"][:cs["pos"]]]
    cs.setdefault("skipped", [])
    cs.setdefault("write", False)
    cs.setdefault("typed", {})


def _apply(cs: dict, state: dict | None, items: dict) -> bool:
    """Bileşenden gelen deste durumu → oturum. Günlük birikimli gelir; yalnızca yeni satırlar cards.jsonl'e yazılır
    (oturumun günlüğüne kayıttan önce eklenir: aynı değerlendirme iki kez yazılmaz). Başka bir oturumun (eski belirteç)
    ya da tanımadığı kartları içeren durum yok sayılır. Yazılan cevap burada bir kez değerlendirilir. Değişiklik olduysa True."""
    if not state or state.get("tok") != cs["tok"]:
        return False
    queue, log = list(state.get("queue") or []), state.get("log") or []
    known = set(cs["queue"])
    if not queue or not set(queue) <= known or len(log) < len(cs["log"]) or len(log) > len(queue):
        return False
    write = bool(state.get("write"))
    changed = queue != cs["queue"] or write != cs["write"]
    cs["queue"], cs["write"] = queue, write
    for qid, (text, unit) in (state.get("typed") or {}).items():
        if qid in known and qid in items and qid not in cs["typed"]:
            verdict, note = typed.check(items[qid], text, unit)
            cs["typed"][qid] = {"a": str(text)[:80], "u": unit, "v": verdict, "n": note}
            changed = True
    for qid, result in log[len(cs["log"]):]:
        if result not in K.RESULTS:
            break
        cs["log"].append([qid, result])
        K.record(qid, result, user=data.uid(), typed=cs["typed"].get(qid))
        cs["res"][qid] = result
        if result == "skip" and qid not in cs["skipped"]:
            cs["skipped"].append(qid)
        cs["streak"] = cs["streak"] + 1 if result == "good" else (cs["streak"] if result == "skip" else 0)
        cs["miss"] = cs.get("miss", 0) + 1 if result == "bad" else (cs.get("miss", 0) if result == "skip" else 0)
        cs["best"] = max(cs["best"], cs["streak"])
        changed = True
    cs["pos"] = len(cs["log"])
    if state.get("ended") and not cs["ended"]:
        cs["ended"] = changed = True
    return changed


# ---------------------------------------------------------------- bileşene giden veri

def _view(it: dict, hist: dict, now: float) -> dict:
    """Kartın görünümü (metinler HTML'e kaçışlı): ön yüz, arka yüz (cevap, çözüm, kanıt) ve aralıklı tekrarın ipucu: bu
    karta Bilemedim / Bildim denirse kaç gün sonra yine gelir (gb / gg; FSRS)."""
    q, h, srcs = it["q"], hist.get(it["id"]), data.sources(it)
    pl = reader.pages_label([p for _, p in srcs if p])  # birden çok bilgiye dayanan kartta bütün kaynaklar
    n = len(str(q["question"]))
    return {"q": C.q_html(q["question"]) + C.figure_html(it), "len": "xlong" if n > 320 else ("long" if n > 190 else ""),
            "ans": C.t(q["options"][q["answer_index"]]) if q["type"] == "multiple_choice" else C.expected(q),
            "sol": [C.t(s) for s in q.get("solution") or []], "ev": [C.t(x) for x, _ in srcs],
            "where": style.esc(" · ".join(x for x in (data.short(it.get("doc", "")), pl) if x)),
            "w": typed.spec(q), "pl": pl, "seen": bool(h and h.get("seen")),
            "gb": K.next_gap(h, "bad", now), "gg": K.next_gap(h or {"exam": (_clock() or (lambda _: None))(it)}, "good", now)}


def _payload(cs: dict, items: dict) -> dict:
    """Bileşenin verisi. Kartların görünümü oturum başına bir kez kurulur (her değerlendirmede yeniden okunmasın)."""
    cache = st.session_state.get("cards_view")
    if not cache or cache[0] != cs["tok"]:
        hist, now = K.student(data.uid()), time.time()
        cache = st.session_state.cards_view = (cs["tok"], {q: _view(items[q], hist, now) for q in dict.fromkeys(cs["queue"])
                                                            if q in items})
    docs = list(dict.fromkeys(items[q]["doc"] for q in cs["queue"] if q in items))
    title = " · ".join(data.short(d) for d in docs[:2]) + (f" +{len(docs) - 2}" if len(docs) > 2 else "")
    return {"tok": cs["tok"], "title": title, "cards": cache[1], "queue": cs["queue"], "log": cs["log"],
            "skipped": cs["skipped"], "started": cs["started"], "pal": SOFT, "write": cs["write"], "typed": cs["typed"],
            "units": [[t, [u for u, _, _ in col]] for t, col in typed.UNITS], "flip": bool(cs.get("preview_flip"))}


# ---------------------------------------------------------------- ekranlar

@st.cache_data(ttl=60, show_spinner=False)
def _drawer(user: str, docs: tuple[str, ...], n_rows: int) -> dict:
    """Kart kutusunun içi (n_rows: yeni değerlendirme gelince önbellek yenilenir): ders grupları ve not başına sayılar
    (cards.outlook; typed: yalnızca cevabı yazılabilen kartların sayısı)."""
    hist, now, by = K.student(user), time.time(), {d: [] for d in docs}
    for it in K.pool(list(docs)):
        by[it["doc"]].append(it)
    rows = {}
    for d, its in by.items():
        o = K.outlook(its, hist, now)
        rows[d] = {"id": d, "name": data.short(d), "cards": o["now"], "soon": o["soon"], "known": o["known"],
                   "typed": K.outlook([it for it in its if typed.spec(it["q"])], hist, now)["now"]}
    groups, pal, out = [], [], []
    for i, c in enumerate(courses.all_courses(user)):
        own = [r for n in c["notes"] if (r := rows.pop(n["doc"], None)) and sum(r["cards"])]
        if own:
            groups.append({"key": c["id"], "name": c["name"]})
            pal.append(TABS[i % len(TABS)])
            out += [{**r, "group": c["id"]} for r in own]
    if rest := sorted((r for r in rows.values() if sum(r["cards"])), key=lambda r: library.natural(r["name"])):
        groups.append({"key": "diger", "name": "Dersi olmayanlar" if groups else "Notlar"})
        pal.append(LOOSE if len(groups) > 1 else TABS[0])
        out += [{**r, "group": "diger"} for r in rest]
    return {"groups": groups, "pal": pal, "docs": out}


def _setup() -> None:
    """Kart kutusu (src/ui/cardsview.py): deste seçimi tarayıcıda, buraya yalnızca "başla" gelir."""
    style.html(PAGE_CSS)
    want = st.session_state.pop("cards_doc", None)
    names = tuple(d["stem"] for d in data.my_documents(True, want) if d["verified"])
    out = {"view": "box", "decks": [10, 20, 30, 50], **_drawer(data.uid(), names, len(data.study()[1]))}
    half = resume.load(data.uid(), "cards")
    left = len(half["queue"]) - half["pos"] if half else 0
    out["half"] = {"left": left} if left > 0 else None
    out["tok"] = hashlib.sha1(json.dumps(out, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    if want in names:  # Notlarım'da destedeki "Kartlar" düğmesi
        st.session_state.cards_pick = {**st.session_state.get("cards_pick", {}), "docs": [want]}
    out["pick"] = st.session_state.get("cards_pick", {})
    if not (raw := cardsview.view(key="cards_box", data=out)):
        return
    a = json.loads(raw)
    if a["do"] == "docs":
        st.switch_page("ui/pages/documents.py")
    if a["do"] == "resume" and half:
        st.session_state.cards = resume.restore_cards(half)
        st.rerun()
    if a["do"] == "start":
        st.session_state.cards_pick = pick = {k: a[k] for k in ("docs", "n", "write", "only")}
        items = [it for it in K.pool([d for d in pick["docs"] if d in names] or list(names))
                 if not pick["write"] or typed.spec(it["q"])]
        if ids := K.pick(items, K.student(data.uid()), int(pick["n"]), time.time(), bool(pick["only"]), clock=_clock()):
            _begin(ids, bool(pick["write"]))
            st.rerun()


def _session() -> None:
    cs, items = st.session_state.cards, _items()
    _norm(cs, items)
    if cs["ended"] or cs["pos"] >= len(cs["queue"]):
        _summary()
        return
    style.html(SESSION_CSS)
    _live()


@st.fragment
def _live() -> None:
    """Oturum parçası: bileşenin her değerlendirmesinde yalnızca bu çalışır (durum işlenir, kayıt yazılır)."""
    cs, items = st.session_state.get("cards"), _items()
    if not cs or "tok" not in cs:
        return
    key = f"fc_{cs['tok']}"
    if _apply(cs, (st.session_state.get(key) or {}).get("sync"), items):
        _remember()
    if cs["ended"] or cs["pos"] >= len(cs["queue"]):
        st.rerun()  # bütün sayfa: özet
    res = flashcards.deck(key=key, data=_payload(cs, items))
    act = res.act or ""
    if act == "leave":  # ara ver: oturum kayıtlı, Bugün sayfası geri getirir (ara süreye sayılmaz)
        _remember()
        st.session_state.pop("cards", None)
        st.switch_page("ui/pages/today.py")
    if act.startswith("src|") and (it := items.get(act[4:])):
        reader.open_source(it, "cards")  # okuyucu kapanınca aynı karta dönülür (bileşen durumu Python'dan kurar)
        st.rerun()


def _summary() -> None:
    """Oturum sonu (src/ui/cardsview.py): çalışılan kartlar sırasıyla; kartın ne zaman geri geleceği kaydedilmiş geçmişten."""
    cs, items = st.session_state.cards, _items()
    done = [q for q in dict.fromkeys(cs["queue"]) if q in cs["res"] and q in items]
    if not done:  # hiç kart değerlendirmeden bitirildi: gösterecek sonuç yok
        _new()
        st.rerun()
    style.html(PAGE_CSS)
    cs.setdefault("mins", max(1, round((time.time() - cs["started"]) / 60)))  # süre ekrana ilk gelişte sabitlenir
    cache = st.session_state.get("cards_end")
    if not cache or cache[0] != cs["tok"]:
        hist, now = K.student(data.uid()), time.time()

        def row(q: str) -> dict:
            v, r, h = _view(items[q], hist, now), cs["res"][q], hist.get(q)
            gap = K.gap_days(h) if h and h.get("seen") else K.next_gap(None, r, now) if r != "skip" else 0
            return {"id": q, "r": r, "gap": gap, "topic": _topic(items[q]), "typed": cs.get("typed", {}).get(q),
                    **{k: v[k] for k in ("q", "ans", "ev", "where", "pl")}}
        cache = st.session_state.cards_end = (cs["tok"], [row(q) for q in done])
        guide.fresh()
    raw = cardsview.view(key="cards_end_view", data={"view": "end", "tok": cs["tok"] + "-son", "items": cache[1], "mins": cs["mins"],
                                                     "best": cs["best"], "at": st.session_state.get("cards_end_at", {}).get(cs["tok"])})
    guide.strip("cards_next")
    if not raw:
        return
    a = json.loads(raw)
    if a["do"] == "src" and a["id"] in items:
        st.session_state.cards_end_at = {cs["tok"]: a["at"]}  # okuyucudan dönünce aynı kart açık
        reader.open_source(items[a["id"]], "cards")
    elif a["do"] in ("bad", "again", "box"):
        {"bad": _only_bad, "again": _again, "box": _new}[a["do"]]()
    st.rerun()


def render() -> None:
    if reader.active():  # kartın "Notta kaynağını aç"ı: okuyucu kapanınca aynı karta dönülür
        reader.show(on_close=lambda r, page: None)
        return
    if "cards_preset" in st.session_state:  # sınav sonucundan: yanlış / boş sorular kart olarak
        items = _items()
        ids = [q for q in st.session_state.pop("cards_preset") if q in items and K.card_ok(items[q]["q"])]
        write = st.session_state.pop("cards_write", False)
        if ids:
            _begin(ids, write)
        else:
            st.session_state.pop("cards", None)
            st.toast("Bu sınavdaki yanlışların şıklı ya da doğru / yanlış sorulardı; karta dönüşmüyor.")
    if "cards" in st.session_state:
        _session()
    else:
        _setup()


render()
