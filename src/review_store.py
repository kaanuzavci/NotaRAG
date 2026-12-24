"""İnceleme verisi: soru setleri, kanıtın sayfada işaretlenmesi, insan kararlarının kaydı.

Arayüzden (src/app.py) bağımsız tutuldu; böylece testlerle ve değerlendirmede (Adım 9) de kullanılabilir.
Kararlar data/reviews.jsonl'a eklenir (yalnızca ekleme; aynı soru için son karar geçerlidir).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from pathlib import Path

import pymupdf

from src import config, jsonl
from src.textnorm import normalize_for_match as norm
from src.textnorm import tr_lower

REVIEWS = config.DATA_DIR / "reviews.jsonl"
FIXES = config.DATA_DIR / "review" / "duzeltmeler.jsonl"  # elle düzeltilmiş soru metinleri (fix_text)
LEVELS = config.DATA_DIR / "review" / "duzeyler.jsonl"  # okunarak düzeltilmiş düzeyler (fix_level)
DOCS = config.DATA_DIR / "sample_docs"

FLAG_TR = {
    "length_cue": "Doğru şık diğerlerinden belirgin uzun (cevabı ele verebilir)",
    "verbatim_cue": "Doğru şık slayttaki cümlenin neredeyse aynısı",
    "absolute_distractors": "Çeldiricilerde 'yalnızca / her zaman' gibi kesin ifadeler",
    "near_verbatim": "Kanıt alıntısı birebir değil, çok yakın eşleşti",
    "vision_evidence": "Kanıt, görsel okuma modelinin yazdığı metinden (slaytın kendi metni değil)",
    "tf_not_statement": "Doğru/Yanlış sorusu ifade değil, soru biçiminde",
    "compute_text_unchecked": "Şıklarda düz sayı yok (ör. √2): şık metni ile değeri kodla karşılaştırılamadı",
    "negative_stem": "Olumsuz soru kökü ('…değildir') vurgulanmamış; öğrenci gözden kaçırabilir",
    "clang_cue": "Doğru şık, sorudaki bir kelimeyi tekrar ediyor (çeldiriciler etmiyor): cevabı ele verebilir",
}
LABEL_TR = {"verified": "✅ Doğrulandı", "needs_review": "🟡 İncelenmeli", "rejected": "❌ Reddedildi"}


def question_id(item: dict) -> str:
    return hashlib.sha1(f"{item.get('model')}|{item['q'].get('question', '')}".encode("utf-8")).hexdigest()[:12]


def _by_id(path: Path) -> dict[str, dict]:
    """Kimlik → kayıt; aynı kimliğin son satırı geçerli."""
    if not path.exists():
        return {}
    return {r["id"]: r for r in (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip())}


def fixes() -> dict[str, dict]:
    """Elle düzeltilmiş soru metinleri: kimlik → {question?, options?, option_notes?, solution?, evidence_quotes?} (FIXES)."""
    return _by_id(FIXES)


def levels() -> dict[str, dict]:
    """Okunarak düzeltilmiş düzeyler: kimlik → {level, why} (LEVELS)."""
    return _by_id(LEVELS)


def fix_level(it: dict, fix: dict | None) -> None:
    """Sorunun okumada görülen düzeyi. Notun kendi soruları ölçülmeden "orta" yazılıyor, cetvel de kolay ile ortayı
    ayıramıyor; bu iki kümenin ortaları tek tek okundu, kolay çıkanlar burada (data/orta_okuma). Soru dosyasına
    yazılmaz; difficulty.effective uygular, gerçek öğrenci cevapları yine üstündür. Kullanıcının koyduğu düzey
    değişmez."""
    if fix and it.get("level_by") != "kullanıcı":
        it.update(level_by="okuma", set_level=fix["level"], level_why=fix.get("why") or "")


def fix_text(q: dict, fix: dict | None) -> dict:
    """Metni düzeltilmiş soru. Soru dosyasına yazılmaz: kimlik metinden hesaplandığı için dosyada değişse çözüm, kart ve
    zorluk kayıtları soruya bağlanamazdı. Şık sayısı ve doğru şıkkın yeri değişemez (uymayan düzeltme uygulanmaz);
    şıklar değişince "neden yanlış" notları da düzeltmeden gelir, yoksa eski şıkkı anlatan not kalırdı."""
    if not fix:
        return q
    out = {**q, "question": fix.get("question") or q["question"]}
    options = fix.get("options")
    if options and len(options) == len(q.get("options") or []):
        out["options"] = options
        if q.get("answer_index") is not None:
            out["answer"] = options[q["answer_index"]]
    notes = fix.get("option_notes")
    if notes and len(notes) == len(out.get("options") or []):
        out["option_notes"] = notes
    if fix.get("solution"):  # yanlış yerden bölünmüş çözüm adımları
        out["solution"] = fix["solution"]
    if fix.get("evidence_quotes"):  # kaynak cümlede kaybolmuş simge
        out["evidence_quotes"], out["evidence_quote"] = fix["evidence_quotes"], fix["evidence_quotes"][0]
    return out


def question_sets() -> list[Path]:
    """Önce tam akıştan çıkan setler (data/questions, python -m src.pipeline), sonra pilot/deney setleri."""
    return (sorted((config.DATA_DIR / "questions").glob("*.jsonl"))
            + sorted((config.DATA_DIR / "pilot").glob("*_dogrulama.jsonl")))


def load_set(path: Path) -> list[dict]:
    from src.difficulty import apply  # etkin zorluk (ölçüm > üretecin etiketi, yapı tavanıyla); dosyaya yazılmaz
    from src.generation.combo import balance
    from src.generation.schema import fix_notes
    items = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    fixed, read = fixes(), levels()
    for it in items:
        it["id"] = question_id(it)
        fix_level(it, read.get(it["id"]))
        if isinstance(it.get("q"), dict):  # öncüllü soruda maddeler şıklara dengeli; dosyaya yazılmaz
            it["q"] = fix_notes(balance(fix_text(it["q"], fixed.get(it["id"]))))  # kaymış şık notları gösterilmez
    return apply(items)


def load_chunks() -> dict[str, dict]:
    path = config.DATA_DIR / "chunks" / "chunks.jsonl"
    return {json.loads(x)["id"]: json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()}


def decisions() -> dict[str, dict]:
    """soru id → son karar"""
    out: dict[str, dict] = {}
    if REVIEWS.exists():
        for line in REVIEWS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["id"]] = r
    return out


REJECT_REASONS = ["Yanlış cevap", "Birden çok doğru şık", "Metinde yok / uydurma", "Çok kolay / ipucu veriyor",
                  "Belirsiz soru", "Anlatım / dil hatası", "Önemsiz ayrıntı"]


def save_decision(item: dict, decision: str, note: str, source: str, reasons: list[str] | None = None,
                  user: str | None = None) -> None:
    """user: kararı veren. Karar ortak havuzu etkiler (herkes için); kimin verdiği kayıtta kalır."""
    rec = {"id": item["id"], "decision": decision, "note": note.strip(), "reasons": reasons or [],
           "time": time.strftime("%Y-%m-%d %H:%M:%S"),
           "set": source, "model": item.get("model"), "question": item["q"].get("question"),
           "system_label": item.get("verification", {}).get("label"),
           "flags": item.get("check", {}).get("flags", [])}
    if user:
        rec["user"] = user
    jsonl.append(REVIEWS, [rec])


def _pdf_for(doc_stem: str) -> Path | None:
    hits = [p for p in DOCS.glob("*.pdf") if p.stem == doc_stem]
    return hits[0] if hits else None


def _page_tokens(page: pymupdf.Page) -> tuple[list, list[tuple[str, tuple[int, ...]]]]:
    """Sayfanın kelimeleri ve normalize edilmiş belirteçleri; her belirteç hangi kelime(ler)den geldiğini bilir.
    Satır sonunda bölünmüş kelime ('bü-' + 'tün') tek belirteç olur ve iki kelimeyi birden işaretler."""
    words = page.get_text("words")  # (x0, y0, x1, y1, metin, blok, satır, sıra)
    toks, i = [], 0
    while i < len(words):
        w = words[i][4]
        if w.endswith("-") and i + 1 < len(words) and words[i + 1][4][:1].islower():
            toks += [(t, (i, i + 1)) for t in norm(w[:-1] + words[i + 1][4]).split()]
            i += 2
            continue
        toks += [(t, (i,)) for t in norm(w).split()]
        i += 1
    return words, toks


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 4 and long_.startswith(short) and len(short) >= 0.7 * len(long_)  # Türkçe ek farkı


def _align(q: list[str], toks: list[tuple[str, tuple[int, ...]]]) -> list[int]:
    """Yerel hizalama (Smith-Waterman, kelime düzeyinde): alıntının kelimelerini sayfanın kelime dizisinde, araya
    giren birkaç kelimeye (kesir çizgisi, '=' işareti, satır sonu) izin vererek bulur. Eşleşen belirteç konumları."""
    m, n = len(q), len(toks)
    H = [[0] * (n + 1) for _ in range(m + 1)]
    best, bi, bj = 0, 0, 0
    for i in range(1, m + 1):
        qi, row, prev = q[i - 1], H[i], H[i - 1]
        for j in range(1, n + 1):
            v = max(0, prev[j - 1] + (2 if _same(qi, toks[j - 1][0]) else -1), prev[j] - 1, row[j - 1] - 1)
            row[j] = v
            if v > best:
                best, bi, bj = v, i, j
    out, i, j = [], bi, bj
    while i > 0 and j > 0 and H[i][j] > 0:
        if _same(q[i - 1], toks[j - 1][0]) and H[i][j] == H[i - 1][j - 1] + 2:
            out.append(j - 1)
            i, j = i - 1, j - 1
        elif H[i][j] == H[i - 1][j] - 1:
            i -= 1
        else:
            j -= 1
    return out[::-1]


# Formül yedeği. Görsel okuma formülü düz yazar ('a1/a2 = b1/b2 ≠ c1/c2', '\alpha \cdot x_i^{1,t+1}'); PDF'in metin
# katmanında aynı formül parçalanmış durur (kesirler alt alta: 'a a b b c c 2 1 2 1 2 1', bu fontta '≠' yerine '!').
# Kelime hizalaması bunu bulamıyordu: havuzun 788 sorusunda 44 kanıt metin katmanı olan sayfada işaretlenemiyordu
# (48'i metin katmanı olmayan, resim slayt).
_TEX = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ",
        "pi": "π", "sigma": "σ", "phi": "φ", "omega": "ω", "neq": "≠", "ne": "≠", "leq": "≤", "le": "≤", "geq": "≥",
        "ge": "≥", "in": "∈", "emptyset": "∅", "varnothing": "∅", "infty": "∞"}
_MTOK = re.compile(r"[^\W\d_]+|\d|[=≠<>≤≥∈∅∞]")


def _math_tokens(s: str) -> list[str]:
    """Formül yedeğinin belirteçleri: harf öbekleri, tek tek rakamlar ve ilişki işaretleri. LaTeX komutu sembole
    çevrilir ya da atılır (\\alpha → α, \\cdot → yok); alt/üst simgeler düz rakam (NFKC: x₁² → x12 → x 1 2).
    '(n choose r)' görsel okumanın kombinasyon yazımı: PDF'te alt alta n ve r, 'choose' yok."""
    s = re.sub(r"\\([a-zA-Z]+)", lambda m: f" {_TEX.get(m.group(1), '')} ", s)
    s = re.sub(r"\bchoose\b", " ", s)
    s = tr_lower(unicodedata.normalize("NFKC", s)).replace("ı", "i")
    return _MTOK.findall(s)


