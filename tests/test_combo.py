"""Kombinasyon soruları (src/generation/combo.py): şık kurulumu, ayrıştırma, soru kurma. API çağırmaz.
Çalıştırma: python -m tests.test_combo"""

import random

from src.generation import combo as C
from src.verification import verify as V

CHUNKS = {
    "d:p001:1": {"id": "d:p001:1", "doc": "d", "page": 1,
                 "text": "Seçim yöntemleri: rulet tekerleği, turnuva seçimi, sıralama seçimi. Turnuva büyüklüğü arttıkça "
                         "zayıf bireylerin seçilme şansı azalır."},
    "d:p002:1": {"id": "d:p002:1", "doc": "d", "page": 2,
                 "text": "Çaprazlama türleri: tek noktalı çaprazlama, iki noktalı çaprazlama, düzgün çaprazlama. "
                         "Mutasyon oranı genellikle düşük tutulur. Elitizm en iyi bireyi korur."},
}
ST = {"model": "gemini-3.8-flash", "lists": [
    {"category": "genetik algoritmadaki seçim yöntemleri", "members": [
        {"name": "Rulet tekerleği", "quote": "rulet tekerleği", "page": 1, "chunk": "d:p001:1"},
        {"name": "Turnuva seçimi", "quote": "turnuva seçimi", "page": 1, "chunk": "d:p001:1"},
        {"name": "Sıralama seçimi", "quote": "sıralama seçimi", "page": 1, "chunk": "d:p001:1"}]},
    {"category": "çaprazlama türleri", "members": [
        {"name": "Tek noktalı çaprazlama", "quote": "tek noktalı çaprazlama", "page": 2, "chunk": "d:p002:1"},
        {"name": "İki noktalı çaprazlama", "quote": "iki noktalı çaprazlama", "page": 2, "chunk": "d:p002:1"},
        {"name": "Düzgün çaprazlama", "quote": "düzgün çaprazlama", "page": 2, "chunk": "d:p002:1"}]}],
    "facts": [
        {"statement": "Turnuva büyüklüğü arttıkça zayıf bireylerin seçilme şansı azalır.",
         "false_version": "Turnuva büyüklüğü arttıkça zayıf bireylerin seçilme şansı artar.", "changed": "azalır → artar",
         "quote": "Turnuva büyüklüğü arttıkça zayıf bireylerin seçilme şansı azalır", "page": 1, "chunk": "d:p001:1"},
        {"statement": "Mutasyon oranı genellikle düşük tutulur.", "false_version": "Mutasyon oranı genellikle yüksek tutulur.",
         "changed": "düşük → yüksek", "quote": "Mutasyon oranı genellikle düşük tutulur", "page": 2, "chunk": "d:p002:1"},
        {"statement": "Elitizm en iyi bireyi korur.", "false_version": "Elitizm en kötü bireyi korur.",
         "changed": "en iyi → en kötü", "quote": "Elitizm en iyi bireyi korur", "page": 2, "chunk": "d:p002:1"},
        {"statement": "Rulet tekerleği bir seçim yöntemidir.", "false_version": "Rulet tekerleği bir çaprazlama türüdür.",
         "changed": "seçim → çaprazlama", "quote": "Seçim yöntemleri: rulet tekerleği", "page": 1, "chunk": "d:p001:1"}]}


