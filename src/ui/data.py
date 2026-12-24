"""Arayüzün okuduğu veriler (yalnızca yerel dosyalar; API çağrısı yok)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import streamlit as st

from src import config
from src import review_store as rs

DOCS_DIR = config.DATA_DIR / "sample_docs"
JOBS_DIR = config.DATA_DIR / "jobs"
EVAL_DIR = config.ROOT / "eval"


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


@st.cache_data(ttl=20)
def chunks() -> dict[str, dict]:
    return {c["id"]: c for c in _jsonl(config.DATA_DIR / "chunks" / "chunks.jsonl")}


@st.cache_data(ttl=20)
def sections() -> list[dict]:
    return _jsonl(config.DATA_DIR / "chunks" / "sections.jsonl")


@st.cache_data(ttl=20)
def parsed(stem: str) -> dict | None:
    p = config.PARSED_DIR / f"{stem}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def short(doc: str) -> str:
    """Belgenin görünen adı (kütüphane kaydından; src/library.py)."""
    from src.library import display_name
    return display_name(doc)


# --- Kişi ve görünürlük (src/accounts.py, src/library.py) ------------------------------------------------------

def user() -> dict | None:
    """Giriş yapmış kişi {id, name, username} (src/ui/auth.py koyar)."""
    return st.session_state.get("user")


def uid() -> str | None:
    u = user()
    return u["id"] if u else None


@st.cache_data(ttl=10)
def _visible(user_id: str) -> set[str]:
    from src import library
    library.sync()  # elle konan PDF'ler ve girişten önceki belgeler kayda girsin
    return library.visible(user_id)


def visible() -> set[str]:
    """Kişinin görebildiği belgeler (kendi yükledikleri + herkese açık olanlar). Belge ya da içeriği gösteren her
    sayfa bununla süzer."""
    return _visible(uid()) if uid() else set()


@st.cache_data(ttl=10)
def doc_meta() -> dict[str, dict]:
    """Belge kaydı: {doc: {name, owner, public, ...}}."""
    from src import library
    return library.all_docs()


def my_documents(own: bool = False, also: str | None = None) -> list[dict]:
    """Görülebilen notlar. own: yalnızca kişinin listesindekiler (sınav ve kart seçimi; başkasının herkese açık notu önce
    "Notlarıma ekle" ile alınır); also: listede olmasa da açıkça istenen not (not penceresindeki "Sınav hazırla")."""
    seen = visible()
    keep = seen & (mine() | {also}) if own else seen
    return [d for d in documents() if d["stem"] in keep]


@st.cache_data(ttl=10)
def _mine(user_id: str) -> set[str]:
    from src import library
    return library.mine(user_id)


def mine() -> set[str]:
    """Kişinin kendi listesindeki notlar (yükledikleri + eklediği herkese açık notlar)."""
    return _mine(uid()) if uid() else set()


@st.cache_data(ttl=30)
def items() -> dict[str, dict]:
    """Bütün sorular (request.all_items; etkin zorluk bindirilmiş), 30 sn önbellek."""
    from src.request import all_items
    return all_items()


def in_use(q: dict) -> bool:
    """Soru bugün bir yerde kullanılıyor mu: sınav yalnızca çoktan seçmeli, bilgi kartı şıksız anlaşılan sorular (çoktan
    seçmeli ya da kısa cevap). Doğru / yanlış şimdilik hiçbir yerde yok. Önbelleksiz: st.cache_data her çağrıda soru
    sözlüğünü baştan sona özetliyordu, hesabın kendisinden çok pahalı."""
    from src import cards as K
    return q.get("type") == "multiple_choice" or K.card_ok(q)


@st.cache_data(ttl=30)
def ready() -> dict[str, int]:
    """Not → hazır soru sayısı: sınava girebilen sorular (_pool_levels). Öğrencinin gördüğü her yerde aynı sayı."""
    return {doc: sum(v["all"].values()) for doc, v in _pool_levels(None).items()}


@st.cache_data(ttl=30)
def _pool_levels(user_id: str | None) -> dict[str, dict[str, dict[str, int]]]:
    """Not → sınava girebilir (doğrulanmış, engellenmemiş, çoktan seçmeli) soruların düzey sayıları: hepsi ("all") ve
    kişinin sınavda hiç görmedikleri ("unseen"). Küçük özet döner (st.cache_data büyük sözlüğü her çağrıda
    kopyalıyor). Yalnızca seçimin görebildiği sorular (R.topic_cover: kanıt sayfası konu haritasında ya da bir konu
    için üretilmiş);"""
    from collections import Counter

    from src import request as R
    blocked, seen = R.blocked_ids(), (R.history(user_id) if user_id else {})
    out: dict[str, dict[str, Counter]] = {}
    cover: dict[str, tuple[set[int], set[str]]] = {}
    for it in items().values():
        if not R.usable(it) or it["id"] in blocked or it["q"].get("type") != "multiple_choice" or it.get("docs"):
            continue  # iki notu birlikte isteyen soru tek notun sayısına girmez (joint_levels)
        pages, titles = cover[it["doc"]] if it["doc"] in cover else cover.setdefault(it["doc"], R.topic_cover(it["doc"]))
        if it["check"].get("evidence_page") not in pages and it.get("unit") not in titles:
            continue
        d = out.setdefault(it["doc"], {"all": Counter(), "unseen": Counter()})
        level = it["q"].get("difficulty") or "medium"
        d["all"][level] += 1
        if it["id"] not in seen:
            d["unseen"][level] += 1
    return {doc: {k: dict(c) for k, c in v.items()} for doc, v in out.items()}


def pool_levels() -> dict[str, dict[str, dict[str, int]]]:
    """Sınav sayfasının havuz paneli: not başına düzey dağılımı, kişinin görmedikleriyle."""
    return _pool_levels(uid())


@st.cache_data(ttl=30)
def _joint_levels(user_id: str) -> list[dict]:
    from collections import Counter

    from src import request as R
    blocked, seen, courses = R.blocked_ids(), R.history(user_id), R.course_sets(user_id)
    out: dict[tuple[str, ...], dict[str, Counter]] = {}
    for it in items().values():
        if it.get("docs") and R.usable(it) and it["id"] not in blocked and R.joint_ok(it, it["docs"], courses):
            d = out.setdefault(tuple(sorted(it["docs"])), {"all": Counter(), "unseen": Counter()})
            level = it["q"].get("difficulty") or "medium"
            d["all"][level] += 1
            d["unseen"][level] += it["id"] not in seen
    return [{"docs": list(k), **{x: dict(c) for x, c in v.items()}} for k, v in out.items()]


def joint_levels() -> list[dict]:
    """Kişinin aynı ders klasöründeki notlarını birlikte isteyen sorular: [{docs, all, unseen: düzey → sayı}]. Sınav
    sayfası bunları yalnızca notların hepsi seçiliyken sayar."""
    return _joint_levels(uid()) if uid() else []


@st.cache_data(ttl=20)
def _mastery(user_id: str, docs: tuple[str, ...]) -> dict:
    from src.mastery import for_user
    return for_user(user_id, set(docs))


@st.cache_data(ttl=20)
def _study(user_id: str) -> tuple[list[dict], list[dict], dict[str, dict]]:
    from src import cards as K
    from src import request as R
    from src.mastery import user_rows
    attempts, card_rows = user_rows(user_id)
    every, used = {**K.card_items(), **R.all_items()}, {r["id"] for r in attempts} | {r["id"] for r in card_rows}
    return attempts, card_rows, {q: {"doc": it["doc"], "page": it.get("check", {}).get("evidence_page"),
                                     "level": it["q"].get("difficulty")} for q in used if (it := every.get(q))}


def study() -> tuple[list[dict], list[dict], dict[str, dict]]:
    """Kişinin bütün sınav cevapları, kart değerlendirmeleri ve bu soruların yeri ({soru: {doc, page, level}})."""
    return _study(uid()) if uid() else ([], [], {})


@st.cache_data(ttl=20)
def _card_state(user_id: str, docs: tuple[str, ...]) -> list[tuple[str, int | None, str, bool, str]]:
    import time as _t

    from src import cards as K
    hist, now = K.student(user_id), _t.time()
    return card_states(K.pool(list(docs)), hist, now)


def card_states(pool: list[dict], hist: dict[str, dict], now: float) -> list[tuple[str, int | None, str, bool, str]]:
    """Kartların (belge, kanıt sayfası, durum, cevabı yazılabilir mi, kimlik); durum: new (hiç görülmedi) | due (tekrar zamanı) | later."""
    from src import cards as K
    from src import typed
    return [(it["doc"], it.get("check", {}).get("evidence_page"),
             "new" if not (h := hist.get(it["id"])) or not h.get("seen") else "due" if K.is_due(h, now) else "later",
             typed.spec(it["q"]) is not None, it["id"])
            for it in pool]


def cards_of(docs: list[str]) -> list[tuple[str, int | None, str, bool, str]]:
    return _card_state(uid(), tuple(sorted(docs))) if uid() else []


@st.cache_data(ttl=3600)
def _demo(docs: tuple[str, ...], day: str) -> dict | None:
    from src import demo
    return demo.build(set(docs))


def demo_ready() -> bool:
    """Örnek ders kurulabilir mi: notları kişinin listesinde."""
    from src import demo
    return bool(uid()) and sum(d in visible() for d in demo.DOCS) >= demo.DOCS_MIN


def demo_data(always: bool = False) -> dict | None:
    """Örnek dersin uydurma geçmişi (src/demo.py): kişi açtıysa (ya da always) ve notlar listesindeyse; yoksa None."""
    from datetime import date

    from src import demo
    return _demo(tuple(sorted(visible())), date.today().isoformat()) if uid() and (always or demo.enabled(uid())) else None


def mastery() -> dict:
    """Beyin analizi (src/mastery.py): görebildiğin notlarda konu konu ne kadar hâkimsin."""
    return _mastery(uid(), tuple(sorted(visible()))) if uid() else {"docs": [], "weak": []}


@st.cache_data(ttl=20)
def _home(user_id: str, docs: tuple[str, ...]) -> dict:
    import time as _t

    from src import cards as K
    pool = K.pool(list(docs))
    hist = K.student(user_id)
    due = K.pick([it for it in pool if hist.get(it["id"], {}).get("seen")], hist, len(pool), _t.time())  # sınavı yakın önce
    return {"due": due}


def due_cards() -> list[str]:
    """Kişinin notlarında bugün tekrar zamanı gelen kartlar (daha önce görülmüş, kutusunun aralığı dolmuş)."""
    return _home(uid(), tuple(sorted(mine())))["due"] if uid() else []


@st.cache_data(ttl=300)
def avatar_b64(user_id: str) -> str | None:
    """Profil resmi (base64 JPEG) ya da None. Resim değişince avatar_b64.clear()."""
    import base64

    from src import accounts
    raw = accounts.avatar(user_id)
    return base64.b64encode(raw).decode("ascii") if raw else None


@st.cache_data(ttl=60)
def topics(doc: str) -> list[dict]:
    """Konu haritası (src/topics.py). Arayüz LLM'e gitmez: harita yoksa bölüm başlıkları."""
    from src.topics import topic_map
    return topic_map(doc, build_missing=False)


