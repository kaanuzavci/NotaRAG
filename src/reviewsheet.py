"""Son tekrar kâğıdı: sınavdan hemen önce bakılacak TEK sayfa (A4 PDF). LLM yok.

İçinde yalnızca kişinin kendi eksikleri var: üstte karıştırdığı kavram çiftleri (src/confusions.py), altında hâlâ düzeltmediği
yanlışların (yer kalırsa boşların) notundaki kaynak cümlesi, sayfa numarası ve takıldığı nokta; not ve konu başlıkları altında.
Aynı cümle bir kez yazılır. Yazı boyu sayfaya sığana kadar küçülür (FONT_MIN altına inmez); yine sığmazsa sondan bilgi çıkar
ve kaç bilginin dışarıda kaldığı sayfada yazar: kâğıt ikinci sayfaya taşmaz.
Yerleşim ölçümü ve yazı kaçışları sınav kâğıdıyla ortak (src/exampaper.py)."""

from __future__ import annotations

from src.exampaper import INK, _e, _measure
from src.textnorm import normalize_for_match as norm

FONT_MAX, FONT_MIN = 10.0, 7.5
MAX_FACTS, MAX_PAIRS = 60, 8
FRAGMENT_WORDS, ASK_MAX = 6, 170  # bundan kısa alıntı parça sayılır; soru bundan uzunsa kâğıda yazılmaz
PAGE_W, PAGE_H, M, GAP = 595, 842, 34, 18
COL = (PAGE_W - 2 * M - GAP) / 2


def pick(facts: list[dict]) -> list[dict]:
    """Aynı cümleyi bir kez alır; çok yanlış yapılan, sonra yanlış (boş değil), sonra yeni olan önce."""
    out, seen = [], set()
    for f in sorted(facts, key=lambda f: (-f["n"], f["kind"] != "bad", -f["t"])):
        k = norm(f["text"])
        if k and not any(k in s or s in k for s in seen):
            seen.add(k)
            out.append(f)
    return out[:MAX_FACTS]


def sentence(text: str, q: dict) -> str:
    """Kâğıtta tek başına anlaşılan bilgi: kaynak cümle; slayttan kopmuş parçaysa ("Genellikle işlemciden dışarı", tablo
    satırı) kısa soru ve cevabı. Soru da uzunsa atlanır (boş döner)."""
    text = str(text).strip()
    if "|" not in text and (len(text.split()) >= FRAGMENT_WORDS or any(c in text for c in "=<>≤≥⇔")):
        return text
    ask, k = str(q.get("question") or "").strip(), q.get("answer_index")
    if q.get("type") == "multiple_choice" and k is not None and len(ask) <= ASK_MAX and "\n" not in ask:
        return f"{ask} → {q['options'][k]}"
    return ""


def _css(font: float) -> str:
    return (f"body {{ font-family: sans-serif; font-size: {font}pt; color: {INK}; line-height: 1.22; }} p {{ margin: 0; }}"
            f".dc {{ font-size: {font * 1.08:.1f}pt; font-weight: bold; color: #FFFFFF; background-color: #1F3A5F; padding: 2pt 5pt; margin: {font * .5:.1f}pt 0 {font * .35:.1f}pt 0; }}"
            f".tp {{ font-weight: bold; color: #1F3A5F; margin: {font * .3:.1f}pt 0 {font * .15:.1f}pt 0; }}"
            f".f {{ margin-left: {font * .95:.1f}pt; text-indent: -{font * .95:.1f}pt; }}"
            f".w {{ margin-left: {font * .95:.1f}pt; color: #A5331F; font-size: {font * .92:.1f}pt; }} .s {{ color: #6B6F7B; font-size: {font * .85:.1f}pt; }}")


def _blocks(facts: list[dict]) -> list[str]:
    """Konu başına bir blok (en çok 4 bilgi); not ve konu başlığı kendi ilk bilgisine yapışıktır (sütun sonunda yalnız kalmaz)."""
    docs: dict[str, dict[str, list[dict]]] = {}
    for f in facts:
        docs.setdefault(f["doc"], {}).setdefault(f["topic"], []).append(f)
    out = []
    for doc, topics in docs.items():
        for i, (topic, rows) in enumerate(topics.items()):
            for j, f in enumerate(rows):
                head = (f'<p class="dc">{_e(doc)}</p>' if i == j == 0 else "") + (f'<p class="tp">{_e(topic)}</p>' if j == 0 else "")
                if j % 4 == 0:
                    out.append("")
                page = f' <span class="s">s.{f["page"]}</span>' if f.get("page") else ""
                trap = f'<p class="w">{_e(f["trap"])}</p>' if f.get("trap") else ""
                out[-1] += (f'{head}<p class="f">• {_e(f["text"])}{page}</p>{trap}')
    return out


