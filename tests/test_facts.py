"""Çalıştırma: python -m tests.test_facts"""

from collections import Counter

from src.generation import facts as F
from src.generation.generate import focus_lines


def test_sentences() -> None:
    text = ("TCP KATMANI\n• Gönderici send çağrısı döndüğünde veri yalnızca yerel tampona kopyalanmış olur.\n"
            "Özet:\n• Kısa satır\nAlıcı ACK gönderdiğinde bayt taşıma katmanına ulaşmıştır. Uygulama bunu henüz "
            "okumamış olabilir.\n• Gönderici send çağrısı döndüğünde veri yalnızca yerel tampona kopyalanmış olur.")
    s = F.sentences(text)
    assert s == ["Gönderici send çağrısı döndüğünde veri yalnızca yerel tampona kopyalanmış olur.",
                 "Alıcı ACK gönderdiğinde bayt taşıma katmanına ulaşmıştır.",
                 "Uygulama bunu henüz okumamış olabilir."]  # büyük harfli başlık, iki nokta, kısa satır, tekrar yok


def test_focus() -> None:
    cands = ["Gönderici send çağrısı döndüğünde veri yalnızca yerel tampona kopyalanmış olur.",
             "Alıcı ACK gönderdiğinde bayt taşıma katmanına ulaşmıştır.",
             "Uzak hedefe giden çerçevede hedef MAC adresi ağ geçidinindir."]
    pool = [{"q": {"evidence_quote": "send çağrısı döndüğünde veri yalnızca yerel tampona kopyalanmış olur"}}] * 3
    used = F.usage(cands, pool)
    assert used == Counter({cands[0]: 3, cands[1]: 0, cands[2]: 0})
    # en az sorulan önce, notun sırasıyla; sınavda geçen bilgi ve başka parçaya verilen cümle alınmaz
    assert F.focus(cands, used, [], set(), 2) == [cands[1], cands[2]]
    assert F.focus(cands, used, ["hedef MAC adresi ağ geçidinindir"], set(), 3) == [cands[1], cands[0]]
    assert F.focus(cands, used, [], {cands[1]}, 1) == [cands[2]]
    assert focus_lines({}) == ""
    lines = focus_lines({"focus": [cands[1]], "avoid": ["ağ geçidi"]})
    assert "Focus" in lines and cands[1] in lines and "Already in this exam" in lines


def _soru(qid: str, text: str, key: str, quote: str, mat: str = "", level: str = "hard", **k) -> dict:
    return {"id": qid, "doc": "d", "material": mat, "check": {"status": "passed_checks", "rejected": []},
            "verification": {"label": "verified"}, **k,
            "q": {"question": text, "options": [key, "b şıkkı", "c şıkkı", "d şıkkı"], "answer_index": 0,
                  "type": "multiple_choice", "difficulty": level, "evidence_quote": quote, "pattern": qid}}


def test_tidy() -> None:
    """Havuzdan kurulan sınavda cevabı başka kökte yazan soru yedekle değişir; aynı kuraldan gelen sorulara dokunulmaz."""
    from src import request as R
    kural = "Toplam gecikme iletim ve yayılma sürelerinin toplamıdır."
    prog = [_soru(f"p{i}", f"Program sorusu {i}?", f"{i} ms", kural, "d:g1", slot_type="chain", case={"x": i}) for i in range(3)]
    a = _soru("a", "Hamming uzaklığı kavramı kaç bitlik hatayı düzeltir?", "bir bit", "Bir bitlik hata düzeltilebilir burada.")
    b = _soru("b", "İki kod sözcüğünün farklı bit sayısına ne denir?", "Hamming uzaklığı", "Farklı bit sayısına uzaklık adı verilir.")
    y1 = _soru("y1", "Yedek bir?", "yanıt y1", "Yedek sorunun birinci bilgisi budur işte.")
    y2 = _soru("y2", "Yedek iki?", "yanıt y2", "Bambaşka bir konunun ikinci bilgisi burada.")
    orta = _soru("o", "Orta yedek?", "yanıt orta", "Orta düzey yedeğin kendi bilgisi burada.", level="medium")
    for it in prog:
        it["slot_type"] = R.CODE_SLOTS[0]
    items = {it["id"]: it for it in (*prog, a, b, y1, y2, orta)}
    assert R.gives(a, b) and not R.gives(b, a)
    ctx = {"items": items, "chosen": ["p0", "p1", "p2", "a", "b"], "backup": ["o", "y1", "y2"], "type_cap": 9}
    out = R._tidy(ctx)
    assert [x[:2] for x in out] == [("b", "y1")] and ctx["chosen"][:3] == ["p0", "p1", "p2"] and len(ctx["chosen"]) == 5
    ctx = {"items": items, "chosen": ["p0", "p1", "p2", "a", "b"], "backup": ["o"], "type_cap": 9}
    assert R._tidy(ctx) == [] and len(ctx["chosen"]) == 5  # aynı düzeyden yedek yok: sınav eksilmez


if __name__ == "__main__":
    test_tidy()
    test_sentences()
    test_focus()
    print("facts: tüm testler geçti")