def _bag_window(q: list[str], toks: list) -> list[int]:
    """Sırasız eşleşme: sayfada alıntıyla en çok ortak belirteci (çokluğuyla) taşıyan EN KISA bölge (alıntının en çok
    ~1,6 katı). Kesirler PDF'te dağınık sırayla durur ('a1/a2' → 'a a … 2 1'); sıralı hizalama yarısını buluyordu.
    '=' ve '≠' sayıldığı için aynı harfli komşu satırlar (eşit / eşit değil) ayrılır; en kısa bölge seçildiği için iki
    komşu satırı birden kapsayan pencere kazanamaz. Alıntının en az %70'i bulunmalı. Kayan sayaç: pencere boyu başına
    sayfa bir kez taranır."""
    from collections import Counter
    need = Counter(q)
    best = (0, 0, 0)  # (bulunan, -boy, -başlangıç): önce en çok bulunan, sonra en kısa, sonra en önce
    for size in range(len(q), min(len(toks), int(len(q) * 1.6) + 2) + 1):
        have, hit = Counter(), 0
        for j, (t, _) in enumerate(toks):
            if have[t] < need[t]:
                hit += 1
            have[t] += 1
            if j >= size:
                old = toks[j - size][0]
                have[old] -= 1
                if have[old] < need[old]:
                    hit -= 1
            if j >= size - 1 and (hit, -size, -(j - size + 1)) > best:
                best = (hit, -size, -(j - size + 1))
    hit, size, at = best[0], -best[1], -best[2]
    if hit < 0.7 * len(q):
        return []
    left, out = Counter(need), []
    for j in range(at, min(len(toks), at + size)):
        if left[toks[j][0]] > 0:
            left[toks[j][0]] -= 1
            out.append(j)
    return out


