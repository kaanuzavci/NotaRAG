"""Rapor: sistem nasıl çalışıyor, ne kadar iyi (ekran src/ui/reportview.py). LLM yok; ölçümler eval/sonuclar_*.json'dan, geri
kalanı canlı kayıtlardan. Bu sayfa yalnızca veriyi hazırlar.
"""

import base64
import hashlib
import json

import pymupdf
import streamlit as st

from src import config
from src import request as R
from src.ui import components as C
from src.ui import data, reportview, style

EXAMPLE = "b7312a2353b4"  # yolculuğu gösterilen soru (ders 10, Hamming uzaklığı); havuzda yoksa ilk uygun hesap sorusu

_CSS = """<style>
.block-container { max-width: none; width: min(1240px, calc(100vw - 300px)); margin: 0 auto; padding-left: 2.5rem; padding-right: 2.5rem; }
@media (max-width: 768px) { .block-container { width: 100%; padding-left: 1rem; padding-right: 1rem; } }
</style>"""


# ---------------------------------------------------------------- bir sorunun yolculuğu

def _picture(doc: pymupdf.Document, page: int, width: int, quote: str = "", cut: bool = False) -> str:
    """Sayfanın görüntüsü (data URL). quote: sarıyla işaretlenen cümle; cut: yalnızca o cümlenin çevresi ("" = bulunamadı)."""
    pg = doc[page - 1]
    clip = pymupdf.Rect(pg.rect)
    if quote:
        from src.review_store import _highlight_rects
        rects = _highlight_rects(pg, quote)
        for r in rects:
            pg.add_highlight_annot(r)
        if cut:
            if not rects:
                return ""
            mid, h = (min(r.y0 for r in rects) + max(r.y1 for r in rects)) / 2, clip.width * .25
            top = min(max(0, mid - h * .55), max(0, clip.height - h))
            clip = pymupdf.Rect(0, top, clip.width, top + h)
    z = width / clip.width
    img = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=clip, alpha=False, annots=True).tobytes("jpg", jpg_quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(img).decode("ascii")


def _usable(it: dict | None) -> bool:
    q, c = (it or {}).get("q", {}), (it or {}).get("check", {})
    return bool(q.get("type") == "multiple_choice" and c.get("evidence_page") and (c.get("computed") or {}).get("key_ok")
                and not (it or {}).get("docs")
                and it["verification"].get("label") == "verified" and it["verification"].get("option_verdicts")
                and (data.DOCS_DIR / f"{it['doc']}.pdf").exists())


def _found(doc: str, page: int, topic: str) -> list[dict]:
    """Bu konu için bir sınav isteğinde aramanın bulduğu sayfalar (kayıtlı istekten; sorunun sayfası aralarında)."""
    for f in sorted(config.DATA_DIR.glob("requests/*.json"), reverse=True):
        text = f.read_text(encoding="utf-8")
        if f'"{doc}"' not in text or topic not in text:
            continue
        hits = [h for h in (json.loads(text).get("sources") or {}).get(topic, []) if h["doc"] == doc and "distance" in h]
        if any(h["page"] == page for h in hits):
            return hits[:4]
    return []


@st.cache_data(ttl=3600, show_spinner=False)
def _example() -> dict | None:
    """Örnek sorunun altı durakta gerçekten başına gelenler (kayıtlardan)."""
    from src.mastery import topic_of
    items = R.all_items()
    it = items.get(EXAMPLE) if _usable(items.get(EXAMPLE)) else next((x for x in items.values() if _usable(x)), None)
    if not it:
        return None
    stem, q, chk, ver = it["doc"], it["q"], it["check"], it["verification"]
    page, topics = chk["evidence_page"], data.topics(stem)
    topic = topic_of(page, topics)
    lines = [x.strip() for c in data.chunks().values() if c["doc"] == stem and c["page"] == page for x in c["text"].splitlines() if x.strip()]
    table = [[c.strip() for c in x.strip("|").split("|")] for x in lines if x.startswith("|") and not set(x) <= set("|:- ")]
    text = [x for x in lines if not x.startswith("|")]
    key, val = q["answer_index"], (chk["computed"].get("value") or "").strip()
    checks = [["Dayanak cümle sayfada birebir var" if chk.get("evidence_match") == "exact" else "Dayanak cümle sayfada bulundu", f"Sayfa {page}"],
              [f"Program hesabı yaptı, sonuç {C.t(val)}", "Cevap anahtarıyla aynı"],
              ["Öteki şıkların hiçbiri bu sonuca eşit değil", ""] if not chk["computed"].get("others_equal") else None]
    with pymupdf.open(data.DOCS_DIR / f"{stem}.pdf") as d:
        found = [{"page": h["page"], "near": round(100 * (1 - h["distance"])), "img": _picture(d, h["page"], 560)}
                 for h in _found(stem, page, topic)]
        img, n = _picture(d, page, 1100), len(d)
        cut = _picture(d, page, 1300, q.get("evidence_quote", ""), cut=True)
    return {"name": data.short(stem), "page": page, "pages": n, "img": img, "cut": cut, "found": found, "topic": topic,
            "topics": [{"title": t["title"], "pages": t["pages"]} for t in topics[:12]],
            "head": text[0] if text else "", "lines": [x[:110] + ("…" if len(x) > 110 else "") for x in text[1:2]],
            "table": [r[:4] for r in table[:3]], "q": C.q_html(q["question"]), "opts": [C._fmt(o) for o in q["options"]],
            "key": key, "steps": [C.t(s) for s in (q.get("solution") or [])[:3]], "quote": C.t(q.get("evidence_quote", "")),
            "checks": [c for c in checks if c], "writer": it.get("model", "").split("/")[-1],
            "solver": ver.get("verifier", "").split("/")[-1],
            "verdicts": [ver["option_verdicts"].get("ABCDEFGH"[i]) == "correct" for i in range(len(q["options"]))]}


def _totals() -> dict:
    docs = data.documents()
    qs = data.all_questions(include_pilot=False) or data.all_questions()
    return {"pages": sum(d["pages"] for d in docs), "vision": sum(d["vision_pages"] for d in docs),
            "topics": sum(len(data.topics(d["stem"])) for d in docs if d["chunks"]), "chunks": sum(d["chunks"] for d in docs),
            "made": len(qs), "passed": sum(q.get("check", {}).get("status") != "rejected" for q in qs),
            "verified": sum(q.get("verification", {}).get("label") == "verified" for q in qs)}


# ---------------------------------------------------------------- ölçümler (dosyası olmayan ölçüm None: karnede görünmez)

MODES = [("dense", "Anlama göre, sistemin kullandığı", "vektör"), ("hybrid_nolang", "Anlam ve kelime birlikte", "hibrit"),
         ("hybrid", "Birlikte, önce sorunun dilindeki notlar", "hibrit, dil kuralı"), ("bm25", "Kelimenin ilk beş harfine göre", "BM25, F5"),
         ("bm25_plain", "Kelimeye göre", "BM25")]
GROUPS = [("all", "Hepsi", lambda g: g == "TÜMÜ"), ("tr", "Türkçe not", lambda g: "tr→tr" in g),
          ("en", "Farklı dilde", lambda g: "tr→en" in g), ("enen", "İngilizce", lambda g: "en→en" in g),
          ("two", "İki belge", lambda g: "iki belge" in g)]


def _search() -> dict | None:
    r = data.eval_json("sonuclar_retrieval")
    if not r:
        return None
    out = []
    for key, name, match in GROUPS:
        gs = [v for g, v in r["groups"].items() if match(g)]
        if gs:
            out.append({"key": key, "name": name, "n": int(sum(next(iter(g.values()))["n"] for g in gs)),
                        "rows": [{"name": label, "tech": tech, **{f"at{k}": int(sum(g[m][f"@{k}"] for g in gs)) for k in (1, 3, 5)}}
                                 for m, label, tech in MODES if all(m in g for g in gs)]})
    return {"groups": out}


def _source() -> dict | None:
    r = data.eval_json("sonuclar_uretim_kaynak_etkisi")
    names = {"kaynaksiz": ("Not verilmeden", "Kendi bilgisinden yazdı"), "rag": ("Doğru sayfalarla", "Sistemin yolu"),
             "yanlis": ("Yanlış sayfalarla", "Başka konudan verildi")}
    return r and {"rows": [{"name": a, "sub": b, **r[k]} for k, (a, b) in names.items()]}


def _trap() -> dict | None:
    r, plain = data.eval_json("sonuclar_dogrulama_guveni"), data.eval_json("sonuclar_duyarlilik")
    if not r:
        return None
    names = {"iki_dogru": ("İki doğru şık", "Bir çeldirici de doğru"), "ayrinti": ("Yanlış ayrıntı", "Doğru şık bozuldu"),
             "belirsiz": ("Belirsiz soru", "İki cevaba açık"), "hesap": ("Kaymış hesap", "Sonuç yanlış yazıldı")}
    rows = [{"name": names[k][0], "sub": names[k][1], "ok": a, "n": n} for k, (a, n) in r["turler"].items() if n]
    return {"rows": rows, "sum": [sum(x["ok"] for x in rows), sum(x["n"] for x in rows)],
            "good": [r["dogru"] - r["kayip"], r["dogru"]],
            "plain": [{"name": m.split("/")[-1], "ok": sum(v[0] for v in x["kinds"].values()), "n": sum(v[1] for v in x["kinds"].values())}
                      for m, x in (plain or {}).items()]}


def _calc() -> dict | None:
    r = data.eval_json("sonuclar_hesap_kontrol")
    if not r:
        return None
    names = {"wrong_key": ("Yanlış cevap anahtarı", "Başka şık işaretlendi"), "two_correct": ("İkinci doğru şık", "Aynı sonuç iki şıkta"),
             "text_mismatch": ("Şık yazısı farklı", "Yazan sayı hesaptan ayrı")}
    rows = [{"name": names[k][0], "sub": names[k][1], "ok": v["caught"], "n": v["total"]} for k, v in r["corruptions"].items()]
    total = [sum(x["ok"] for x in rows), sum(x["n"] for x in rows)]
    rows.append({"name": "Hatasız sorular", "sub": "Yanlış alarm olmamalı", "ok": r["n_clean"] - r["false_alarms_on_clean"], "n": r["n_clean"]})
    return {"rows": rows, "sum": total, "n": r["n_clean"]}


def _level() -> dict | None:
    r = data.eval_json("sonuclar_iz_d")
    return r and {"rows": [{"name": f"{x['duzey'].capitalize()} sınav", "sub": f"Hedef en az {x['hedef']}", "ok": x["tutan"], "n": x["n"]}
                           for x in r["sinavlar"]], "docs": r["not"], "wrong": r["yanlis"]}


def _bloom() -> dict | None:
    r = data.eval_json("sonuclar_bloom")
    names = {"remember": "Bilgi soruları", "apply": "Uygulama soruları"}
    return r and {"rows": [{"name": names.get(x["koşul"], x["koşul"]), "ok": x["verified"], "n": x["soru"], "none": x["soru üretmeyen birim"]}
                           for x in r], "unfounded": sum(x["dayanaksız"] for x in r), "units": r[0]["birim"]}


def _batch() -> dict | None:
    r = data.eval_json("sonuclar_toplu_uretim")
    return r and {"rows": [{"name": x["yöntem"].split(",")[0], "calls": 12 if "taban" in x["yöntem"] else 1, "ok": x["verified"], "n": x["soru"]}
                           for x in r]}


def _human() -> dict:
    qs, decs = {q["id"]: q for q in data.all_questions()}, data.decisions()
    names, by, reasons = {"verified": "Sistemin doğruladığı", "needs_review": "Emin olamadığı"}, {}, {}
    read = []
    for qid, d in decs.items():
        if qid in qs:
            row = by.setdefault(names.get(qs[qid].get("verification", {}).get("label"), "Sistemin elediği"), [0, 0])
            row[0] += d["decision"] == "approve"
            row[1] += 1
            read.append({"q": C.t(qs[qid]["q"]["question"]), "doc": data.short(qs[qid]["doc"]), "ok": d["decision"] == "approve"})
            for x in d.get("reasons", []):
                reasons[x] = reasons.get(x, 0) + 1
    return {"rows": [{"name": k, "ok": a, "n": n} for k, (a, n) in by.items()], "ok": sum(a for a, _ in by.values()),
            "n": sum(n for _, n in by.values()), "reasons": sorted(reasons.items(), key=lambda x: -x[1])[:5],
            "list": sorted(read, key=lambda x: x["ok"])[:40]}


def _pupil() -> dict:
    seen = data.visible()  # yalnızca görebildiğin notların soruları
    items = {q: it for q, it in R.all_items().items() if it["doc"] in seen}
    stats = {q: s for q, s in data.item_stats().items() if q in items}
    low = sorted(stats.items(), key=lambda x: (x[1]["rate"], -x[1]["n"]))
    return {"n": len(stats), "rate": sum(s["rate"] for s in stats.values()) / max(1, len(stats)),
            "reported": sum(q in items for q in data.reports()),
            "low": [{"q": C.t(items[q]["q"]["question"]), "doc": data.short(items[q]["doc"]), "ok": s["correct"], "n": s["n"]} for q, s in low[:40]]}


def render() -> None:
    style.html(_CSS)
    marks = {"search": _search(), "source": _source(), "trap": _trap(), "calc": _calc(), "level": _level(), "bloom": _bloom(), "batch": _batch(),
             "human": _human(), "pupil": _pupil()}
    out = {"totals": _totals(), "ex": _example(), "marks": marks}
    out["tok"] = hashlib.sha1(json.dumps(out, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    reportview.view(key="report", data=out)


render()
