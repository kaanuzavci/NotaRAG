"""Zorluk katmanı testleri (internetsiz, gerçek kayıtlara dokunmaz). Çalıştırma: python -m tests.test_difficulty"""

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from src import difficulty as D
from src.simulate import correct

COPY_Q = {"type": "multiple_choice", "question": "Organik tarımda sentetik gübre kullanılmaması hangi sonucu doğurur?",
          "options": ["Verim düşer", "Toprak tuzlanır", "Erozyon artar", "Su kirlenir"], "answer_index": 0,
          "answer": "Verim düşer", "evidence_quote": "Organik tarımda sentetik gübre kullanılmadığı için verim düşer",
          "bloom_level": "remember", "difficulty": "hard"}
APPLY_Q = {"type": "short_answer", "question": "x² - 6x + 4 = 0 denkleminin kökleri için x₁² + x₂² kaçtır?",
           "answer": "28", "compute": "6**2 - 2*4", "solution": ["x₁+x₂=6, x₁x₂=4", "36-8=28"],
           "evidence_quote": "x1 + x2 = -b/a", "bloom_level": "apply", "difficulty": "hard"}
ONE_OP = {**APPLY_Q, "question": "8 kişiden 3 kişilik ekip kaç farklı şekilde seçilir?", "answer": "56",
          "compute": "binomial(8, 3)", "solution": ["C(8,3)=56"]}


def test_structure() -> None:
    f = D.features(COPY_Q)
    assert f["answer_in_source"] and f["overlap"] >= 0.5
    assert D.cap(COPY_Q) == ("easy", "cevap kaynak cümlede aynen yazılı ve soru o cümleyi büyük ölçüde tekrar ediyor")
    assert D.cap({**COPY_Q, "evidence_quote": "Ürün rotasyonu toprağı korur"})[0] == "medium"  # hatırlama tavanı
    assert D.cap(APPLY_Q)[0] == "medium"  # tek kural (Vieta), iki adım: zor olamaz
    multi = {**APPLY_Q, "solution": ["genel terim", "üs koşulu r=4", "C(6,4)·16=240"], "compute": "binomial(6, 4) * (-2)**4"}
    assert D.cap(multi)[0] == "hard"  # üç adım, üç+ işlem: tavan yok
    assert D.cap(ONE_OP)[0] == "easy"  # tek formül
    assert D.features({**APPLY_Q, "compute": "Integer(26)"})["ops"] is None  # düz sayı: işlem sayısı bilinmiyor
    # "Zor" için yapısal koşul: en az iki ayrı bilgi/kural (notta bulunan ayrı alıntı) ya da çok adımlı hesap
    text_q = {**COPY_Q, "evidence_quote": "Ürün rotasyonu toprağı korur", "bloom_level": "understand"}
    assert D.cap(text_q, D.features(text_q, {"facts": 1}))[0] == "medium"
    assert D.cap(text_q, D.features(text_q, {"facts": 2}))[0] == "hard"
    assert D.features(text_q)["facts"] == 1  # eski soru: tek kanıt alıntısı
    padded = {**APPLY_Q, "compute": "Integer(26)", "solution": ["a", "b", "c", "d"]}  # şişirilmiş adım, düz sayı
    assert D.cap(padded, D.features(padded, {"facts": 1}))[0] == "medium"