def _math_align(quote: str, page: pymupdf.Page, words: list) -> tuple[list[int], list]:
    """Formül yedeği: alıntıyı ve sayfayı _math_tokens'la önce sıralı (_align), tutmazsa sırasız (_bag_window)
    eşleştirir. Sırasız eşleşme yalnızca harfi olan alıntıda (rakam ağırlıklı tablo satırlarında her satır birbirine
    benzer). Sayfada tek başına duran '!' bazı fontlarda '≠' işaretidir. (eşleşen belirteç konumları, sayfa belirteçleri)"""
    toks = [(t, (i,)) for i, w in enumerate(words) for t in (["≠"] if w[4] == "!" else _math_tokens(w[4]))]
    q = _math_tokens(quote)
    if len(q) < 3 or not toks:
        return [], toks
    letters = sum(t.isalpha() for t in q) >= 3 and sum(t.isdigit() for t in q) <= len(q) / 2
    # Ayırt edici işaret varsa ('≠', '<', '∅'…) sırasız eşleşme önce: sıralı hizalama işaretin yerini kaçırınca
    # 'a₁/a₂ = b₁/b₂ ≠ c₁/c₂' ile '… = c₁/c₂' satırlarını eşit puanlıyor, ilkini (yanlış adımı) seçiyordu.
    matched = _bag_window(q, toks) if letters and any(t in "≠<>≤≥∈∅" for t in q) else []
    if not matched:
        matched = _align(q, toks)
        if len(matched) < 0.6 * len(q):
            matched = _bag_window(q, toks) if letters else []
    # En az bir gerçek kelime (iki harf ya da daha uzun) eşleşmeli: yalnızca x, 1, 2 gibi tek harf ve rakamla eşleşme
    # başka formüle kayıyordu (denetim, 18 yeni işaretin 4'ü: 'x₁² + x₂²' alıntısı 'kökler çarpımı' satırına, tablo
    # satırı boş bölgeye). Kelimesiz doğru formüller ('−1 < x < 0') de böylece işaretlenmez: yanlış yer gösterilmesin.
    if not any(len(toks[j][0]) >= 2 and toks[j][0].isalpha() for j in matched):
        return [], toks
    return matched, toks


