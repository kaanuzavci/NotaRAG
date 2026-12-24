"""Bunu anlamadım, Karıştırdıklarım ve son tekrar kâğıdı. Çalıştırma: python -m tests.test_study_help (API çağırmaz)."""

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from src import confusions as F
from src import explain as X
from src import reviewsheet as RS


def mc(qid, question, options, k, page=1, doc="d", quote="Organizasyon mimarinin donanımda nasıl gerçekleştirildiğini açıklar.", **kw):
    return {"id": qid, "doc": doc, "chunk_ids": [f"{doc}:{page}"], "check": {"status": "ok", "evidence_page": page}, "verification": {"label": "verified"},
            "q": {"type": "multiple_choice", "question": question, "options": options, "answer_index": k, "difficulty": "medium", "evidence_quote": quote, **kw}}


PAIR = mc("p", "Donanımın kuruluşunu ne anlatır?", ["Mimari", "Organizasyon", "Komut kümesi", "Derleyici"], 1,
          option_notes=["Mimari programcının gördüğüdür.", "", "", ""])
SET = "Aşağıdaki yargılardan hangileri doğrudur?\nI. A kaydı IPv4 adresini verir.\nII. Port bir kablo yuvasıdır.\nIII. DNS yolu çözümlemez."
STMT = mc("s", SET, ["Yalnız I", "I ve II", "I ve III", "II ve III"], 2, option_notes=["", "III de cevaba girer.", "", ""])


def test_figure_source():
    """Görselli soruda öğrenciye görme modelinin şekil tarifi gösterilmez."""
    from src.ui import data, quiz
    it = mc("f", "Şekle göre hangisi doğrudur?", ["a", "b", "c", "d"], 0, page=51, quote="with an outlier at approximately 12000",
            figure={"page": 51}, solution=["Önce bıyığın dışındaki noktalara bakılır.", "Sonra adı okunur."])
    assert data.sources(it) == [(data.FIGURE_SOURCE, 51)] and data.by_note(it) == [("d", [(data.FIGURE_SOURCE, 51)])]
    hs = quiz.hints({"sources": {}, "params": {}}, it)
    assert len(hs) == 2 and "51. sayfa" in hs[0][1] and "bıyığın" in hs[1][1] and "outlier" not in str(hs)


def test_confusions():
    assert F.is_term("Dönüşüm hunisi analizi") and not F.is_term("12 bit") and not F.is_term("I ve III") and not F.is_term("Yalnız II")
    assert not F.is_term("MAN, LAN, WAN, MAN") and not F.is_term('"QRS"') and F.is_term("Çarpan (Multiplier, Q)")  # liste ve değer kavram değil
    assert F.picked_set("I, II ve IV") == {"I", "II", "IV"} and F.picked_set("Mimari") is None
    assert F.of_question(PAIR["q"], 0) == [{"kind": "pair", "right": "Organizasyon", "mine": "Mimari", "note": "Mimari programcının gördüğüdür."}]
    got = F.of_question(STMT["q"], 1)  # II doğru sanıldı, III atlandı; bileşimi anlatan not gösterilmez
    assert [(g["text"][:4], g["true"], g["note"]) for g in got] == [("Port", False, ""), ("DNS ", True, "")]
    for stem in ("Aşağıdakilerden hangileri yanlıştır?", "x = 3 için hangileri doğrudur?"):  # ters soru ve durum anlatan kök girmez
        assert F.of_question({**STMT["q"], "question": SET.replace("Aşağıdaki yargılardan hangileri doğrudur?", stem)}, 1) == []
    assert F.of_question(mc("n", "Kaçtır?", ["8", "16", "32", "64"], 0)["q"], 1) == []


def test_collect():
    twin = {**PAIR, "id": "p2", "q": {**PAIR["q"], "question": "Programcı neyi görür?", "answer_index": 0}}
    items = {x["id"]: x for x in (PAIR, twin, STMT)}
    row = lambda q, a, t, ok=False: {"id": q, "correct": ok, "answer": a, "t": t, "request": f"r{t}", "user": "u"}
    rows = [row("p", 0, 1), row("p2", 1, 2), row("s", 1, 3)]
    got = F.collect(rows, {}, items, lambda it: True)
    assert [(e["kind"], e["n"]) for e in got] == [("pair", 2), ("statement", 1), ("statement", 1)]  # aynı çift iki yönde: bir kayıt
    assert set(F.questions(got[0], items, set())) == {"p", "p2"}
    assert [e["kind"] for e in F.collect(rows + [row("s", 2, 4, True)], {}, items, lambda it: True)] == ["pair"]  # düzelen çıkar
    assert F.collect(rows, {}, items, lambda it: False) == []
    text, page = F.about("Mimari", "d", {}, [{"page": 7, "text": "Kısa.\nMimari, programcının görebildiği özellikleri tanımlar."}])
    assert text.startswith("Mimari") and page == 7 and F.about("Derleyici", "d", {}, []) == ("", None)