def test_compound() -> None:
    """Bileşik soru (tek kökte birden çok ayrı şey) zor olamaz; havuzdaki gerçek örneklerin biçimleri."""
    base = {"type": "multiple_choice", "question": "Yeni bir durumda kural uygulanınca sonuç ne olur?", "answer_index": 0,
            "answer": "x", "evidence_quote": "kural bir", "bloom_level": "apply", "difficulty": "hard"}
    semi = {**base, "options": ["4 kromozom seçilir; onluk karşılığı 22'dir.", "5 kromozom seçilir; onluk karşılığı 22'dir.",
                                "4 kromozom seçilir; onluk karşılığı 23'tür.", "4 kromozom seçilir; onluk karşılığı 13'tür."]}
    comma = {**base, "options": ["280 ton gübre, 100 ton tahıl verimi", "280 ton gübre, 150 ton tahıl verimi",
                                 "47 ton gübre, 100 ton tahıl verimi", "240 ton gübre, 100 ton tahıl verimi"]}
    parts = {**base, "question": "Buna göre (1) darboğaz nerededir ve (2) hangi yazmaç komutu tutar?",
             "options": [f"(1) {a} darboğazdır; (2) komutu {b} tutar" for a, b in
                         (("bellek", "komut yazmacı"), ("CPU", "komut yazmacı"), ("bellek", "program sayacı"),
                          ("disk", "kontrol birimi"))]}
    # Noktalamasız: şıklar ortak kalıpta iki bağımsız yerde değişiyor (bir çeldirici sayıyı, biri yönü)
    slots = {**base, "answer_index": 3, "options": [
        "Toplam su tutma kapasitesi 51.000 litre artarken nitrat yükü azalır.",
        "Toplam su tutma kapasitesi 34.000 litre artarken nitrat yükü azalır.",
        "Toplam su tutma kapasitesi 68.000 litre artarken nitrat yükü artar.",
        "Toplam su tutma kapasitesi 68.000 litre artarken nitrat yükü azalır."]}
    # Etiket numaraları bölünüş değil (toplam sabit ama sayılar şıktan şıka değişmiyor): bileşik kalır
    tasks = {**base, "options": [f"Görev 1 {a}; Görev 2 {b}" for a, b in
                                 (("CPU'da hızlanır", "GPU'da yavaşlar"), ("GPU'da hızlanır", "CPU'da yavaşlar"),
                                  ("CPU'da yavaşlar", "GPU'da hızlanır"), ("GPU'da yavaşlar", "CPU'da hızlanır"))]}
    for q in (semi, comma, parts, slots, tasks):
        assert D.compound(q) and D.cap(q, D.features(q, {"facts": 2}))[0] == "medium"
    # Tek cevap: koordinat / küme virgülü, "bu nedenle" gerekçesi, LaTeX içindeki noktalı virgül ayrı cevap değil
    single = {**base, "options": ["(0, 6)", "(3, 4)", "(4, 0)", "(5, -1)"]}
    reason = {**base, "options": [f"Q'yu {k} çözüm domine eder; bu nedenle rank değeri {k + 1}'dir." for k in range(4)]}
    sets = {**base, "options": ["3, 5 ve 7 numaralı kromozomlar", "1 ve 2", "4, 6", "yalnızca 8"]}
    latex = {**base, "options": [f"$f(x; a) = {k}$" for k in range(4)]}
    # Birlikte değişen yuvalar tek cevap (toplam sabit); "0.75'ten küçük" tek koşul (ek ayırıcı sayılmaz)
    coupled = {**base, "options": [f"{k} doğru tahmin ve {5 - k} kez yanlış yol" for k in (3, 1, 2, 4)]}
    # Virgüllü bölünüş de tek cevap
    split = {**base, "options": ["4 kaçırma, 1 isabet", "1 kaçırma, 4 isabet", "2 kaçırma, 3 isabet", "3 kaçırma, 2 isabet"]}
    cond = {**base, "options": ["ρ değeri 0.75'ten küçük olmalıdır.", "ρ değeri 0.75'ten büyük olmalıdır.",
                                "ρ değeri 0.25'ten küçük olmalıdır.", "ρ değeri 0.25'ten büyük olmalıdır."]}
    # Kökte verilen bilgiyi "(1) … (6)" diye numaralandıran öncül sorusu bileşik değil (havuz doldurmada yanlış alarm)
    steps = {**base, "question": "Adımlar: (1) başlat, (2) uygunluk, (3) seçim. Hangileri doğrudur?",
             "options": ["Yalnız III", "I ve II", "Yalnız II", "II ve III"]}
    for q in (single, reason, sets, latex, coupled, split, cond, steps):
        assert not D.compound(q), q["options"][0]
    assert D.cap(single, D.features(single, {"facts": 2}))[0] == "hard"


def test_fact_count() -> None:
    from src.verification.checks import count_facts
    chunks = [{"page": 3, "text": "Mutasyon çeşitliliği artırır. Seçim uygun bireyleri korur."},
              {"page": 5, "text": "Çaprazlama iki ebeveynin genlerini birleştirir."}]
    # iki ayrı bilgi (iki sayfa); aynı bilgiyi tekrar eden alıntı bir kez sayılır; notta olmayan sayılmaz
    assert count_facts(["Mutasyon çeşitliliği artırır", "Çaprazlama iki ebeveynin genlerini birleştirir",
                        "mutasyon çeşitliliği artırır.", "Elitizm en iyiyi korur"], chunks) == (2, [3, 5])


def test_levels() -> None:
    # Benzetim alt sınırdır: sınıfın hepsi doğruysa (tavan) bilgi yok; çaba düzeye katılmaz (pilotta soru tipini ölçtü)
    assert D.sim_level(1.0, 80) is None and D.sim_level(1.0, 1500) is None  # tip bilinmiyorsa çaba kullanılmaz
    assert D.sim_level(0.75) == "medium" and D.sim_level(0.5, 100) == "medium" and D.sim_level(0.25, 100) == "hard"
    # Çaba yalnızca çoktan seçmelide alt sınır (TurkishMMLU'da ayarlandı); D/Y'de soru tipini ölçtüğü için yok
    mc, tf = "multiple_choice", "true_false"
    assert D.sim_level(1.0, 500, mc) is None and D.sim_level(1.0, 700, mc) == "medium" and D.sim_level(1.0, 1500, mc) == "hard"
    assert D.sim_level(1.0, 1500, tf) is None and D.sim_level(0.25, 700, mc) == "hard"
    # Etkin düzey: ölçüm > iddia; yapı tavanı ölçümü de kısar; gerçek öğrenci verisi kısılmaz
    it = {"id": "x", "q": dict(COPY_Q)}
    assert D.effective(it)["level"] == "easy" and D.effective(it)["capped_from"] == "hard"
    sim = {"p": 0.25, "think": 1200, "level": "hard"}
    text_q = {**COPY_Q, "evidence_quote": "Ürün rotasyonu toprağı korur", "bloom_level": "understand", "difficulty": "easy"}
    e = D.effective({"id": "y", "q": text_q, "check": {"facts": 2}}, sim=sim)
    assert e["source"] == "benzetim" and e["level"] == "hard"
    # Tavan: hepsi doğru → iddia geçerli (ölçüm düşürmez); bir yanılma kolay iddiayı ortaya çıkarır, zoru düşürmez
    ceil = {"p": 1.0, "think": 400, "level": None}
    e = D.effective({"id": "y", "q": text_q, "check": {"facts": 2}}, sim=ceil)
    assert e["source"] == "üretici" and e["level"] == "easy" and e["sim_ceiling"]
    one_miss = {"p": 0.75, "think": 400, "level": "medium"}
    assert D.effective({"id": "y", "q": text_q, "check": {"facts": 2}}, sim=one_miss)["level"] == "medium"
    hard_claim = {**text_q, "difficulty": "hard"}
    assert D.effective({"id": "y", "q": hard_claim, "check": {"facts": 2}}, sim=one_miss)["level"] == "hard"
    assert D.effective({"id": "y", "q": dict(APPLY_Q)}, sim=sim)["source"] == "üretici"  # hesap sorusu benzetilmez
    # Sözel kısa cevap da benzetilmez: metin eşleşmesi doğru ama farklı sözcüklü cevabı yanlış sayıyor (sahte p=0)
    sa_text = {**text_q, "type": "short_answer", "options": None, "answer_index": None, "answer": "Verim kaybı riski"}
    assert not D.measurable(sa_text) and D.measurable(text_q) and D.measurable({**text_q, "type": "true_false"})
    assert D.effective({"id": "y", "q": sa_text, "check": {"facts": 2}}, sim=sim)["source"] == "üretici"
    real = {"n": 6, "p": 0.2, "level": "hard"}
    assert D.effective(it, sim=sim, real=real)["level"] == "hard"
    assert D.effective(it, real={"n": 2, "p": 0.2, "level": "hard"})["level"] == "easy"  # az veri → tavan geçerli