def _highlight_rects(page: pymupdf.Page, quote: str) -> list[pymupdf.Rect]:
    """Kanıtı sayfada bul ve satır satır işaretlenecek dikdörtgenleri döndür.

    1. Alıntı sayfada birebir geçiyorsa harf düzeyinde kesin konum.
    2. Geçmiyorsa kelime düzeyinde hizalama: satır sonu tireleri, kesir gibi iki boyutlu formüller, görsel okumanın
       LaTeX'i ('\frac{100 \cdot a}{a+b}'), üst simgeler ('2ⁿ' ↔ '2n') ve noktalama farkları eşleşmeyi bozmaz.
       Önceki yöntem birebir parça arıyordu; formüllü alıntılarda yalnızca bir iki kelime işaretleniyordu.
    3. O da tutmazsa formül yedeği (_math_align): harf / rakam / ilişki işareti düzeyinde hizalama. Tek harfler her yerde
       geçtiği için eşleşme sayfanın küçük bir bölgesinde toplanmıyorsa (yüksekliğin %25'inden fazlasına yayılıyorsa)
       işaretlenmez: yanlış yeri işaretlemektense hiç işaretlememek.
    """
    quote = " ".join(quote.replace("|", " ").split())  # tablo alıntısı: Markdown çizgileri PDF'te yok
    if not quote:
        return []
    hits = page.search_for(quote)
    if hits:
        return hits
    q = norm(quote).split()
    words, toks = _page_tokens(page)
    if not words:
        return []
    matched = _align(q, toks) if q and toks else []
    math = len(matched) < max(2, 0.6 * len(q))
    if math:
        matched, toks = _math_align(quote, page, words)
        if not matched:
            return []
    # Uçlarda başka satıra taşan tek harflik eşleşmeleri at ('… a+b' alıntısının 'b'si alt satırdaki 'B maddesinin'e
    # yapışıyordu): kısa belirteç, komşu eşleşmeyle aynı satırda değilse alıntının parçası sayılmaz.
    # Formül yedeğinde yapılmaz: kesrin payı ve paydası zaten ayrı satırlarda (yerine yayılma denetimi, aşağıda).
    line_of = lambda j: words[toks[j][1][0]][5:7]
    while not math and len(matched) > 2 and len(toks[matched[-1]][0]) <= 2 and line_of(matched[-1]) != line_of(matched[-2]):
        matched.pop()
    while not math and len(matched) > 2 and len(toks[matched[0]][0]) <= 2 and line_of(matched[0]) != line_of(matched[1]):
        matched.pop(0)
    if math:  # kopuk eşleşme (iki satır yukarıdaki 'd₁ ve d₂'nin rakamları) işaretlenmez: eşleşmeler dikeyde ~1 satır
        # arayla birbirine bağlanır, en büyük bağlı küme kalır. Satır numarasıyla değil konumla: PDF dizgi formülünün
        # her harfini ayrı 'satır' sayıyor.
        box = {j: words[toks[j][1][0]] for j in matched}
        near = lambda a, b: abs((a[1] + a[3]) - (b[1] + b[3])) / 2 <= 1.3 * max(a[3] - a[1], b[3] - b[1]) \
            and abs((a[0] + a[2]) - (b[0] + b[2])) / 2 <= page.rect.width * 0.4
        groups, left = [], set(matched)
        while left:
            todo, group = [left.pop()], set()
            while todo:
                j = todo.pop()
                group.add(j)
                for k in [k for k in left if near(box[j], box[k])]:
                    left.discard(k)
                    todo.append(k)
            groups.append(group)
        main = max(groups, key=len)
        if len(main) < 2:
            return []
        matched = [j for j in matched if j in main]
    idx = sorted({w for j in matched for w in toks[j][1]})
    # Eşleşen kelimelerin arasındaki en çok 3 kelimelik boşluğu da işaretle ('=' işareti, kesrin paydası)
    fill = [w for a, b in zip(idx, idx[1:]) if 1 < b - a <= 4 for w in range(a + 1, b)]
    lines: dict[tuple[int, int], pymupdf.Rect] = {}
    for w in sorted(set(idx) | set(fill)):
        x0, y0, x1, y1, _, blk, ln, _ = words[w]
        r = pymupdf.Rect(x0, y0, x1, y1)
        lines[(blk, ln)] = lines[(blk, ln)] | r if (blk, ln) in lines else r
    if math and lines:
        span = pymupdf.Rect(next(iter(lines.values())))
        for r in lines.values():
            span |= r
        if span.height > page.rect.height * 0.25:
            return []
    return list(lines.values())


