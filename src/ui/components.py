"""Ortak arayüz parçaları: sınav kâğıdı görünümünde soru kartı (İnceleme ve Sınav Hazırla sayfaları)."""

from __future__ import annotations

import base64
import re

from src.textnorm import pretty_math, stem_blocks
from src.ui import data, style

LETTERS = "ABCD"
TYPE_TR = {"multiple_choice": "Çoktan seçmeli", "short_answer": "Kısa cevap", "true_false": "Doğru / Yanlış"}
DIFF_TR = {"easy": "Kolay", "medium": "Orta", "hard": "Zor"}
# Düzey renkleri: sıralı veri (kolay < orta < zor) → tek ton, açıktan koyuya (dataviz yönergesi, "ordinal" doğrulayıcısı
# #FFFDF8 zeminde geçti: tekdüze açıklık, adım farkı ≥ 0,06, açık uç 2,08:1). Kimlik yalnızca renkte değil: lejantta ad
# ve sayı, yayın üzerinde ipucu.
LEVEL_COLORS = {"easy": "#86b6ef", "medium": "#2a78d6", "hard": "#184f95"}


def t(x) -> str:
    """Ekranda gösterilecek metin: LaTeX ve ^ gösterimi okunur Unicode (2^n → 2ⁿ, kesirler, x₁), HTML'e kaçışlı.
    Saklanan veri değişmez; yalnızca gösterim."""
    return style.esc(pretty_math(str(x)))


# Sayılı basit kesir (1/x, 11/15, x/2; en az bir yanı sayı): üst üste çizilir. İki yanı da harf olan ("G/Ç",
# "performans/watt") ya da tarih/yol gibi zincirler (1/2/3) dokunulmaz. İndisli değişken (a₁, aşağıda) de kesrin bir
# yanı olabilir: 'a1/a2' → a₁ üstte, a₂ altta.
_FRAC = re.compile(r"(?<![\w/.,])(-?\d+(?:,\d+)?|[A-Za-z][₀-₉]*)/(\d+(?:,\d+)?|[A-Za-z][₀-₉]*)(?![\w/])")
# İndisli değişken: tek küçük harf + 1-2 rakam, kendi başına ('a1', 'x2', 'd1') → alt simge (a₁). Büyük harf ('A4
# kâğıt') ve uzun kelime ('covid19') dokunulmaz; '#' sonrası atlanır: kaçışlı kesme işareti '&#x27;' içindeki 'x27'
# bozulmasın.
_IDX = re.compile(r"(?<![\w#₀-₉])([a-z])(\d{1,2})(?![\w])")
_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_UNSUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_SENT = re.compile(r"(?<=[.!?:;])\s+(?=[A-ZÇĞİÖŞÜ0-9(])")


def _idx(s: str) -> str:
    return _IDX.sub(lambda m: m.group(1) + m.group(2).translate(_SUB), s)


def _fmt(x: str) -> str:
    s = _idx(t(x))
    s = _FRAC.sub(lambda m: (f'<span class="nr-frac"><span>{m.group(1)}</span><span>{m.group(2)}</span></span>'
                             if m.group(1)[-1].isdigit() or m.group(2)[0].isdigit() else m.group(0)), s)
    # Alt simge karakterleri (₁) çoğu yazı tipinde, hele küçültülmüş kesrin içinde, okunmayacak kadar küçük: HTML <sub>
    return re.sub(r"[₀-₉]+", lambda m: f"<sub>{m.group(0).translate(_UNSUB)}</sub>", s)


def _tex(g: str) -> str:
    """Kesrin bir yanı LaTeX'te: alt simge rakamları _{…} olur (KaTeX Unicode alt simgeyi çizmiyor)."""
    return re.sub(r"[₀-₉]+", lambda m: "_{" + m.group(0).translate(_UNSUB) + "}", g)


def opt_md(x) -> str:
    """Şık düğmesinin yazısı (Streamlit Markdown): okunur Unicode + sayılı kesir LaTeX'le üst üste ($\\frac{a}{b}$).
    Düğme HTML almıyor; Markdown'daki LaTeX'i çiziyor. İndisli değişken kesirde a_{1}, kesir dışında a₁."""
    s = _idx(pretty_math(str(x)))
    return _FRAC.sub(lambda m: (f"$\\dfrac{{{_tex(m.group(1))}}}{{{_tex(m.group(2))}}}$"  # boyu style.py (.st-key-nr_opts .katex)
                                if m.group(1)[-1].isdigit() or m.group(2)[0].isdigit() else m.group(0)), s)