def test_claims_and_elo() -> None:
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "llm.sqlite"
        with closing(sqlite3.connect(db)) as c:
            c.execute("CREATE TABLE cache (key TEXT, model TEXT, response TEXT, created REAL)")
            c.execute("INSERT INTO cache VALUES ('k','m',?,0)", (json.dumps({"units": [{"unit": "U1", "questions": [
                {"question": "AB - BA = 54 ise kaç AB vardır?", "difficulty": "medium"}]}]}),))
            c.commit()
        claims = D.claims_from_cache(db)
        assert claims[D.norm("AB - BA = 54 ise kaç AB vardır?")] == "medium"
        it = {"id": "z", "q": {**APPLY_Q, "question": "AB - BA = 54 ise kaç AB vardır?", "difficulty": "hard"}}
        assert D.effective(it, claims=claims)["claim"] == "medium"  # zorla yazılmış 'hard' yerine üretecin iddiası
    att = [{"id": "zor", "correct": False}] * 6 + [{"id": "kolay", "correct": True}] * 6
    r = D.elo(att)
    assert r["zor"]["d"] > 0 > r["kolay"]["d"] and r["zor"]["n"] == 6
    assert D.elo([{"id": "q", "correct": False, "retry": True}]) == {}  # ikinci denemeler sayılmaz
    # Yetenek kişi başına: güçlü bir öğrencinin doğruları zayıf öğrencinin zorluk tahminini kaydırmaz
    many = [{"id": f"k{i}", "correct": True, "user": "guclu"} for i in range(20)] + [{"id": "q", "correct": False, "user": "yeni"}]
    assert D.elo(many)["q"]["d"] < D.elo([{"id": f"k{i}", "correct": True} for i in range(20)]
                                         + [{"id": "q", "correct": False}])["q"]["d"]
    # Başlangıç (makine tahmini, "jump-start"): zor tahmin edilen soruda birkaç doğru cevap etiketi hemen "kolay"a
    # savurmaz; tahminsiz başlangıçtan daha zor kalır
    few = [{"id": "z", "correct": True, "user": f"u{i}"} for i in range(5)]
    assert D.elo(few, {"z": D.PRIOR_LOGIT["hard"]})["z"]["d"] > D.elo(few)["z"]["d"]


def test_item_analysis() -> None:
    """Klasik madde analizi: ayırt edicilik iyi öğrenciyi zayıftan ayıran soruda pozitif, ters soruda negatif (işaret); hiç
    seçilmeyen çeldirici işaretlenir (en az 10 kişi). Gerçek kayıtlara dokunmaz."""
    from src import request as R
    mc = next(it for it in R.all_items().values() if R.usable(it) and it["q"].get("type") == "multiple_choice")
    key = mc["q"]["answer_index"]
    wrong = (key + 1) % 4
    rows = []
    for u in range(12):  # 0-5 güçlü, 6-11 zayıf: güçlüler dolgu sorularını bilir
        strong = u < 6
        rows += [{"id": f"dolgu{k}", "correct": strong, "user": f"u{u}"} for k in range(5)]
        rows.append({"id": mc["id"], "correct": strong, "user": f"u{u}", "answer": key if strong else wrong})
        rows.append({"id": "ters", "correct": not strong, "user": f"u{u}"})
    a = R.item_analysis(rows)
    good = a[mc["id"]]
    assert good["n"] == 12 and good["p"] == 0.5 and good["r_pb"] > 0.9
    assert good["choices"][key] == 6 and good["choices"][wrong] == 6
    assert any("işlemeyen çeldirici" in f for f in good["flags"])  # iki çeldirici hiç seçilmedi
    assert a["ters"]["r_pb"] < 0 and any("negatif" in f for f in a["ters"]["flags"])
    assert R.item_analysis(rows[:7])[mc["id"]]["flags"] == []  # az kişi: işaret yok


