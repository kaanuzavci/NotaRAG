"""Görselli sorular.

Akış (not başına bir kez, yüklemenin arka plan işi; pipeline._figures_bg):
  1. candidates: sayfalardaki şekil bölgeleri. İçerik resimleri (pdf_parser._content_images) ve vektör çizim kümeleri
     (slayta çizilmiş tablo, kutu dizisi, şema; ders_10'daki CRC bölmesi, SECDED tablosu). Slayt şablonu (sayfaların
     çoğunda aynı yerde duran çizim, sayfa boyu dikdörtgen) atılır. Bölge, yanındaki kısa etiket satırlarıyla genişler
     ("Alınan", "1. adım", sütun numaraları); slaytın açıklama paragrafları girmez (cevabı ele verirdi).
  2. describe (PROMPTS §2z, rol vision): kırpılmış şekil → soru sorulabilir mi + eksiksiz metin tarifi. Tek geçiş.
  3. question (§2zb, rol generate_batch, şekil resim olarak): yalnızca şekle bakarak cevaplanan bir çoktan seçmeli soru.
  4. Doğrulama: verify_item; farklı aileden doğrulayıcı (gpt-oss) resmi göremez, sayfa metni + şeklin tarifiyle çözer
     (verify.verify_item tarifi bağlama ekler). Zayıf nokta: tarif yanlışsa soru tutarlı ama yanlış olabilir.
Sorunun düzeyi üreticinin iddiası (cetvel ölçmez: çözücü modeller resmi görmüyor). Sınavda: request.prepare(figures=True)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from src import config

FIGURES = True        # yüklemede görselli soru üretimi
PER_DOC = 2  # yüklemede not başına görselli soru
DESCRIBE_MAX = 8      # en çok bu kadar aday şekle bakılır (en büyük / en dolu olanlardan)
TRIES = 4             # en çok bu kadar soru denenir
MIN_AREA = 0.05       # şeklin sayfaya oranı en az
TEMPLATE_SHARE = 0.3  # sayfaların bu kadarında aynı yerde duran çizim şablondur
NEAR_X, NEAR_Y = 90, 26  # bölgeye eklenen etiket satırının en çok uzaklığı (pt)
LABEL_MAX_W = 0.33    # etiket satırı sayfa genişliğinin en çok bu kadarı (paragraf satırı girmez)
TOP_LABEL_W = 60      # üstteki etiket en çok bu genişlikte (sütun numarası / kısa başlık; giriş cümlesi girmez)
MARGIN = 4
DIR = config.DATA_DIR / "figures"


def _rkey(r) -> tuple:
    return tuple(round(v) for v in r)


def _merge(rects: list) -> list:
    """Kesişen / dokunan bölgeleri birleştir."""
    import pymupdf
    out = [pymupdf.Rect(r) for r in rects]
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                if (out[i] + (-6, -6, 6, 6)).intersects(out[j]):
                    out[i] |= out[j]
                    del out[j]
                    changed = True
                    break
            if changed:
                break
    return out


def _with_labels(page, r):
    """Bölgeyi yanındaki kısa etiket satırlarıyla genişlet (satır / sütun adları); uzun paragraf satırı girmez."""
    W = page.rect.width
    import pymupdf
    lines = [pymupdf.Rect(ln["bbox"]) for b in page.get_text("dict")["blocks"] if b.get("type") == 0
             for ln in b["lines"]]
    out = pymupdf.Rect(r)
    for _ in range(2):
        zone = out + (-NEAR_X, -NEAR_Y, NEAR_X, NEAR_Y)
        for ln in lines:
            if ln.width <= LABEL_MAX_W * W and zone.intersects(ln) and not out.contains(ln):
                # etiket şeklin yanında ya da üstünde: dikeyde ya da yatayda şekille örtüşmeli
                if ln.y1 >= out.y0 - NEAR_Y and ln.y0 <= out.y1 + NEAR_Y and (
                        ln.x1 >= out.x0 - NEAR_X and ln.x0 <= out.x1 + NEAR_X):
                    # yalnızca solda satır adı ya da üstte kısa sütun başlığı; sağdaki metin açıklamadır
                    # (s.32: "Son pencere 1011 … 0000" cevabı veriyordu), üstteki uzun satır giriş cümlesi
                    left = ln.x1 <= out.x0 + 2 and ln.y0 < out.y1 and ln.y1 > out.y0
                    top = ln.y1 <= out.y0 + 2 and ln.x0 < out.x1 and ln.x1 > out.x0 and ln.width <= TOP_LABEL_W
                    if left or top:
                        out |= ln
    return out


def candidates(pdf: Path) -> list[dict]:
    """Şekil adayları [{page, rect, share, items}], puana göre (alan × çizim yoğunluğu), sayfa başına en büyüğü."""
    import pymupdf

    from src.ingestion import pdf_parser as P

    out = []
    with pymupdf.open(pdf) as doc:
        tpl = P._template_xrefs(doc)
        sig = Counter(_rkey(d["rect"]) for p in doc for d in p.get_drawings())
        common = {s for s, n in sig.items() if n >= TEMPLATE_SHARE * doc.page_count}
        for page in doc:
            W, H = page.rect.width, page.rect.height
            area = W * H
            dr = [d for d in page.get_drawings() if _rkey(d["rect"]) not in common
                  and not (d["rect"].width > .9 * W and d["rect"].height > .9 * H)]
            rects = list(P._content_images(page, tpl))
            if dr:
                try:
                    rects += [pymupdf.Rect(c) for c in page.cluster_drawings(drawings=dr, x_tolerance=12, y_tolerance=12)]
                except Exception:  # noqa: BLE001
                    pass
            best = None
            for r in _merge(rects):
                if r.get_area() < MIN_AREA * area or r.get_area() > 0.9 * area:
                    continue
                n = sum(1 for d in dr if r.contains(d["rect"]))
                score = r.get_area() / area * (1 + min(n, 40) / 10)
                if best is None or score > best[0]:
                    best = (score, r, n)
            if best:
                r = _with_labels(page, best[1]) & page.rect
                out.append({"page": page.number + 1, "rect": [round(v, 1) for v in r], "share": round(
                    r.get_area() / area, 3), "items": best[2], "score": round(best[0], 3)})
    return sorted(out, key=lambda c: -c["score"])


def crop(pdf: Path, page: int, rect: list[float], zoom: float = 2.0) -> bytes:
    import pymupdf
    with pymupdf.open(pdf) as doc:
        pg = doc[page - 1]
        clip = (pymupdf.Rect(rect) + (-MARGIN, -MARGIN, MARGIN, MARGIN)) & pg.rect
        return pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False).tobytes("jpg", jpg_quality=88)


def page_text(doc: str, page: int, chunks: dict[str, dict]) -> str:
    return "\n".join(c["text"] for c in chunks.values() if c.get("doc") == doc and c.get("page") == page)


def _fill(section: str, **kw) -> str:
    from src.prompts import load_prompt
    s = load_prompt(section)
    for k, v in kw.items():
        s = s.replace("{" + k + "}", str(v))
    return s


def describe(img: bytes, text: str, language: str = "tr") -> dict:
    from src.llm.router import call, parse_json
    lang = {"tr": "Turkish", "en": "English"}.get(language, language)
    r = call("vision", _fill("2z", output_language=lang, page_text=text[:6000] or "(empty)"), image=img,
             json_mode=True, max_tokens=3000)
    try:
        out = parse_json(r.text)
    except Exception:  # noqa: BLE001
        out = None
    return {**(out if isinstance(out, dict) else {"usable": False, "why": "JSON okunamadı"}), "model": r.model}


def question(doc: str, fig: dict, img: bytes, chunks: dict[str, dict], language: str = "tr") -> dict | None:
    """Şekil için bir soru → havuz kaydı (kod kontrolleri yapılmış, doğrulanmamış) ya da None."""
    from src.generation.generate import _postprocess
    from src.llm.router import call, parse_json

    lang = {"tr": "Turkish", "en": "English"}.get(language, language)
    text = page_text(doc, fig["page"], chunks)
    r = call("generate_batch", _fill("2zb", output_language=lang, title=fig.get("title") or "",
                                     description=fig["description"], page_text=text[:6000] or "(empty)"),
             image=img, json_mode=True, max_tokens=4000)
    try:
        raw = parse_json(r.text)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if not isinstance(raw, dict):
        return None
    real = [c for c in chunks.values() if c.get("doc") == doc and c.get("page") == fig["page"]]
    if not real:
        return None
    pseudo = {"id": f"{doc}:fig:p{fig['page']:03d}", "doc": doc, "page": fig["page"], "text": fig["description"]}
    unit = {"title": fig.get("title") or "Şekil", "pages": [fig["page"]], "chunks": real + [pseudo]}
    out = _postprocess([raw], unit, r.model)
    if not out:
        return None
    it = out[0]
    ck = it["check"]  # "Şekildeki …" atfı burada gerekli: bağlama atıf kontrolü uyarıya döner
    if "context_reference" in ck["rejected"]:
        ck["rejected"].remove("context_reference")
        ck["flags"].append("context_reference")
        if not ck["rejected"]:
            ck["status"] = "passed_checks"
    it["chunk_ids"] = [c["id"] for c in real]  # doğrulayıcı sayfa metnini görsün; tarif q.figure'dan eklenir
    it["q"]["pattern"] = "figure"
    it["q"]["figure"] = {"page": fig["page"], "rect": fig["rect"], "file": fig["file"], "title": fig.get("title"),
                         "kind": fig.get("kind"), "description": fig["description"]}
    it.update(material=f"{doc}:fig:p{fig['page']:03d}", slot_type="figure")
    return it


def make(doc: str, language: str = "tr", chunks: dict | None = None, n: int = PER_DOC, log=print) -> list[dict]:
    """Notun görselli soruları: adaylar → tarif → soru → doğrulama; doğrulananlardan en çok n. Envanter (adaylar ve
    tarifleri) data/figures/<belge>.json, kırpılmış şekiller data/figures/<belge>/p<sayfa>.jpg."""
    from src import review_store as rs
    from src.verification.verify import verify_item

    chunks = chunks or rs.load_chunks()
    pdf = config.DATA_DIR / "sample_docs" / f"{doc}.pdf"
    inv_path = DIR / f"{doc}.json"
    inv = json.loads(inv_path.read_text(encoding="utf-8")) if inv_path.exists() else {}
    cands = inv.get("candidates") or candidates(pdf)
    (DIR / doc).mkdir(parents=True, exist_ok=True)
    good, tried = [], 0
    for fig in cands[:DESCRIBE_MAX]:
        if len(good) >= n or tried >= TRIES:
            break
        fig["file"] = f"{doc}/p{fig['page']:03d}.jpg"
        img_path = DIR / fig["file"]
        img = crop(pdf, fig["page"], fig["rect"])
        img_path.write_bytes(img)
        if "usable" not in fig:
            d = describe(img, page_text(doc, fig["page"], chunks), language)
            fig.update({k: d.get(k) for k in ("usable", "kind", "title", "description", "why", "model")})
        if not fig.get("usable") or not str(fig.get("description") or "").strip():
            continue
        tried += 1
        it = question(doc, fig, img, chunks, language)
        if not it or it["check"]["status"] == "rejected":
            fig["result"] = "kod kontrolü"
            continue
        it["verification"] = verify_item(it, chunks, light=True)
        fig["result"] = it["verification"]["label"]
        if it["verification"]["label"] == "verified":
            good.append(it)
    DIR.mkdir(parents=True, exist_ok=True)
    inv_path.write_text(json.dumps({"candidates": cands}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"    görselli sorular: {len(cands)} aday şekil, {sum(bool(c.get('usable')) for c in cands)} uygun, "
        f"{tried} denendi, {len(good)} doğrulandı")
    return good


def add_to_pool(doc: str, items: list[dict], language: str = "tr") -> int:
    """Doğrulanan görselli soruları notun havuz dosyasına EKLER (üzerine yazmaz; aynı kimlik varsa atlanır)."""
    from src import pipeline
    from src.review_store import question_id
    out = pipeline.OUT / f"{doc}_{language}.jsonl"
    old = {question_id(json.loads(x)) for x in out.read_text(encoding="utf-8").splitlines() if x.strip()} \
        if out.exists() else set()
    new = [it for it in items if question_id(it) not in old]
    with out.open("a", encoding="utf-8") as f:
        for it in new:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    return len(new)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    d = sys.argv[1]
    if "--adaylar" in sys.argv:  # API'siz: yalnızca adaylar ve kırpılmış şekiller
        cs = candidates(config.DATA_DIR / "sample_docs" / f"{d}.pdf")
        (DIR / d).mkdir(parents=True, exist_ok=True)
        for c in cs:
            (DIR / d / f"aday_p{c['page']:03d}.jpg").write_bytes(
                crop(config.DATA_DIR / "sample_docs" / f"{d}.pdf", c["page"], c["rect"]))
        print(len(cs), "aday:", [(c["page"], c["share"], c["items"]) for c in cs[:12]])
    else:
        got = make(d)
        print("havuza eklendi:", add_to_pool(d, got))