@st.cache_data(ttl=300)
def has_math(doc: str) -> bool:
    """Belgede formül içeren bölüm var mı (hesap sorusu seçeneği yalnızca o zaman gösterilir)."""
    from src.generation.generate import build_units, math_units
    try:
        return bool(math_units(build_units(doc)))
    except Exception:
        return False


def course_boards(sample: bool = False) -> list[dict]:
    """Dersler, haftalarının durumuyla (kişinin kendi kayıtları; src/mastery.py ile aynı kaynak).
    sample: açıksa uydurma geçmişli örnek ders de (src/demo.py)."""
    import time as _t

    from src import cards as K
    from src import courses as CO
    known, (attempts, card_rows, items) = mastery()["docs"], study()
    out = [_board(c, known, attempts, card_rows, items, cards_of([n["doc"] for n in c["notes"]]))
           for c in CO.all_courses(uid())]
    if sample and (d := demo_data()):
        docs = [n["doc"] for n in d["course"]["notes"]]
        out.append(_board(d["course"], d["mastery"]["docs"], d["attempts"], d["cards"], d["places"],
                          card_states(K.pool(docs), d["history"], _t.time())))
    return out


def _board(c: dict, known: list, attempts: list, card_rows: list, items: dict, states: list) -> dict:
    """Bir dersin haftaları, ilerlemesi ve haftalarında bekleyen kartlar ([tekrar zamanı, yeni, sırası gelmedi];
    cards: hepsi, typed: cevabı yazılabilenler). deck {hafta: {new, wrong, opened}}: günün kart payı için (today.load) açılmamış
    kartlar; sınavda yanlış yapılanlar önce (wrong tanesi), doğru yapılanlar hiç girmez. opened: ilk kez bugün açılan kart."""
    from datetime import date

    from src import courses as CO
    from src import today
    from src.mastery import question_states
    maps = {n["doc"]: topics(n["doc"]) for n in c["notes"]}
    board, cards, deck = CO.board(c, known, maps), {}, {}
    asked, first = question_states(attempts, {}), {}
    for r in card_rows:
        if r.get("result") != "skip" and r.get("t"):
            first.setdefault(r["id"], date.fromtimestamp(r["t"]))
    for doc, page, state, can_type, qid in states:
        week = CO.note_week(c, doc, page)
        for kind in ("cards", "typed")[:1 + can_type]:
            cards.setdefault((week, kind), [0, 0, 0])[("due", "new", "later").index(state)] += 1
        d, verdict = deck.setdefault(week, {"new": [], "wrong": 0, "opened": 0}), asked.get(qid, {}).get("state")
        d["opened"] += first.get(qid) == date.today()
        if state == "new" and verdict == "weak":
            d["new"].insert(d["wrong"], qid)
            d["wrong"] += 1
        elif state == "new" and verdict != "known":
            d["new"].append(qid)
    for w in board["weeks"]:
        w.update({kind: cards.get((w["week"], kind), [0, 0, 0]) for kind in ("cards", "typed")})
    return today.mark({**c, **board, "deck": deck, "progress": CO.progress(c, board["weeks"], attempts, card_rows, items, maps)})