def test_fresh_attempts() -> None:
    """Ölçüme yalnızca kişinin soruyu ilk görüşü girer: tekrar çözme ("Baştan çöz"), ikinci deneme ve kartta
    cevabı görülmüş soru sayılmaz. Kişi alanı olmayan eski satırlar ilk hesabın (legacy)."""
    rows = [{"id": "q1", "correct": False, "time": "2026-10-05 10:00:00"},           # eski satır → kaan
            {"id": "q1", "correct": True, "user": "kaan", "t": 2e9},                # kaan yeniden çözdü
            {"id": "q1", "correct": True, "user": "demo", "t": 2e9},
            {"id": "q2", "correct": False, "user": "demo", "retry": True, "t": 2e9},  # ikinci deneme
            {"id": "q3", "correct": True, "user": "demo", "t": 2e9 + 50},           # önce kartta gördü
            {"id": "q4", "correct": True, "user": "demo", "t": 2e9 + 50}]           # kartı sınavdan sonra
    fresh = D.fresh_attempts(rows, legacy="kaan", card_seen={("demo", "q3"): 2e9, ("demo", "q4"): 2e9 + 99})
    assert [(a["user"], a["id"], a["correct"]) for a in fresh] == [("kaan", "q1", False), ("demo", "q1", True),
                                                                   ("demo", "q4", True)]


def test_simulated_answer_check() -> None:
    mc = {"q": {"type": "multiple_choice", "options": ["a", "b", "c", "d"], "answer_index": 2}}
    assert correct(mc, "B", [3, 2, 0, 1]) and not correct(mc, "A", [3, 2, 0, 1]) and correct(mc, "Cevap: B", [3, 2, 0, 1])
    tf = {"q": {"type": "true_false", "answer": "false"}}
    assert correct(tf, "Yanlış", None) and not correct(tf, "Doğru.", None)
    sa = {"q": {**APPLY_Q}, "check": {"computed": {"value": "28"}}}
    assert correct(sa, "28", None) and not correct(sa, "30", None)


def test_evolve_offline() -> None:
    """Zorlaştırma (PROMPTS §2d) LLM'siz: istem A ve B parçalarını taşır; iki parçadan alıntılı yeni soru 2 bilgi sayılır."""
    from src import request as R
    from src import review_store as rs
    from src.generation import generate as G
    from src.llm.router import Result
    chunks = rs.load_chunks()
    text_items = [it for it in R.all_items().values() if R.usable(it) and not it["q"].get("compute")]
    a_it, b_it = text_items[0], next(x for x in text_items if x["doc"] != text_items[0]["doc"])
    part_b = {"chunks": [chunks[c] for c in b_it["chunk_ids"]]}
    words = lambda c: " ".join(chunks[c]["text"].split()[:7])
    qa, qb = words(a_it["chunk_ids"][0]), words(b_it["chunk_ids"][0])
    seen = {}

    def fake(role, prompt, **kw):
        seen["prompt"], seen["role"] = prompt, role
        q = {"question": "İki bilgiyi birleştiren yeni soru nedir?", "type": "short_answer", "answer": "x",
             "evidence_quote": qa, "evidence_quotes": [qa, qb], "bloom_level": "apply", "difficulty": "hard"}
        return Result(json.dumps({"units": [{"unit": "U1", "questions": [q]}]}), "test-model", False)

    orig, G.call = G.call, fake
    try:
        out = G.evolve_request([(a_it, part_b)], "tr", "hard")
    finally:
        G.call = orig
    assert "EVOLVE TASK" in seen["prompt"] and "Part A:" in seen["prompt"] and "Part B:" in seen["prompt"]
    assert out and out[0]["check"]["facts"] == 2 and out[0]["requested_difficulty"] == "hard"
    assert seen["role"] == "generate_hard"  # zor zorlaştırma Argon'lu zincirden (models.APPROVED['generate_hard'])
    # Zor kuralı v3: ters çıkarım eklendi; "yöntemi söylenmeyen" pilotta 0/7 → yok. 2026-11-23: yanılgılı öncül
    # (I-II-III) zor metinden çıktı (düzey tanımı: zincirleme kural; ders_5'te okumada 0/4)
    assert all(p in seen["prompt"] for p in ("chain", "reverse_inference", "inference_limit"))
    assert "misconception_premises" not in G.DIFFICULTY_TARGET["hard"]
    assert "hidden_method" not in seen["prompt"] and "THREE dependent steps" in seen["prompt"]
    # v4 geri alındı: "anahtar gözlemin her parçasına uyan tek şık" cümlesi ters çıkarımın anahtarını şıklardan ele
    # veriyordu (8 sorunun 6'sı yalnızca şıklarla çözüldü); "birim başına bir" sınırı 2 soruluk parçalarda işlemedi
    assert "consistent with every part of the observation at once" not in seen["prompt"]
    assert "at most ONE question per unit" not in seen["prompt"]
    # v5 geri alındı: Halk Sağlığı %44 → %17 (şıklar anahtarı ele verdi), Fizik %40
    assert "multi_condition" not in seen["prompt"]
    # Hesap problemi (§2c): yalnızca zincir (öncül / "ulaşılamaz" biçimi SymPy şemasına uymaz)
    orig, G.call = G.call, fake
    try:
        G.generate_request([({"title": "t", "pages": [1], "chunks": part_b["chunks"], "text": "x"}, 1,
                             ["multiple_choice"])], "tr", "hard", worked=True)
    finally:
        G.call = orig
    assert "THREE dependent steps" in seen["prompt"] and "DECISION" in seen["prompt"]
    assert "misconception_premises" not in seen["prompt"]
    # "Orta": zor kalıplarının aynısı ama toplu üretim zincirinden (3.8 Flash); hesap probleminde orta eski kural ("two
    # steps"), şemaya alan eklenmez
    unit = {"title": "t", "pages": [1], "chunks": part_b["chunks"], "text": "x"}
    orig, G.call = G.call, fake
    try:
        G.generate_request([(unit, 1, ["multiple_choice"])], "tr", "medium")
        text_medium, role_medium = seen["prompt"], seen["role"]
        # Zor istekte kalıp kodla: birim başlığında tipin yanında, istemin başında uyma notuyla
        G.generate_request([(unit, 2, ["multiple_choice"] * 2)], "tr", "hard",
                           patterns=[["reverse_inference", "chain"]])
        text_hard = seen["prompt"]
        G.generate_request([(unit, 1, ["multiple_choice"])], "tr", "medium", worked=True)
    finally:
        G.call = orig
    assert "1) multiple_choice — pattern reverse_inference, 2) multiple_choice — pattern chain" in text_hard
    assert G.PATTERN_NOTE in text_hard and G.PATTERN_NOTE not in text_medium and "— pattern" not in text_medium
    assert role_medium == "generate_batch" and "misconception_premises" in text_medium
    # Orta 2026-10-16 zor metninde kaldı (ölçülmüş: 18/26 orta; v3 orta için ölçülmedi) + içerikten yanlış kuralı;
    # 2026-10-25'ten (kart 5) çıkarım sınırı kalıbı yok (okumada %45 kolay)
    assert G.DIFFICULTY_TARGET["medium"].startswith(G.MEDIUM_1025) and "reverse_inference" not in text_medium
    assert "inference_limit" not in G.DIFFICULTY_TARGET["medium"] and "inference_limit" in G.HARD_1016
    assert G.PLAIN_FALSE in text_medium and G.PLAIN_FALSE in G.DIFFICULTY_TARGET["hard"]
    # Zor düzenekler zorda var, ortada yok
    assert G.HARD_MECHANISMS in G.DIFFICULTY_TARGET["hard"] and G.HARD_MECHANISMS not in text_medium
    assert '"new_case"' not in text_medium
    assert "carry out two steps" in seen["prompt"] and "misconception_premises" not in seen["prompt"]