def _place(blocks: list[str], font: float, top: float) -> list[tuple] | None:
    """[(sütun, y, yükseklik)] ya da tek sayfaya sığmıyorsa None."""
    css, gap, bottom, col, y, out = _css(font), font * .32, PAGE_H - M - 16, 0, top, []
    for b in blocks:
        h = _measure(b, COL, css) + 1
        if y + h > bottom:
            col, y = col + 1, top
            if col == 2 or y + h > bottom:
                return None
        out.append((col, y, h))
        y += h + gap
    return out


def _pairs_html(pairs: list[dict]) -> str:
    def cell(name: str, text: str) -> str:
        if text.lower().startswith(name.lower() + ":"):  # "NameError: Raised when…": ad iki kez yazılmasın
            text = text[len(name) + 1:].strip()
        return f'<td width="50%"><b>{_e(name)}</b>{": " + _e(text) if text else ""}</td>'
    rows = "".join(f'<tr>{cell(p["right"], p["right_text"])}{cell(p["mine"], p["mine_text"])}</tr>' for p in pairs)
    return f'<p class="h">Karıştırdıkların</p><table>{rows}</table>'


_PAIR_CSS = (f"body {{ font-family: sans-serif; font-size: 8.4pt; color: {INK}; line-height: 1.22; }} p.h {{ font-size: 10pt; font-weight: bold; color: #A5331F; margin: 0 0 3pt 0; }}"
             "table { width: 100%; } td { border-bottom: .5pt solid #D9CDB4; padding: 2.5pt 6pt 2.5pt 0; vertical-align: top; }")
_HEAD_CSS = (f"body {{ font-family: sans-serif; color: {INK}; }} h1 {{ font-size: 17pt; margin: 0; }} p {{ font-size: 9pt; color: #4A5163; margin: 2pt 0 0 0; }}")


def build(title: str, date: str, facts: list[dict], pairs: list[dict]) -> tuple[bytes, dict]:
    """facts: [{doc, topic, text, page, trap, kind, n, t}], pairs: [{right, right_text, mine, mine_text}] →
    (pdf, {facts: sayfadaki bilgi, left: sığmayan, pairs, font})."""
    import pymupdf
    facts, pairs = pick(facts), pairs[:MAX_PAIRS]
    if not facts and not pairs:
        raise ValueError("Kâğıda konacak yanlış yok.")
    width, y = PAGE_W - 2 * M, M + 44
    ph = _measure(_pairs_html(pairs), width, _PAIR_CSS) + 2 if pairs else 0
    while pairs and ph > PAGE_H * .4:  # çiftler sayfayı kaplamasın
        pairs = pairs[:-1]
        ph = _measure(_pairs_html(pairs), width, _PAIR_CSS) + 2
    top, keep, font = y + (ph + 12 if pairs else 0), list(facts), FONT_MAX
    while True:
        blocks = _blocks(keep)
        placed = _place(blocks, font, top)
        if placed is not None:
            break
        if font > FONT_MIN:
            font = round(font - .5, 1)
        else:
            keep = keep[:-max(1, len(keep) // 20)]
    left = len(facts) - len(keep)
    doc = pymupdf.open()
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    page.insert_htmlbox(pymupdf.Rect(M, M, PAGE_W - M, M + 38), f'<h1>Son tekrar kâğıdı</h1><p>{_e(title)} · {_e(date)}</p>', css=_HEAD_CSS)
    page.draw_line((M, y - 5), (PAGE_W - M, y - 5), color=(.2, .22, .3), width=1.1)
    if pairs:
        page.insert_htmlbox(pymupdf.Rect(M, y, PAGE_W - M, y + ph + 4), _pairs_html(pairs), css=_PAIR_CSS)
    css = _css(font)
    for b, (col, by, h) in zip(blocks, placed):
        x = M + col * (COL + GAP)
        page.insert_htmlbox(pymupdf.Rect(x, by, x + COL, by + h + 5), b, css=css)
    if any(c == 1 for c, _, _ in placed):
        page.draw_line((PAGE_W / 2, top), (PAGE_W / 2, PAGE_H - M - 16), color=(.8, .78, .72), width=.6)
    more = f"Sığmayan {left} bilgi yanlış defterinde. " if left else ""
    page.insert_htmlbox(pymupdf.Rect(M, PAGE_H - M - 10, PAGE_W - M, PAGE_H - M + 6),
                        f'<p style="font-family:sans-serif;font-size:7.5pt;color:#6B6F7B;margin:0">{more}Cümleler kendi notlarından; s. = notun sayfası · NotaRAG</p>')
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out, {"facts": len(keep), "left": left, "pairs": len(pairs), "font": font}
