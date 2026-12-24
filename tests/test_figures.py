"""Görselli sorular (src/generation/figures.py, request._pick_figures): API çağırmaz.

Çalıştırma: python -m tests.test_figures
"""

from src import config
from src import request as R
from src.generation import figures as F

PDF = config.DATA_DIR / "sample_docs" / "ders_10_sunum.pdf"


def test_candidates():
    """ders_10: slayt şablonu (sayfa boyu dikdörtgen) dışarıda; s.32 CRC adımları aday, sağdaki açıklama kırpıntıda yok."""
    if not PDF.exists():
        print("  (ders_10_sunum.pdf yok, atlandı)")
        return
    cs = F.candidates(PDF)
    assert cs, "ders_10'da şekil adayı bulunmalı"
    p32 = next(c for c in cs if c["page"] == 32)
    x0, y0, x1, y1 = p32["rect"]
    assert x1 < 600, f"s.32 sağdaki açıklama metni bölgeye girmiş: {p32['rect']}"
    assert x0 < 60, f"s.32 satır adları (Alınan, 1. adım …) bölgede olmalı: {p32['rect']}"


def _it(i, level, figure=False, doc="a"):
    q = {"difficulty": level, "type": "multiple_choice"}
    if figure:
        q["figure"] = {"page": 1, "file": "x.jpg"}
    return {"id": i, "doc": doc, "q": q, "verification": {"label": "verified"}, "check": {"status": "passed_checks"}}


def test_pick():
    items = {i: it for i, it in ((x["id"], x) for x in [
        _it("f1", "easy", True), _it("f2", "medium", True), _it("f3", "hard", True), _it("f4", "medium", True, doc="b"),
        _it("n1", "medium")])}
    assert R.figure_ids(items) == {"f1", "f2", "f3", "f4"}
    ctx = {"items": items, "docs": {"a"}, "blocked": set(), "skip": set(), "chosen": []}
    got = R._pick_figures(2, "medium", ctx)
    assert got[0] == "f2" and got[1] == "f3", got  # önce aynı düzey, sonra komşu (FILL_FROM["medium"] = hard)
    assert "f4" not in got and ctx["chosen"] == got  # seçilmeyen notun sorusu girmez
    ctx = {"items": items, "docs": {"a"}, "blocked": {"f2"}, "skip": set(), "chosen": []}
    assert R._pick_figures(5, "medium", ctx)[0] == "f3"  # engellenen girmez; düzey tutmazsa öbürleri de


if __name__ == "__main__":
    import sys
    import time
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    test_candidates()
    test_pick()
    print(f"figures: tüm testler geçti ({time.time() - t0:.1f} sn)")