def test_cetvel() -> None:
    """Cetvel: eşiğin üstü zor, altında 'zor' iddiası orta'ya iner; yapı tavanı ve gerçek öğrenci önceliği korunur; zor
    üretim kendi rolünden; Vertex kapalıysa hata çağırana gider."""
    from src import simulate as S
    from src.generation import generate as G
    from src.llm.router import AllModelsExhausted
    hard_mc = {"type": "multiple_choice", "question": "Yeni bir durumda iki kuralı uygulayan soru hangisidir?",
               "options": ["31", "30", "28", "34"], "answer_index": 0, "answer": "31", "evidence_quote": "kural bir",
               "bloom_level": "apply", "difficulty": "hard"}
    it = {"id": "x1", "q": hard_mc, "check": {"facts": 2}}
    assert D.cap(hard_mc, D.features(hard_mc, it["check"]))[0] == "hard"
    hi, lo = {"think": D.THINK_HARD_CETVEL}, {"think": D.THINK_HARD_CETVEL - 1}
    assert D.effective(it, effort=hi) == {"level": "hard", "source": "cetvel", "claim": "hard", "think": hi["think"]}
    assert D.effective(it, effort=lo)["level"] == "medium"  # zor iddiası ölçümle orta'ya iner
    assert D.effective({**it, "q": {**hard_mc, "difficulty": "easy"}}, effort=lo)["level"] == "easy"  # iddia kalır
    copy_it = {"id": "x2", "q": COPY_Q, "check": {}}
    assert D.effective(copy_it, effort=hi)["level"] == "easy"  # yapı tavanı cetvelden de üstün
    real = {"n": D.MIN_REAL, "level": "easy", "p": 0.9}
    assert D.effective(it, real=real, effort=hi)["source"] == "öğrenci"  # gerçek öğrenci her şeyin önünde
    assert D.effective({**it, "q": {**hard_mc, "type": "true_false"}}, effort=hi)["source"] != "cetvel"  # yalnızca ÇS
    # Kayıt: kind='effort' satırları ayrı okunur (benzetim satırlarını bozmaz)
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / "difficulty.jsonl"
        log.write_text(json.dumps({"id": "x1", "kind": "effort", "think": 900}) + "\n"
                       + json.dumps({"id": "x1", "kind": "sim", "p": 1.0, "think": 400}) + "\n", encoding="utf-8")
        assert D.efforts(log)["x1"]["think"] == 900 and D.measurements(log)["x1"]["p"] == 1.0
    assert G._role("hard", None) == "generate_hard" and G._role("medium", None) == "generate_batch"
    assert G._role("hard", "_pilot") == "_pilot"  # açıkça verilen rol korunur (deneyler)
    # Vertex kapalı (tavan / deneme sonu): hata hemen çağırana → request._settle Gemma'ya döner, beklemez
    orig = S.call
    S.call = lambda *a, **k: (_ for _ in ()).throw(AllModelsExhausted("kapalı", []))
    try:
        S.run_effort([{**it, "id": "yeni-olculmemis"}])
        raise AssertionError("Vertex kapalıyken hata bekleniyordu")
    except AllModelsExhausted as e:
        assert not e.transient
    finally:
        S.call = orig