@st.cache_data(ttl=10)
def item_stats() -> dict[str, dict]:
    from src.request import item_stats as _s
    return _s()


@st.cache_data(ttl=10)
def reports() -> dict[str, list[dict]]:
    from src.request import reported
    return reported()


def set_label(name: str, kind: str) -> str:
    """Dosya adından okunur set adı: 'qwen_qwen3.8-27b_english_tr' → 'Genetic Algorithms → TR · qwen3.8-27b (pilot)'"""
    if kind == "belge":
        stem, _, lang = name.rpartition("_")
        return f"{short(stem)} · {lang.upper()}"
    if name.startswith("bloom_"):
        return f"Deney · yalnızca {'hatırlama' if 'remember' in name else 'uygulama'}"
    if name.startswith("toplu_"):
        return f"Toplu üretim · {name.split('_')[1]} (karşılaştırma)"
    if name.startswith("v1_"):
        return f"Eski sürüm · {name[3:]}"
    model = "qwen3.8-27b" if "qwen" in name else ("gpt-oss-120b" if "gpt-oss" in name else name)
    target = "Genetic Algorithms → TR" if "english_tr" in name else "Yapay Zeka"
    return f"{target} · {model} (pilot)"


@st.cache_data(max_entries=4000, show_spinner=False)
def _locate(doc: str, quotes: tuple[str, ...], ids: tuple[str, ...] = ()) -> list[tuple[str, int]]:
    """Notta bulunan alıntılar ve sayfaları (doğrulamadaki eşleştirme: checks.locate_evidence; API yok). ids: yalnızca
    bu parçalarda ara."""
    from src.verification.checks import _distinct, locate_evidence
    cs = [c for c in chunks().values() if c["doc"] == doc and (not ids or c["id"] in ids)]
    out = []
    for x in _distinct(list(quotes)):
        kind, c = locate_evidence(x, cs)
        if kind:
            out.append((x, c["page"]))
    return out