def test_all() -> None:
    assert C.label(frozenset({0, 2, 3})) == "I, III ve IV" and C.label(frozenset({1})) == "Yalnız II"
    assert C.label(frozenset({3, 4})) == "IV ve V"
    rnd = random.Random(1)
    # 3 maddede tek doğru: 2026-10-29'a kadar yakınlık kesin kuraldı ve ipucusuz üçlü yoktu (None); yakınlık tercih
    # olunca ipucusuz ve dengeli üçlü var ("Yalnız I, Yalnız II, Yalnız III, I ve III")
    one = C.combo_options([True, False, False], rnd)
    assert one and C.spread_ok([frozenset(C.NUMS.index(x) for x in V.option_set(o)) for o in one[0]], 3)
    for n, ks in ((3, (2,)), (4, (2, 3)), (5, (2, 3))):  # combo._split'in seçebildiği doğru sayıları
        for k in ks:
            for _ in range(20):
                truth = [True] * k + [False] * (n - k)
                rnd.shuffle(truth)
                built = C.combo_options(truth, rnd)
                if built is None:
                    assert n == 3, (n, k)  # üç maddede kurnazlık süzgecini geçen üçlü olmayabilir
                    continue
                opts, key = built
                assert len(set(opts)) == 4
                q = {"options": opts, "question": "Hangileri doğrudur?\n" + "\n".join(f"{x}. a" for x in C.NUMS[:n])}
                sets, nums, want_true = V._premise_parts(q)
                assert want_true and sets[key] == frozenset(C.NUMS[i] for i, t in enumerate(truth) if t)
                idx = [frozenset(C.NUMS.index(x) for x in s) for s in sets]
                assert C._cue_free(idx, idx[key], n)
                assert C.spread_ok(idx, n)  # her madde 1-3 şıkta
    # 5 maddeli soru ayrıştırılır (V); "yer alır" doğruları soran soru sayılır
    q = {"options": ["I ve II", "I, II ve V", "II, III ve V", "I, II, IV ve V"],
         "question": "Aşağıdakilerden hangileri seçim yöntemleri arasında yer alır?\nI. a\nII. b\nIII. c\nIV. d\nV. e"}
    sets, nums, want_true = V._premise_parts(q)
    assert nums == C.NUMS and want_true and frozenset({"I", "II", "V"}) in sets
    # liste sorusu: yanlış maddeler öbür grubun gerçek üyeleri; kod kontrolünden geçer
    rnd = random.Random(3)
    it = None
    for _ in range(10):
        it = C.list_question(ST, 0, 5, rnd, CHUNKS) or it
    assert it and it["check"]["status"] == "passed_checks", it and it["check"]
    q = it["q"]
    assert q["pattern"] == "combo_list" and q["difficulty"] == "hard" and "yer alır" in q["question"]
    lines = q["question"].split("\n")[1:]
    assert len(lines) == 5 and sum("çaprazlama" in x.lower() for x in lines) == 5 - len(V._premise_parts(q)[0][q["answer_index"]])
    assert q["option_notes"][q["answer_index"]] == "" and all(q["option_notes"][i] for i in range(4) if i != q["answer_index"])
    # yanlış madde adayı: aynı kavram (ortak içerik sözcüğü) ya da biçimce farklı (cümle ↔ isim) olamaz
    steps = [{"name": "Mutasyon gerçekleştirme"}, {"name": "Seçim gerçekleştirme"}, {"name": "Elitizm uygulama"}]
    assert not C._fits({"name": "Mutasyon"}, steps) and not C._fits({"name": "Rulet tekerleği seçimi"}, steps)
    assert C._fits({"name": "Paylaşım fonksiyonu"}, steps)
    assert not C._fits({"name": "Su kirliliğini önemli ölçüde azaltır ve toprağı korur"}, [{"name": "Sulama"},
                                                                                          {"name": "Tarım ilacı"}])
    # yargı sorusu: yanlış maddeler tek ayrıntısı değişmiş sürüm
    it = C.statement_question(ST["facts"], 4, random.Random(5), CHUNKS, "Genetik algoritma", ST["model"])
    assert it and it["check"]["status"] == "passed_checks", it["check"]
    q = it["q"]
    assert q["pattern"] == "combo_statements" and q["difficulty"] == "medium" and len(q["question"].split("\n")) == 5
    assert q["question"].startswith("Genetik algoritma ile ilgili")
    assert C.statement_question(ST["facts"], 5, random.Random(5), CHUNKS, "x", "m") is None  # 4 yargıdan 5 madde olmaz
    # Yargılardan biri konunun sayfaları dışından (yakın sayfa) geliyorsa kökte konu adı yok
    it = C.statement_question(ST["facts"], 4, random.Random(5), CHUNKS, "Seçim yöntemleri", ST["model"], pages={1})
    assert it["q"]["question"].startswith("Aşağıdaki yargılardan hangileri doğrudur?")
    it = C.statement_question(ST["facts"], 4, random.Random(5), CHUNKS, "Genetik algoritma", ST["model"], pages={1, 2})
    assert it["q"]["question"].startswith("Genetik algoritma ile ilgili")
    # doğrulama: combo sorusu genel ayar kapalıyken de öncül öncül (§4h) yoldan gider
    seen = {}
    saved = V._premise_verdict, V.PREMISE_VERIFY
    V.PREMISE_VERIFY = False
    V._premise_verdict = lambda role, q, ctx, parts, key: seen.update(p=parts) or (
        type("R", (), {"model": "m"})(), {"reason": ""}, {c: "unknown" for c in "ABCD"}, "verified", "")
    try:
        V.verify_mcq(q, "ctx", "r", light=True)
        assert seen["p"][1] == C.NUMS[:4]
    finally:
        V._premise_verdict, V.PREMISE_VERIFY = saved


