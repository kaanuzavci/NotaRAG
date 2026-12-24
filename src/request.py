"""Sınav isteği — sistemin RAG akışı: seçilen konular → ARAMA → hazır havuz → eksikse hedefli üretim + doğrulama.

1. Arama: kullanıcı konuları hazır listeden SEÇER (src/topics.py); her konunun adı sorgudur. Seçili belgelerde
   dense arama (eval: isabet@5 %98,6; Türkçe konu İngilizce slaytta da bulunur) → en ilgili parçalar.
2. Havuz: o sayfalara bağlı, istenen tip ve zorlukta, DOĞRULANMIŞ ve insan/öğrenci tarafından reddedilmemiş ya
   da hatalı bildirilmemiş sorular → anında verilir, token harcanmaz.
3. Eksik: yalnızca bulunan parçalardan, seçilen zorlukta ve tiplerde üretim (§2 + §2b; hesap §2c) → kod
   kontrolleri → kör doğrulama → havuza eklenir (data/questions/istek_<dil>.jsonl). Bir dahaki istekte hazırdır.

Arka plan işi: python -m src.request <istek_id>   (arayüz başlatır; ilerleme data/requests/<id>.json'da)
"""

from __future__ import annotations

import copy
import json
import math
import random
import sys
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from src import config, jsonl
from src import review_store as rs
from src.generation import hard_types as H
from src.textnorm import normalize_for_match as norm

REQ_DIR = config.DATA_DIR / "requests"
QDIR = config.DATA_DIR / "questions"
ATTEMPTS = config.DATA_DIR / "review" / "attempts.jsonl"
REPORTS = config.DATA_DIR / "review" / "reports.jsonl"
KINDS = {"multiple_choice": "Çoktan seçmeli", "true_false": "Doğru / Yanlış", "short_answer": "Kısa cevap",
         "computed": "Hesap sorusu"}
DIFFS = {"easy": "Kolay", "medium": "Orta", "hard": "Zor"}
CAPPED = ("hard", "medium")  # çeşit sınırının işlediği düzeyler (_varied, _count, _Flow.type_cap)
MAX_CONTEXT = 4000
TOPIC_K = 4          # konu başına en çok parça
SLACK = 0.08         # en iyi eşleşmeden bu kadar uzak (kosinüs) parçalar da alınır


def kind(q: dict) -> str:
    return "computed" if q.get("compute") else q.get("type", "?")


# ---------------------------------------------------------------- 1. arama

@lru_cache(maxsize=1)
def _index_at(sig: tuple):
    from src.retrieval.index import Index
    return Index()


def _index():
    """Arama dizini; parça dosyası (chunks.jsonl) değişince yeniden kurulur. 2026-10-31'e kadar süreç başına bir kezdi:
    uygulama açıkken yüklenen belge ayrı süreçte Chroma'ya yazılıyor, bellekteki parça listesi (by_id) eski
    kalıyordu → sınav hazırlarken KeyError ('ds_lec04_python_temelleri:p003:1'), uygulama yeniden başlatılana kadar."""
    s = (config.DATA_DIR / "chunks" / "chunks.jsonl").stat()
    return _index_at((s.st_mtime_ns, s.st_size))


def _nearest(topic: str, where: dict, tries: int = 6) -> tuple:
    """Dizinde arama → (dizin, sonuç). Başka bir not o sırada yükleniyorsa dizin birkaç saniyeliğine yeniden yazılıyor
    (Index.build koleksiyonu silip kuruyor) ve arama hata ya da boş veriyor: kısa beklenir, Chroma'nın süreç içi
    belleği de temizlenip yeniden denenir."""
    from chromadb.api.client import SharedSystemClient
    from chromadb.errors import ChromaError
    for k in range(tries):
        try:
            idx = _index()
            col = idx.client.get_collection("chunks", embedding_function=None)
            r = col.query(query_embeddings=[idx.embedder.embed_query(topic).tolist()], n_results=12, where=where,
                          include=["distances"])
            if r["ids"][0] or k == tries - 1 or col.count() >= len(idx.by_id):
                return idx, r
        except ChromaError:
            if k == tries - 1:
                raise
        time.sleep(1.5)
        _index_at.cache_clear()
        SharedSystemClient.clear_system_cache()


def retrieve(topic: str, docs: list[str]) -> list[dict]:
    """Konu adı → seçili belgelerde en ilgili parçalar (dense; görsel okuma bekleyenler hariç)."""
    idx, r = _nearest(topic, {"doc": docs[0]} if len(docs) == 1 else {"doc": {"$in": docs}})
    # Chroma'da olup parça dosyasında olmayan kimlik atlanır (yükleme sürerken iki dosya bir an ayrı olabilir)
    pairs = [(i, d) for i, d in zip(r["ids"][0], r["distances"][0]) if i in idx.by_id]
    if not pairs:
        return []
    ids, dist = [i for i, _ in pairs], [d for _, d in pairs]
    keep = [i for i, d in zip(ids, dist) if d <= dist[0] + SLACK and not idx.by_id[i].get("pending_vision")]
    return [{**idx.by_id[i], "distance": round(d, 3)} for i, d in zip(ids, dist) if i in keep[:TOPIC_K]]


# ---------------------------------------------------------------- 2. havuz

def _jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


_ALL: dict = {}  # süreç içi bellek: kaynak dosyalar değişmedikçe aynı sözlük


def _all_signature() -> tuple:
    """all_items sonucunu belirleyen dosyalar: soru setleri, zorluk ölçümleri (difficulty.LOG), çözüm ve kart kayıtları
    (gerçek öğrenci düzeyi), üretim önbelleği (üretecin iddiası)."""
    from src import cards
    from src.difficulty import ATTEMPTS, LOG
    paths = sorted(QDIR.glob("*.jsonl")) + [LOG, ATTEMPTS, cards.LOG, rs.FIXES, rs.LEVELS, config.DATA_DIR / "llm.sqlite"]
    return tuple((str(p), s.st_mtime_ns, s.st_size) if (s := p.stat() if p.exists() else None) else (str(p),)
                 for p in paths)


def all_items() -> dict[str, dict]:
    """Tam akış ve istek setlerindeki tüm sorular (pilot/deney setleri havuza girmez: farklı istem ve modeller). Kaynak
    dosyalar değişmedikçe bellekteki sözlük döner. Çağıranlar soruları yalnızca okur; değiştirmez."""
    sig = _all_signature()
    if _ALL.get("sig") == sig:
        return _ALL["items"]
    from src.difficulty import apply
    from src.generation.combo import balance
    from src.generation.schema import fix_notes
    out, fixed, read = {}, rs.fixes(), rs.levels()  # elle düzeltilmiş metinler ve düzeyler (review_store)
    for p in sorted(QDIR.glob("*.jsonl")):
        for it in _jsonl(p):
            it["id"] = rs.question_id(it)
            rs.fix_level(it, read.get(it["id"]))
            if isinstance(it.get("q"), dict):  # öncüllü soruda maddeler şıklara dengeli (combo.balance); dosyaya yazılmaz
                it["q"] = fix_notes(balance(rs.fix_text(it["q"], fixed.get(it["id"]))))  # kaymış şık notu gösterilmez
            place(it)
            out.setdefault(it["id"], it)
    apply(list(out.values()))  # q["difficulty"] = etkin zorluk (ölçüm > üretecin etiketi; yapı tavanı) — src/difficulty.py
    _ALL.update(sig=sig, items=out)
    return out


# Ortak soru (src/generation/cross.py) yalnızca sınavda çıkar ve yalnızca notlarının hepsi seçiliyse; tek notu sayan
# ya da gösteren yerler (hazır soru sayısı, kartlar, okuyucu, örnek ders) onu saymaz.

def place(it: dict) -> None:
    """Sorunun notu (it["doc"], ilk kanıt parçasınınki); parçaları birden çok nottansa hepsi (it["docs"]) ve
    dayandığı sayfalar (it["places"]: [(not, sayfa)])."""
    ids = [str(c).split(":") for c in it.get("chunk_ids") or []]
    it["doc"] = ids[0][0] if ids else "?"
    if len(docs := list(dict.fromkeys(c[0] for c in ids))) > 1:
        it["docs"] = docs
        it["places"] = [(c[0], int(c[1].lstrip("p"))) for c in ids]  # parça kimliği "<not>:p014:1"


def notes_of(it: dict) -> list[str]:
    return it.get("docs") or [it["doc"]]


def course_sets(user: str | None) -> list[set[str]]:
    """Kişinin ders klasörleri, not kümeleri olarak."""
    from src import library
    return [set(f["docs"]) for f in library.folders(user)] if user else []


def joint_ok(it: dict, docs, courses: list[set[str]]) -> bool:
    """Ortak soru bu notlarla sorulabilir mi: notlarının hepsi docs'ta ve kişinin tek bir ders klasöründe. Tek notluk
    soruda hep True."""
    own = set(it.get("docs") or ())
    return not own or (own <= set(docs) and any(own <= c for c in courses))


def reported() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in _jsonl(REPORTS):
        out.setdefault(r["id"], []).append(r)
    return out


def blocked_ids() -> set[str]:
    """Havuzdan çıkarılan sorular: insanın reddettiği ya da öğrencinin hatalı bildirdiği (insan onaylamadıysa)."""
    decs = rs.decisions()
    out = {qid for qid, d in decs.items() if d["decision"] == "reject"}
    for qid, reps in reported().items():
        d = decs.get(qid)
        if not d or d["time"] < max(r["time"] for r in reps):  # bildirimden sonra onaylanmadıysa
            out.add(qid)
    return out


def usable(it: dict) -> bool:
    return it.get("verification", {}).get("label") == "verified" and it["check"]["status"] != "rejected"


# Aynı bilgi = aynı malzeme öğesi ya da bir kanıt alıntısı öbürününkini içeriyor / neredeyse aynı (H._same_fact).
# 2026-10-24 ölçümü: geçmiş 55 sınavın 44'ünde böyle çift vardı (sınav başına 3,5; Fizik zor sınavında dört soru
# yüzme / batma koşulu; hücrede 200 nm sınırı hem yargılı hem kural sorusunda, kaynakları farklı: §2f bilgi yapısı ve
# §2h harita). Tekrar eden soru son çare: başka uygun soru yoksa girer.
CODE_SLOTS = ("code_chain", "code_model")  # programdan kurulan sorular: zincir (§2s) ve tek kural (§2p)
FACT_MIN = 15  # bundan kısa alıntı (normalleştirilmiş harf) bilgi sayılmaz: "C-Osmoz" gibi liste öğesi her alıntıda geçer


def facts(it: dict) -> tuple[str, list[str]]:
    """Sorunun bilgisi: (malzeme öğesi "<belge>:<öğe>" ya da "", kanıt alıntıları). Kodla kurulan zincir sorusunda bilgi =
    program + durum: aynı programın başka durumu ayrı soru sayılır; programın kural alıntıları karşılaştırılmaz (her
    durumda aynılar)."""
    q, mat = it["q"], it.get("material") or ""
    if it.get("slot_type") in CODE_SLOTS and it.get("case") is not None:
        return f"{mat}|{json.dumps(it['case'], sort_keys=True, ensure_ascii=False)}", []
    quotes = [x for x in dict.fromkeys([q.get("evidence_quote")] + list(q.get("evidence_quotes") or []))
              if x and len(H._norm(x)) >= FACT_MIN]
    return ":".join(mat.split(":")[:2]) if mat else "", quotes


def same_fact(a: tuple[str, list[str]], b: tuple[str, list[str]]) -> bool:
    return (bool(a[0]) and a[0] == b[0]) or any(H._same_fact(x, y) for x in a[1] for y in b[1])


class _Facts:
    """Sınava girmiş soruların bilgileri (havuzdan seçilenler + yeniler). Karışık sınavın düzeyleri aynı kaydı
    kullanır (aynı bilgi kolayda da zorda da bir kez); lock: düzeylerin akışları aynı anda yazar."""

    def __init__(self, items: list[dict] = ()):
        self.lock = threading.Lock()
        self.exam = [facts(it) for it in items]
        self.of: dict[str, tuple[str, list[str]]] = {}  # soru kimliği → bilgisi (yeni sorular, finish için)

    def repeats(self, f: tuple[str, list[str]]) -> bool:
        return any(same_fact(f, g) for g in self.exam)


# ---------------------------------------------------------------- istek