# İnceleme'deki sayfa görünümü. Sunucu kırpmaz: sayfayı (dikey sayfada boş kenarlar atılmış) çizer, yazı boyunu ve
# kanıtın yerini verir; yakınlaştırmayı alanın gerçek boyuna göre tarayıcı yapar (style.py.nr-zoom): sayfa bütün
# sığıp okunuyorsa bütün, okunmuyorsa kanıtın yazısı READ_FONT_PX olacak kadar yakın ve kanıt ortada.
READ_FONT_PX = 12   # kanıtın yazısı ekranda en az bu boyda
OUT_MIN, OUT_MAX = 1100, 2400  # çizim genişliği (px): yakınlaştırılmış hâl %150 ölçekli ekranda da keskin


def _content_box(page: pymupdf.Page) -> pymupdf.Rect:
    """Sayfanın dolu kısmı (metin blokları ve resimler, küçük kenar payıyla); boş kenar boşlukları gösterilmez.
    Dolu kısım sayfanın küçük bir parçasıysa (metni resim olan slayt: tek metin sayfa numarası) sayfanın tamamı."""
    box = None
    rects = [pymupdf.Rect(b[:4]) for b in page.get_text("blocks")] + [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()]
    for r in rects:
        if r.is_empty or r.is_infinite:
            continue
        box = r if box is None else box | r
    full = pymupdf.Rect(page.rect)
    if box is None or (box & full).get_area() < full.get_area() * 0.4:
        return full
    return (box + (-10, -10, 10, 10)) & full