def test_cetvel_notlu() -> None:
    """2026-10-16: cetvelde zor = notsuz VE notlu çaba ≥ eşik (notsuz çaba nottaki bir sayıyı bilmemekten de yükselir).
    Notlu ölçüm yalnızca notsuz eşiği geçende yapılır; eski kayıtlarda (think_open yok) yalnızca notsuz."""
    from src import simulate as S
    from src.llm.router import Result
    T = D.THINK_HARD_CETVEL
    assert D.cetvel_hard({"think": T}) and not D.cetvel_hard({"think": T - 1})  # eski kayıt
    assert D.cetvel_hard({"think": T, "think_open": T}) and not D.cetvel_hard({"think": T + 500, "think_open": T - 1})
    assert not D.cetvel_hard({"think": T - 1, "think_open": T + 500})
    hard_mc = {"type": "multiple_choice", "question": "Yeni bir durumda iki kuralı uygulayan soru hangisidir?",
               "options": ["31", "30", "28", "34"], "answer_index": 0, "answer": "31", "evidence_quote": "kural bir",
               "bloom_level": "apply", "difficulty": "hard"}
    it = {"id": "x1", "q": hard_mc, "check": {"facts": 2}, "chunk_ids": ["c1"]}
    e = D.effective(it, effort={"think": T + 300, "think_open": T - 100})
    assert e["level"] == "medium" and e["think_open"] == T - 100  # hatırlama: notu görünce kısa
    # Ölçüm: notsuz eşiğin altındaysa notlu çağrı yapılmaz; üstündeyse notlarla (bağlam) ikinci çağrı
    calls, rec = [], []
    thinks = iter([T - 50, T + 200, T + 100])
    S.call = lambda role, prompt, **k: (calls.append(prompt), Result("A", "vertex/test", False, next(thinks)))[1]
    orig_rec, S.D.record = S.D.record, rec.append
    chunks = {"c1": {"page": 3, "text": "NOTUN METNİ"}}
    try:
        low = S.effort({**it, "id": "a"}, chunks)
        high = S.effort({**it, "id": "b"}, chunks)
    finally:
        from src.llm.router import call as real_call
        S.call, S.D.record = real_call, orig_rec
    assert "think_open" not in low and len(calls) == 3 and "NOTUN METNİ" in calls[2] and "NOTUN METNİ" not in calls[1]
    assert high["think"] == T + 200 and high["think_open"] == T + 100 and high["ok_open"] and D.cetvel_hard(high)
    assert [r["id"] for r in rec] == ["a", "b"]
    # Şık testi (§6b): cetvel zor dese de cevap yalnızca şıklardan bulunuyorsa zor sayılmaz; bulunmuyorsa zor kalır
    hi = {"think": T + 300, "think_open": T + 100}
    e = D.effective(it, effort=hi, cue={"cue": True})
    assert e["level"] == "medium" and e["cue"]
    assert D.effective(it, effort=hi, cue={"cue": False})["level"] == "hard"
    assert D.effective(it, effort=hi)["level"] == "hard"  # test yapılmamış: cetvel kararı
    # 2026-10-17: şıklardan bulunan bir düzey aşağı: orta → kolay da (seviye isabeti); kolay kolay kalır
    lo = {"think": T - 50}
    e = D.effective(it, effort=lo, cue={"cue": True})  # zor iddiası, cetvel tutmadı → orta → şıklardan → kolay
    assert e["level"] == "easy" and e["cue"]
    easy_it = {**it, "q": {**hard_mc, "difficulty": "easy"}}
    assert D.effective(easy_it, effort=lo, cue={"cue": True})["level"] == "easy"
    assert "cue" not in D.effective(easy_it, effort=lo, cue={"cue": True})
    # Kombinasyon sorusunda şık testi düzeyi indirmez (şıklar kodla ipucusuz kuruluyor; test şans düzeyinde)
    combo_it = {**it, "q": {**hard_mc, "pattern": "combo_statements"}}
    assert D.effective(combo_it, effort=lo, cue={"cue": True})["level"] == "medium"
    # run_cue etkin düzeyi kolaydan yukarı olan, test edilmemiş çoktan seçmelilerde çağırır (kolayda karar değişmez)
    from src.verification import verify as V
    asked = []
    V.call = lambda role, prompt, **k: (asked.append(prompt), Result('{"choice": "A"}', "vertex/test", False))[1]
    orig_eff, orig_cues = S.D.efforts, S.D.cues
    S.D.efforts = lambda: {"a": {"think": T - 50}, "b": {"think": T + 200, "think_open": T + 100},
                           "c": {"think": T - 50}, "d": {"think": T - 50}}
    S.D.cues = lambda: {"d": {"cue": False}}
    S.D.record = rec.append
    try:
        out = S.run_cue([{**it, "id": "a", "model": "vertex/gemini-4-argon"}, {**it, "id": "b", "model": "vertex/gemini-4-argon"},
                         {**easy_it, "id": "c", "model": "vertex/gemini-4-argon"}, {**it, "id": "d", "model": "vertex/gemini-4-argon"}],
                        log=lambda s: None)
    finally:
        from src.llm.router import call as real_call2
        V.call, S.D.efforts, S.D.cues, S.D.record = real_call2, orig_eff, orig_cues, orig_rec
    # a: orta (zor iddiası, cetvel tutmadı), b: zor → test; c: kolay, d: daha önce test edilmiş → atlanır. İkinci bakış:
    # ilk seçim anahtarı (A) tuttu → şıklar ters sırada yeniden sorulur; model yine "A" der (konuma bağlı tahmin, ters
    # sırada anahtar D'de) → ipucu sayılmaz
    assert [e["id"] for e in out] == ["a", "b"] and len(asked) == 4
    assert not any(e["cue"] for e in out) and all(e["pick"] == "A" and e["pick2"] == "A" for e in out)
    assert '"31"' not in asked[1] or asked[1].index("34") < asked[1].index("31")  # ters sıra: 34 önce, 31 sonda
    # ters sırada da anahtarı bulursa ipucu
    picks = iter(["A", "D"])
    V.call = lambda role, prompt, **k: Result(f'{{"choice": "{next(picks)}"}}', "vertex/test", False)
    S.D.record = rec.append
    try:
        e = S.cue({**it, "id": "e", "model": "vertex/gemini-4-argon"})
    finally:
        V.call, S.D.record = real_call2, orig_rec
    assert e["cue"] and e["pick2"] == "D"
    # ikinci bakışa zincirdeki hiçbir model yanıt vermezse ilk bakış geçerli: ipucu kalır (boş yanıt "bulunmuyor"
    # sayılmaz). Sahte çağrı zincirin sıradaki modeli adına yanıtlar: _judge boş yanıtta zinciri sonuna kadar dener.
    picks = iter(["A"])
    V.call = lambda role, prompt, **k: Result(f'{{"choice": "{next(picks, "")}"}}', V.ROLES[role][0], False)
    S.D.record = rec.append
    try:
        e = S.cue({**it, "id": "f", "model": "vertex/gemini-4-argon"})
    finally:
        V.call, S.D.record = real_call2, orig_rec
    assert e["cue"] and e["pick"] == "A" and e["pick2"] == ""