FIGURE_SOURCE = "Cevap, sorudaki şekilden okunuyor."


def sources(item: dict) -> list[tuple[str, int | None]]:
    """Sorunun bütün kaynak cümleleri, sayfa sırasıyla: [(alıntı, sayfa)]. Sorular üretimden beri her kullandığı kuralın
    cümlesini (evidence_quotes) taşıyor; arayüz yalnızca ilkini (evidence_quote) gösteriyordu. Notta bulunmayan ek
    alıntı gösterilmez (modelin kendi cümlesi kaynak sayılmaz); hiçbiri bulunmazsa eskisi gibi ana alıntı. İki notu
    birlikte isteyen soruda önce ilk notun, sonra öbürünün cümleleri (by_note)."""
    if item.get("docs"):
        return [s for _, srcs in by_note(item) for s in srcs]
    q = item["q"]
    if fig := q.get("figure"):  # alıntı notun cümlesi değil, modelin şekil tarifi
        return [(FIGURE_SOURCE, fig["page"])]
    main, page = q.get("evidence_quote") or "", item.get("check", {}).get("evidence_page")
    quotes = tuple(x for x in dict.fromkeys([main] + list(q.get("evidence_quotes") or [])) if x)
    found = _locate(item.get("doc", ""), quotes) if len(quotes) > 1 else []
    if not found:
        return [(main, page)] if main else []
    return sorted(found, key=lambda s: s[1])