def q_html(text) -> str:
    """Soru metni, sınav kâğıdı düzeninde: öncüller (I., II., … V.) ve satır başı etiketli maddeler ((X), 1., a), •) ayrı
    satırlarda, etiketler hizalı; soru cümlesi (sondaki "…?") kalın; paragraflar korunur; sayılı kesirler üst üste.
    HTML'de satır sonları yok sayıldığı için önceden metin tek paragraf hâlinde akıyordu. Saklanan metin değişmez.
    Satır düzeni textnorm.stem_blocks'ta (basılı kâğıtla ortak)."""
    blocks = stem_blocks(text)
    ask = max((i for i, b in enumerate(blocks) if b[0] == "p" and "?" in b[1]), default=None)
    out, stmts = [], []
    for i, b in enumerate(blocks):
        if b[0] == "s":
            stmts.append(f'<div><b>{t(b[1])}</b><span>{_fmt(b[2])}</span></div>')
            continue
        if stmts:
            out.append(f'<div class="nr-stmts">{"".join(stmts)}</div>')
            stmts = []
        if i == ask:  # soru cümlesi: paragrafın son cümlesi; virgüllüyse ("… olduğuna göre, X kaçtır?") yalnız son parça
            parts = _SENT.split(b[1])
            head, last = " ".join(parts[:-1]), parts[-1]
            cut = last.rfind(", ")
            if cut > 0 and len(last[cut + 2:].split()) >= 3:
                head, last = (head + " " + last[:cut + 1]).strip(), last[cut + 2:]
            out.append(f'<p>{_fmt(head) + " " if head else ""}<b class="nr-ask">{_fmt(last)}</b></p>')
        else:
            out.append(f"<p>{_fmt(b[1])}</p>")
    if stmts:
        out.append(f'<div class="nr-stmts">{"".join(stmts)}</div>')
    return "".join(out)


def expected(q: dict) -> str:
    """Beklenen cevap; hesaplanmamış bir formülse değeri de: '9!/(3!·2!) = 30240' (öğrenci sayıyı yazabilsin)."""
    ans = str(q.get("answer", ""))
    if q.get("type") == "short_answer" and re.search(r"\d", ans) and re.search(r"[!/*·⋅^]|choose|C\(", ans):
        from src.grading import safe_value
        v = safe_value(ans)
        if v is not None and getattr(v, "is_number", False) and str(v) != ans.strip():
            return f"{t(ans)} = {t(v)}"
        if v is not None and getattr(v, "free_symbols", None):  # sembolik: sadeleşmiş hali (C(n, 2)·2 = n·(n − 1))
            import sympy as sp
            simple = str(sp.factor(sp.expand_func(v))).replace("**", "^").replace("*", "·")
            if simple.replace(" ", "") != ans.replace(" ", ""):
                return f"{t(ans)} = {t(simple)}"
    return t(ans)


def type_label(q: dict) -> str:
    return "Hesap sorusu" if q.get("compute") else TYPE_TR.get(q.get("type"), "?")


def _options(q: dict, reveal: bool, chosen=None) -> str:
    """Şıklar: yuvarlak harf + metin. reveal: doğru şık yeşil; chosen (öğrencinin cevabı) yanlışsa kırmızı."""
    if q.get("type") == "multiple_choice" and q.get("options"):
        opts = [(LETTERS[i], o, i == q.get("answer_index"), chosen == i) for i, o in enumerate(q["options"])]
    elif q.get("type") == "true_false":
        opts = [("D", "Doğru", q.get("answer") == "true", chosen == "true"),
                ("Y", "Yanlış", q.get("answer") == "false", chosen == "false")]
    else:
        if chosen is not None:
            mine = f'<span class="k">Senin cevabın</span>{t(chosen or "(boş)")}'
            body = mine + (f'<span class="k" style="margin-top:.5rem">Beklenen cevap</span>{expected(q)}'
                           if reveal else "")
        elif reveal:
            body = f'<span class="k">Beklenen cevap</span>{expected(q)}'
        else:
            body = '<span class="k">Cevap</span><span style="color:#9A9283">Kısa bir cevap yazılır.</span>'
        return f'<div class="nr-answer">{body}</div>'
    rows = []
    for letter, text, correct, picked in opts:
        cls = " ok" if reveal and correct else (" bad" if reveal and picked else "")
        tag = ("✓ Doğru cevap" if reveal and correct else ("Senin cevabın" if picked else ""))
        rows.append(f'<div class="nr-opt{cls}"><span class="l">{letter}</span><span>{_fmt(text)}</span>'
                    f'{f"<span class=ck>{tag}</span>" if tag else ""}</div>')
    # Seçilen yanlış şıkkın temsil ettiği hata (yeni sorularda option_notes; PROMPTS §2): "neden yanlış?"
    notes = q.get("option_notes") or []
    if reveal and isinstance(chosen, int) and chosen != q.get("answer_index") and chosen < len(notes) and notes[chosen]:
        rows.append(f'<div class="nr-why"><b>Bu şıkkı seçtiysen:</b> {t(notes[chosen])}</div>')
    return '<div class="nr-opts">' + "".join(rows) + "</div>"