def test_combo_rule() -> None:
    """5 yargılı kombinasyon kuralla zor: cetvel ne derse desin; 4 yargılı ölçülür; mutlak sözcük kestirmesi anahtarı
    veriyorsa kural uygulanmaz; öğrenci verisi önce."""
    lines = ["Seçilim ile ilgili aşağıdaki yargılardan hangileri doğrudur?", "I. Elitizm en iyiyi korur.",
             "II. Turnuva rastgele seçer.", "III. Rulet uygunlukla orantılıdır.", "IV. Mutasyon çeşitlilik katar.",
             "V. Çaprazlama iki ebeveyn kullanır."]
    q = {"type": "multiple_choice", "pattern": "combo_statements", "question": "\n".join(lines),
         "options": ["I ve III", "I, III ve IV", "II ve V", "I, III, IV ve V"], "answer_index": 3, "difficulty": "hard"}
    it = {"q": q, "check": {"facts": 5}}
    assert D.premises(q) == 5 and D.premises({**q, "options": ["a", "b", "c", "d"]}) == 0
    # 2026-11-23: kuralla zor kapalı (düzey tanımı: zincirleme kural); biçim de cetvelle ölçülür. Düzenek duruyor:
    # 2026-12-21: 5 öncüllü dengeli şıklı biçim kör okumada 10/10 zor → "öncül" kaynağıyla zor (COMBO_RULE_HARD); mutlak
    # sözcük kestirmesi varsa yine cetvel; 4 öncüllü ölçülür.
    assert not D.RULE_HARD and D.COMBO_RULE_HARD
    e = D.effective(it, effort={"think": 300})
    assert e["level"] == "hard" and e["source"] == "öncül"
    q4 = {**q, "question": "\n".join(lines[:5]), "options": ["I ve III", "I, III ve IV", "II ve IV", "I ve II"]}
    assert D.effective({"q": q4, "check": {"facts": 4}}, effort={"think": 300})["source"] == "cetvel"
    cue = {**q, "question": q["question"].replace("II. Turnuva rastgele", "II. Turnuva her zaman rastgele")}
    assert D.absolute_cue(cue) and D.effective({"q": cue, "check": {"facts": 5}}, effort={"think": 300})["source"] != "öncül"
    D.COMBO_RULE_HARD = False
    try:
        assert D.effective(it, effort={"think": 300})["source"] == "cetvel"
    finally:
        D.COMBO_RULE_HARD = True
    D.RULE_HARD = True
    try:
        _combo_rule_on(q, it, lines)
    finally:
        D.RULE_HARD = False


def test_user_level() -> None:
    """Kullanıcının koyduğu düzey: cetvel ne derse desin; gerçek öğrenci verisi ezer."""
    q = {"type": "multiple_choice", "question": "Hangileri sırayla gelir?", "options": ["a", "b", "c", "d"],
         "answer_index": 0, "difficulty": "medium", "pattern": "ordering"}
    it = {"q": q, "check": {"facts": 2}, "level_by": "kullanıcı", "set_level": "hard"}
    e = D.effective(it, effort={"think": 100})
    assert e["level"] == "hard" and e["source"] == "kullanıcı"
    assert D.effective(it, real={"n": 8, "level": "medium", "p": 0.7})["source"] == "öğrenci"
    assert D.effective({**it, "set_level": "çok zor"}, effort={"think": 100})["source"] == "cetvel"


def test_read_level() -> None:
    """Okunarak düzeltilen düzey: ölçümü ezer; kullanıcının düzeyini ve gerçek öğrenci verisini ezmez."""
    from src.review_store import fix_level
    q = {"type": "multiple_choice", "question": "Tanımı nedir?", "options": ["a", "b", "c", "d"], "answer_index": 0, "difficulty": "medium"}
    it, fix = {"q": q, "check": {"facts": 1}}, {"id": "x", "level": "easy", "why": "notta yazıyor"}
    fix_level(it, None)
    assert "level_by" not in it
    fix_level(it, fix)
    e = D.effective(it, effort={"think": 100})
    assert (e["level"], e["source"]) == ("easy", "okuma")
    assert D.effective(it, real={"n": 8, "level": "medium", "p": 0.7})["source"] == "öğrenci"
    mine = {"q": q, "check": {"facts": 1}, "level_by": "kullanıcı", "set_level": "hard"}
    fix_level(mine, fix)
    assert mine["set_level"] == "hard"