def _font_size(page: pymupdf.Page, near: pymupdf.Rect | None) -> float | None:
    """Kanıtın çevresindeki yazının ortanca punto boyu (yoksa sayfanınki; metinsiz sayfada None)."""
    sizes, close = [], []
    for b in page.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            for s in line["spans"]:
                if s["text"].strip():
                    sizes.append(s["size"])
                    if near is not None and pymupdf.Rect(s["bbox"]).intersects(near + (-40, -40, 40, 40)):
                        close.append(s["size"])
    pick = sorted(close or sizes)
    return pick[len(pick) // 2] if pick else None


def render_evidence(item: dict, chunks: dict[str, dict]) -> tuple[bytes | None, str, dict]:
    """(jpeg, açıklama, yerleşim). Kanıt sayfası, kanıt sarıyla işaretlenmiş olarak; orijinal PDF değiştirilmez.
    Yerleşim (components.page_card → CSS): a = boy/en, ex/ey = kanıtın ortası (0-1), ef / pf = kanıt satırlarının /
    paragrafının genişliği (payıyla, sayfanın kesri), r = kanıtın yazısının READ_FONT_PX olduğu görüntü genişliği
    (px; yazı yoksa 0 → sayfa bütün)."""
    page_no = item.get("check", {}).get("evidence_page") or (item.get("pages") or [None])[0]
    cid = next(iter(item.get("chunk_ids") or []), None)
    if not page_no or not cid or cid not in chunks:
        return None, "Kanıt sayfası bulunamadı.", {}
    pdf = _pdf_for(chunks[cid]["doc"])
    if pdf is None:
        return None, "PDF dosyası bulunamadı.", {}
    doc = pymupdf.open(pdf)  # bellekte açılır; işaretleme diske yazılmaz
    page = doc[page_no - 1]
    rects = _highlight_rects(page, item["q"].get("evidence_quote", ""))
    for r in rects:
        page.add_highlight_annot(r)
    # Yatay sayfa (slayt) bütün: yazı kutusuna kırpılan slayt "yalnızca madde" gösteriyordu. Dikey sayfada boş kenarlar
    clip = pymupdf.Rect(page.rect) if page.rect.width >= page.rect.height else _content_box(page)
    ev = None
    for r in rects:
        ev = pymupdf.Rect(r) if ev is None else ev | r
    size = _font_size(page, ev) if ev is not None else None
    r_px = READ_FONT_PX / size * clip.width if size else 0.0
    z = min(OUT_MAX, max(OUT_MIN, 1.6 * r_px)) / clip.width
    img = page.get_pixmap(matrix=pymupdf.Matrix(z, z), annots=True, clip=clip).tobytes("jpeg", jpg_quality=88)
    fit = {"a": clip.height / clip.width, "ex": 0.5, "ey": 0.0, "ef": 1.0, "pf": 1.0, "r": r_px}
    if ev is not None:
        par = pymupdf.Rect(ev)  # kanıtın paragrafı: kanıta değen metin blokları (satırları kesilmesin)
        for b in page.get_text("blocks"):
            if pymupdf.Rect(b[:4]).intersects(ev):
                par |= pymupdf.Rect(b[:4])
        fit.update(ex=((ev.x0 + ev.x1) / 2 - clip.x0) / clip.width, ey=((ev.y0 + ev.y1) / 2 - clip.y0) / clip.height,
                   ef=min(1.0, (ev.width + 24) / clip.width), pf=min(1.0, (par.width + 24) / clip.width))
    src = next((c for c in chunks.values() if c["doc"] == chunks[cid]["doc"] and c["page"] == page_no), {})
    if rects:
        note = f"Sayfa {page_no} — kanıt sarıyla işaretli."
    elif src.get("source") == "vision" and len(page.get_text("words")) >= 15:  # metin katmanı var ama bozuk (formül)
        note = (f"Sayfa {page_no} — bu sayfanın metni görselden okundu; kanıt PDF'in kendi metninde farklı biçimde "
                "(ör. parçalanmış formül) duruyor, otomatik işaretlenemedi.")
    elif src.get("source") == "vision":
        note = f"Sayfa {page_no} — bu sayfanın metni görselden okundu; kanıt PDF'te metin olarak bulunmadığı için işaretlenemiyor."
    else:
        note = f"Sayfa {page_no} — kanıt sayfada otomatik işaretlenemedi (alıntı satırlara bölünmüş olabilir)."
    return img, note, fit


def agreement(items_by_id: dict[str, dict], decs: dict[str, dict]) -> dict:
    """Sistem etiketi × insan kararı: Adım 9'daki 'insan kabul oranı' ve 'doğrulayıcı isabeti'nin verisi."""
    table: dict[str, dict[str, int]] = {}
    for qid, d in decs.items():
        if qid not in items_by_id:
            continue
        lab = items_by_id[qid].get("verification", {}).get("label", "?")
        table.setdefault(lab, {"approve": 0, "reject": 0})
        table[lab][d["decision"]] = table[lab].get(d["decision"], 0) + 1
    return table