def test_plain_false() -> None:
    """Yanlış sürüm asıl yargıda olmayan bir mutlak sözcükle kurulmuşsa seçilmez."""
    f = {"statement": "Planlamada halkın katılımı sağlanmalıdır.",
         "false_version": "Planlamayı halkın katılımı olmadan sadece uzmanlar yapmalıdır."}
    assert not C.plain_false(f)
    assert C.plain_false({**f, "false_version": "Planlamada halkın katılımı gerekmez."})
    # Asıl yargıda zaten olan mutlak sözcük sorun değil (değişen başka bir ayrıntı)
    assert C.plain_false({"statement": "Bağışıklama yalnızca bulaşıcı hastalıklarda kullanılır.",
                          "false_version": "Bağışıklama yalnızca kronik hastalıklarda kullanılır."})


def test_balance() -> None:
    """Öncül dağılımı: bozuk çeldirici değişir, doğru şık yerinde kalır, dengeli soru dokunulmaz, öncüllü olmayan soru
    dokunulmaz."""
    stem = "Buna göre hangileri doğrudur?\nI. a\nII. b\nIII. c"
    q = {"type": "multiple_choice", "question": stem, "options": ["I ve II", "Yalnız I", "I ve III", "I, II ve III"],
         "answer_index": 2, "answer": "I ve III", "option_notes": ["n0", "n1", "", "n3"]}  # I her şıkta
    b = C.balance(q)
    sets = [V.option_set(o) for o in b["options"]]
    assert b["options"][2] == "I ve III" and b["answer_index"] == 2 and len(set(sets)) == 4
    assert all(1 <= sum(x in s for s in sets) <= 3 for x in ("I", "II", "III"))
    changed = [i for i in range(4) if b["options"][i] != q["options"][i]]
    assert len(changed) == 1 and b["option_notes"][changed[0]] not in ("", q["option_notes"][changed[0]])
    assert C.balance(q) == b  # her okunuşta aynı
    assert C.balance(b) == b  # dengeli soru değişmez
    # 5 maddede V hiçbir şıkta yok → V'li bir şık gelir; eski notlardaki "V yanlış: …" gerekçesi kullanılır
    q5 = {"type": "multiple_choice", "question": stem + "\nIV. d\nV. e", "answer_index": 0, "answer": "I ve II",
          "options": ["I ve II", "I, II ve III", "II ve IV", "Yalnız I"],
          "option_notes": ["", "III yanlış: tersi", "I de doğru; IV yanlış: başka grup", "II de doğru; V yanlış: uydurma"]}
    b5 = C.balance(q5)
    sets5 = [V.option_set(o) for o in b5["options"]]
    assert b5["options"][0] == "I ve II" and any("V" in s for s in sets5)
    assert all(1 <= sum(x in s for s in sets5) <= 3 for x in C.NUMS)
    assert any("uydurma" in n for n in b5["option_notes"])
    plain = {"type": "multiple_choice", "question": "Hangisi?", "options": ["a", "b", "c", "d"], "answer_index": 0}
    assert C.balance(plain) is plain


if __name__ == "__main__":
    test_all()
    test_plain_false()
    test_balance()
    print("combo: tüm testler geçti")