def figure_html(item: dict) -> str:
    """Notun kendi sorusunun şekli (reader.figure_jpeg) ya da görselli sorunun kırpılmış şekli (q.figure,
    src/generation/figures.py), soru metninin altında; şekilsiz soruda boş."""
    if f := item["q"].get("figure"):
        from src.generation.figures import DIR
        p = DIR / f["file"]
        return (f'<div class="nr-fig"><img alt="Sorunun şekli (notun {f["page"]}. sayfası)" '
                f'src="data:image/jpeg;base64,{base64.b64encode(p.read_bytes()).decode()}"></div>' if p.exists() else "")
    page = (item.get("own") or {}).get("page")
    if item["q"].get("pattern") != "own_question" or not page:
        return ""
    from src.ui import reader
    d = next((x for x in data.documents() if x["stem"] == item.get("doc")), None)
    img = reader.figure_jpeg(d["file"], page, item["q"].get("question", "")) if d else None
    return (f'<div class="nr-fig"><img alt="Sorunun şekli (notun {page}. sayfası)" '
            f'src="data:image/jpeg;base64,{base64.b64encode(img).decode()}"></div>' if img else "")


def evidence_html(srcs: list[tuple[str, int | None]]) -> str:
    """Kaynak kutusu (data.sources): tek cümle eskisi gibi; birden çoksa her biri ayrı satırda, solda sayfası."""
    if len(srcs) <= 1:
        return f'<div class="nr-evidence"><span class="nr-hl">{t(srcs[0][0] if srcs else "")}</span></div>'
    rows = "".join(f'<div class="ev"><span class="pg">{f"s. {p}" if p else ""}</span><span><span class="nr-hl">{t(x)}'
                   f'</span></span></div>' for x, p in srcs)
    return f'<div class="nr-evidence">{rows}</div>'


def question_card(item: dict, number: int, reveal: bool = True, chosen=None, verdict: bool = True,
                  options: bool = True, topic: str = "", type_chip: bool = True, source: bool = True,
                  split: bool = False) -> str:
    """Soru kartı HTML'i. reveal=False: cevap/kanıt gizli. options=False: yalnızca soru (sınavda şıklar ayrı seçilir).
    topic: başlıkta tip ve zorluğun yanında konu (sınav sonucunda gözden geçirme). type_chip / source=False: tip
    etiketi ve kanıt alıntısı yok (İnceleme: yalnızca çoktan seçmeli, kanıt yandaki sayfada sarıyla işaretli).
    split: ana alan (.nr-main) ve sistemin kararı (.nr-foot) ayrı kutularda; İnceleme'de iki kartın ana alanları aynı
    boyda, alt satırlar ayrı hizalanır (style.py .nr-split)."""
    q, chk, ver = item["q"], item.get("check", {}), item.get("verification", {})
    chips = [type_label(q) if type_chip else "", DIFF_TR.get(q.get("difficulty"), ""), topic,
             "Notun kendi sorusu" if q.get("pattern") == "own_question" else "",  # 2026-10-21, own_questions
             f"{len(item['docs'])} not birlikte" if item.get("docs") else ""]  # 2026-12-23, generation/cross.py
    chips_html = "".join(f'<span class="nr-chip">{style.esc(c)}</span>' for c in chips if c)
    tail = ""
    if reveal:
        if q.get("solution"):
            steps = "".join(f"<li>{t(s)}</li>" for s in q["solution"])
            tail += f'<div class="nr-label">Çözüm</div><ol class="nr-solution">{steps}</ol>'
        if source:
            from src.ui.reader import pages_label
            for doc, srcs in data.by_note(item):  # iki notu birlikte isteyen soruda her notun kaynağı ayrı başlıkta
                pages = pages_label([p for _, p in srcs if p])
                where = " · ".join(x for x in (data.short(doc), pages) if x)
                label = ("Uygulanan kural" if q.get("compute") else "Kaynak") + ("lar" if len(srcs) > 1 else "")
                tail += (f'<div class="nr-label">{label}{f" · {style.esc(where)}" if where else ""}</div>'
                         f'{evidence_html(srcs)}')
    foot = (f'<div class="nr-verdict">{style.pill(ver.get("label", "?"))}<span>{style.esc(ver.get("why", ""))}</span></div>'
            if reveal and verdict else "")
    body = _options(q, reveal, chosen) if options else ""
    main = (f'<div class="nr-qhead"><span class="nr-qnum">SORU {number}</span>{chips_html}</div>'
            f'<div class="nr-q">{q_html(q.get("question", "(şema dışı)"))}</div>{figure_html(item)}{body}{tail}')
    if split:
        return f'<div class="nr-exam nr-split"><div class="nr-main">{main}</div><div class="nr-foot">{foot}</div></div>'
    return f'<div class="nr-exam">{main}{f"<div class=nr-grow></div>{foot}" if foot else ""}</div>'