def by_note(item: dict) -> list[tuple[str, list[tuple[str, int | None]]]]:
    """Kaynak cümleler not not: [(not, [(alıntı, sayfa)])]. Tek notluk soruda tek öğe (sources). İki notu birlikte
    isteyen soruda her alıntı yalnızca sorunun o nottaki parçalarında aranır: notlar birbirini tekrar edebiliyor."""
    if not item.get("docs"):
        return [(item.get("doc", ""), sources(item))]
    q = item["q"]
    quotes = tuple(x for x in dict.fromkeys([q.get("evidence_quote")] + list(q.get("evidence_quotes") or [])) if x)
    out = [(d, sorted(_locate(d, quotes, tuple(c for c in item["chunk_ids"] if c.startswith(d + ":"))), key=lambda s: s[1]))
           for d in item["docs"]]
    return [(d, srcs) for d, srcs in out if srcs]


@st.cache_data(ttl=300, max_entries=64)
def _set_items(path: str, mtime: float, size: int) -> list[dict]:
    """Bir setin soruları. Dosya değişince (mtime/boyut anahtarı) yeniden okunur; 5 dk'da bir de, çünkü etkin zorluk
    dosya dışındaki ölçümlerle (öğrenci çözümleri) değişebilir. Eskiden bütün setler 10 sn'de bir baştan okunuyordu
    (~730 ms; İnceleme'de her "Sonraki" bunu bekliyordu)."""
    items = rs.load_set(Path(path))
    from src.request import place
    for it in items:
        place(it)
    return items


def question_sets() -> list[dict]:
    """[{key, name, kind ('belge' | 'pilot'), path, items}] — tam akış çıktıları önce."""
    out = []
    for p in rs.question_sets():
        kind = "belge" if p.parent.name == "questions" else "pilot"
        name = p.stem.replace("_dogrulama", "")
        st_ = p.stat()
        items = _set_items(str(p), st_.st_mtime, st_.st_size)
        for it in items:
            it["set"], it["set_kind"] = name, kind
        out.append({"key": str(p), "name": name, "kind": kind, "items": items})
    return out


