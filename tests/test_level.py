"""Düzey denetimi: denetçinin çözümünden düzeye kod karar verir. API çağırmaz. Çalıştırma: python -m tests.test_level"""

from src.verification import level as L

NOTE = ("8N1 biçiminde tek bir baytın kapladığı süre bir başlama, sekiz veri ve bir bitiş süresinin toplamıdır. "
        "Toplam hat hızının onda biri çerçeve hızını verir ve bu değer sekiz ile çarpılarak yararlı veri hızı elde edilir. "
        "TTL alanı sıfıra ulaştığında paket düşürülür.")
CHUNKS = {"c1": {"id": "c1", "page": 72, "text": NOTE}}
IT = {"chunk_ids": ["c1"], "q": {"type": "multiple_choice", "question": "?", "options": ["a", "b", "c", "d"],
                                 "answer_index": 0}}
R1 = "tek bir baytın kapladığı süre bir başlama, sekiz veri ve bir bitiş süresinin toplamıdır"
R2 = "Toplam hat hızının onda biri çerçeve hızını verir"


def step(rule: str, prev: bool) -> dict:
    return {"rule": rule, "uses_previous": prev, "result": "x"}


def traps(*steps: int) -> dict:
    return {c: {"step": s, "mistake": "m"} for c, s in zip("BCD", steps)}


def test_decide() -> None:
    d = L.decide
    hard = {"steps": [step(R1, False), step(R2, True), step("", True)], "recognition": False, "new_case": True,
            "answer": "A", "options": traps(1, 2, 0)}
    assert d(hard, IT, CHUNKS)["level"] == "hard"
    # çeldiricilerden yalnız biri adım hatası → orta
    assert d({**hard, "options": traps(1, 0, 0)}, IT, CHUNKS)["level"] == "medium"
    # iki kural ama ikincisi öncekini kullanmıyor (iki ayrı soru) → orta
    r = d({**hard, "steps": [step(R1, False), step(R2, False)]}, IT, CHUNKS)
    assert r["level"] == "medium" and r["rules"] == 2 and not r["dependent"]
    # aynı kuralın iki alıntısı tek kural
    same = {**hard, "steps": [step(R1, False), step(R1 + ".", True)]}
    assert d(same, IT, CHUNKS)["rules"] == 1 and d(same, IT, CHUNKS)["level"] == "medium"
    # notta olmayan (uydurulmuş) kural sayılmaz
    fake = {**hard, "steps": [step(R1, False), step("Her paket üç kez yeniden gönderilir ve sonra düşer", True)]}
    r = d(fake, IT, CHUNKS)
    assert r["rules"] == 1 and r["missing_rules"] == 1 and r["level"] == "medium"
    # tanımayla bulunuyor → kolay; yeni durum yok ve tek bilgi → kolay
    assert d({**hard, "recognition": True}, IT, CHUNKS)["level"] == "easy"
    assert d({**hard, "steps": [step("TTL alanı sıfıra ulaştığında paket düşürülür", False)], "new_case": False},
             IT, CHUNKS)["level"] == "easy"
    # denetçi başka şık buldu → düzey yok (belirsiz olabilir); çözüm yok → düzey yok
    assert d({**hard, "answer": "C"}, IT, CHUNKS)["level"] is None and not d({**hard, "answer": "C"}, IT, CHUNKS)["agree"]
    assert d({"answer": "A"}, IT, CHUNKS)["level"] is None
    # bozuk alanlar çökertmez
    assert d({**hard, "options": {"B": "x", "C": None, "D": {"step": "iki"}}}, IT, CHUNKS)["level"] == "medium"


def test_check_only_mcq() -> None:
    tf = {**IT, "q": {"type": "true_false", "question": "?", "answer": "true"}}
    assert L.check(tf, CHUNKS, "verify")["level"] is None


if __name__ == "__main__":
    test_decide()
    test_check_only_mcq()
    print("level: tüm testler geçti")