def test_recalled() -> None:
    """Yüklemede yazılan "hatırla / anla" sorusunun orta iddiası tutmaz (okumada 121'de 111 kolay); hesap, uygulama, sınav
    için yazılan ve cetvelin zor ölçtüğü soru değişmez; kısa cevapta ölçülmemiş "zor" iddiası orta."""
    q = {"type": "multiple_choice", "question": "Hangisi doğrudur?", "options": ["a", "b", "c", "d"], "answer_index": 0,
         "difficulty": "medium", "bloom_level": "understand"}
    level = lambda it, think=100: D.effective({"check": {"facts": 2}, **it}, effort={"think": think})["level"]  # noqa: E731
    assert level({"q": q}) == "easy" and D.effective({"q": q, "check": {"facts": 2}}, effort={"think": 9000, "think_open": 9000})["level"] == "hard"
    assert level({"q": {**q, "bloom_level": "apply"}}) == "medium" and level({"q": {**q, "compute": {"expression": "3*4+2"}}}) == "medium"
    assert level({"q": q, "requested_difficulty": "medium"}) == "medium"
    short = {"type": "short_answer", "question": "Hangi dağılım?", "answer": "Poisson", "difficulty": "hard", "bloom_level": "remember"}
    assert D.effective({"q": short, "check": {"facts": 1}})["level"] != "hard"


def test_real_steps() -> None:
    """Zincirin gerçek adım sayısı: yarıya bölme + iki toplama 0; hız dönüşümlü bölme + çarpımlı toplam 2; yardımcı
    fonksiyondaki min sayılır; bozuk kod None."""
    adds = "def step_1(p):\n    return p['t'] // 2\n\ndef step_2(p, r):\n    return r + p['a']\n\n" \
           "def step_3(p, r):\n    return r + p['b']\n"
    mixed = "def step_1(p):\n    return p['size'] // (p['speed'] * 1000)\n\ndef step_2(p, r):\n    return r + p['prop']\n\n" \
            "def step_3(p, r):\n    return r + (p['n'] - 1) * step_1(p)\n"
    helper = "def _neck(p):\n    return min(p['up'], p['core'])\n\ndef step_1(p):\n    return _neck(p)\n\n" \
             "def step_2(p, r):\n    return p['size'] / r\n"
    assert D.real_steps(adds) == 0 and D.real_steps(mixed) == 2 and D.real_steps(helper) == 2
    assert D.real_steps("def step_1(p) return") is None and D.real_steps(None) is None and not D.REAL_STEPS


def _combo_rule_on(q: dict, it: dict, lines: list[str]) -> None:
    e = D.effective(it, effort={"think": 300})
    assert e["level"] == "hard" and e["source"] == "kural"
    four = {**q, "question": "\n".join(lines[:5]), "options": ["I ve III", "I, III ve IV", "II ve IV", "III ve IV"],
            "answer_index": 1}
    assert D.premises(four) == 4 and D.effective({**it, "q": four}, effort={"think": 300})["source"] == "cetvel"
    # tek yanlış öncül (II) mutlak sözcük taşıyor: kurnaz tahmin ("mutlak olan yanlış") anahtarı veriyor → kural yok
    absolute = {**q, "question": q["question"].replace("II. Turnuva rastgele", "II. Turnuva her zaman rastgele")}
    assert D.absolute_cue(absolute)
    assert D.effective({**it, "q": absolute}, effort={"think": 300})["source"] == "cetvel"
    assert D.effective(it, real={"n": 30, "level": "medium", "p": 0.6})["level"] == "medium"


def test_absolute_cue() -> None:
    """Öncüllü soruda "mutlak sözcüklü öncül yanlış, gerisi doğru" kestirmesi anahtarı veriyorsa bir düzey aşağı. Kestirme
    anahtarı vermiyorsa ya da öncül sorusu değilse dokunulmaz."""
    stem = "\n".join(["Bu yaklaşımla ilgili;", "I. Biyolojik etken kalksa da sosyal riskler sürer.",
                      "II. Tıbbi tedavi tek başına yayılımı engeller.", "III. Bireyin çevresi göz ardı edilmiştir.",
                      "yargılarından hangileri doğrudur?"])
    q = {"type": "multiple_choice", "question": stem, "options": ["I ve III", "Yalnız I", "II ve III", "I, II ve III"],
         "answer_index": 0, "difficulty": "medium"}
    assert D.absolute_cue(q)
    assert not D.absolute_cue({**q, "answer_index": 1})  # anahtar "Yalnız I": kestirme I ve III der, tutmaz
    plain = stem.replace("tek başına yayılımı engeller", "yayılımı artırır")
    assert not D.absolute_cue({**q, "question": plain})  # mutlak sözcük yok
    assert not D.absolute_cue({**q, "question": "Hangisi doğrudur?", "options": ["a", "b", "c", "d"]})
    e = D.effective({"q": q, "check": {}}, effort={"think": 100})
    assert e["level"] == "easy" and e.get("absolute")


if __name__ == "__main__":
    test_structure()
    test_compound()
    test_fact_count()
    test_levels()
    test_claims_and_elo()
    test_item_analysis()
    test_fresh_attempts()
    test_simulated_answer_check()
    test_evolve_offline()
    test_cetvel()
    test_cetvel_notlu()
    test_absolute_cue()
    test_combo_rule()
    test_real_steps()
    test_user_level()
    test_read_level()
    test_recalled()
    print("difficulty: tüm testler geçti")