# Bitiş özeti (kart oturumu ve sınav sonucu). Grafik ilkeleri (dataviz yönergesi): hikâye "nerede zorlandım?" →
# grup başına tek oran (isabet) ölçer çubuğuyla, tek seri → tek renk ve lejant yok; her değer yazılı (renk tek başına
# anlam taşımaz); büyük sayılar düz yazı tipiyle. Durum renkleri yalnızca etiketli kutucuklarda (doğru / yanlış / boş).
STATUS_DOT = {"Doğru": "#3B8D66", "Bildim": "#3B8D66", "Yanlış": "#C6503A", "Bilemedim": "#C6503A",
              "Boş": "#B9AF98", "Atladım": "#B9AF98"}
DIFF_ORDER = ["Kolay", "Orta", "Zor"]


def _rate(counts: list[int], skip_neutral: bool) -> tuple[int, int]:
    """(bilinen, payda). Kartta atlananlar paydaya girmez (değerlendirilmedi); sınavda boş yanlış sayılır."""
    return counts[0], counts[0] + counts[1] + (0 if skip_neutral else counts[2])


def _group(records: list[dict], key: str, labels: tuple[str, ...]) -> dict[str, list[int]]:
    agg: dict[str, list[int]] = {}
    for r in records:
        agg.setdefault(r[key] or "Belirsiz", [0] * len(labels))[labels.index(r["status"])] += 1
    return agg


def _detail(name: str, counts: list[int], labels: tuple[str, ...]) -> str:
    return style.esc(f"{name} — " + " · ".join(f"{lab}: {c}" for lab, c in zip(labels, counts)))


def _meter(name: str, counts: list[int] | None, labels: tuple[str, ...], skip_neutral: bool) -> str:
    if not counts or not sum(counts):
        return (f'<div class="nr-m none"><div class="t"><span class="nm">{style.esc(name)}</span><span class="v">–</span>'
                f'</div><div class="nr-track"></div><div class="c">bu turda yok</div></div>')
    good, total = _rate(counts, skip_neutral)
    pct = round(100 * good / total) if total else None
    extra = f" · {counts[2]} {labels[2].lower()}" if skip_neutral and counts[2] else ""
    return (f'<div class="nr-m" title="{_detail(name, counts, labels)}"><div class="t"><span class="nm">{style.esc(name)}</span>'
            f'<span class="v">{"–" if pct is None else f"%{pct}"}</span></div>'
            f'<div class="nr-track"><i style="width:{pct or 0}%"></i></div><div class="c">{good} / {total}{extra}</div></div>')


def _topic_row(name: str, counts: list[int], labels: tuple[str, ...], skip_neutral: bool) -> str:
    good, total = _rate(counts, skip_neutral)
    pct = round(100 * good / total) if total else None
    weak = '<b class="nr-weak">↻ tekrar et</b>' if pct is not None and pct < 50 else ""
    return (f'<div class="nr-tr" title="{_detail(name, counts, labels)}"><div class="nm"><span>{style.esc(name)}</span>{weak}</div>'
            f'<div class="nr-track"><i style="width:{pct or 0}%"></i></div>'
            f'<div class="v">{"–" if pct is None else f"%{pct}"}</div><div class="c">{good}/{total}</div></div>')