def all_questions(include_pilot: bool = True) -> list[dict]:
    seen, out = set(), []
    for s in question_sets():
        if s["kind"] == "pilot" and not include_pilot:
            continue
        for it in s["items"]:
            if it["id"] not in seen:
                seen.add(it["id"])
                out.append(it)
    return out


def decisions() -> dict[str, dict]:
    return rs.decisions()


@st.cache_data(ttl=20)
def documents() -> list[dict]:
    secs = sections()
    chs = chunks().values()
    qs = all_questions()
    out = []
    for pdf in sorted(DOCS_DIR.glob("*.pdf")):
        p = parsed(pdf.stem) or {}
        pages = p.get("pages", [])
        mine = [q for q in qs if q["doc"] == pdf.stem]
        out.append({
            "stem": pdf.stem, "file": pdf.name, "title": p.get("title") or pdf.stem, "language": p.get("language", "?"),
            "pages": p.get("n_pages", 0), "size_mb": pdf.stat().st_size / 1e6,
            "vision_pages": sum(pg.get("source") == "vision" for pg in pages),
            "pending_vision": sum(pg.get("quality") == "needs_vision" for pg in pages),
            "table_pages": sum("tables_extracted" in pg.get("flags", []) for pg in pages),
            "chunks": sum(c["doc"] == pdf.stem for c in chs),
            "sections": sum(s["doc"] == pdf.stem for s in secs),
            "questions": len(mine),
            "verified": sum(q.get("verification", {}).get("label") == "verified" for q in mine),
            "parsed": bool(p),
        })
    return out


@st.cache_data(ttl=60)
def eval_json(name: str) -> dict | list | None:
    p = EVAL_DIR / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def quota() -> list[dict]:
    from src.llm import ledger
    return ledger.report()


# --- Arka plan işleri (Yükle ve Üret) -------------------------------------------------------------

STEP_RE = re.compile(r"^(\d)/6 (.*)$")


def start_job(pdf_name: str, language: str | None) -> Path:
    """Tam akışı ayrı bir süreçte başlatır; arayüz kapansa da devam eder. Çıktı data/jobs/<belge>.log"""
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    stem = Path(pdf_name).stem
    log = JOBS_DIR / f"{stem}.log"
    args = [sys.executable, "-m", "src.pipeline", pdf_name] + ([language] if language else [])
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    with log.open("w", encoding="utf-8") as fh:
        subprocess.Popen(args, cwd=config.ROOT, stdout=fh, stderr=subprocess.STDOUT, creationflags=flags,
                         env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
    (JOBS_DIR / f"{stem}.json").write_text(json.dumps({"file": pdf_name, "started": time.time()}), encoding="utf-8")
    return log


def job_status(stem: str) -> dict | None:
    meta, log = JOBS_DIR / f"{stem}.json", JOBS_DIR / f"{stem}.log"
    try:  # BOM'lu ya da yarım yazılmış iş dosyası tüm sayfaları çökertmesin (başka araçla yazılmış olabilir)
        started = json.loads(meta.read_text(encoding="utf-8-sig"))["started"]
    except (OSError, ValueError, KeyError):
        return None
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []
    step, label = 0, "Başlıyor"
    for ln in lines:
        m = STEP_RE.match(ln.strip())
        if m:
            step, label = int(m.group(1)), m.group(2)
    done = any(ln.startswith("Bitti") for ln in lines)
    failed = any("Traceback" in ln for ln in lines) and not done
    waiting = next((ln.strip() for ln in reversed(lines[-5:]) if "⏳" in ln), None)
    return {"step": 6 if done else step, "label": label, "done": done, "failed": failed, "waiting": waiting,
            "tail": [ln for ln in lines if ln.strip()][-8:], "started": started}


def jobs() -> list[tuple[str, dict]]:
    if not JOBS_DIR.exists():
        return []
    return [(p.stem, s) for p in sorted(JOBS_DIR.glob("*.json"), key=lambda p: -p.stat().st_mtime)
            if (s := job_status(p.stem))]