def test_explain_check():
    part = [{"id": "d:1", "doc": "d", "page": 4, "text": "Organizasyon, mimarinin donanımda nasıl gerçekleştirildiğini açıklar."}]
    out = {"answer": "B", "idea": "Fikir", "steps": ["bir", ""], "why_not": "neden", "quote": "mimarinin donanımda nasıl gerçekleştirildiğini açıklar", "remember": "kısa"}
    r = X.check(PAIR, 0, out, part)
    assert r["ok"] and r["page"] == 4 and r["steps"] == ["bir"] and r["why_not"] == "neden"
    assert not X.check(PAIR, 0, {**out, "answer": "A"}, part)["ok"]  # anahtarla uyuşmayan anlatım gösterilmez
    assert X.check(PAIR, 0, {**out, "quote": "Notta hiç geçmeyen uydurma bir cümle buraya yazıldı."}, part)["quote"] == ""
    assert X.check(PAIR, None, out, part)["why_not"] == ""  # boş bırakılan soruda seçilen şık yok
    prompt = X.build_prompt(PAIR, 0, part)
    assert "The student chose: A) Mimari" in prompt and "{" not in prompt.split("Respond with JSON")[0]
    assert "B) Organizasyon" in prompt and "answer_index" not in prompt  # doğru şık modele söylenmez


def test_explain_store():
    """Anlatım bir kez yazılır; model kapalıysa kayıt oluşmaz, sonra yeniden denenir."""
    from src import review_store
    from src.llm import router
    saved, calls = (X.LOG, router.call, review_store.load_chunks), []
    X.LOG = Path(tempfile.mkdtemp()) / "a.jsonl"
    review_store.load_chunks = lambda: {"d:1": {"id": "d:1", "doc": "d", "page": 1, "text": PAIR["q"]["evidence_quote"]}}

    def fake(role, prompt, **kw):
        calls.append(role)
        if len(calls) == 1:
            raise router.AllModelsExhausted("kapalı", [], 0.0)
        return SimpleNamespace(text=json.dumps({"answer": "B", "idea": "Fikir", "quote": PAIR["q"]["evidence_quote"]}), model="m")
    router.call = fake
    try:
        assert X.make(PAIR, 0) is None and not X.LOG.exists()
        assert X.make(PAIR, 0)["ok"] and X.make(PAIR, 0)["idea"] == "Fikir"
        assert calls == ["explain", "explain"]  # üçüncü istek saklı kayıttan
    finally:
        X.LOG, router.call, review_store.load_chunks = saved


def test_close():
    other = "Tamamen başka bir bilgiyi anlatan, uzunca bir kaynak cümlesi."
    assert X.close(PAIR, STMT) and X.close(PAIR, mc("a", "S?", ["a", "b"], 0, page=9))  # aynı sayfa; aynı bilgi
    assert not X.close(PAIR, mc("b", "S?", ["a", "b"], 0, page=9, quote=other))


def test_sheet():
    import pymupdf
    fact = lambda i, **kw: {"doc": f"not {i % 3}", "topic": f"konu {i % 7}", "text": f"Bu {i}. bilgi, sınavdan önce bakılacak kadar uzun bir cümledir ve kendi notundan gelir.",
                            "page": i, "trap": "Karıştırılan nokta burada yazar." if i % 2 else "", "kind": "bad", "n": 1, "t": i, **kw}
    pair = {"right": "Organizasyon", "right_text": "Donanım.", "mine": "Mimari", "mine_text": "Programcı."}
    pdf, info = RS.build("Ders", "23.12.2026", [fact(i) for i in range(5)], [pair])
    assert info["left"] == 0 and info["pairs"] == 1 and info["font"] == RS.FONT_MAX
    pdf, info = RS.build("Ders", "23.12.2026", [fact(i, n=9 if i == 3 else 1) for i in range(60)], [pair] * 20)
    doc = pymupdf.open(stream=pdf)
    assert len(doc) == 1 and info["left"] > 0 and info["facts"] + info["left"] == 60  # ikinci sayfaya taşmaz, kaçının dışarıda kaldığını yazar
    assert f"Sığmayan {info['left']}" in doc[0].get_text() and "Bu 3. bilgi" in doc[0].get_text()  # en çok yanılınan içeride
    assert len(RS.pick([fact(1), fact(1)])) == 1  # aynı cümle bir kez
    q = {"type": "multiple_choice", "question": "Adres yolunun yönü nedir?", "options": ["Dışarı", "İçeri"], "answer_index": 0}
    assert RS.sentence("Genellikle işlemciden dışarı", q) == "Adres yolunun yönü nedir? → Dışarı"  # slayt parçası
    assert RS.sentence("| 3a | 0011 |", {**q, "question": "x" * 200}) == "" and RS.sentence("a = b", q) == "a = b"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