def summary_html(records: list[dict], labels: tuple[str, ...], *, title: str, note: str, hero_label: str,
                 hero_sub: str, extra_tile: tuple[str, str] | None = None,
                 skip_neutral: bool = False, topics_shown: int = 6) -> str:
    """records: [{"status": labels[i], "diff": "Kolay"…, "type", "topic"}] → tek özet kartı (HTML)."""
    counts = [sum(r["status"] == lab for r in records) for lab in labels]
    good, total = _rate(counts, skip_neutral)
    tiles = "".join(f'<div class="tile"><div class="k"><i style="background:{STATUS_DOT[lab]}"></i>{lab}</div>'
                    f'<div class="v">{c}</div></div>' for lab, c in zip(labels, counts))
    if extra_tile:
        tiles += f'<div class="tile"><div class="k">{style.esc(extra_tile[0])}</div><div class="v">{style.esc(extra_tile[1])}</div></div>'
    out = (f'<div class="nr-sum"><div class="title">{style.esc(title)}</div><div class="note">{style.esc(note)}</div>'
           f'<div class="head"><div class="hero"><div class="k">{style.esc(hero_label)}</div>'
           f'<div class="v">%{round(100 * good / total) if total else 0}</div><div class="d">{style.esc(hero_sub)}</div></div>'
           f'<div class="tiles">{tiles}</div></div>')
    diff = _group(records, "diff", labels)
    out += ('<div class="sec"><div class="h">Zorluğa göre</div><div class="meters">'
            + "".join(_meter(d, diff.get(d), labels, skip_neutral) for d in DIFF_ORDER) + "</div></div>")
    # "Soru tipine göre" bölümü kaldırıldı

    def weakness(kv: tuple[str, list[int]]) -> tuple[float, int]:
        g, t = _rate(kv[1], skip_neutral)
        return (g / t if t else 2.0, -sum(kv[1]))  # değerlendirilmemiş konu en sona
    rows = [_topic_row(n, c, labels, skip_neutral) for n, c in sorted(_group(records, "topic", labels).items(), key=weakness)]
    # Fazla konular katlanır; açılınca düğme listenin sonuna geçer ve "Daha az göster" olur. Sıra CSS'te (details[open]
    # esnek kutu, summary sonda)
    more = (f'<details class="nr-more"><summary><span class="m">+ {len(rows) - topics_shown} konu daha</span>'
            f'<span class="l">Daha az göster</span></summary>{"".join(rows[topics_shown:])}</details>'
            if len(rows) > topics_shown else "")
    out += (f'<div class="sec"><div class="h">Konulara göre<small>en çok zorlandığın önce</small></div>{"".join(rows[:topics_shown])}'
            f'{more}</div>')
    return out + "</div>"


def page_card(item: dict, png: bytes | None, note: str, reveal: bool = True, split: bool = False,
              view: dict | None = None) -> str:
    """Kaynak sayfa kartı (kanıt sarıyla işaretli sayfa görüntüsü; PNG ya da JPEG). split: question_card'daki gibi ana
    alan / alt not. view: yerleşim (review_store.render_evidence): sayfa alana bütün sığıp okunuyorsa bütün, yoksa
    okunur büyüklükte ve kanıt ortada (style.py .nr-zoom)."""
    page = item.get("check", {}).get("evidence_page")
    head = (f'<div class="nr-page-head"><span class="nr-qnum">KAYNAK{f" · S.{page}" if page else ""}</span>'
            f'<span class="doc">{style.esc(data.short(item.get("doc", "")))}</span></div>')
    if not reveal:
        frame = '<div class="hidden">Kaynak sayfa gizli.<br>Soruyu çözdükten sonra göster.</div>'
        note = "Cevap ve kanıt gizli."
    elif png:
        mime = "jpeg" if png[:2] == b"\xff\xd8" else "png"
        frame = f'<img alt="Kaynak sayfa" src="data:image/{mime};base64,{base64.b64encode(png).decode()}">'
        if view:
            css = ";".join(f"--{k}:{v:.4f}" for k, v in view.items())
            tip = '<span class="nr-zoom-tip">Tekerlek: yakınlaştır · sürükle: kaydır · çift tık: ilk hâli</span>'
            frame = f'<div class="nr-zoom" style="{css}">{frame}{tip}</div>'
    else:
        frame = f'<div class="hidden">{style.esc(note)}</div>'
    main, foot = f'{head}<div class="nr-page-frame">{frame}</div>', f'<div class="nr-page-note">{style.esc(note)}</div>'
    if split:
        return f'<div class="nr-page nr-split"><div class="nr-main">{main}</div><div class="nr-foot">{foot}</div></div>'
    return f'<div class="nr-page">{main}{foot}</div>'