def _split(n: int, k: int) -> list[int]:
    return [n // k + (1 if i < n % k else 0) for i in range(k)]


# "Karışık" sınav dengeli. Düzeye bakmadan seçilince kolay geliyordu: belge işlenirken havuza giren sorular
# çoğunlukla kolay (Halk Sağlığı 14/14, Bilgisayar Performansı 33/42). Her düzey önce havuzdan, eksiği kendi yolundan
# (üretim + ölçüm), üçü aynı anda (_run_mixed).
MIX_SHARE = {"easy": 0.3, "medium": 0.4, "hard": 0.3}


def mix_counts(n: int) -> dict[str, int]:
    """Karışık sınavın düzey dağılımı: 10 → 3 kolay, 4 orta, 3 zor; 5 → 1, 3, 1 (orta en büyük pay)."""
    easy, hard = math.floor(n * MIX_SHARE["easy"]), math.floor(n * MIX_SHARE["hard"])
    return {"easy": easy, "medium": n - easy - hard, "hard": hard}


# ---------------------------------------------------------------- kişiye göre seçim (kullanıcı girişinin 2. adımı)

# Yanlış yapılan soru, kaçıncı yanlışıysa o kadar gün sonra sınava geri gelir (aralıklı tekrar; 4. yanlıştan sonra 14).
REVIEW_DAYS = (1, 3, 7, 14)
REVIEW_SHARE = 0.3  # bir sınavın en çok bu kadarı tekrar: sınav yeni öğrenmeyi de ölçsün
# Kişiye göre seçim (personal_order) açık mı? True yapınca tekrar / görülmemiş önceliği geri gelir.
USE_HISTORY = False


def history(user: str | None) -> dict[str, dict]:
    """Kişinin sınav geçmişi: soru → {wrong: yanlış sayısı, ok: son cevap doğru mu, t: son çözüm}. İkinci denemeler
    (retry) de sayılır: tekrar için önemli olan kişinin soruyu en son bilip bilmediği (madde ölçümünden farklı)."""
    if not user:
        return {}
    from src.accounts import legacy_owner
    legacy, out = legacy_owner(), {}
    for a in _jsonl(ATTEMPTS):
        if (a.get("user") or legacy) != user:
            continue
        t = a.get("t")
        if not t:  # eski satırlar: zaman yalnızca metin
            try:
                t = time.mktime(time.strptime(a.get("time", ""), "%Y-%m-%d %H:%M:%S"))
            except ValueError:
                t = 0.0
        h = out.setdefault(a["id"], {"wrong": 0, "ok": False, "t": 0.0})
        if t >= h["t"]:
            h["ok"], h["t"] = bool(a.get("correct")), t
        h["wrong"] += 0 if a.get("correct") else 1
    return out


# 4.1: yeni sınav önce kişinin hiç görmediği bilgilere, sonra gördüğü bilginin görmediği açısına (şablon + düzey,
# templates.angle) gider; aynı bilgi aynı açıdan (birebir aynı soru dahil) yalnızca son çare: sıranın sonunda,
# havuzda başka uygun soru yoksa girer. ANGLE_STRICT: aynı açı sınava hiç girmez, yedek olur, eksik üretilir. Yanlış
# yapılan bilgiye ağırlık (4.2) istenmedi. Kaydı olmayan kişide (yeni hesap) etkisiz.
USE_ANGLES = True
ANGLE_STRICT = False


def seen_angles(user: str | None, docs: list[str], items: dict[str, dict]) -> dict | None:
    """Kişinin seçili belgelerde sınavda gördüğü sorular: {"ids": kimlikler, "rows": [(bilgi, açı)]}; kayıt yoksa None."""
    from src.generation.templates import angle
    ids = [i for i in history(user) if i in items and set(notes_of(items[i])) & set(docs)] if user else []
    return {"ids": set(ids), "rows": [(facts(items[i]), angle(items[i]["q"])) for i in ids]} if ids else None


def _tier(it: dict, seen: dict) -> int:
    """0: bilgisini hiç görmedi; 1: bilgisini gördü ama bu açıdan değil; 2: aynı bilgi aynı açıdan ya da aynı soru."""
    from src.generation.templates import angle
    if it["id"] in seen["ids"]:
        return 2
    f, a = facts(it), angle(it["q"])
    hits = [b for g, b in seen["rows"] if same_fact(f, g)]
    return 0 if not hits else (2 if a in hits else 1)


def _due(h: dict, now: float) -> bool:
    """Son cevabı yanlış ve tekrar zamanı gelmiş mi?"""
    return not h["ok"] and now - h["t"] >= 86400 * REVIEW_DAYS[min(max(h["wrong"], 1), len(REVIEW_DAYS)) - 1]


def personal_order(ids: list[str], hist: dict[str, dict], quota: int, now: float | None = None,
                   max_review: int | None = None) -> list[str]:
    """Kişiye göre sıra (ids önceden karıştırılmış): zamanı gelmiş yanlışlar (en çok max_review; verilmezse
    quota'nın REVIEW_SHARE'i) → görülmemişler → kalan tekrarlar → doğru yapılmış görülmüşler (en eskisi önce) →
    zamanı gelmemiş yanlışlar. Sınav konulara bölündüğü için prepare sınırı bütün sınava uygular (max_review).
    Görülmemiş soru kalmamışsa boş yerleri sınırı aşan tekrarlar doldurur: yeni üretim (kota) yerine tekrar."""
    now = now or time.time()
    due = [i for i in ids if i in hist and _due(hist[i], now)]
    new = [i for i in ids if i not in hist]
    seen = sorted((i for i in ids if i in hist and hist[i]["ok"]), key=lambda i: hist[i]["t"])
    later = [i for i in ids if i in hist and not hist[i]["ok"] and i not in due]
    k = math.ceil(quota * REVIEW_SHARE) if max_review is None else max(0, max_review)
    return due[:k] + new + due[k:] + seen + later


def allowed_types(kinds: list[str]) -> set[str]:
    """Sınavda hangi soru biçimleri: istenen düz tipler; hesap sorusu (kind 'computed') istenen biçimlerden birindeyse.
    Sınav sayfası ["multiple_choice", "computed"] ister → yalnızca dört şıklı sorular."""
    return {k for k in kinds if k != "computed"} or {"multiple_choice", "short_answer"}


def pick(order: list[str], hist: dict[str, dict], quota: int, now: float, max_review: int) -> tuple[list[str], list[str]]:
    """Kişisel sıradan sınava girecekler ve yedekler. Girenler: payı içindeki zamanı gelmiş yanlışlar + görülmemişler. Daha
    önce çözülmüşler (doğru yapılanlar, payı aşan ya da zamanı gelmemiş yanlışlar) yalnızca yedek: eksik kısım YENİ
    üretilir, üretim olmazsa (kota) yedek doldurur (items_of). Önceden boşluğu doğrudan tekrarlar dolduruyordu."""
    due_ok = [i for i in order[:max(0, max_review)] if i in hist and _due(hist[i], now)]
    take = (due_ok + [i for i in order if i not in hist])[:quota]
    return take, [i for i in order if i not in take]


def topic_pages(docs: list[str], topics: list[str]) -> dict[str, set[tuple[str, int]]]:
    """Konu → konu haritasındaki sayfaları {(belge, sayfa)}. Seçim aramanın getirdiği sayfalarla birlikte bunlara da bakar
    (_select). 2026-11-24, ders_7: 8. sayfadaki zor soru, konusunun ("Sinyal Bozulmaları ve Güç Kaybı", s. 7-8)
    arama sonucunda o sayfa çıkmadığı için hiçbir sınava giremiyordu; havuz paneli onu sayıyordu ("5 zor var", sınav
    4)."""
    from src.topics import topic_map
    want, out = set(topics), {}
    for d in docs:
        for t in topic_map(d, build_missing=False):  # haritası yoksa bölüm başlıkları (LLM'e gitmez)
            if t["title"] in want:
                out.setdefault(t["title"], set()).update((d, p) for p in t.get("pages") or [])
    return out


def topic_cover(doc: str) -> tuple[set[int], set[str]]:
    """Belgenin konu haritasındaki bütün sayfalar ve konu adları: sınav seçiminin her durumda görebildiği sorular
    (kanıt sayfası bunlardan ya da unit bir konu adı). Havuz paneli bununla sayar (data._pool_levels): panel sınava
    giremeyecek soruyu "var" diye göstermesin."""
    from src.topics import topic_map
    tm = topic_map(doc, build_missing=False)
    return {p for t in tm for p in t.get("pages") or []}, {t["title"] for t in tm}


def _joint_ids(sources: dict[str, list], ctx: dict) -> set[str]:
    """Bu seçime girebilen ortak sorular: joint_ok ve sayfaları seçilen konulardan (seçilmeyen bir konunun sayfasına
    dayanan girmez; hiçbir konuda olmayan sayfa, ör. kapak ya da özet, engel değil)."""
    joint = [it for it in ctx["items"].values() if it.get("docs") and joint_ok(it, ctx.get("docs") or (), ctx.get("courses") or [])]
    if not joint:
        return set()
    wide = {(c["doc"], c["page"]) for cs in sources.values() for c in cs}.union(*ctx.get("topic_pages", {}).values())
    cover = {d: topic_cover(d)[0] for d in {d for it in joint for d in it["docs"]}}
    return {it["id"] for it in joint if all(p in wide or p[1] not in cover[p[0]] for p in it["places"])
            and all(any(p in wide for p in it["places"] if p[0] == d) for d in it["docs"])}


def _select(sources: dict[str, list], quota: dict[str, int], level: str | None, ctx: dict) -> dict[str, int]:
    """Bir düzeyin havuzdan seçimi, konu payıyla (quota). Seçilenler ctx["chosen"]a, yedekler ctx["backup"]a eklenir;
    dönen: konu → eksik soru sayısı. level None: düzeye bakılmaz (eski istekler, sınıf sınavı dışı).
    Konunun soruları: kanıt sayfası aramanın getirdiği ya da konu haritasındaki sayfalardan (ctx["topic_pages"],
    topic_pages) olanlar ve o konu için üretilmiş olanlar (unit = konu adı; kanıtı notun soru slaytlarında olabilir).
    Ortak soru (_joint_ids) dayandığı sayfalardan biri konudaysa o konunun payından girer."""
    extra, missing, joint = [], {}, _joint_ids(sources, ctx)
    # Uygun sorular bir kez süzülür, sayfaya ve konu adına göre dizilir: her konuda bütün havuz baştan taranıyordu; 36
    # notun 470 konusunda sınav 100 saniyeyi aşıyordu.
    pool = [it for it in ctx["items"].values() if usable(it) and it["id"] not in ctx["blocked"] and it["id"] not in ctx["skip"]
            and (not it.get("docs") or it["id"] in joint) and kind(it["q"]) in ctx["kinds"] and it["q"].get("type") in ctx["types"]
            and (not level or it["q"].get("difficulty") == level)]
    at_page, at_unit = {}, {}
    for k, it in enumerate(pool):
        for p in it["places"] if it.get("docs") else [(it["doc"], it["check"].get("evidence_page"))]:
            at_page.setdefault(p, set()).add(k)
        if not it.get("docs") and it["doc"] in ctx.get("docs", ()):
            at_unit.setdefault(it.get("unit"), set()).add(k)
    for t, chunks in sources.items():
        pages = {(c["doc"], c["page"]) for c in chunks} | ctx.get("topic_pages", {}).get(t, set())
        near = set().union(*(at_page.get(p, ()) for p in pages), at_unit.get(t, ()) if t in ctx.get("topic_pages", {}) else ())
        cands = [pool[k] for k in sorted(near) if pool[k]["id"] not in ctx["chosen"]]  # havuzdaki sırayla
        random.shuffle(cands)  # her istekte farklı sorular (kişisel sıra grupların içinde rastgele kalır)
        if ctx.get("seen"):  # 4.1: görülmemiş bilgi → görülmüş bilginin yeni açısı → aynı açı (son çare)
            tier = {c["id"]: _tier(c, ctx["seen"]) for c in cands}
            cands.sort(key=lambda c: tier[c["id"]])  # kararlı: grupların içinde karışık sıra kalır
            if ANGLE_STRICT:  # aynı açı sınava girmez: yedek olur, eksik üretilir
                ctx["backup"] += [c["id"] for c in cands if tier[c["id"]] == 2]
                cands = [c for c in cands if tier[c["id"]] < 2]
        if WEAK_LAST and level == "medium":  # kart 4: okumada sık kolay çıkan kalıplar sona (4.1 sırası korunur)
            cands.sort(key=lambda c: (tier[c["id"]] if ctx.get("seen") else 0, weak_medium(c)))
        if WEAK_LAST and level == "hard":  # karar adımı az zincir kalıbının soruları sona
            if "weak_chains" not in ctx:  # setdefault her konuda yeniden hesaplatıyordu
                ctx["weak_chains"] = weak_chains(ctx.get("docs") or ())
            cands.sort(key=lambda c: (tier[c["id"]] if ctx.get("seen") else 0, c.get("material") in ctx["weak_chains"]))
        q, hist = quota.get(t, 0), ctx["hist"]
        # sınırı aşan eşleştirme (_varied) sıraya girmez: ne bu konuya ne öbür konulara, yedeğe de değil
        order = _varied(personal_order([c["id"] for c in cands], hist, q, ctx["now"], ctx["reviews_left"]), ctx, level)
        take, spare = pick(order, hist, q, ctx["now"], ctx["reviews_left"])
        _count(take, ctx, level)
        ctx["backup"] += spare
        extra += [i for i in spare if i not in hist]  # konunun payından artan görülmemişler
        ctx["reviews_left"] -= sum(i in hist for i in take)
        ctx["chosen"] += take
        if len(take) < q:
            missing[t] = q - len(take)
    # Bir konuda eksik kalırsa önce öbür konuların artan görülmemiş soruları doldurur; ancak o da yetmezse üretilir.
    for t in list(missing):
        while missing[t] and (spare_ids := _varied([i for i in extra if i not in ctx["chosen"]], ctx, level)):
            ctx["chosen"].append(spare_ids[0])
            _count(spare_ids[:1], ctx, level)
            missing[t] -= 1
        if not missing[t]:
            del missing[t]
    return missing


# Orta sınavda havuzdan önce güçlü kalıplar. Kodla kolaylık işareti aramak tutmadı: sistemin orta dediklerinde isabet
# %50, kolayların %19'u (kart 4). Bunlar silinmez, üretim istemez: sıranın sonuna (havuzda güçlü soru yetmezse
# girer).
WEAK_LAST = True


# Zor sınavda kuralla zor (eşleştirme, hikâye, 5 yargılı kombinasyon; difficulty.effective "kural") en çok bu kadar
# soru zor sayılır. Fazlası son çare (sınırı aşan öncüllü gibi, ortadan sonra) ve zor payına sayılmaz. Havuzdan
# seçimde (_varied) 2026-11-21'den katı: fazlası sınava girmez, eksik üretilir.
RULE_HARD_MAX = 1


def rule_hard(it: dict) -> bool:
    return (it.get("difficulty") or {}).get("source") == "kural"


def weak_medium(it: dict) -> bool:
    """Orta düzeyde okumada sık kolay çıkan soru: çıkarım sınırı, kalıpsız düz soru (hesap değil), tipli orta deneme, notun
    kendi sorusu."""
    q = it["q"]
    pat = str(q.get("pattern") or "")
    return (pat in ("inference_limit", "own_question") or (not pat and not q.get("compute"))
            or (it.get("requested_difficulty") == "medium" and it.get("slot_type") in H.MEDIUM_ORDER))


# Havuzdan seçimde tekrar ve (zorda) öncüllü sınırı katı. ders_8 zor 20 sınavı bütünüyle havuzdan kuruldu: 1. ve 2.
# soru aynı yargıları soruyordu, 3 soru aynı iletim süresi bilgisindeydi, 20 soruda 9 öncüllü vardı (sınır 6). Son
# çare kuralı havuzda soru varken üretimi engelliyordu. Şimdi böyle sorular yer açar (eksik üretilir) ve yalnızca
# üretim de yetmezse sınavı tamamlar (req["spare_ids"], _Flow.finish): sınav yine yarım başlamaz.
STRICT_POOL = True


def _varied(order: list[str], ctx: dict, level: str | None = None) -> list[str]:
    """Sıradaki öncüllü sorulardan sınırın (ctx["premise_left"], COMBO_SHARE) izin verdiği kadarı ve zor düzeyde her
    çeşitten (hard_types.type_of) sınırın (ctx["type_cap"]) izin verdiği kadarı yerinde kalır, fazlası sıranın
    sonuna: önce öbürleri girer, sınırı aşan ancak başka uygun soru yoksa (son çare; havuzda soru varken sınır
    yüzünden yeniden üretim yapılmaz). Eşleştirmenin sınırı katı: sınırı aşan eşleştirme sıraya hiç girmez.
    2026-10-22'de havuzdan seçilen 7 zor sorunun 4'ü eşleştirmeydi. Aynı kümeden ikinci eşleştirme de girmez
    (ctx["matching_mats"]): aynı gün bir sınavda iki LAN / MAN / WAN eşleştirmesinin şıkları ve anahtarı birebir
    aynıydı. Hikâyeli eşleştirme de aynı kurala bağlı; bir küme sınavda bir kez (eşleştirme ya da hikâye, set_key).
    Sınavda bilgisi zaten geçen soru (same_fact; seçilenler ya da sırada önce gelenler) en sona: sınırı aşanlardan
    da sonra, son çare. Zor düzeyde kuralla zor (rule_hard) en çok RULE_HARD_MAX (ctx["rule_left"]). Zor düzeyde
    çeşit sınırı ve kuralla zor sınırı katı: aşan soru son çare olarak da girmez (eksik üretilir)."""
    keep, over, again, left = [], [], [], ctx["premise_left"]
    spare = ctx.setdefault("spare", [])  # STRICT_POOL: havuzdan girmeyen, sınavın son yedeği (finish)
    rules = ctx.get("rule_left", RULE_HARD_MAX)
    used = Counter(_used(ctx, level)) if level in CAPPED else None
    mats = {H.set_key(m) for m in ctx.get("matching_mats") or ()}
    seen = list(_exam_facts(ctx))
    for i in order:
        q = ctx["items"][i]["q"]
        premise, tk = premise_style(q), H.type_of(q, i)
        full = used is not None and used[tk] >= ctx.get("type_cap", 1)
        mat = H.set_key(ctx["items"][i].get("material") or "")
        if tk in H.SET_TYPES and (full or mat in mats):
            continue
        f = facts(ctx["items"][i])
        if any(same_fact(f, g) for g in seen):
            if STRICT_POOL:  # havuzdan girmez, eksik üretilir; üretim de yetmezse sınavı yedek olarak tamamlar
                spare.append(i)
            else:
                again.append(i)
            continue
        if tk in H.SET_TYPES and mat:
            mats.add(mat)
        rule = level == "hard" and rule_hard(ctx["items"][i])
        if level == "hard" and (full or (rule and rules <= 0)):
            continue  # zorda katı: son çare olarak da girmez, eksik üretilir
        if STRICT_POOL and level == "hard" and premise and left <= 0:
            spare.append(i)
            continue
        if (premise and left <= 0) or full:
            over.append(i)
            continue
        seen.append(f)
        left -= premise
        rules -= rule
        if used is not None:
            used[tk] += 1
        keep.append(i)
    return keep + over + again


def _exam_facts(ctx: dict) -> list[tuple[str, list[str]]]:
    """Seçimde sınava girmiş soruların bilgileri (ilk çağrıda ctx["chosen"]dan: pool_fill sınavın sorularıyla başlar)."""
    if "facts" not in ctx:
        ctx["facts"] = [facts(ctx["items"][i]) for i in ctx.get("chosen", ()) if i in ctx["items"]]
    return ctx["facts"]


def _used(ctx: dict, level: str | None) -> Counter:
    """Düzeyin çeşit sayacı. ctx["type_used"] sınavın ana düzeyinin (ctx["type_level"]: tek düzeyli sınavda o düzey,
    karışıkta zor) sayacıdır: istekte saklanır, _Flow yeni zor soruları buna göre sınırlar. Öbür düzeylerin sayacı
    ayrı. 2026-11-24: karışıkta orta soruların çeşitleri zorun sayacına yazılıyordu, zor payında (sınır 1) çeşit
    hakkını orta sorular bitiriyordu."""
    if level == ctx.get("type_level", level):
        return ctx.setdefault("type_used", Counter())
    return ctx.setdefault("type_used_other", {}).setdefault(level, Counter())


def _count(ids: list[str], ctx: dict, level: str | None) -> None:
    """Seçilenleri sınırlara say: öncüllü yer, (zor ve orta düzeyde, CAPPED) çeşit sayısı, (zorda) kuralla zor ve
    sınavın bilgileri."""
    _exam_facts(ctx).extend(facts(ctx["items"][i]) for i in ids)
    ctx["premise_left"] -= sum(premise_style(ctx["items"][i]["q"]) for i in ids)
    if level == "hard":
        ctx["rule_left"] = ctx.get("rule_left", RULE_HARD_MAX) - sum(rule_hard(ctx["items"][i]) for i in ids)
    if level in CAPPED:
        _used(ctx, level).update(H.type_of(ctx["items"][i]["q"], i) for i in ids)
    ctx.setdefault("matching_mats", set()).update(  # kümenin eşleştirmesi / hikâyesi sınavda bir kez (_varied, _Flow)
        H.set_key(ctx["items"][i]["material"]) for i in ids
        if ctx["items"][i]["q"].get("pattern") in H.SET_TYPES and ctx["items"][i].get("material"))


# Havuzdan kurulan sınavda son bakış: karma 20'de 19. sorunun kökü 9. sorunun cevabını veriyordu. Bütünüyle havuzdan
# sınav §4j denetiminden geçmiyor (model çağrısı, yalnızca üretimin sonunda); bu bakış kodla ve anında. Yalnızca
# yerine konabilecek yedek varsa değiştirir: sınav eksilmez, düzey değişmez, üretim istenmez. Aynı kuraldan gelen
# soruya SINIR YOK: aynı gün "en çok 2" denendi, kullanıcı geri aldırdı (zor soru zaten az).
KEY_MIN = 8    # bundan kısa cevap (normalleştirilmiş harf) başka sorunun kökünde rastlantıyla geçer


def gives(a: dict, b: dict) -> bool:
    """a'nın kökü b'nin cevabını yazıyor mu? (b'nin kendi kökünde de geçen söz cevabı vermez.)"""
    q = b["q"]
    opts, k = q.get("options") or [], q.get("answer_index")
    key = norm(opts[k] if opts and k is not None else q.get("answer") or "")
    return bool(set(notes_of(a)) & set(notes_of(b))) and len(key) >= KEY_MIN and key in norm(a["q"]["question"]) and key not in norm(q["question"])


def _tidy(ctx: dict) -> list[tuple[str, str, str]]:
    """Seçilmiş sınavda (ctx["chosen"], yerinde değişir) cevabı başka bir kökte yazan soruyu aynı düzeyden bir yedekle
    değiştirir. Yedek öncüllü ve çeşit sınırlarını bozmaz, yeni bir tekrar getirmez. Dönen: [(çıkan, giren, neden)]."""
    items, chosen, out = ctx["items"], ctx["chosen"], []
    spares = [i for i in dict.fromkeys(ctx["backup"]) if i in items and i not in chosen]

    def clash(i: str, others: list[str]) -> str:
        return "cevabı başka bir sorunun kökünde yazıyor" if any(gives(items[o], items[i]) for o in others) else ""

    for i in list(reversed(chosen)):  # son girenler değişsin: önce gelenlerin sırası (4.1) korunur
        others = [o for o in chosen if o != i]
        if items[i]["q"].get("figure") or not (why := clash(i, others)):
            continue
        q, exam = items[i]["q"], [facts(items[o]) for o in others]
        kinds = Counter(H.type_of(items[o]["q"], o) for o in others if items[o]["q"].get("difficulty") == q.get("difficulty"))
        for s in spares:
            r = items[s]
            if (r["q"].get("difficulty") != q.get("difficulty") or (premise_style(r["q"]) and not premise_style(q))
                    or H.type_of(r["q"], s) in H.SET_TYPES or kinds[H.type_of(r["q"], s)] >= ctx.get("type_cap", 1)
                    or (rule_hard(r) and not rule_hard(items[i])) or any(same_fact(facts(r), g) for g in exam)):
                continue
            if clash(s, others) or any(gives(r, items[o]) for o in others):
                continue
            chosen[chosen.index(i)] = s
            spares.remove(s)
            out.append((i, s, why))
            break
    return out


FIG_SHARE = 0.2  # görselli soru payı


def figure_ids(items: dict[str, dict]) -> set[str]:
    """Görselli sorular (src/generation/figures.py): yalnızca öğrenci "görselli sorular olsun" dediğinde sınava girer."""
    return {i for i, it in items.items() if it["q"].get("figure")}


def _pick_figures(n: int, level: str | None, ctx: dict) -> list[str]:
    """Seçili notların doğrulanmış görselli sorularından en çok n tane: önce istenen düzey, sonra komşusu (FILL_FROM),
    sonra öbürü (deneme: notta görselli soru az, öğrenci açtıysa görsün); karışıkta düzeye bakılmaz. Seçilenler
    ctx["chosen"]a eklenir."""
    c = [it for it in ctx["items"].values() if it["q"].get("figure") and usable(it) and it["doc"] in ctx["docs"]
         and it["id"] not in ctx["blocked"] and it["id"] not in ctx["skip"] and it["id"] not in ctx["chosen"]]
    random.shuffle(c)
    rank = (lambda it: 0) if not level else (lambda it: {level: 0, FILL_FROM[level]: 1}.get(it["q"].get("difficulty"), 2))
    got = [it["id"] for it in sorted(c, key=rank)][:n]
    ctx["chosen"] += got
    return got


def prepare(docs: list[str], topics: list[str], difficulty: str | None, kinds: list[str], n: int,
            language: str = "tr", user: str | None = None, pool: bool = True, unseen_only: bool = False,
            figures: bool = False, groups: list[list[str]] | None = None, course: dict | None = None) -> dict:
    """Aramayı ve havuz eşleştirmesini yapar (anında); eksik kalan soru sayısını hesaplar. İstek dosyasını yazar. user:
    sınavı hazırlayan (kayıt için; sınavı bağlantıyla açan herkes kendi hesabıyla çözer). Verilirse havuzdan seçim
    kişiye göre (personal_order): zamanı gelmiş yanlışlar, sonra görmediği sorular. difficulty None = karışık:
    dengeli (mix_counts), her düzey ayrı seçilir, eksikleri düzey düzey (level_missing). pool=False: havuz yok
    sayılır, her soru üretilir (ölçüm: aynı notta istem karşılaştırması, eval/yeni_belge). unseen_only: kişinin daha
    önce gördüğü (sınavda çıkmış) sorular seçilmez. figures: öğrencinin "görselli sorular olsun" seçimi: notlarda
    doğrulanmış görselli soru varsa n'nin FIG_SHARE kadarı onlardan; kapalıyken görselli sorular sınava hiç girmez.
    groups: ders sayfasından gelen sınav: haftaların konu adları. Konular haftalardan sırayla birer birer dizilir,
    böylece soru payı haftalara eşit dağılır (topics yok sayılır). course: kayıt için {id, weeks}."""
    from src.topics import topic_map

    if not topics and not groups and len(docs) > 1:
        # konu seçilmemiş birkaç not: notlara eşit
        groups = [[t["title"] for t in topic_map(d)] for d in docs]
    if groups:
        from src.courses import interleave
        groups = random.sample(groups, len(groups))  # artan soru hep ilk haftaya / ilk nota gitmesin
        topics = interleave([random.sample(g, len(g)) for g in groups])

    if not topics:  # konu seçilmediyse: seçili belgelerin bütün konuları
        topics = [t["title"] for d in docs for t in topic_map(d)]
    sources = {t: retrieve(t, docs) for t in topics}
    sources = {t: s for t, s in sources.items() if s}
    items, now = (all_items() if pool else {}), time.time()
    hist = history(user) if (USE_HISTORY or unseen_only) else {}
    ctx = {"items": items, "blocked": blocked_ids(), "kinds": kinds, "types": allowed_types(kinds), "hist": hist,
           "seen": seen_angles(user, docs, items) if USE_ANGLES else None,
           "now": now, "chosen": [], "backup": [], "skip": set(hist) if unseen_only else set(),
           # Tekrar sınırı bütün sınava (konu başına değil: 10 konudan birer soruda her konunun tek yeri tekrara giderdi)
           "reviews_left": math.ceil(n * REVIEW_SHARE),
           # öncüllü soru sınırı da bütün sınava (yeni sorular dahil); ortada yarısı (PREMISE_SHARE)
           "premise_left": premise_room(n, difficulty),
           # zor soruların çeşit sınırı (karışıkta zor payına göre): havuzdan seçilen + yeni (_Flow.type_count)
           "type_used": Counter(), "type_cap": H.cap(mix_counts(n)["hard"]) if difficulty is None else type_cap(n, difficulty),
           "type_level": difficulty or "hard", "topic_pages": topic_pages(docs, list(sources)), "docs": set(docs),
           "courses": course_sets(user)}
    figs = _pick_figures(max(1, round(n * FIG_SHARE)), difficulty, ctx) if figures and pool else []
    ctx["blocked"] = ctx["blocked"] | figure_ids(items)  # görselli sorular olağan seçime girmez
    mixed = difficulty is None
    order = list(sources)
    if mixed and not groups:  # düzeyler konulara sırayla dağılsın (hep aynı konu kolay, aynı konu zor olmasın)
        random.shuffle(order)
    level_missing, missing, off = {}, {}, 0
    counts = mix_counts(n) if mixed else {difficulty: n}
    for i in figs:  # görselli soru kendi düzeyinin payından düşer (karma 20'de orantılı düşünce zor 6 → 5 olmuştu)
        lv = items[i]["q"].get("difficulty")
        lv = lv if counts.get(lv) else max(counts, key=counts.get)
        counts[lv] -= 1
    for level, count in counts.items():
        k = max(1, len(order))
        quota = dict(zip(order[off % k:] + order[:off % k], _split(count, k)))
        off += count
        miss = _select(sources, quota, level, ctx)
        if level == "hard" and not mixed:
            miss = _extra_five(sources, miss, n, ctx)
        if miss:
            level_missing[level] = miss
        for t, m in miss.items():
            missing[t] = missing.get(t, 0) + m
    tidy = _tidy(ctx) if pool else []
    chosen = ctx["chosen"]
    mix = {"tekrar": sum(i in hist and _due(hist[i], now) for i in chosen),
           "yeni": sum(i not in hist for i in chosen)}
    mix["gorulmus"] = len(chosen) - mix["tekrar"] - mix["yeni"]
    req = {"id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4], "created": time.time(),
           "params": {"docs": docs, "topics": topics, "difficulty": difficulty, "kinds": kinds, "n": n,
                      "language": language, **({"mixed": True} if mixed else {}),
                      **({"unseen_only": True} if unseen_only else {}),
                      **({"figures": len(figs)} if figures else {}), **({"course": course} if course else {})},
           "sources": {t: [{"doc": c["doc"], "page": c["page"], "chunk": c["id"], "distance": c["distance"]}
                           for c in s] for t, s in sources.items()},
           "pool_ids": chosen, "missing": missing, "new_ids": [], "status": "ready" if not missing else "partial",
           "progress": "", "user": user, "mix": mix if user else None,
           "backup_ids": list(dict.fromkeys(i for i in ctx["backup"] if i not in chosen)),
           # STRICT_POOL: tekrar / öncüllü sınırı yüzünden havuzdan girmeyenler; üretim yetmezse son yedek (finish)
           "spare_ids": list(dict.fromkeys(i for i in ctx.get("spare", []) if i not in chosen)),
           "premise_left": max(0, ctx["premise_left"]),  # yeni sorulara kalan öncüllü yer (_Flow)
           "type_used": dict(ctx["type_used"]),  # havuzdan seçilen zor soruların çeşitleri (_Flow.type_count)
           # havuzdan seçilen eşleştirmelerin kümeleri: yeni üretim aynı kümeden eşleştirme kurmaz (_drive, _Flow)
           "matching_used": sorted(ctx.get("matching_mats") or ()),
           # 4.1 kaydı: havuzdan seçilenlerin kaçı kişi için yeni bilgi, gördüğü bilginin yeni açısı ya da aynı açısı
           **({"angles": dict(Counter(("yeni_bilgi", "yeni_aci", "ayni_aci")[_tier(items[i], ctx["seen"])]
                                      for i in chosen))}
              if ctx["seen"] else {}),
           **({"tidy": [{"out": a, "in": b, "why": why} for a, b, why in tidy]} if tidy else {}),
           **({"level_missing": level_missing} if mixed else {})}
    save(req)
    return req


def pool_fill(req: dict, apply: bool = False, near: dict[str, str] | None = None, write: bool = True) -> int:
    """Eksiği havuzdaki komşu düzeyden doldurur (FILL_FROM: zor sınav → orta; karışıkta her düzey kendi komşusundan). Seçim
    prepare'deki gibi (konunun sayfaları, doğrulanmış, engellenmemiş, öncüllü ve zorda çeşit sınırı); eksik konuda
    soru yoksa öbür konuların sorusu girer. apply=False: yalnızca kaç soru gireceği (arayüzdeki düğme); True: istek
    güncellenir, eksik kalmadıysa sınav hazır. near: eksik düzey → yerine bakılacak düzey (verilmezse FILL_FROM);
    write=False: istek dosyası yazılmaz (deneme). Dönen: giren soru sayısı."""
    p, near = req["params"], near or FILL_FROM
    hist = history(req.get("user")) if (USE_HISTORY or p.get("unseen_only")) else {}
    have, items = list(dict.fromkeys(req["pool_ids"] + req["new_ids"])), all_items()
    ctx = {"items": items, "blocked": blocked_ids() | figure_ids(items), "kinds": p["kinds"], "types": allowed_types(p["kinds"]),
           "seen": seen_angles(req.get("user"), p["docs"], items) if USE_ANGLES else None,
           "hist": hist, "now": time.time(), "chosen": list(have), "backup": [], "reviews_left": 0,
           "skip": set(hist) if p.get("unseen_only") else set(),
           "premise_left": req.get("premise_left", premise_room(p["n"], p["difficulty"])),
           "type_used": Counter(req.get("type_used") or {}),
           "type_cap": H.cap(mix_counts(p["n"])["hard"]) if p.get("mixed") else type_cap(p["n"], p["difficulty"]),
           "type_level": p["difficulty"] or "hard", "topic_pages": topic_pages(p["docs"], list(req["sources"])),
           "docs": set(p["docs"]), "courses": course_sets(req.get("user"))}
    by_level = req.get("level_missing") or ({p["difficulty"]: req["missing"]} if p["difficulty"] else {})
    left = {lv: _select(req["sources"], miss, near[lv], ctx) if lv in near else miss for lv, miss in by_level.items() if miss}
    picked = ctx["chosen"][len(have):]
    if apply and picked:
        missing = {}
        for miss in left.values():
            for t, m in miss.items():
                missing[t] = missing.get(t, 0) + m
        req["pool_ids"] += picked
        req["backup_ids"] = [i for i in req.get("backup_ids") or [] if i not in picked]  # yoksa "yedekten geldi" de sayılır (reused)
        req["missing"] = missing
        if p.get("mixed"):
            req["level_missing"] = {lv: m for lv, m in left.items() if m}
        req["premise_left"], req["type_used"] = max(0, ctx["premise_left"]), dict(ctx["type_used"])
        req["pool_fill"] = req.get("pool_fill", []) + picked  # hangi sorular komşu düzeyden (kayıt)
        if req.get("mix"):
            req["mix"]["yeni"] += sum(i not in hist for i in picked)
            req["mix"]["gorulmus"] += sum(i in hist for i in picked)
        req["status"] = "partial" if missing else "ready"
        if write:
            save(req)
    return len(picked)


BEFORE_FILL = ("pool_ids", "missing", "level_missing", "mix", "premise_left", "type_used", "status", "backup_ids")
EASY_FILL = 0.5  # karışık sınav kendiliğinden tamamlanırken kolay soruların en çok payı; aşacaksa öğrenciye sorulur


def fill_mixed(req: dict) -> bool:
    """Karışık sınavın eksiğini hemen havuzdan tamamlar. Önce komşu düzey (zor → orta), o da yetmezse kolay; ancak sınav
    bütünüyle tamamlanıyor ve kolaylar EASY_FILL payını aşmıyorsa. Başlangıç ekranı neyin yerine ne konduğunu söyler
    ve eksiği yazdırmayı sunar (unfill + start). Tek düzey seçilen sınava (zor, orta, kolay) dokunmaz. Dönen:
    tamamlandı mı."""
    if not req["params"].get("mixed") or req["status"] != "partial":
        return False
    out = json.loads(json.dumps(req))
    pool_fill(out, apply=True, write=False)
    if out["missing"]:
        pool_fill(out, apply=True, near={"hard": "easy", "medium": "easy"}, write=False)
    items = all_items()
    easy = sum(items[i]["q"].get("difficulty") == "easy" for i in out["pool_ids"])
    if out["missing"] or easy > EASY_FILL * req["params"]["n"]:
        return False
    out["before_fill"] = {k: req[k] for k in BEFORE_FILL if k in req}
    req.update(out)
    save(req)
    return True


def unfill(req: dict) -> None:
    """fill_mixed'in koyduğu soruları çıkarır: istek eksikleriyle eski hâline döner (sonra start üretir)."""
    req.update(req.pop("before_fill"))
    req.pop("pool_fill", None)
    save(req)


def save(req: dict) -> None:
    REQ_DIR.mkdir(parents=True, exist_ok=True)
    tmp = REQ_DIR / f"{req['id']}.tmp"
    tmp.write_text(json.dumps(req, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(REQ_DIR / f"{req['id']}.json")


def load(req_id: str) -> dict | None:
    p = REQ_DIR / f"{req_id}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def items_of(req: dict) -> list[dict]:
    """Sınavın soruları: havuzdan seçilenler + yeni üretilenler. Üretim bittiği hâlde eksik kalırsa (kota, yoğunluk)
    boşluk kişinin daha önce çözdüğü sorularla (backup_ids) dolar: boş sınav yerine tekrar."""
    items = all_items()
    ids = list(dict.fromkeys(req["pool_ids"] + req["new_ids"]))
    if req.get("status") == "done":
        ids += [i for i in req.get("backup_ids") or [] if i not in ids]
    ids = [i for i in ids if i in items][: req["params"]["n"]]
    out = [items[i] for i in ids]
    if req["params"].get("mixed"):  # karışık sınavda düzeyler karışık sırada, istek kimliğiyle sabit (kullanıcı
        random.Random(req["id"]).shuffle(out)  # 2026-10-20: kolay → orta → zor sırası zoru ele veriyordu)
    return out


def reused(req: dict) -> int:
    """Sınavda yedekten gelen (daha önce çözülmüş) soru sayısı: arayüz bunu söyler."""
    backup = set(req.get("backup_ids") or [])
    return sum(it["id"] in backup for it in items_of(req))


def start(req: dict) -> None:
    """Eksikleri arka planda üret (arayüz kapansa da sürer). Anahtarsız kurulumda başlamaz: istek olduğu gibi kalır."""
    import subprocess

    if config.offline():
        return

    req["status"], req["progress"] = "generating", "Başlıyor"
    save(req)
    flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS) if sys.platform == "win32" else 0
    log = (REQ_DIR / f"{req['id']}.log").open("w", encoding="utf-8")
    subprocess.Popen([sys.executable, "-m", "src.request", req["id"]], cwd=config.ROOT, stdout=log,
                     stderr=subprocess.STDOUT, creationflags=flags,
                     env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})


# ---------------------------------------------------------------- 3. eksikleri üret + doğrula (arka plan)

def _unit(topic: str, refs: list[dict], chunks: dict[str, dict], wide: bool = False) -> dict:
    """Konunun üretim bağlamı: aramanın bulduğu parçalar. wide=True (bir konudan çok soru istendiğinde): aynı
    sayfalardaki diğer parçalar da eklenir — konunun dışına çıkmadan daha çok malzeme (sınır 6.000 karakter)."""
    from src.generation.generate import _render
    ids = [r["chunk"] for r in refs]
    if wide:
        pages = {(r["doc"], r["page"]) for r in refs}
        ids += [cid for cid, c in chunks.items() if (c["doc"], c["page"]) in pages and cid not in ids
                and not c.get("pending_vision")]
    limit = 6000 if wide else MAX_CONTEXT
    picked, size = [], 0
    for cid in ids:
        c = chunks[cid]
        if picked and size + len(c["text"]) > limit:
            break
        picked.append(c)
        size += len(c["text"])
    picked.sort(key=lambda c: (c["doc"], c["page"]))
    return {"title": topic, "chunks": picked, "text": _render(picked), "pages": sorted({c["page"] for c in picked})}


def _dur(seconds: float) -> str:
    m = max(1, round(seconds / 60))
    return f"{m // 60} sa {m % 60} dk" if m >= 60 else f"{m} dk"


PARALLEL = 8  # aynı anda doğrulanıp ölçülen yeni soru (_Flow.settle); Vertex'te dakikalık sınır yok. 4'tü
#               : parçalar art arda gelince 12-15 soru dörderli sıraya giriyordu
EXTRA = 0.2  # eksiğin üstüne fazla üretim payı (elenenleri telafi; fazlası havuza). 2026-10-18'e kadar 0,4: onarım
#              (repairable / generate.repair_request) reddedilen soruların bir kısmını geri kazandırıyor "Zor":
# üretilenlerin ancak ~%25-35'i zor ölçülüyor; %20 fazlayla 10 zor istekte ~3 zor çıkıyordu. Fazlası boşa gitmez:
# orta ölçülenler havuza, zor sınavı tamamlamaya (FILL_FROM). 2026-10-22: 2 → 2,5. Asıl çare üretimin kendisi (§2j
# DEPTH); bu pay ilk turun yetme olasılığını artırır. 2026-10-25: 3 denendi, GERİ ALINDI. ders_2 havuzsuz zor 10: 11
# parça aynı anda gidince doğrulayıcı (Vertex gpt-oss) eşzamanlılık sınırına takıldı (429), 388 sn (kart 8: 216);
# kullanılabilir aday 28 (30), okumada zor 3/10 (kart 8: 5). Daha çok aday zor oranını artırmıyor, süreyi uzatıyor.
HARD_ASK = 2.5
# İstenen düzeyde soru eksik kalırsa boşluk, aynı istekte komşu düzeyde ölçülmüş (doğrulanmış) sorularla dolar. Halk
# Sağlığı'nda zor sınava 6 orta, orta sınava 2 zor yedek girmemişti. 2026-10-19'dan beri yalnızca zor sınavda ve en
# çok %30'u orta ile doluyordu (HARD_FILL; "10 zor istendiğinde 7-8 zor, kalanların orta olması sorun değil").
FILL_FROM = {"hard": "medium", "medium": "hard", "easy": "medium"}
# Zor sınavda zorun en az payı. Bundan azı zor ölçüldüyse orta yedek sınavı "dolu" saymaz: süre varsa (ROUND2_S)
# eksik zor kadar ikinci tur (_Flow.short, _drive). Tur da yetmezse sınav yine orta ile tamamlanır (yarım başlamaz)
# ve ilerleme yazısı kaç zor çıktığını söyler. Yalnızca "Zor" seçilen sınavda (karışığın zor payında değil).
# 2026-10-26: 0,7 → 0,5: bugünkü üreticilerle okumada zor ~%30-50, seçici isabeti ~%50; dokuz kart (istem, çeşit,
# aday payı) 7/10'u getirmedi, ikinci tur süreyi 5 dk'nın üstüne taşıyordu (309-388 sn) ama okumadaki zoru
# artırmıyordu. Not türüne göre ayrı eşik için notu sınıflandıran bir ölçüm yok: tek eşik.
HARD_MIN = 0.5
# Zor istekte düz soruların kalıbı kodla atanır, sırayla bütün parçalara. İstemle sınırlamak işlemedi: zor v4'ün
# "birim başına en çok bir yanılgılı öncül" kuralı 2 soruluk parçalarda payı %50'de bıraktı, model kalıbı kendisi
# seçince zincir ve çıkarım sınırı hiç çıkmadı. Zincir: gerçek öğrenci verisinin en net bulgusu bağımlı adım sayısı
# (TurkishMMLU, ENEM). eval/sonuclar_yeni_belge.md
HARD_PATTERNS = ["reverse_inference", "inference_limit", "chain", "reverse_inference", "inference_limit",
                 "reverse_inference", "chain", "inference_limit", "reverse_inference", "misconception_premises"]
# Çıkarım sınırının anahtarı köke bağlı olmayan tek şık çıktı, aynı iki ters çıkarım şablonu tekrarlandı,
# doğrulamadan geçemeyen 21'de 8 (v3 19'da 2). Kavramsal notta hangi kalıbın kurulabileceğini model daha iyi seçiyor.
# Düzenek deney için duruyor.
ASSIGN_PATTERNS = False
# Ortada kalıp ataması: düz parçalarda sırayla üçte ikisi zincir, üçte biri yanılgılı öncül (PATTERN_NOTE: kalıp
# kurulamazsa başka kalıp, ama atanmadıkça yanılgılı öncül değil). Neden: orta istemi iki kalıba indirilince
# (generate.MEDIUM_1025, kart 5) yeni notta (ders_2_sunum) okumada 10/10 orta çıktı ama model öncülsüz yalnızca 3
# zincir yazdı, sınavın 7'si öncüllü oldu (sınır COMBO_SHARE son çare olarak aşıldı). KAPALI: atanan zincirlerin 6'da
# 4'ü kolay ölçüldü, öncüllü yine 7 (bu kez 5'i modelin yanılgılı öncülü), sınavda 3 soru aynı bilgiyi tekrarladı
# (notun hep aynı örneği: send / TCP ACK / ödeme). Düzenek deney için duruyor.
MEDIUM_PATTERNS = ["chain", "chain", "misconception_premises"]
ASSIGN_MEDIUM = False
# Kodla kurulan kombinasyon soruları (combo.py, "hangileri doğrudur?"): orta ve zor istekte ek kaynak (üretim
# maliyeti yok); düzeyi her soruda ölçülür (5 yargılı biçimin hepsi zor değil). Öncüllü sorular (I-II-III, şıklar
# kombinasyon) sınavın en çok üçte biri: kodla kurulanlar ve modelin yazdıkları (zor istemindeki
# misconception_premises) birlikte, havuzdan seçimde de (_select). 2026-10-20'ye kadar yalnızca kodla kurulanlar
# sayılıyordu: zor sınavlarda öncüllü pay %30-80'di (Halk Sağlığı %56-70, ders_3_sunum 5'te 4).
COMBO_SHARE = 1 / 3
# Orta sınavda yarısı. Neden: üç yeni not ölçümünde (ders_2 iki kez, ders_4) orta düzeyi en güvenilir tutan biçim bu
# (okumada yanılgılı öncül %7 kolay, 4 yargılı kombinasyon hep orta); öncülsüz orta sorular kolaya kayıyordu,
# sınavlar zaten son çare olarak 7-9 öncüllüye çıkıyordu. Karışık sınavda bütün sınav için COMBO_SHARE (düzeyler
# aralarında böler, _Mixed).
PREMISE_SHARE = {"medium": 1 / 2}
# 2026-11-23: zor sınavda kodla kurulan kombinasyon yok. 5 yargılı biçim Ekim'de okumada %71 zorca sayılmıştı, ama
# yargıları notun tanımlarını hatırlatıyor; ders_5'in iki zor isteğinde 5/5'i, öncüllü sorular 4/4 okumada orta
# (zincirleme kural yok). Orta sınavda 4 yargılı kalır. Zor: 5 öncüllü yeniden
COMBO_ITEMS = {"medium": 4, "hard": 5}
# Zor sınavda bir biçimin en çok payı. Orta ve karışıkta hard_types.cap (10 soruda 2). Bilgi tekrarı kuralı aynen.
HARD_TYPE_SHARE = 1 / 2


def type_cap(n: int, level: str | None) -> int:
    """n soruluk sınavda (ya da karışığın bir düzeyinde) bir biçimin en çok soru sayısı."""
    return max(1, math.ceil(n * HARD_TYPE_SHARE)) if level == "hard" else H.cap(n)


def premise_room(n: int, level: str | None) -> int:
    """n soruluk sınavda öncüllü soru yeri: ortada yarısı (PREMISE_SHARE), öbürlerinde ve karışıkta üçte biri."""
    return math.floor(n * PREMISE_SHARE.get(level, COMBO_SHARE))


# Zor sınavda hazır soru yetmiyorsa ek 5 öncüllü: 10 soruda 3 yerine 4, 20'de 6 yerine 8. Hazır soru yetiyorsa sınır
# değişmez: ek öncüllü yalnızca başka biçimin yerini alırdı (BMU, Veri İletişim).
FIVE_SHARE = 0.4


def _extra_five(sources: dict[str, list], missing: dict[str, int], n: int, ctx: dict) -> dict[str, int]:
    """Zor sınavın eksiğini, öncüllü sınırını FIVE_SHARE'e kadar aşarak havuzdaki 5 öncüllülerle doldurur (öbür bütün
    kurallar aynen). Yeni üretimin öncüllü yeri artmaz. Dönen: konu → kalan eksik."""
    from src.difficulty import premises
    room = math.floor(n * FIVE_SHARE) - premise_room(n, "hard")
    if not missing or room <= 0:
        return missing
    left, skip = max(0, ctx["premise_left"]), ctx["skip"]
    ctx["premise_left"] = left + room
    ctx["skip"] = skip | {i for i, it in ctx["items"].items() if not premise_style(it["q"]) or premises(it["q"]) < 5}
    missing = _select(sources, missing, "hard", ctx)
    ctx["premise_left"], ctx["skip"] = min(left, ctx["premise_left"]), skip
    return missing


def premise_style(q: dict) -> bool:
    """Öncüllü soru mu: kodla kurulan kombinasyon ya da şıklarının hepsi öncül kombinasyonu ("Yalnız II", "I ve III")."""
    from src.verification.verify import option_set
    opts = q.get("options") or []
    return str(q.get("pattern") or "").startswith("combo") or (bool(opts) and None not in map(option_set, opts))


def repairable(it: dict) -> bool:
    """Onarıma gidebilir mi: kod kontrolünden geçmiş, doğrulanmamış, hesap sorusu olmayan çoktan seçmeli ve
    doğrulayıcı en az bir şıkta karar vermiş (anahtar yanlış, başka şık doğru). Çekimser kalınanlar (hepsi
    'unknown' ya da boş) onarılmaz: sorun soruda değil doğrulayıcıda olabilir."""
    v = it.get("verification") or {}
    # open_miss: doğrulayıcı onaylamıştı, cetvelin notlu çözümü anahtarı bulamadı (_Flow.settle): onarımın dayanağı yok
    if (it["check"]["status"] == "rejected" or v.get("label") == "verified" or v.get("open_miss") or it["q"].get("compute")
            or it["q"].get("type") != "multiple_choice" or it.get("repaired_from")
            or str(it["q"].get("pattern") or "").startswith("combo")  # kodla kurulan soru modelle yeniden yazılmaz
            or it.get("slot_type") in CODE_SLOTS):  # zincir sorusu da
        return False
    return any(str(x).strip().lower() in ("correct", "incorrect") for x in (v.get("option_verdicts") or {}).values())
_LOCK = threading.Lock()  # paralel işçiler: istek dosyası ve sayaç


def _progress(req: dict, text: str) -> None:
    with _LOCK:  # aynı istek dosyasını iki işçi aynı anda yazmasın (geçici dosyanın yerine konması çakışırdı)
        if req.get("status") == "done":  # geç kalan işçi bitmiş sınavın son mesajını eski ilerleme yazısıyla ezmesin
            return
        req["progress"] = text
        save(req)
    print(text, flush=True)


GEN_PART = 3      # bir üretim isteğinde en çok soru; parçalar paralel gider (_parts)
GEN_PARALLEL = 6  # aynı anda en çok üretim isteği (onarım, zorlaştırma ve kombinasyon da bu sıradan)


def _parts(spec: list[tuple[dict, int, list[str]]], size: int = GEN_PART) -> list[list[tuple[dict, int, list[str]]]]:
    """Üretim planı → istek başına en çok `size` soruluk parçalar. Çok soru istenen konu bölünür, az sorulu konular aynı
    istekte birleşir. 2026-10-19'a kadar bütün eksik tek istekteydi: 12 soru ~3 dk (düşünme token'ları soru
    sayısıyla büyüyor); dört parça aynı anda ~1 dk. Aynı konunun parçaları birbirini görmez; tekrar kod kontrolünde
    (mark_duplicates) elenir."""
    flat = [(u, min(size, n - k), types[k:k + size]) for u, n, types in spec for k in range(0, n, size)]
    parts, cur = [], []
    for s in flat:
        if cur and sum(n for _, n, _ in cur) + s[1] > size:
            parts.append(cur)
            cur = []
        cur.append(s)
    return parts + [cur] if cur else parts


# Odak cümleleri: her düz parçanın birimine o sayfaların havuzda çok sorulmuş cümleleri ("anahtar yapma"), sınavda
# zaten geçen bilgiler (yasak) ve orta / kolayda en az sorulmuş, başka parçaya verilmemiş cümleler (soru başına
# FOCUS_PER_Q) yazılır; tipli yuvalara yalnızca yasak (yuvanın malzemesi zaten kendi odağı). False: eski yol. KAPALI:
# adaylar daha çok farklı cümleye dokundu (aday başına 3,5; önceki iki ölçüm 2,7) ama kolaya yakın iki sorudan biri
# tam odak olarak verilen tanım cümlelerinden kuruldu (sorulmamış cümlelerin çoğu tanım); model sınavın yalnızca 4
# sorusunu yazdı (6'sı kodla kombinasyon), etki küçük. Sonraki deneme: odakta yalnızca kural cümleleri. Sınav içi
# tekrar asıl olarak kapanıştaki çift denetimiyle (§4j "same") kesiliyor.
FOCUS = False
FOCUS_PER_Q = 2


def _bank(u: dict, flow: "_Flow") -> tuple[list[str], Counter]:
    """Birimin cümleleri ve her birine dokunan havuz sorusu sayısı (facts.usage; aynı belgenin soruları)."""
    from src.generation import facts as F
    docs = {c["doc"] for c in u.get("chunks", [])}
    cands = F.sentences("\n".join(c["text"] for c in u.get("chunks", [])))
    pool = [it for it in flow.keep if any(c.split(":p")[0] in docs for c in it.get("chunk_ids", [])[:1])]
    return cands, F.usage(cands, pool)


def _exam_quotes(flow: "_Flow") -> list[str]:
    return list(dict.fromkeys(x for _, quotes in flow.facts.exam for x in quotes))


def _focus(part: list[tuple[dict, int, list[str]]], flow: "_Flow") -> list[tuple[dict, int, list[str]]]:
    """Parçanın birimlerine odak + çok sorulmuş + yasak (birimler kopyalanır: aynı konunun parçaları aynı birimi
    paylaşır)."""
    from src.generation import facts as F
    avoid = _exam_quotes(flow)
    out = []
    for u, n, types in part:
        cands, used = _bank(u, flow)
        pick = []
        if flow.p["difficulty"] != "hard":  # zorda odak yok (sorulmamış cümlelerin çoğu tanım: facts.py)
            with flow.cv:  # paralel parçalar aynı cümleyi almasın
                pick = F.focus(cands, used, avoid, flow.focus_taken, FOCUS_PER_Q * n)
                flow.focus_taken.update(pick)
        out.append(({**u, "focus": pick, "overused": F.overused(cands, used), "avoid": avoid}, n, types))
    return out


def _plan(req: dict, chunks: dict[str, dict]) -> tuple[list, list]:
    """Eksiklerin üretim planı → (düz sorular, hesap soruları): [(birim, sayı, tipler)]."""
    from src.generation.generate import math_units

    p = req["params"]
    plain_kinds = [k for k in p["kinds"] if k != "computed"]
    spec_plain, spec_worked = [], []
    # Fazla üretim BÜTÜN isteğe göre: eksiğin EXTRA'sı kadar soru, en çok eksiği olan konulara birer birer. Önce konu
    # başına en az 1 fazlaydı: 10 konudan birer soru eksikken 20 soru üretiliyordu.
    extra = math.ceil(sum(req["missing"].values()) * EXTRA)
    plus = {t: 0 for t in req["missing"]}
    for t in sorted(req["missing"], key=req["missing"].get, reverse=True)[:extra]:
        plus[t] = 1
    for t, m in req["missing"].items():
        u = _unit(t, req["sources"][t], chunks, wide=m > 4)
        # Üst sınır 12: ilk sürümde 6'ydı ve tek konudan 7 soru eksik olunca istenen bile eksiğin altında kalıyordu.
        ask = min(12, m + plus[t] + max(0, math.ceil(m * EXTRA) - 1))
        if p["difficulty"] == "hard":
            ask = min(12, math.ceil(m * HARD_ASK))
        # Hesap sorusu yalnızca formül/kural içeren konudan (generate.math_units); yoksa hepsi düz soru olur
        if "computed" in p["kinds"] and (not plain_kinds or math_units([u])):
            share = ask if not plain_kinds else math.ceil(ask / len(p["kinds"]))
            forms = [t for t in ("multiple_choice", "short_answer") if t in allowed_types(p["kinds"])]
            spec_worked.append((u, share, forms[: max(1, min(2, share))]))
            ask -= share
        if ask > 0 and plain_kinds:
            spec_plain.append((u, ask, [plain_kinds[i % len(plain_kinds)] for i in range(ask)]))
    return spec_plain, spec_worked


# Zor istekte tipli plan: notun malzeme haritası (src/generation/material.py) varsa her yuva bir çeşit + o çeşide
# uyan malzeme (src/generation/hard_types.py); malzeme yetmezse kalan v3 yolundan (model kalıbı seçer). False: hep
# v3.
TYPED_HARD = True
# Zor planda tipli yuvaların payı; kalanı v3. Neden: havuzda zor istenmiş sorularda cetvelle zor oranı tipli (model
# yazımı) 157'de 16 (%10), v3 her notta daha yüksek (Fizik 49'da 23 / tipli 10'da 0; Halk %17 / %9; ders_1 %14 / %7).
# Tipli sistem çeşitliliği getirdi, o yüzden tamamen kapatılmıyor; çeşit sınırı (type_cap) ikisine birden işler.
TYPED_SHARE = 0.5
# Orta istekte de tipli plan: malzeme yetmezse kalan eski orta metninden (generate.HARD_1016). False: hep eski yol.
# KAPALI: hücre orta 10'da tipli 8 sorunun 4'ü kolay (önceki yol 10'da 3), Halk'ta tipli 13 sorunun 11'i kolay (eski
# yolun öncüllü soruları 5'te 4 orta). Kusurlar: tek farklı şık (çeldiriciler saçma / mutlak / başka türden), kural
# kökte yazılı, kavramsal notun "kuralı" bir ilke (uygulamak = tanımak).
TYPED_MEDIUM = False


def _plan_hard(req: dict, chunks: dict[str, dict], used: set[str] = frozenset(),
               banned: set[str] = frozenset()) -> tuple[list, list, list]:
    """Zor isteğin planı → (düz sorular, hesap soruları, tipli yuvalar). Toplam eksiğin HARD_ASK katı (ortada 1 + EXTRA
    katı):
    - hesap zinciri (§2c) formül / kural içeren konulardan, en çok 2 × çeşit sınırı (sınava sınır kadarı girer);
    - tipli yuvalar (hard_types.plan): çeşit başına en çok 2 × sınır, aynı malzeme bir kez, havuzda kullanılmış
      malzeme (used) sona; model yazacaklar için malzeme metni ve o sayfaların bağlamı (unit) burada hazırlanır;
      ortada çeşitler MEDIUM_ORDER, bağlanacak bilgi yok (§2o);
    - kalan (malzeme yetmedi): zorda v3, ortada eski orta metni, en çok eksiği olan konulara.
    Notların hiçbirinin malzeme haritası yoksa tamamen eski yol (_plan)."""
    from src.generation import material as M
    from src.generation.generate import math_units

    p = req["params"]
    hard = p["difficulty"] == "hard"
    mats = {d: m for d in p["docs"] if (m := M.load(d, p["language"]))}
    if not mats:
        return (*_plan(req, chunks), [])
    total = math.ceil(sum(req["missing"].values()) * (HARD_ASK if hard else 1 + EXTRA))
    per = 2 * H.cap(p["n"])
    spec_worked, left = [], per
    if "computed" in p["kinds"]:
        forms = [t for t in ("multiple_choice", "short_answer") if t in allowed_types(p["kinds"])]
        for t in sorted(req["missing"], key=req["missing"].get, reverse=True):
            u = _unit(t, req["sources"][t], chunks, wide=req["missing"][t] > 4)
            if left > 0 and math_units([u]):
                k = min(left, max(1, math.ceil(req["missing"][t] * (HARD_ASK if hard else 1 + EXTRA) / 2)))
                spec_worked.append((u, k, forms[: max(1, min(2, k))]))
                left -= k
    worked = sum(k for _, k, _ in spec_worked)
    ask = max(0, total - worked)
    if hard:  # kart 7: yuvaların TYPED_SHARE'i tipli, kalanı v3 (aşağıda)
        ask = math.ceil(ask * TYPED_SHARE)
    slots = H.plan(mats, req["sources"], ask, p["n"], used, seed=req["id"], per_type=per,
                   banned=banned, types=None if hard else H.MEDIUM_ORDER, level="hard" if hard else "medium")
    for s in slots:
        if s["type"] not in H.CODE_BUILT:
            s["material_text"], anchors = H.material_text(s["kind"], s["item"], s["material"], s.get("link_skip", 0),
                                                          link=hard, slot_type=s["type"])
            refs = [{"doc": s["doc"], "page": a["page"], "chunk": a["chunk"]} for a in anchors]
            s["unit"] = _unit(s["topic"], refs, chunks, wide=True) if refs else None
    # malzemenin ikinci kullanımına bağlı bilgi kalmadıysa yuva yok (yerini v3 doldurur)
    slots = [s for s in slots if s["type"] in H.CODE_BUILT or s["material_text"]]
    spec_plain, rest = [], total - worked - len(slots)
    if rest > 0:
        plain = [k for k in p["kinds"] if k != "computed"] or ["multiple_choice"]
        topics = sorted(req["missing"], key=req["missing"].get, reverse=True)
        for t, k in zip(topics, _split(rest, len(topics))):
            if k:
                spec_plain.append((_unit(t, req["sources"][t], chunks, wide=True), k,
                                   [plain[i % len(plain)] for i in range(k)]))
    return spec_plain, spec_worked, slots


# Zincirli soru modeli: zor istekte notun hesaplanabilir zincirlerinden kodla kurulan, zinciri kodla denetlenmiş
# sorular (düzey "yapı": difficulty.effective). Ön denemede okumada 8 sorunun 6'sı zor. Program zincir başına bir kez
# (depo: chain_model.STORE); sınavda program başına bir soru (aynı program iki soruda aynı bilgiyi sorardı).
CHAIN_HARD = True
CHAIN_PARALLEL = 4  # aynı anda yazılan program
CHAIN_MAX = 12      # bir istekte en çok zincir yuvası (program başına ~0,05 $ bir kez; sonra depodan)
CHAIN_PREP_MAX = 16  # yüklemede not başına en çok yazılan program (prepare_chains)
# Yüklemedeki hazırlık sürüyorsa sınav en çok bu kadar bekler (sn), sonra eksikleri kendisi yazar. 2026-11-24 ikinci
# uçtan uca ölçüm: programlar sınav sırasında yazılınca zincir soruları düz sorulardan sonra geldi, sınav 508 sn
# sürdü ve "aynı bilgi" yarışını kaybettiler (10 soruluk sınava biri girdi).
CHAIN_WAIT_S = 300
# Zincir önce: zor sınavda zincir soruları kurulup doğrulanır, model üretimi yalnızca kalan eksik için başlar
# (yetiyorsa hiç: maliyet ~0, süre saniyeler). Programlar sırayla dolaşılır (her programdan farklı durumlar);
# doğrulamada düşecekler için CHAIN_SPARE fazla kurulur.
CHAIN_FIRST = True
# Bir programdan bir sınavda en çok bu kadar soru (çeşit sınırı type_cap'ten küçükse o). 2026-12-23: 2; not az
# programlıysa sınır istenen sayıya göre genişler.
CHAIN_PER_PROGRAM = 3
CHAIN_SPARE = 4  # 2026-11-24 ders_7: 12 sorunun 1'i kanıt alıntısından, 3'ü (düzeltilen) tekrar denetiminden düştü


def _chain_slots(req: dict, chunks: dict[str, dict], strong, limit: int | None = CHAIN_MAX) -> list[dict]:
    """Zor isteğin zincir yuvaları, iki kaynaktan: notun hesaplanabilir kuralları (§2t, chain_model.extract_rules; malzeme
    haritası formül notunda ince kalabiliyor) ve malzeme haritası; ikisinin de bağımlı zincirleri §2r ile (bir kez,
    dosyada). Yalnızca en az iki ayrı kaynaktan zincirler (chain_model.distinct: tek yordamın adımları zincir değil)
    ve malzemesi sınavın konularına en çok hard_types.NEAR sayfa uzak olanlar; 3 adımlılar önce, en çok CHAIN_MAX.
    strong(fn, *args): model çağrısını güçlü zincirle (yoğunlukta bekleyerek) yapar."""
    from src.generation import chain_model as C
    from src.generation import material as M
    from src.generation import multihop as MH

    p, lang, out = req["params"], req["params"]["language"], []
    for doc in p["docs"]:
        pages = [r["page"] for refs in req["sources"].values() for r in refs if r["doc"] == doc]
        if not pages:
            continue
        sources = []
        rules = strong(C.extract_rules, doc, [c for c in chunks.values() if c["doc"] == doc], "generate_hard", lang)
        if rules:
            mk = {"rules": rules}
            sources.append((mk, MH.load_chains(doc, lang, "_kurallar")
                            or strong(MH.extract_chains, doc, mk, "generate_hard", 12, lang, "_kurallar")))
        if m := M.load(doc, lang):
            sources.append((m, MH.load_chains(doc, lang) or strong(MH.extract_chains, doc, m, "generate_hard", 12, lang)))
        for m, chains in sources:
            known = MH.statements(m)  # kuralı listeden çıkmış ("geçen hafta" sayfası) eski zincir kurulmaz
            for c in chains:
                if not C.distinct(c["steps"]) or any(x not in known for x in c["steps"]):
                    continue
                text, anchors = MH.material_text(c, m)
                if not anchors or min(abs(a["page"] - q) for a in anchors for q in pages) > H.NEAR:
                    continue
                refs = [{"doc": doc, "page": a["page"], "chunk": a["chunk"]} for a in anchors]
                out.append({"doc": doc, "mid": C.chain_mid(doc, c["steps"]), "chain": c["steps"], "material_text": text,
                            "unit": _unit(anchors[0].get("topic") or c["case"][:60], refs, chunks, wide=True)})
    out = list({s["mid"]: s for s in out}.values())
    return sorted(out, key=lambda s: -len(s["chain"]))[:limit]


def _write_programs(slots: list[dict], language: str, strong) -> dict[str, dict]:
    """Depoda olmayan zincirlerin programları (en çok CHAIN_PARALLEL aynı anda) → bütün yuvaların depo kayıtları.
    Yazılamayan (kota) kaydedilmez, sonraki istek yeniden dener."""
    from src.generation import chain_model as C
    from src.llm.router import AllModelsExhausted

    store = {mid: rec for doc in {s["doc"] for s in slots} for mid, rec in C.load_store(doc, language).items()}

    def write(s: dict) -> None:
        try:
            made = strong(C.ask, s, language, "generate_hard", s["mid"])
        except AllModelsExhausted:
            return
        rec = C.record(s, made)
        # karar adımı az görünen kalıbı ölçüm modeli okur
        if rec["ok"] and C.decision_steps(rec["model"]["code"]) < C.STRONG_DECISIONS:
            rec["reading"] = C.read_class(rec, language)
        C.save_rec(s["doc"], rec, language)
        store[s["mid"]] = rec

    todo = [s for s in slots if s["mid"] not in store]
    if todo:
        with ThreadPoolExecutor(CHAIN_PARALLEL) as ex:
            list(ex.map(write, todo))
    return store


def chain_tier(slot: dict, made: dict) -> int:
    """Zincir programının güven kademesi (küçük önce): 0 = 3 gerçek adımlı; 1 = 2 adımlı, malzeme haritasından (r / c
    kuralları); 2 = 2 adımlı, notun hesaplanabilir kural listesinden (§2t, k kuralları). 2026-11-26 kör okumaları
    (35 soru): 3 adımlı 23/23, 2 adımlı malzeme 16/16, 2 adımlı k 7/19 zor; k kurallarının ikilisi çoğu zaman notun
    çözümlü örneğini ya da tek formülü yeniden kuruyor (dB örneği, baud × log2 M, eşleme tablosu). Sonradan bulunmuş
    desen: programı atmaz, yalnızca sıraya koyar. 2026-12-22: önce güçlü kalıplar (chain_model.strong_program: 0-2),
    sonra öbürleri (3-5); iki grubun içinde aynı sıra. Zayıflar da kurulur: zor soru sayısı düşmez."""
    from src.generation import chain_model as C
    base = 0 if C.strong_program(made) else 3
    steps = ((made.get("result") or made.get("capacity") or {}).get("steps")) or 0
    if steps >= 3:
        return base
    return base + (2 if all(str(x).startswith("k") for x in slot.get("chain") or ["k"]) else 1)


def weak_chains(docs, language: str = "tr") -> set[str]:
    """Notların güçlü olmayan zincir kalıpları (kimlik)."""
    from src.generation import chain_model as C
    return {mid for d in docs for mid, r in C.load_store(d, language).items() if r.get("ok") and not C.strong_program(r)}


# Orta sınavın kod soruları. Orta soruların en çok kolaya kayanı modelin kalıpsız düz sorularıydı (okumada %66
# kolay). Burada onların yerini programdan kurulan sorular alır: güçlü olmayan zincir kalıpları (zorda sona kalanlar)
# + tek kural programları (item_model, §2p; Kasım okumasında 16 soruda 0 kolay). Programlar yüklemede bir kez
# yazılır; sınavda üretim çağrısı yoktur, yalnızca doğrulama. Hesaplanabilir kuralı olmayan (kavramsal) notta program
# çıkmaz, orta sınav eski yolundan kurulur.
MEDIUM_CODE = True
MEDIUM_PROGRAMS = 4  # nottaki orta kalıp hedefi (zayıf zincir + tek kural); eksik kadar tek kural programı yazılır.
# 4 kalıp × 2 soru orta 10'a yeter; 8'di
RULE_PROGRAMS_MIN = 2
MEDIUM_SPARE = 3     # doğrulamada düşecekler için fazla kurulan


def _rule_slots(req: dict, chunks: dict[str, dict]) -> list[dict]:
    """Tek kural yuvaları: notun hesaplanabilir kuralları (§2t, dosyada olmalı: chain_model.extract_rules), sınavın
    konularına en çok hard_types.NEAR sayfa uzak olanlar; malzeme = kural + tuzağı + bağlanacak bilgiler."""
    from src.generation import chain_model as C
    from src.generation import material as M

    p, lang, out = req["params"], req["params"]["language"], []
    for doc in p["docs"]:
        pages = [r["page"] for refs in req["sources"].values() for r in refs if r["doc"] == doc]
        path = C.STORE / f"{doc}_kurallar_{lang}.json"
        if not pages or not path.exists():
            continue
        rules = C.not_recap(json.loads(path.read_text(encoding="utf-8")), [c for c in chunks.values() if c["doc"] == doc])
        m = M.load(doc, lang) or {}
        mk = {"rules": rules + list(m.get("rules") or []), "chains": m.get("chains") or [],
              "term_sets": m.get("term_sets") or [], "contrasts": m.get("contrasts") or []}
        for r in rules:
            if min(abs(r["page"] - q) for q in pages) > H.NEAR:
                continue
            text, anchors = H.material_text("rule", r, mk, slot_type="code_model")
            refs = [{"doc": doc, "page": a["page"], "chunk": a["chunk"]} for a in anchors]
            out.append({"doc": doc, "mid": f"{doc}:{r['id']}:code_model", "chain": [r["id"]], "page": r["page"],
                        "trap": bool(r.get("trap")), "material_text": text,
                        "unit": _unit(r.get("topic") or r["rule"][:60], refs, chunks, wide=True)})
    return out


def _write_rule_programs(slots: list[dict], n: int, busy: set[str], language: str, strong) -> int:
    """En çok n yeni tek kural programı (§2p): önce hiçbir zayıf zincirde geçmeyen (busy) ve tuzağı yazılı kurallar,
    notun sayfalarına yayılmış. Dönen: depodaki çalışan program sayısı."""
    from src.generation import chain_model as C
    from src.generation import item_model as IM
    from src.llm.router import AllModelsExhausted

    store = {m: r for d in {s["doc"] for s in slots} for m, r in C.load_store(d, language, C.RULE_DIR).items()}
    todo = sorted((s for s in slots if s["mid"] not in store), key=lambda s: s["page"])
    todo = [s for i in range(3) for s in todo[i::3]]  # sayfalara yay
    todo.sort(key=lambda s: (s["chain"][0] in busy, not s["trap"]))

    def write(s: dict) -> None:
        try:
            made = strong(IM.ask, s, language, "generate_hard", s["mid"])
        except AllModelsExhausted:
            return
        rec = C.record(s, made)
        C.save_rec(s["doc"], rec, language, C.RULE_DIR)
        store[s["mid"]] = rec

    if todo[:max(0, n)]:
        with ThreadPoolExecutor(CHAIN_PARALLEL) as ex:
            list(ex.map(write, todo[:n]))
    return sum(bool(r.get("ok")) for r in store.values())


def diverse(slots: list[dict], store: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """Çalışan programlı yuvalar → (birbirinden farklı kurallı olanlar, kuralı öncekilerle çakışanlar). Sınavda bir
    bilgi iki kez sorulmaz (_Facts): ortak kurallı iki zincir sorusu "aynı bilgi" sayılıp son çareye kalıyordu."""
    from src.generation import chain_model as C
    used, first, rest = set(), [], []
    for s in slots:
        if not (store.get(s["mid"]) or {}).get("ok"):
            continue
        keys = {f"{s['doc']}:{st}" for st in s["chain"]} | {f"{s['doc']}:{C.source(st)}" for st in s["chain"]}
        (rest if keys & used else first).append(s)
        if not keys & used:
            used |= keys
    return first, rest


def prepare_chains(doc: str, language: str, chunks: dict[str, dict], strong=None) -> dict:
    """Yüklemede (pipeline), bir kez: notun bütün sayfaları için zincir yuvaları ve eksik programlar → depo. Sürerken
    işaret dosyası (chain_model.mark_path): o sırada gelen sınav isteği aynı programları ikinci kez yazmaz, bekler.
    Dönen: {"chains": yuva, "programs": çalışan program, "capacity": birbirinden farklı kurallı program}."""
    import time as _t
    from src.generation import chain_model as C
    strong = strong or (lambda fn, *a, **k: fn(*a, **k))
    pages = sorted({c["page"] for c in chunks.values() if c["doc"] == doc})
    req = {"params": {"docs": [doc], "language": language}, "sources": {"_": [{"doc": doc, "page": p} for p in pages]}}
    C.STORE.mkdir(parents=True, exist_ok=True)
    mark = C.mark_path(doc)
    mark.write_text(_t.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    try:
        slots = _chain_slots(req, chunks, strong, limit=CHAIN_PREP_MAX)
        store = _write_programs(slots, language, strong)
        weak = weak_chains([doc], language)
        singles = 0
        if MEDIUM_CODE:  # orta sınavın kalıpları: zayıf zincirler + eksik kadar tek kural programı
            busy = {x for s in slots if s["mid"] in weak for x in s["chain"]}
            singles = _write_rule_programs(_rule_slots(req, chunks), max(RULE_PROGRAMS_MIN, MEDIUM_PROGRAMS - len(weak)),
                                           busy, language, strong)
    finally:
        mark.unlink(missing_ok=True)
    first, rest = diverse(slots, store)
    return {"chains": len(slots), "programs": len(first) + len(rest), "capacity": len(first),
            "strong": len(first) + len(rest) - len(weak), "medium": len(weak) + singles}


def _ensure_material(flow: "_Flow") -> None:
    """Zor istekte notun malzeme haritası yoksa (eski not) bir kez çıkarılır (tüm-not isteği ~0,03-0,06 $; 15 sayfadan
    uzun notta bölümler de, toplam ~0,05-0,15 $, ~20-40 sn); kota /
    yoğunlukta atlanır (plan v3'e döner)."""
    from src.generation import material as M
    from src.llm.router import AllModelsExhausted
    p = flow.p
    for doc in p["docs"]:
        if M.load(doc, p["language"]) is None:
            flow.say("Zor soru malzemesi çıkarılıyor (not başına bir kez)")
            try:
                M.extract(doc, p["language"], flow.chunks)
            except AllModelsExhausted:
                pass


def _used_material(docs: list[str]) -> set[str]:
    """Havuzdaki sorularda kullanılmış malzeme kimlikleri (aynı nottan ikinci zor sınav başka malzemeye gider)."""
    return {it["material"] for it in all_items().values() if it.get("material") and it.get("doc") in docs}


def _combo_plan(req: dict) -> dict[str, int]:
    """Konu → kodla kurulacak kombinasyon sorusu sayısı. Sınava en çok öncüllü yer kadar (premise_left, COMBO_SHARE) girer;
    iki katı kurulur (ölçülen düzeyi tutmayanlar havuza kalır, kurmak bedava). 2026-10-25 (kart 6) ortada öncüllü
    yer kadar denendi, geri alındı: boşluğu modelin yanılgılı öncülleri doldurdu, onlar notun aynı örneğine yığıldı
    (3 bilgi tekrarı); kombinasyonun yargıları her seferinde farklı (combo_items: aynı yargı iki soruda olmaz)."""
    p = req["params"]
    if p["difficulty"] not in COMBO_ITEMS or "multiple_choice" not in p["kinds"]:
        return {}
    left = 2 * req.get("premise_left", premise_room(p["n"], p["difficulty"]))
    plan = {}
    for t in sorted(req["missing"], key=req["missing"].get, reverse=True) * 2:  # konulara sırayla birer birer
        if left <= 0:
            break
        plan[t] = plan.get(t, 0) + 1
        left -= 1
    return plan


def _cloze_plan(req: dict) -> list[dict]:
    """Orta istekte boşluk doldurmaya gidecek kavram kümeleri. Notun malzeme haritasından, sınavın konularına en çok
    hard_types.NEAR sayfa uzak kümeler, önce karışan üçlüler (_confusion); sınav başına en çok hard_types.cap(n) (10
    soruda 2): bir biçim sınavı doldurmasın. Haritası olmayan notta yok (yüklemede çıkarılır; orta istek harita
    çıkarmaz)."""
    from src.generation import material as M

    p = req["params"]
    missing = sum(req["missing"].values())
    if p["difficulty"] != "medium" or "multiple_choice" not in p["kinds"] or not missing:
        return []  # sınav havuzdan dolduysa kurulmaz
    mats = {d: m for d in p["docs"] if (m := M.load(d, p["language"]))}
    if not mats:
        return []
    # eski çeşit listesiyle (ORDER_1022): eşleştirme 2026-11-23'te zor plandan çıktı, kümeler ve seçim aynı kalsın
    sets = H.candidates(mats, req["sources"], random.Random(req["id"]), types=H.ORDER_1022)["matching"]
    return sorted(sets, key=lambda c: (c.get("rank", 0), c["distance"]))[:min(H.cap(p["n"]), missing)]


def combo_items(req: dict, plan: dict[str, int], chunks: dict[str, dict]) -> list[dict]:
    """Konunun sayfalarındaki doğru yargılar + tek ayrıntısı değiştirilmiş sürümleri → "hangileri doğrudur?" (§2f
    bilgi yapısı; belge yüklenirken çıkarılır, yoksa burada bir istekle). Aynı yargı iki soruda olmaz."""
    from src.generation import combo as C

    p, out, used = req["params"], [], set()
    if not plan or p["difficulty"] not in COMBO_ITEMS:  # kolay / karışıkta kombinasyon yok
        return []
    n_items = COMBO_ITEMS[p["difficulty"]]
    rnd = random.Random(req["id"])
    for t, k in plan.items():
        refs = req["sources"][t]
        for doc in dict.fromkeys(r["doc"] for r in refs):
            st = C.structure(doc, p["language"], chunks)
            pages = {r["page"] for r in refs if r["doc"] == doc}
            for _ in range(k):
                # konunun sayfalarına en yakın yargılar (en çok 4 sayfa uzakta: slaytta bir konu birkaç sayfaya
                # yayılıyor; eval/kombinasyon.py ile aynı)
                near = sorted((min(abs(f["page"] - pg) for pg in pages), i) for i, f in enumerate(st["facts"])
                              if f["quote"] not in used and C.plain_false(f))
                facts = [st["facts"][i] for d, i in near if d <= 4][: n_items + 2]
                it = C.statement_question(facts, n_items, rnd, chunks, t, st["model"], pages=pages)
                if not it:
                    break
                used.update(it["q"].get("evidence_quotes") or [])
                it.pop("id", None)
                out.append(it)
    return out


# Sınav kapanırken "cevabı veren çift" denetimi. Beş sınavın dördünde bir sorunun kökü / şıkkı aynı sınavdaki başka
# bir sorunun cevabını veriyordu: aynı malzeme iki çeşitte. Kullanıcı konu sınırı istemedi (malzemesi az notta sınav
# eksik kalırdı); yalnızca çift ayrılır. Testler kapatır (API çağırmasın).
CUE_CHECK = True


def cue_pairs(qs: list[dict]) -> list[tuple[int, int, str]]:
    """Sınavda cevabı veren çiftler: (veren, cevabı verilen, neden), qs'teki dizinlerle. Bütün sınav tek çağrıda,
    üreticiden farklı aileden onaylı doğrulayıcı (sorular Gemini'nin: gpt-oss); çağrı olmazsa ya da yanıt bozuksa boş
    (sınav beklemez)."""
    from src.llm.router import AllModelsExhausted
    from src.verification.verify import _fill, _judge, verifier_role
    mc = [k for k, it in enumerate(qs) if it["q"].get("type") == "multiple_choice" and it["q"].get("options")
          and it["q"].get("answer_index") is not None]
    if len(mc) < 2:
        return []
    blocks = [f"### {k + 1}.\n{qs[k]['q']['question'].strip()}\n"
              + "\n".join(f"{'ABCDE'[i]}) {o}" for i, o in enumerate(qs[k]["q"]["options"]))
              + f"\nCorrect: {'ABCDE'[qs[k]['q']['answer_index']]}" for k in mc]
    try:
        _, out = _judge(verifier_role("vertex/gemini-4-argon"), _fill("4j", questions="\n\n".join(blocks)), 6000,
                        ("pairs",))
    except AllModelsExhausted:
        return []
    pairs, raw = [], out.get("pairs")
    for x in raw if isinstance(raw, list) else []:
        try:
            a, b = int(x.get("from")) - 1, int(x.get("gives")) - 1
        except (TypeError, ValueError, AttributeError):
            continue
        # "same": aynı bilgi iki soruda, başka sözle de; ikisinde de b değişir. Harf benzerliğine dayanan bilgi kimliği
        # (facts / same_fact) başka sözle yazılmış tekrarı göremiyordu: altı eski sınavda sistem 0-3 tekrar sayarken bu
        # denetim 2-7 çift buldu (bilinenlerin hepsi: "DNS yolu çözmez", "ACK ≠ ödeme", "ARP ağ geçidi")
        if a != b and a in mc and b in mc:
            kind = "aynı bilgi: " if x.get("kind") == "same" else ""
            pairs.append((a, b, (kind + str(x.get("why", "")))[:200]))
    return pairs


def _split_cues(parts: list[list[str]], spares: list[str]) -> list[tuple[str, str, str]]:
    """Sınavın bölümlerinde (havuzdan, yeni, tamamlama; yerinde değişir) cevabı verilen soruyu sıradaki yedekle
    değiştirir; bilgisi sınavda geçmeyen yedek önce (same_fact). Yedek kalmadıysa soru kalır: sınav eksik kalmaz
    (kullanıcı). Değişen yeni soru yeniden denetlenmez (tek çağrı, sınav beklemesin). Dönen: (çıkan, giren, neden)."""
    exam = [i for part in parts for i in part]
    items = all_items()
    qs = [items[i] for i in exam if i in items]
    if len(qs) != len(exam):
        return []
    spares = [s for s in dict.fromkeys(spares) if s in items and s not in exam]
    out, gone = [], set()
    for a, b, why in cue_pairs(qs):
        victim = exam[b]
        if victim in gone or exam[a] in gone or not spares:
            continue
        now = [facts(items[i]) for part in parts for i in part if i != victim]
        repl = next((s for s in spares if not any(same_fact(facts(items[s]), g) for g in now)), spares[0])
        spares.remove(repl)
        for part in parts:
            if victim in part:
                part[part.index(victim)] = repl
        gone.add(victim)
        out.append((victim, repl, why))
    return out


class _Flow:
    """Bir sınav isteğinin akışı: her soru kendi yolundan, beklemeden ilerler.

    Üretim parçaları paralel gider; bir parça dönünce soruları hemen doğrulamaya girer (diğer parçaları beklemez).
    Doğrulamadan geçemeyen soru hemen onarıma (§2g), "orta" istenip kolay ölçülen soru hemen zorlaştırmaya (§2d)
    gider. İstenen sayı dolunca istek "done" olur ve sınav açılır; yoldaki sorular bitirilip havuza yazılır ama
    sınavı değiştirmez. 2026-10-18'e kadar üretim → doğrulama → onarım → zorlaştırma dört ardışık turdu ve her tur
    en yavaş sorusunu bekliyordu: 10 yeni orta soru 13,4 dk. Sınav yarım başlamaz: ancak istenen sayı dolunca ya da
    her şey bitince açılır.
    """

    def __init__(self, req: dict, chunks: dict[str, dict], parent: "_Mixed | None" = None):
        self.req, self.p, self.chunks = req, req["params"], chunks
        self.parent = parent  # karışık sınavın bir düzeyi: ilerleme ve kapanış üst isteğe (dosyaya bu yazmaz)
        self.need = max(0, self.p["n"] - len(req["pool_ids"]))
        self.types = allowed_types(self.p["kinds"])
        self.keep = list(all_items().values())  # tekrar denetimi: havuz + bu isteğin yeni soruları
        self.good: list[str] = []
        self.cv = threading.Condition()
        self.pending, self.errors = 0, []
        self.second = 0           # yoldaki onarım / zorlaştırma
        self.ready = False        # istenen sayı doldu
        self.parts = [0, 0]       # dönen / toplam üretim parçası
        self.seen = [0, 0]        # doğrulaması biten / gelen soru
        self.fixed = [0, 0]       # zorlaştırılarak / onarılarak sınava giren
        self.fill: list[tuple[str, bool]] = []  # komşu düzeyde ölçülenler (FILL_FROM) ve öncüllü mü: eksik kalırsa
        # istenen düzeyde ama sınırı aşan (soru, öncüllü sınırı mı): çeşit sınırını aşan ortadan önce, öncüllü sınırını
        # aşan ortadan sonra girer (finish)
        self.over: list[tuple[str, bool]] = []
        # Sınavda bilgisi zaten geçen, istenen düzeydeki sorular: en son çare (finish); eksiğe sayılır (short), ikinci
        # tur başka bilgiyle dener. Sınavın bilgileri (facts): karışık sınavda düzeylerin ortak kaydı.
        self.again: list[str] = []
        items = all_items()
        self.facts = parent.facts if parent else _Facts([items[i] for i in req["pool_ids"] if i in items])
        self.round2 = 0  # ikinci üretim turunun istediği eksik (_drive, ROUND2_S)
        # Yeni öncüllü soru sınırı: sınavın COMBO_SHARE'inden havuzdan seçilen öncüllüler düşülmüş (prepare)
        self.premise_cap = req.get("premise_left", premise_room(self.p["n"], self.p["difficulty"]))
        self.premises = 0
        # Çeşit sınırı: bir kalıp sınavda en çok hard_types.cap(n) (10 soruda 2), havuzdan seçilenler dahil (prepare →
        # type_used). Fazlası son çare (over): "birbirini tekrarlamayan tiplerde zor sorular". Kalıpsız düz soru sınıra
        # girmez (her biri ayrı, H.type_of); kolayda sınır yok (kolay sorular çoğunlukla kalıpsız).
        self.type_cap = type_cap(self.p["n"], self.p["difficulty"]) if self.p["difficulty"] in CAPPED else self.p["n"]
        self.type_count = Counter(req.get("type_used") or {})
        # sınavdaki eşleştirme / hikâyelerin kümeleri (bir kez; H.set_key)
        self.matching_mats = {H.set_key(m) for m in req.get("matching_used") or []}
        # Zor sınavda zorun en az payı (HARD_MIN): havuzdan gelen zorlar düşülmüş, kaç yeni zor gerekiyor
        self.hard_min = 0
        # sınavdaki kuralla zor sayısı (havuzdan gelenler dahil); zorda RULE_HARD_MAX'tan fazlası zor sayılmaz
        pool = [items[i] for i in req["pool_ids"] if i in items]
        self.rule_hard = sum(rule_hard(it) for it in pool)
        if self.p["difficulty"] == "hard" and parent is None:
            pool_hard = sum(it["q"].get("difficulty") == "hard" and not rule_hard(it) for it in pool)
            pool_hard += min(RULE_HARD_MAX, self.rule_hard)
            self.hard_min = max(0, math.ceil(HARD_MIN * self.p["n"]) - pool_hard)
        self.used_material: set[str] = set()  # bu istekte malzemesi kullanılan yuvalar (ikinci tur başka malzemeye)
        self.chain_cap: int | None = None  # nottan kurulabilen, birbirinden farklı kurallı zincir sorusu (chains_from)
        self.focus_taken: set[str] = set()  # parçalara odak olarak verilmiş cümleler (_focus; ikinci tur başkalarını alır)
        self.gen = ThreadPoolExecutor(GEN_PARALLEL)
        self.work = ThreadPoolExecutor(PARALLEL)

    # -- iş sırası
    def submit(self, pool: ThreadPoolExecutor, fn, *args) -> None:
        with self.cv:
            self.pending += 1

        def wrap() -> None:
            try:
                fn(*args)
            except Exception as e:  # bir işin hatası öbürlerini durdurmaz; sonunda yükselir (sessizce yutulmaz)
                import traceback
                traceback.print_exc()
                with self.cv:
                    self.errors.append(e)
            finally:
                with self.cv:
                    self.pending -= 1
                    self.cv.notify_all()

        pool.submit(wrap)

    def wait(self, close: bool = True) -> None:
        """Bütün işler bitene kadar bekler; close=False: iş sıraları açık kalır (ikinci üretim turu)."""
        with self.cv:
            while self.pending:
                self.cv.wait()
        if close:
            self.gen.shutdown()
            self.work.shutdown()

    def short(self) -> int:
        """Elde olanla (komşu düzey ve öncüllü son çare dahil, finish) sınavın kaç sorusu eksik kalır? Zor sınavda zor
        payı da (hard_min): zor ölçülen az kaldıysa orta yedek eksiği kapatmaz, ikinci tur zor dener (_drive)."""
        with self.cv:
            gap = max(0, self.need - len(self.good) - len(self.fill) - len(self.over))
            hard = len(self.good) + sum(not strict for _, strict in self.over)  # sınava ortadan önce girecek zorlar
            return max(gap, self.hard_min - hard)

    def say(self, text: str | None = None) -> None:
        if self.ready:  # sınav açıldı: ilerleme yazısı sabit kalır
            return
        if self.parent:
            self.parent.say(text)
            return
        with self.cv:
            have = len(self.req["pool_ids"]) + len(self.good)
            text = text or (f"{min(have, self.p['n'])}/{self.p['n']} soru hazır · üretim {self.parts[0]}/"
                            f"{self.parts[1]} parça geldi · doğrulama {self.seen[0]}/{self.seen[1]}"
                            + (f" · {self.second} soru düzeltiliyor" if self.second else ""))
        _progress(self.req, text)

    # -- üretim
    def _strong(self, fn, *args, **kwargs):
        """Zor üretimde geçici yoğunluk (Argon / Pro 429, 503): STRONG_WAITS kadar bekleyip aynı güçlü zincir yeniden denenir,
        daha zayıf modele geçilmez. Yetmezse hata çağırana gider; parça boş döner, eksik ikinci turda (ROUND2_S)
        denenir. Öbür düzeylerde düz çağrı."""
        from src.llm.router import AllModelsExhausted
        for wait in (*(STRONG_WAITS if self.p["difficulty"] == "hard" else ()), None):
            try:
                return fn(*args, **kwargs)
            except AllModelsExhausted as e:
                if not e.transient or wait is None:
                    raise
                self.say(f"Zor soru modelleri şu an yoğun; ~{_dur(wait)} sonra yeniden denenecek")
                time.sleep(wait)

    def generate(self, part: list, worked: bool, patterns: list[list[str]] | None = None) -> None:
        from src.generation.generate import generate_request, generate_unit
        from src.llm.router import AllModelsExhausted
        from src.pipeline import patient

        p = self.p
        try:
            new = self._strong(generate_request, part, p["language"], p["difficulty"], worked=worked, patterns=patterns)
        except AllModelsExhausted as e:
            if worked or p["difficulty"] == "hard":  # §2c ve zor için yedek yol yok
                self.say(f"{'Hesap' if worked else 'Zor'} soruları şu an üretilemiyor "
                         f"({'yoğunluk' if e.transient else 'kota'})")
                new = []
            else:  # §2 yedek: onaylı birim başına üretici (qwen), kota dolarsa bekler
                new = [it for u, n, types in part
                       for it in patient(generate_unit, u, "", p["language"], "generate", n=n, types=types,
                                         difficulty=p["difficulty"], what="üretim")]
        with self.cv:
            self.parts[0] += 1
        self.take(new)

    def generate_typed(self, slots: list[dict]) -> None:
        """Tipli yuvalar (zorda §2j, ortada §2o; malzemeyle, hard_types.plan). Yedek yol yok: kota / yoğunlukta parça
        boş döner, eksik kalırsa ikinci tur (ROUND2_S) başka malzemeyle dener."""
        from src.generation.generate import generate_typed
        from src.llm.router import AllModelsExhausted
        try:
            new = self._strong(generate_typed, slots, self.p["language"], level=self.p["difficulty"])
        except AllModelsExhausted as e:
            self.say(f"{DIFFS[self.p['difficulty']]} sorular şu an üretilemiyor ({'yoğunluk' if e.transient else 'kota'})")
            new = []
        with self.cv:
            self.parts[0] += 1
        self.take(new)

    def build_matching(self, slots: list[dict]) -> None:
        """Eşleştirme yuvaları (src/generation/matching.py): örnek durumlu biçim. Durum yazılamazsa (kota, bozuk yanıt) tanımlı
        biçimler kodla, sırayla "named" / "terms" (düzeyleri ölçülür)."""
        from src.generation import matching
        from src.llm.router import AllModelsExhausted
        try:
            cases = matching.write_cases([s["item"] for s in slots], self.p["language"], self.chunks)
        except (AllModelsExhausted, ValueError):
            cases = {}
        new = []
        for k, s in enumerate(slots):
            seed = f"{self.req['id']}|{s['mid']}"
            it = matching.build(s["item"], "cases", self.chunks, s["material"]["model"], seed,
                                cases=cases.get(s["item"]["id"]))
            if it is None:
                variant = matching.VARIANTS[k % len(matching.VARIANTS)]
                it = matching.build(s["item"], variant, self.chunks, s["material"]["model"], seed=seed)
            if it:
                it.pop("id", None)
                it.update(material=s["mid"], slot_type=s["type"])
                new.append(it)
        self.take(new)

    def build_story(self, slots: list[dict]) -> None:
        """Hikâyeli eşleştirme yuvaları. Hikâye yazılamazsa (kota, bozuk yanıt, ad ya da notun sözcüğü geçen bölüm) yuva boş
        kalır: tanımlı biçime düşülmez, eşleştirmeyle aynı soru olurdu."""
        from src.generation import matching
        from src.llm.router import AllModelsExhausted
        try:
            stories = matching.write_stories([s["item"] for s in slots], self.p["language"], self.chunks,
                                             seed=self.req["id"])
        except (AllModelsExhausted, ValueError):
            stories = {}
        new = []
        for s in slots:
            story = stories.get(s["item"]["id"])
            it = story and matching.build_story(s["item"], story, self.chunks)
            if it:
                it.pop("id", None)
                it.update(material=s["mid"], slot_type=s["type"])
                new.append(it)
        self.take(new)

    def cloze_from(self, sets: list[dict]) -> None:
        """Orta istekte boşluk doldurma soruları (matching.build_cloze; kodla, LLM yok; _cloze_plan)."""
        from src.generation import matching
        new = []
        for c in sets:
            it = matching.build_cloze(c["item"], self.chunks, c["material"]["model"], seed=f"{self.req['id']}|{c['mid']}")
            if it:
                it.pop("id", None)
                it.update(material=f"{H.set_key(c['mid'])}:cloze")
                new.append(it)
        self.take(new)

    def take(self, new: list[dict], second: str = "") -> None:
        """Gelen sorular: tekrar denetimi (havuz + bu istek) → her biri ayrı işçide doğrulama ve ölçüm."""
        from src.verification.checks import mark_duplicates

        with self.cv:
            mark_duplicates(new, keep=self.keep)  # havuzdakinin ya da öbür parçanın tekrarı doğrulamaya gitmez
            self.keep += new
            self.seen[1] += len(new)
        for it in new:
            it["request"] = self.req["id"]
            if self.round2:  # ikinci üretim turunun sorusu
                it["round"] = 2
            self.submit(self.work, self.settle, it, second)
        self.say()

    # -- soru başına: doğrulama → ölçüm → kayıt → karar
    def settle(self, it: dict, second: str) -> None:
        from src.llm.router import AllModelsExhausted
        from src.pipeline import patient
        from src.verification.verify import verify_new

        from src import simulate
        from src.difficulty import RANK, apply

        p = self.p
        if it["check"]["status"] == "rejected":
            it["verification"] = {"label": "rejected", "why": "kod kontrolü: " + ", ".join(it["check"]["rejected"])}
        else:
            note = lambda why, s: self.say(f"Doğrulama: {why}; ~{_dur(s)} sonra kendiliğinden devam edecek")
            it["verification"] = patient(verify_new, it, self.chunks, what="doğrulama", on_wait=note)
        fit = usable(it) and kind(it["q"]) in p["kinds"]
        if p["difficulty"] and fit:
            # Zorluk iddia değil ölçüm: çoktan seçmelide cetvel (Vertex, notsuz dikkatli çözümün çabası; difficulty.effective) +
            # kolaydan yukarı ölçülende şık testi; öbürlerinde ya da Vertex kapalıysa benzetilmiş öğrenci (Gemma; ayrı ücretsiz
            # kota); hepsinde yapı tavanı. Ölçülemezse iddia + yapı tavanı. Kodla kurulan zincir sorusu ölçülmez: düzeyini yapı
            # belirler (difficulty.effective, "yapı"); cetvel 3 adımlı soruda soru başına 0,02-0,05 $ tutup sınavı 0,3 $'a
            # çıkarıyordu, şık testi ders_5 / ders_7 okumasında zorca olan 5 zincir sorusunu "orta"ya düşürdü. Doğruluk kör
            # doğrulamada (yukarıda) kalır.
            m, measured = {**copy.deepcopy(it), "id": rs.question_id(it)}, it.get("slot_type") in CODE_SLOTS
            if m["q"].get("type") == "multiple_choice" and not measured:
                try:
                    e = next(iter(simulate.run_effort([m], log=lambda s: None, chunks=self.chunks)), {})
                    simulate.run_cue([m], log=lambda s: None)
                    measured = True
                    if e.get("ok_open") is False:
                        # Notu önünde tutan dikkatli çözüm anahtarı bulamadı: soru belirsiz ya da anahtarı tartışmalı olabilir. 2026-10-22:
                        # "gönderirken hiç veri alamıyor" hem simplex hem half-duplex okunuyordu, doğrulayıcı geçirmişti; notlu ölçülen 328
                        # sorudan yalnızca bunda oldu. Sınava girmez, incelemeye.
                        it["verification"] = {**it["verification"], "label": "needs_review", "open_miss": True,
                                              "why": "cetvelin notlu dikkatli çözümü anahtarı bulamadı (belirsiz olabilir)"}
                        fit = False
                except AllModelsExhausted:
                    pass  # cetvel kapalı (tavan / deneme sonu): Gemma benzetimiyle
            if not measured:
                try:
                    simulate.run([m], self.chunks, log=lambda s: None)
                except AllModelsExhausted:
                    pass
        with _LOCK:  # dosyaya üretecin etiketiyle (etkin düzey yüklenirken bindirilir, src/difficulty.py)
            QDIR.mkdir(parents=True, exist_ok=True)
            with (QDIR / f"istek_{p['language']}.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(it, ensure_ascii=False) + "\n")
        level, rule = None, False
        if fit:
            c = {**copy.deepcopy(it), "id": rs.question_id(it)}
            level = apply([c])[0]["q"]["difficulty"] if p["difficulty"] else None
            rule = p["difficulty"] == "hard" and level == "hard" and rule_hard(c)
        target = RANK.get(p["difficulty"]) if p["difficulty"] else None
        typed = fit and it["q"].get("type") in self.types
        hit = typed and (target is None or RANK[level] == target)
        premise = premise_style(it["q"])
        tk = H.type_of(it["q"], rs.question_id(it))
        f = facts(it)
        with self.cv, self.facts.lock:
            self.seen[0] += 1
            if second:
                self.second -= 1
            # bilgisi sınavda zaten geçiyor (havuzdan seçilen ya da önce gelen yeni soruda; karışıkta öbür düzeylerde de)
            dup = self.facts.repeats(f)
            self.facts.of[rs.question_id(it)] = f
            # sınavın en çok üçte biri öncüllü; bir çeşit en çok type_cap (zor sınavda; öbür düzeylerde çeşitlilik)
            premise_full = premise and self.premises >= self.premise_cap
            # aynı kümeden ikinci eşleştirme / hikâye sınava hiç girmez (şıkları ve anahtarı birebir aynı çıkıyordu)
            mat = H.set_key(it.get("material") or "")
            twin = tk in H.SET_TYPES and mat in self.matching_mats
            # zorda kuralla zor en çok RULE_HARD_MAX (kart 7): fazlası ortadan sonra, zor payına sayılmaz
            rule_full = rule and self.rule_hard >= RULE_HARD_MAX
            full = premise_full or twin or rule_full or self.type_count[tk] >= self.type_cap
            # sınırı aşan eşleştirme / hikâye de en sona
            strict = premise_full or rule_full or (tk in H.SET_TYPES and full)
            if hit and twin:
                pass  # havuza yazıldı; bu sınava girmez
            elif hit and dup and not self.ready:
                self.again.append(rs.question_id(it))
            elif hit and full and not self.ready:
                self.over.append((rs.question_id(it), strict))
            elif hit and not self.ready:
                self.good.append(rs.question_id(it))
                self.facts.exam.append(f)
                self.premises += premise
                self.rule_hard += rule
                self.type_count[tk] += 1
                if tk in H.SET_TYPES and mat:
                    self.matching_mats.add(mat)
                if second:
                    self.fixed[0 if second == "evolve" else 1] += 1
            elif typed and p["difficulty"] and level == FILL_FROM[p["difficulty"]] and not self.ready and not twin:
                self.fill.append((rs.question_id(it), premise, tk))
            enough = len(self.good) >= self.need
        if enough:
            self.finish()
            return
        if second or self.ready or dup:
            return  # ikinci tur bir kez; bilgisi sınavda olan soru onarılmaz / zorlaştırılmaz (yine aynı bilgi, kredi)
        if repairable(it) and not full:  # sınava giremeyecek öncüllü soru onarılmaz (kredi)
            self.second_round("repair", it)
        elif fit and target is not None and level and p["difficulty"] == "medium" and RANK[level] < target:
            # Zorlaştırma yalnızca "orta" için: "zor"da iki konuyu birleştiren yeni soru çoğunlukla bileşik çıkıyordu
            # (zor soru pilotu, Argon: 10 sorunun 9'u; difficulty.compound → en çok orta), kredi boşa gidiyordu.
            self.second_round("evolve", it)

    def second_round(self, what: str, it: dict) -> None:
        """Onarım (§2g: doğrulayıcının gerekçesiyle bir kez düzelt) ya da zorlaştırma (§2d: başka bir konuyla
        birleştirerek). Yalnızca eksik kalma ihtimali varken: hazır + yoldaki ≥ eksik ise başlatılmaz."""
        with self.cv:
            if self.ready or len(self.good) + self.second >= self.need:
                return
            self.second += 1
        self.submit(self.gen, self._second, what, it)
        self.say()

    def _second(self, what: str, it: dict) -> None:
        from src.generation.generate import evolve_request, repair_request
        from src.llm.router import AllModelsExhausted

        p = self.p
        try:
            if what == "repair":
                new = repair_request([it], p["language"], p["difficulty"])
            else:
                new = evolve_request([(it, _part_b(it, self.req, self.chunks))], p["language"], p["difficulty"],
                                     worked=bool(it["q"].get("compute")))
        except AllModelsExhausted:
            new = []
        if not new:
            with self.cv:
                self.second -= 1
            self.say()
            return
        with self.cv:  # tek soru beklenir; fazlası ikinci tura sayılmaz
            self.second += len(new) - 1
        self.take(new, second=what)

    def chains_from(self) -> None:
        """Zincirli sorular (CHAIN_HARD): zincirler ve eksik programlar (güçlü zincir, yoğunlukta _strong bekler) →
        çalışan programlar sırayla dolaşılır, her birinden bu isteğe özgü farklı durumlar (eksik + CHAIN_SPARE soru;
        CHAIN_FIRST kapalıyken program başına bir) → kod kontrolü (build) → take. Bir zincirin programı yazılamazsa
        (kota, "kurulamaz") yalnızca o zincir düşer."""
        from src.generation import chain_model as C
        from src.llm.router import AllModelsExhausted

        p = self.p
        self._await_programs()
        try:
            slots = _chain_slots(self.req, self.chunks, self._strong, limit=None)
        except AllModelsExhausted:
            self.say("Zincir soruları şu an kurulamadı")
            return
        store = {mid: rec for doc in p["docs"] for mid, rec in C.load_store(doc, p["language"]).items()}
        # hazır programların hepsi (güçlü kalıp sıranın dışında kalmasın); yeni yazılacaklar en çok CHAIN_MAX'a kadar
        ready = [s for s in slots if s["mid"] in store]
        slots = ready + [s for s in slots if s["mid"] not in store][:max(0, CHAIN_MAX - len(ready))]
        if missing := sum(s["mid"] not in store for s in slots):
            self.say(f"Zincir soruları için {missing} program yazılıyor (not başına bir kez)")
            store = _write_programs(slots, p["language"], self._strong)
        first, rest = diverse(slots, store)
        rnd, progs = random.Random(self.req["id"]), []
        for s in first + rest:  # önce birbirinden farklı kurallı zincirler
            rec = store[s["mid"]]
            res = C.cases(rec["model"], s["mid"], p["language"])
            if order := C.case_order(res.get("cases") or [], rnd):
                progs.append(({"model": rec["model"], "result": res, "llm": rec.get("llm"),
                               "reading": rec.get("reading")}, s, order))
        self.chain_cap = len(progs)
        # kombinasyonlara ayrılan yer (combo_seats, zor sınavda öncül payı) zincirden istenmez
        want = max(1, self.need - getattr(self, "combo_seats", 0)) + CHAIN_SPARE if CHAIN_FIRST else len(progs)
        # Önce 3 adımlı programlar, program başına en çok çeşit sınırı kadar (type_of program başına); kalan yer 2
        # adımlılardan. Bir kademenin içinde programlar sırayla, her turda her programın yeni bir durumu.
        top = getattr(self, "type_cap", want)
        cap = min(top, CHAIN_PER_PROGRAM) if CHAIN_FIRST else 1
        # az programlı notta sınır, istenen sayı dolana kadar çeşit sınırına doğru genişler (model üretimine düşmesin)
        while CHAIN_FIRST and cap < top and sum(min(cap, len(o)) for _, _, o in progs) < want:
            cap += 1
        items = []
        for t in sorted({chain_tier(s, made) for made, s, _ in progs}):
            tier = [x for x in progs if chain_tier(x[1], x[0]) == t]
            for k in range(max(min(cap, len(order)) for _, _, order in tier)):
                for made, s, order in tier:
                    if len(items) < want and k < min(cap, len(order)) and (it := C.build(s, made, order[k])):
                        items.append(it)
        if items:
            self.take(items)

    def _await_programs(self) -> None:
        """Yüklemedeki program hazırlığı sürüyorsa en çok CHAIN_WAIT_S bekler (aynı programlar ikinci kez yazılmasın)."""
        from src.generation import chain_model as C
        t0 = time.time()
        while any(C.preparing(d) for d in self.p["docs"]) and time.time() - t0 < CHAIN_WAIT_S:
            self.say("Notun soru kalıpları hazırlanıyor (yüklemede bir kez); bekleniyor")
            time.sleep(10)

    def medium_programs(self) -> list[tuple]:
        """Orta sınavın hazır kalıpları (MEDIUM_CODE): güçlü olmayan zincirler ve tek kural programları, bu isteğin
        konularından → [(kurucu, program, yuva, durum sırası)], dönüşümlü ve önce kuralı çakışmayanlar. Yalnızca
        depodan: burada program yazılmaz (yüklemede, prepare_chains). Durumlar zor sınavınkinden başka tohumla,
        birim çevirmesiz. Notun aynı cümlelerine (en az iki) dayanan iki program aynı soruyu sorar → tek çeşit
        sayılır (type_id), sınıra birlikte girer."""
        from src.generation import chain_model as C
        from src.generation import item_model as IM

        p, lang = self.p, self.p["language"]
        self._await_programs()
        rnd, groups = random.Random(self.req["id"]), []
        chains = {m: r for d in p["docs"] for m, r in C.load_store(d, lang).items()
                  if r.get("ok") and not C.strong_program(r)}
        if chains:
            docs = [d for d in p["docs"] if any(m.startswith(f"{d}:") for m in chains)]
            sub = {**self.req, "params": {**p, "docs": docs}}
            groups.append([(C, chains[s["mid"]], s) for s in _chain_slots(sub, self.chunks, self._strong, limit=None)
                           if s["mid"] in chains])
        rules = {m: r for d in p["docs"] for m, r in C.load_store(d, lang, C.RULE_DIR).items() if r.get("ok")}
        if rules:
            groups.append([(IM, rules[s["mid"]], s) for s in _rule_slots(self.req, self.chunks) if s["mid"] in rules])
        for g in groups:
            rnd.shuffle(g)
        mixed = [x for i in range(max(map(len, groups), default=0)) for g in reversed(groups) for x in g[i:i + 1]]
        used, first, rest, kin = set(), [], [], {}
        for mod, rec, s in mixed:
            basis = frozenset(norm(x) for x in rec["model"].get("evidence_quotes") or [])
            twin = len(basis) > 1 and basis in kin
            s = {**s, "type_id": kin.setdefault(basis, s["mid"]) if len(basis) > 1 else s["mid"]}
            keys = {f"{s['doc']}:{C.source(x)}" for x in s["chain"]}
            res = (C.cases(rec["model"], s["mid"] + ":orta", lang, units=False) if mod is C
                   else IM.cases(rec["model"], s["mid"] + ":orta", lang))
            if not (order := C.case_order(res.get("cases") or [], rnd)):
                continue
            (rest if twin or keys & used else first).append((mod, {"model": rec["model"], "result": res, "llm": rec.get("llm")},
                                                     s, order))
            used |= keys
        return first + rest

    def medium_from(self, progs: list[tuple]) -> None:
        """Orta sorular programlardan: her turda her kalıptan bir durum, kalıp başına en çok çeşit sınırı kadar."""
        want = max(1, self.need - getattr(self, "combo_seats", 0)) + MEDIUM_SPARE
        items, seats = [], Counter()  # ikiz kalıplar sınırı paylaşır (medium_programs, type_id)
        for k in range(self.type_cap):
            for mod, made, s, order in progs:
                if (len(items) < want and k < len(order) and seats[s["type_id"]] < self.type_cap
                        and (it := mod.build(s, made, order[k], level="medium"))):
                    items.append(it)
                    seats[s["type_id"]] += 1
        if items:
            self.take(items)

    def combos_from(self, plan: dict[str, int]) -> None:
        from src.llm.router import AllModelsExhausted
        try:
            self.take(combo_items(self.req, plan, self.chunks))
        except AllModelsExhausted:  # bilgi yapısı çıkarılamadı (yeni belge, kota): öbür kaynaklar sürer
            self.say("Kombinasyon soruları şu an kurulamadı")

    # -- son
    def finish(self) -> None:
        with self.cv:
            if self.ready:
                return
            self.ready = True  # iki işçi aynı anda bitirmesin; bundan sonra ilerleme yazısı sabit
            good = list(self.good)
        req, p = self.req, self.p
        # İstenen düzey eksik kaldıysa: aynı istekte komşu düzeyde ölçülen (doğrulanmış) sorularla, eksik kadar; önce öncüllü
        # sınırı içinde kalanlar. Sınav yine eksikse sınır son çare olarak aşılır: önce istenen düzeyde, sonra komşu düzeyde
        # ölçülen öncüllüler.
        gap, left, fill, late = max(0, self.need - len(good)), self.premise_cap - self.premises, [], []
        kinds = Counter(self.type_count)
        for qid, premise, tk in self.fill:  # çeşit sınırı tamamlamada da (aynı kalıptan orta yığılmasın)
            if (premise and left <= 0) or kinds[tk] >= self.type_cap:
                late.append(qid)
                continue
            left -= premise
            kinds[tk] += 1
            fill.append(qid)
        # Çeşit sınırını aşan ZOR soru ortadan önce gelir; öncüllü sınırını aşan ise ortadan sonra (son çare, B kararı).
        # Bilgisi sınavda zaten geçen (again ya da sıradaki bir öncekiyle aynı bilgi) hepsinden sonra (son çare).
        queue = ([(q, False) for q, premise_full in self.over if not premise_full] + [(q, True) for q in fill]
                 + [(q, False) for q, premise_full in self.over if premise_full] + [(q, True) for q in late]
                 + [(q, False) for q in self.again])
        # STRICT_POOL: havuzdan tekrar / öncüllü sınırı yüzünden girmeyen istenen düzeydeki sorular, en son yedek
        # (karışık sınavın alt akışında yok: yedekler bütün düzeylerden)
        spare = [] if self.parent else [q for q in req.get("spare_ids") or [] if q not in req["pool_ids"] and q not in good]
        if spare:
            now = all_items()
            spare = [q for q in spare if q in now]
            with self.facts.lock:
                for q in spare:
                    self.facts.of.setdefault(q, facts(now[q]))
            queue += [(q, False) for q in spare]
        fresh, repeat = [], []
        with self.facts.lock:
            for q, is_fill in queue:
                f = self.facts.of.get(q, ("", []))
                if self.facts.repeats(f):
                    repeat.append((q, is_fill))
                    continue
                fresh.append((q, is_fill))
                if len(fresh) <= gap:
                    self.facts.exam.append(f)
            picked = (fresh + repeat)[:gap]
            repeats = picked[len(fresh[:gap]):]
            self.facts.exam += [self.facts.of.get(q, ("", [])) for q, _ in repeats]
        good += [q for q, is_fill in picked if not is_fill]
        fill = [q for q, is_fill in picked if is_fill]
        spared = sum(q in spare for q in good)  # havuzdan son yedek (yeni soru değil)
        swaps = []
        if CUE_CHECK:  # cevabı veren çift: cevabı verilen soru yedekle değişir; önce aynı düzeyde yedekler
            spares = (list(req.get("backup_ids") or []) + [q for q, strict in self.over if not strict]
                      + [q for q, _, _ in self.fill])
            swaps = _split_cues([req["pool_ids"], good, fill], spares)
        have = len(set(req["pool_ids"] + good + fill))
        level = f" ({DIFFS[p['difficulty']].lower()} olarak ölçülen)" if p["difficulty"] else ""
        # Başka düzeyden kaç soru: sınavın son hâlinden (havuzdan seçilenler ve cevabı veren çift yedekleri dahil).
        # 2026-12-21: ders_8 zor sınavı "1 orta soruyla tamamlandı" diyordu, sınavda 3 orta vardı (biri tamamlamadan, ikisi
        # havuzdan / değişen yedekten).
        off: Counter = Counter()
        if p["difficulty"]:
            now = all_items()
            final = list(dict.fromkeys(req["pool_ids"] + good + fill))
            lv = [((now.get(i) or {}).get("q") or {}).get("difficulty") for i in final]
            off = Counter(x for x in lv if x in DIFFS and x != p["difficulty"])
            if None in lv or any(x not in DIFFS for x in lv):  # düzeyi bilinmeyen soru (eski kayıt): eski sayım
                off = Counter({FILL_FROM[p["difficulty"]]: len(fill)}) if fill else Counter()
        filled = (f"; {DIFFS[p['difficulty']].lower()} yetmediği için "
                  + " ve ".join(f"{n} {DIFFS[x].lower()}" for x, n in off.most_common())
                  + " soruyla tamamlandı") if off else ""
        short = have < p["n"]
        evolved, repaired = self.fixed
        with _LOCK:
            req["new_ids"] = good + fill
            if swaps:
                req["cue_swaps"] = [{"out": a, "in": b, "why": why} for a, b, why in swaps]
            if repeats:  # bekçi ölçümü: başka soru kalmadığı için bilgisi tekrarlanan
                req["fact_repeats"] = [q for q, _ in repeats]
            req["status"] = "done"
            req["progress"] = (f"{len(good) - spared} yeni soru doğrulandı{level}" +
                               (f"; {spared} soru yeni üretim yetmediği için havuzdan (bilgisi sınavda geçiyor ya da "
                                f"öncüllü sınırını aşıyor)" if spared else "") +
                               (f", {evolved} tanesi zorlaştırılarak" if evolved else "") +
                               (f", {repaired} tanesi düzeltilerek" if repaired else "") +
                               (f" (eksik {self.round2} soru için ikinci üretim turuyla)" if self.round2 else "") +
                               filled +
                               (f"; {len(swaps)} soru başka bir sorunun cevabını verdiği için değiştirildi"
                                if swaps else "") +
                               (f"; {len(repeats)} soru sınavdaki bir bilgiyi yeniden soruyor (başka soru kalmadı)"
                                if repeats else "") +
                               (f"; istenen {p['n']} sorudan {have} tanesi hazır" if short else "") +
                               ("; tanım, şema ya da tarihçe ağırlıklı konulardan zor soru seyrek çıkar (en çok orta)"
                                if short and p["difficulty"] == "hard" else "") +
                               # kapasite: ortayla tamamlandıysa açıkça söyle
                               (f"; bu konulardan kodla kurulabilen zincirli zor soru kalıbı: "
                                f"{self.chain_cap}" if off and p["difficulty"] == "hard" and self.chain_cap is not None
                                else ""))
            if not self.parent:
                save(req)
        print(req["progress"], f"· {time.time() - req.get('started', time.time()):.0f} sn", flush=True)
        if self.parent:
            self.parent.closed_one(p["difficulty"])


class _Mixed:
    """Karışık sınavın üst isteği: her düzeyin eksiği kendi _Flow'unda (kolay / orta / zor yolları), üçü aynı anda.
    İlerleme yazısı düzeylerin toplamı; sınav her düzey kendi payını kapatınca açılır (sınav yarım başlamaz);
    düzeylerin yoldaki soruları bitirilip havuza yazılır ama sınavı değiştirmez."""

    def __init__(self, req: dict, chunks: dict[str, dict]):
        self.req, self.lock, self.ready = req, threading.Lock(), False
        self.closed: set[str] = set()  # sorularını yazmış (kapanmış) düzeyler
        self.flows: dict[str, _Flow] = {}
        items = all_items()  # sınavın bilgileri düzeylerin ortak kaydında (aynı bilgi bütün sınavda bir kez)
        self.facts = _Facts([items[i] for i in req["pool_ids"] if i in items])
        # Kalan öncüllü yer düzeylere bölünür, önce zora (öncüllü soru en çok zor ve ortada)
        levels = [lv for lv in ("hard", "medium", "easy") if lv in req["level_missing"]]
        premise = dict(zip(levels, _split(req.get("premise_left", len(levels)), len(levels))))
        for level, missing in req["level_missing"].items():
            sub = {**req, "params": {**req["params"], "difficulty": level, "n": sum(missing.values())},
                   "missing": missing, "pool_ids": [], "new_ids": [], "backup_ids": [], "progress": "",
                   "premise_left": premise[level]}
            sub["params"].pop("mixed", None)
            self.flows[level] = _Flow(sub, chunks, parent=self)

    def say(self, note: str | None = None) -> None:
        if self.ready:
            return
        have = len(self.req["pool_ids"]) + sum(min(len(f.good), f.need) for f in self.flows.values())
        parts = " · ".join(f"{DIFFS[lv].lower()} {min(len(f.good), f.need)}/{f.need}" for lv, f in self.flows.items())
        _progress(self.req, f"{min(have, self.req['params']['n'])}/{self.req['params']['n']} soru hazır · yeni: {parts}"
                  + (f" · {note}" if note and not note.startswith("Yeni sorular") else ""))

    def closed_one(self, level: str | None = None) -> None:
        """Bir düzey kapandı (payı doldu ya da işi bitti; soruları yazıldı); hepsi kapandıysa sınav açılır.
        level None: her iş bitti (bir düzey hata verip kapanamadıysa da elde olanla açılır)."""
        with self.lock:
            if level:
                self.closed.add(level)
            if self.ready or (level and len(self.closed) < len(self.flows)):
                return
            self.ready = True
        req, n = self.req, self.req["params"]["n"]
        new = [i for f in self.flows.values() for i in f.req["new_ids"]]
        have = len(set(req["pool_ids"] + new))
        made = ", ".join(f"{DIFFS[lv].lower()} {len(f.req['new_ids'])}" for lv, f in self.flows.items())
        notes = "; ".join(f.req["progress"].split("; ", 1)[1] for f in self.flows.values()
                          if "; " in f.req["progress"] and "tamamlandı" in f.req["progress"])
        with _LOCK:
            req["new_ids"] = new
            req["status"] = "done"
            req["progress"] = (f"Karışık sınav: havuzdan {len(req['pool_ids'])}, yeni {len(new)} ({made})"
                               + (f"; {notes}" if notes else "")
                               + (f"; istenen {n} sorudan {have} tanesi hazır" if have < n else ""))
            save(req)
        print(req["progress"], f"· {time.time() - req.get('started', time.time()):.0f} sn", flush=True)


def run(req_id: str) -> None:
    req = load(req_id)
    req["started"] = time.time()
    chunks = rs.load_chunks()
    if req["params"].get("mixed") and req.get("level_missing"):
        _run_mixed(req, chunks)
        return
    _drive(_Flow(req, chunks))


def _run_mixed(req: dict, chunks: dict[str, dict]) -> None:
    mixed = _Mixed(req, chunks)
    errors: list[Exception] = []

    def go(flow: _Flow) -> None:
        try:
            _drive(flow)
        except Exception as e:  # bir düzeyin hatası öbürlerini durdurmaz
            errors.append(e)

    mixed.say()
    threads = [threading.Thread(target=go, args=(f,)) for f in mixed.flows.values()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    mixed.closed_one()  # her düzey kapandıysa sınav zaten açıldı; kapanamayan (hata) varsa elde olanla açılır
    if errors and not req["new_ids"]:
        raise errors[0]


# İkinci üretim turu: her iş bitince sınav komşu düzeyle de dolmuyorsa yalnızca eksik kadar bir tur daha, ancak istek
# başlayalı _round2_window kadar saniye geçmediyse. Önce iki ölçümde sınav 9/10 kaldı: yedek bitmişti. ROUND2_S: 10
# soruluk sınavın penceresi (hedef 10 soru ≤ 5 dk; ilk tur çoğunlukla 1,5-4 dk).
ROUND2_S = 240
# Zor üretimde güçlü zincir (Argon → Pro; Argon yoğunsa router._shared_busy beklemeden Pro'ya geçer) yoğunken bekleme
# adımları, saniye. Kısa tutuldu: router her modelde dakikalık sınırı zaten bir kez bekliyor; uzun yoğunlukta eksik
# ikinci tura kalır.
STRONG_WAITS = (30, 60)


def _round2_window(n: int) -> float:
    """İkinci tur penceresi (sn), sınavın soru sayısıyla orantılı: 10 soruda ROUND2_S, 20 soruda iki katı (en az bir kat).
    Karışık sınavda sınavın toplam soru sayısı verilir (düzeyler aynı anda üretir)."""
    return ROUND2_S * max(1.0, n / 10)


def _drive(flow: "_Flow") -> None:
    """Bir düzeyin akışı: plan (zor istekte tipli: _plan_hard) → paralel parçalar (+ kombinasyon, eşleştirme) → bekle →
    (eksikse ikinci tur, kullanılmamış malzemeyle) → kapat."""
    req, chunks = flow.req, flow.chunks
    level = req["params"]["difficulty"]
    typed = (TYPED_HARD and level == "hard") or (TYPED_MEDIUM and level == "medium")
    if TYPED_HARD and level == "hard":  # orta istek harita çıkarmaz (yüklemede çıkarılır; yoksa eski yol)
        _ensure_material(flow)
    used = _used_material(req["params"]["docs"]) if typed else set()

    # bu sınavda kullanılmış malzeme hiç alınmaz: havuzdan gelen eşleştirmelerin kümeleri, ikinci turda ilk turun yuvaları
    banned = set(req.get("matching_used") or [])

    def plan(r: dict) -> tuple[list, list, list]:
        return (_plan_hard(r, chunks, used | flow.used_material, banned | flow.used_material) if typed
                else (*_plan(r, chunks), []))

    def submit_typed(slots: list[dict]) -> int:
        """Tipli yuvalar: model yazacakları GEN_PART'lık parçalarla; eşleştirmeler ve hikâyeli eşleştirmeler kodla,
        her biri tek iş (durumları / bölümleri tek istekte model yazar)."""
        flow.used_material.update(s["mid"] for s in slots)
        by_model = [s for s in slots if s["type"] not in H.CODE_BUILT]
        if FOCUS:
            from src.generation import facts as F
            avoid = _exam_quotes(flow)
            by_model = [{**s, "unit": {**s["unit"], "avoid": avoid, "overused": F.overused(*_bank(s["unit"], flow))}}
                        for s in by_model]
        parts = [by_model[i:i + GEN_PART] for i in range(0, len(by_model), GEN_PART)]
        flow.parts[1] += len(parts)
        for part in parts:
            flow.submit(flow.gen, flow.generate_typed, part)
        if code := [s for s in slots if s["type"] == "matching"]:
            flow.submit(flow.gen, flow.build_matching, code)
        if code := [s for s in slots if s["type"] == "story"]:
            flow.submit(flow.gen, flow.build_story, code)
        return len(slots)

    def submit(spec_plain: list, spec_worked: list) -> int:
        parts = [(part, False) for part in _parts(spec_plain)] + [(part, True) for part in _parts(spec_worked)]
        flow.parts[1] += len(parts)
        # kalıplar bütün düz parçalara sırayla: zorda HARD_PATTERNS (ASSIGN_PATTERNS kapalı), ortada MEDIUM_PATTERNS
        k, level = 0, req["params"]["difficulty"]
        pats = (HARD_PATTERNS if ASSIGN_PATTERNS and level == "hard" else
                MEDIUM_PATTERNS if ASSIGN_MEDIUM and level == "medium" else None)
        for part, worked in parts:
            if FOCUS and not worked:
                part = _focus(part, flow)
            patterns = None
            if pats and not worked:
                patterns = []
                for _, n, _ in part:
                    patterns.append([pats[(k + i) % len(pats)] for i in range(n)])
                    k += n
            flow.submit(flow.gen, flow.generate, part, worked, patterns)
        return sum(n for part, _ in parts for _, n, _ in part)

    chains = CHAIN_HARD and level == "hard" and "multiple_choice" in req["params"]["kinds"]
    base = req
    combos_done = False
    # orta sınav: notun hazır programları varsa kod soruları + kombinasyon önce, model yalnızca eksik için
    medium = (flow.medium_programs() if MEDIUM_CODE and level == "medium" and flow.need
              and "multiple_choice" in req["params"]["kinds"] else [])
    if medium or (chains and CHAIN_FIRST):  # zincir soruları önce kurulup doğrulanır; model yalnızca kalan eksik için
        # 5 öncüllü kombinasyon zincirle aynı anda: kodla kurulur, yalnızca doğrulama bekler. Önceden yalnızca zincirden
        # sonraki boşlukta kuruluyordu; zincir 10'u doldurunca hiç girmiyordu.
        if combos := _combo_plan(req):
            flow.combo_seats = min(sum(combos.values()), req.get("premise_left", premise_room(req["params"]["n"], level)))
            flow.submit(flow.gen, flow.combos_from, combos)
            combos_done = True
        if medium:
            flow.medium_from(medium)
        else:
            flow.chains_from()
        flow.wait(close=False)
        if not (gap := flow.short()):
            flow.wait()
            flow.finish()
            return
        topics = sorted(req["missing"], key=req["missing"].get, reverse=True)
        base = {**req, "missing": {t: m for t, m in zip(topics, _split(gap, len(topics))) if m}}
    spec_plain, spec_worked, slots = plan(base)
    model_slots = sum(s["type"] not in H.CODE_BUILT for s in slots)
    n_parts = len(_parts(spec_plain)) + len(_parts(spec_worked)) + math.ceil(model_slots / GEN_PART)
    kinds = f"; {len({s['type'] for s in slots})} çeşit" if slots else ""
    flow.say(f"Yeni sorular üretiliyor ({sum(n for _, n, _ in spec_plain + spec_worked) + len(slots)} soru, "
             f"{n_parts} parça aynı anda{kinds})")
    if chains and not CHAIN_FIRST:
        flow.submit(flow.gen, flow.chains_from)  # API beklemeyen sorular önce gelir, sınava önce girer
    submit(spec_plain, spec_worked)
    submit_typed(slots)
    if not combos_done and (combos := _combo_plan(base)):
        flow.submit(flow.gen, flow.combos_from, combos)
    if cloze := _cloze_plan(base):
        flow.submit(flow.gen, flow.cloze_from, cloze)
    flow.wait(close=False)
    gap = flow.short()
    n_exam = (flow.parent.req if flow.parent else req)["params"]["n"]
    if gap and time.time() - req.get("started", time.time()) < _round2_window(n_exam):
        topics = sorted(req["missing"], key=req["missing"].get, reverse=True)  # en çok eksiği olan konulardan
        miss = {t: m for t, m in zip(topics, _split(gap, len(topics))) if m}
        flow.round2 = gap
        sp, sw, sl = plan({**req, "missing": miss})
        asked = submit(sp, sw) + submit_typed(sl)
        flow.say(f"Sınav {gap} {'zor ' if flow.hard_min else ''}soru eksik: eksik kadar ikinci üretim turu ({asked} soru)")
        flow.wait(close=False)
    flow.wait()
    flow.finish()  # istenen sayı dolmadıysa: elde olanla (eksik sayısı yazılır)
    if flow.errors and not flow.good:
        raise flow.errors[0]


def _part_b(it: dict, req: dict, chunks: dict[str, dict]) -> dict:
    """Zorlaştırmada birleştirilecek ikinci not parçası: aynı sınavın başka bir konusu (tek konuysa konunun geniş
    bağlamı)."""
    topics = list(req["sources"])
    t = it.get("unit") if it.get("unit") in topics else topics[0]
    other = topics[(topics.index(t) + 1) % len(topics)] if len(topics) > 1 else t
    return _unit(other, req["sources"][other], chunks, wide=other == t)


# ---------------------------------------------------------------- öğrenci denemeleri ve bildirimler

def record_attempt(req_id: str, results: dict[str, bool], retry: bool = False, answers: dict | None = None,
                   hints: dict | None = None, user: str | None = None) -> None:
    """retry=True: yanlışların ikinci denemesi — madde istatistiğine girmez (güçlük ilk denemeden ölçülür). answers:
    öğrencinin verdiği cevap da saklanır → puanlama düzelirse eski denemeler yeniden puanlanabilir ve hangi
    çeldiricinin seçildiği görülür (hiç seçilmeyen çeldirici = işe yaramayan çeldirici). user: çözen kişi. Aynı
    kişinin aynı soruyu yeniden çözmesi de yazılır; ölçüme yalnızca ilk görüşü girer (difficulty.fresh_attempts)."""
    now, rows = time.time(), []
    for qid, correct in results.items():
        rec = {"id": qid, "correct": bool(correct), "request": req_id, "retry": retry,
               "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "t": now}
        if user:
            rec["user"] = user
        if answers is not None and answers.get(qid) is not None:
            rec["answer"] = answers[qid]
        if hints and hints.get(qid):
            rec["hints"] = hints[qid]  # kullanılan ipucu sayısı (ipucuyla doğru ≠ ipucusuz doğru)
        rows.append(rec)
    jsonl.append(ATTEMPTS, rows)


def item_stats() -> dict[str, dict]:
    """Soru başına öğrenci istatistiği (madde analizi): kaç kişi çözdü ve doğru oranı. Her kişinin yalnızca soruyu ilk
    görüşü sayılır (tekrarlar ve kartta görülmüş sorular değil): difficulty.real_attempts. Boş bırakılan soru orana
    girmez."""
    from src import jsonl
    from src.difficulty import ATTEMPTS, real_attempts
    from src.mastery import kept_requests, result
    out: dict[str, dict] = {}
    kept = kept_requests(jsonl.read(ATTEMPTS))
    for a in real_attempts():
        if result(a, kept) == "blank":
            continue
        s = out.setdefault(a["id"], {"n": 0, "correct": 0})
        s["n"] += 1
        s["correct"] += int(a["correct"])
    for s in out.values():
        s["rate"] = s["correct"] / s["n"]
    return out


MIN_ANALYSIS = 10  # madde analizi işaretleri için en az farklı kişi (ön denemede yaygın alt sınırlar 10-30)


def item_analysis(rows: list[dict] | None = None) -> dict[str, dict]:
    """Klasik madde analizi: her kişinin soruyu ilk görüşü (difficulty.real_attempts). → {id: {n, p, r_pb, choices, flags}}
    - p: doğru oranı (madde güçlüğü; düşük = zor).
    - r_pb: ayırt edicilik, nokta-çift serili korelasyon: soruyu bilmek ile kişinin ÖBÜR sorulardaki başarısı (kendi
      sorusu çıkarılır). Düşük ya da negatif → soru iyi öğrenciyle zayıfı ayırmıyor; negatifse anahtar ya da soru
      hatalı olabilir. En az 3 kişi ve değişkenlik yoksa None.
    - choices: çoktan seçmelide şık başına seçilme sayısı (kaydedilen cevap = şıkkın sırası).
    - flags (en az MIN_ANALYSIS kişi): "işlemeyen çeldirici" (hiç seçilmeyen yanlış şık), "negatif ayırt edicilik"."""
    from src.difficulty import real_attempts
    rows = real_attempts() if rows is None else rows
    by_user: dict[str | None, list[dict]] = {}
    by_item: dict[str, list[dict]] = {}
    for a in rows:
        by_user.setdefault(a.get("user"), []).append(a)
        by_item.setdefault(a["id"], []).append(a)
    total = {u: (sum(bool(x["correct"]) for x in v), len(v)) for u, v in by_user.items()}
    items, out = all_items(), {}
    for qid, mine in by_item.items():
        xs = [float(bool(a["correct"])) for a in mine]
        rest = []  # kişinin bu soru dışındaki başarısı
        for a in mine:
            c, n = total[a.get("user")]
            rest.append((c - bool(a["correct"])) / (n - 1) if n > 1 else None)
        pairs = [(x, r) for x, r in zip(xs, rest) if r is not None]
        r_pb = None
        if len(pairs) >= 3:
            mx, mr = sum(x for x, _ in pairs) / len(pairs), sum(r for _, r in pairs) / len(pairs)
            sxx = sum((x - mx) ** 2 for x, _ in pairs)
            srr = sum((r - mr) ** 2 for _, r in pairs)
            if sxx and srr:
                r_pb = round(sum((x - mx) * (r - mr) for x, r in pairs) / (sxx * srr) ** 0.5, 2)
        e = {"n": len(mine), "p": round(sum(xs) / len(xs), 2), "r_pb": r_pb, "flags": []}
        q = (items.get(qid) or {}).get("q", {})
        if q.get("type") == "multiple_choice" and q.get("options"):
            picks = [a["answer"] for a in mine if isinstance(a.get("answer"), int)]
            e["choices"] = [picks.count(i) for i in range(len(q["options"]))]
            if len(mine) >= MIN_ANALYSIS and picks:
                dead = [i for i, c in enumerate(e["choices"]) if c == 0 and i != q["answer_index"]]
                if dead:
                    e["flags"].append(f"işlemeyen çeldirici: {', '.join('ABCD'[i] for i in dead)}")
        if len(mine) >= MIN_ANALYSIS and r_pb is not None and r_pb < 0:
            e["flags"].append("negatif ayırt edicilik (anahtar ya da soru hatalı olabilir)")
        out[qid] = e
    return out


def fixed(ids: list[str], note: str = "", user: str | None = None, req_id: str | None = None) -> dict:
    """Seçilmiş sorulardan SABİT sınav (sınıf denemesi: herkes aynı soruları çözer; madde analizi ve zorluk ölçümü
    için). Bağlantıyla (?sinav=<id>) açılır; konu araması yok, soru kendi biriminin adıyla görünür. req_id: belli bir ad
    (kılavuzun örnek sınavı "ornek", scripts/ornek_sinav.py)."""
    items = all_items()
    ids = [i for i in dict.fromkeys(ids) if i in items]
    req = {"id": req_id or time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4], "created": time.time(),
           "params": {"docs": sorted({d for i in ids for d in notes_of(items[i])}), "topics": [], "difficulty": None,
                      "kinds": sorted({kind(items[i]["q"]) for i in ids}), "n": len(ids), "language": "tr"},
           "sources": {}, "pool_ids": ids, "missing": {}, "new_ids": [], "status": "ready", "progress": note,
           "user": user, "mix": None, "fixed": True}
    save(req)
    return req


def report(qid: str, note: str, req_id: str | None = None, user: str | None = None) -> None:
    rec = {"id": qid, "note": note.strip(), "request": req_id, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    if user:
        rec["user"] = user
    jsonl.append(REPORTS, [rec])


if __name__ == "__main__":
    run(sys.argv[1])