# Kaynak sayfada fare tekerleğiyle yakınlaştırma. Görünmez bir CCv2 bileşeni sayfaya bir kez dinleyici ekler;
# dinleyiciler belgenin geneline bağlı ve yalnızca.nr-zoom içinde çalışır (kartlar st.markdown HTML'i, kendi
# betikleri çalışmaz). Kişinin ayarı resmin satır içi stilinde: yeni soruda resim değişince (load) silinir, CSS
# yerleşimi geri gelir. Tekerlek imlecin altındaki noktayı sabit tutar; en uzaktayken aşağı tekerlek sayfayı kaydırır
# (alan sayfayı tutsak etmesin).
_ZOOM_JS = """
export default function () {
  if (window.__nrZoom) return
  window.__nrZoom = true
  const box = (e) => e.target && e.target.closest ? e.target.closest(".nr-zoom") : null
  const geo = (z, img) => {
    const zr = z.getBoundingClientRect(), r = img.getBoundingClientRect()
    return { zr, W: zr.width, H: zr.height, l: r.left - zr.left, t: r.top - zr.top, w: r.width, h: r.height }
  }
  // alandan küçükse ortada; büyükse kenarı alanın içine taşmaz
  const fit = (pos, size, room) => size <= room ? (room - size) / 2 : Math.min(0, Math.max(room - size, pos))
  const put = (img, l, t, w, h) => {
    for (const [k, v] of [["left", l], ["top", t], ["width", w], ["height", h]]) img.style.setProperty(k, v + "px", "important")
  }
  const reset = (img) => {
    if (!img) return
    for (const k of ["left", "top", "width", "height"]) img.style.removeProperty(k)
    const z = img.closest(".nr-zoom")
    if (z) z.classList.remove("used")
  }
  document.addEventListener("wheel", (e) => {
    const z = box(e), img = z && z.querySelector("img")
    if (!img || !img.naturalWidth || e.ctrlKey) return
    const g = geo(z, img), a = g.h / g.w
    const minW = Math.min(g.W, g.H / a), maxW = Math.max(g.W, img.naturalWidth * 1.25)
    const step = Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.0015))
    const w = Math.min(maxW, Math.max(minW, g.w * step))
    if (e.deltaY > 0 && w >= g.w - 0.5) return
    e.preventDefault()
    if (Math.abs(w - g.w) < 0.5) return
    const k = w / g.w, h = w * a, cx = e.clientX - g.zr.left, cy = e.clientY - g.zr.top
    put(img, fit(cx - (cx - g.l) * k, w, g.W), fit(cy - (cy - g.t) * k, h, g.H), w, h)
    z.classList.add("used")
  }, { passive: false })
  let drag = null
  document.addEventListener("pointerdown", (e) => {
    const z = box(e), img = z && z.querySelector("img")
    if (!img || e.button !== 0) return
    e.preventDefault()
    drag = { z, img, x: e.clientX, y: e.clientY, g: geo(z, img) }
    z.classList.add("drag")
  })
  document.addEventListener("pointermove", (e) => {
    if (!drag) return
    const { img, g } = drag
    put(img, fit(g.l + e.clientX - drag.x, g.w, g.W), fit(g.t + e.clientY - drag.y, g.h, g.H), g.w, g.h)
    drag.z.classList.add("used")
  })
  const stop = () => { if (drag) { drag.z.classList.remove("drag"); drag = null } }
  document.addEventListener("pointerup", stop)
  document.addEventListener("pointercancel", stop)
  document.addEventListener("dblclick", (e) => { const z = box(e); if (z) reset(z.querySelector("img")) })
  document.addEventListener("load", (e) => {
    if (e.target.tagName === "IMG" && e.target.closest(".nr-zoom")) reset(e.target)
  }, true)
}
"""


def page_zoom() -> None:
    """Kaynak sayfa alanlarına tekerlekle yakınlaştırma, sürükleme ve çift tıkla sıfırlama ekler (yukarıda). Sayfada bir
    kez çağrılır; bileşenin kendisi görünmez (style.py .st-key-nr_zoom_js)."""
    from src.ui.shelf import Component
    global _ZOOM
    if _ZOOM is None:
        _ZOOM = Component("nr_zoom", html="<span></span>", css="", js=_ZOOM_JS)
    _ZOOM(key="nr_zoom_js", data={})


_ZOOM = None
