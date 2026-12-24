"""Akışın yeniden çalıştırılması havuzu silmemeli. Çalıştırma: python -m tests.test_pipeline"""

import math

from src import request as _R
from src.pipeline import merge_existing
from src.review_store import question_id

_R.CHAIN_HARD = False  # zincir yolu kendi testinde (test_chain_model); buradaki akışlar öbür kaynakları sınar

_R.CUE_CHECK = False  # sınav kapanışındaki çift denetimi doğrulayıcı çağırır (§4j); akış testleri onsuz (test_cue_pairs)


from src.verification import verify as _V

_MISSING, _V.missing_check = _V.missing_check, lambda q, role: {"missing": ""}  # API çağırır (§4l); kendi testinde geri konur


def _q(text: str, chunk: str = "D:p1", model: str = "qwen") -> dict:
    return {"model": model, "q": {"question": text}, "chunk_ids": [chunk],
            "check": {"status": "passed_checks", "rejected": []}, "verification": {"label": "verified"}}


def test_all() -> None:
    chunks = {"D:p1": {}, "D:p2": {}}
    old = [_q("Moore Yasası neyi öngörür?"), _q("CPI neyi ölçer?", "D:p2"), _q("Eski sayfadaki soru?", "D:p9")]
    items = [_q("Moore Yasası neyi öngörür?"),                 # önbellekten aynen geldi → atlanır
             _q("Moore Yasası neyi öngörür?", model="gemini"),  # başka modelden aynı metin → tekrar, reddedilir
             _q("Amdahl Yasası hızlanmayı nasıl sınırlar?", model="gemini")]
    kept, stale, new = merge_existing(old, items, chunks)
    assert [question_id(i) for i in kept] == [question_id(i) for i in old[:2]]  # eskiler korunur, değişmez
    assert len(stale) == 1 and stale[0]["chunk_ids"] == ["D:p9"]              # parçası kalmayan düşer
    assert len(new) == 2 and new[0]["check"]["rejected"] == ["duplicate"]     # tekrar doğrulamaya gitmez
    assert new[1]["check"]["status"] == "passed_checks"
    assert all(i["check"]["status"] == "passed_checks" for i in kept)


def test_new_note_units() -> None:
    """Yeni notta bulunanlar: başka haftanın slaytı, birleşik birimde soru sayısı, takılan görsel okuma."""
    from src.chunking.chunker import is_recap
    from src.generation.generate import _n_questions
    from src.ingestion.vision import squash
    assert all(map(is_recap, ("GEÇEN HAFTA…", "Gelecek hafta...", "Haftaya…", "SUNUM İÇERİĞİ", "Next week", "OUTLINE")))
    assert not any(map(is_recap, (None, "", "2. Haftadan 3. Haftaya", "Bu Hafta...", "Geçen Süre ve CPU Süresi", "7. Haftaya Bağlantı")))
    many = "\n".join(f"[s.{p}] " + "a" * 380 for p in range(1, 11))
    assert _n_questions("[s.1] " + "a" * 3800) == 4 and _n_questions(many) == 7 and _n_questions("[s.1] kısa") == 1
    assert squash("sonuç\n1 0 1 0\n" + "1 " * 300 + "son") == "sonuç\n1 0 1 0\n1 … son"
    assert squash("| --- | --- | --- |") == "| --- | --- | --- |"


def test_repair() -> None:
    """Onarım: doğrulayıcının karar verip kabul etmediği çoktan seçmeli düzeltilmeye gider; çekimser, doğrulanmış, kodla
    reddedilmiş, hesap ve zaten onarılmış sorular gitmez. repair_request yanıtı birim birim asılına bağlar. API
    çağırmaz (call sahte)."""
    import json as _json
    from types import SimpleNamespace

    from src import request as R
    from src import review_store as rs
    from src.generation import generate as G

    def item(label="needs_review", verdicts=None, **kw):
        q = {"question": "x + y = 13, M'nin 9 ile bölümünden kalandır. M² kaç?", "type": "multiple_choice",
             "options": ["6", "4", "7", "1"], "answer_index": 2, "answer": "7", "evidence_quote": "A = Bx + K"}
        q.update(kw.pop("q", {}))
        return {"unit": "Bölme", "model": "vertex/gemini-4-argon", "chunk_ids": ["c1"], "q": q,
                "check": {"status": kw.pop("status", "passed_checks"), "rejected": []},
                "verification": {"label": label, "why": "anahtar yanlış", "verifier_reason": "remainder < 9",
                                 "option_verdicts": verdicts if verdicts is not None else
                                 {"A": "incorrect", "B": "incorrect", "C": "incorrect", "D": "incorrect"}}, **kw}

    assert R.repairable(item())
    assert not R.repairable(item(verdicts={c: "unknown" for c in "ABCD"}))   # çekimser: sorun doğrulayıcıda olabilir
    assert not R.repairable(item(label="verified"))
    assert not R.repairable(item(status="rejected"))
    assert not R.repairable(item(q={"compute": "x**2"}))
    assert not R.repairable(item(repaired_from="abc"))                       # bir kez
    seen = {}
    fixed = {"question": "Birer basamaklı x, y için EKOK 42; M ≡ x + y (mod 9). M² ≡ ? (mod 9)", "type": "multiple_choice",
             "options": ["6", "4", "7", "1"], "answer_index": 2, "answer": "7", "evidence_quote": "A = Bx + K"}
    saved = G.call, rs.load_chunks
    G.call = lambda role, prompt, **k: seen.update(role=role, prompt=prompt) or SimpleNamespace(
        text=_json.dumps({"units": [{"unit": "U1", "questions": [fixed]}]}), model="vertex/gemini-4-argon")
    rs.load_chunks = lambda: {"c1": {"id": "c1", "page": 1, "text": "A = Bx + K ve 0 ≤ K < x"}}
    try:
        out = G.repair_request([item()], "tr", "hard")
    finally:
        G.call, rs.load_chunks = saved
    assert seen["role"] == "generate_hard" and "REPAIR TASK" in seen["prompt"] and "remainder < 9" in seen["prompt"]
    assert len(out) == 1 and out[0]["repaired_from"] == rs.question_id(item())
    assert out[0]["q"]["question"].startswith("Birer basamaklı") and out[0]["requested_difficulty"] == "hard"


def test_parts() -> None:
    """Üretim planı paralel parçalara: çok soru istenen konu bölünür, az sorulu konular birleşir."""
    from src import request as R
    u = {"title": "x"}
    parts = R._parts([(u, 7, ["m"] * 7), ({"title": "y"}, 1, ["m"]), ({"title": "z"}, 2, ["m", "s"])], size=3)
    assert [[n for _, n, _ in p] for p in parts] == [[3], [3], [1, 1], [2]]
    assert parts[3][0][2] == ["m", "s"] and sum(n for p in parts for _, n, _ in p) == 10


def test_flow() -> None:
    """Sınav isteğinin akışı: parçalar paralel üretilir, gelen soru hemen doğrulanır; reddedilen hemen onarıma, "orta"
    istenip kolay ölçülen hemen zorlaştırmaya gider; istenen sayı dolunca istek "done" olur. Kombinasyon soruları
    sınavın en çok üçte biri; istenen düzey eksik kalınca aynı istekte komşu düzeyde ölçülenlerle tamamlanır (zor →
    orta, orta → zor). Bir işçinin hatası akışı kilitlemez. API çağırmaz."""
    import copy
    import json
    import math
    import tempfile
    from pathlib import Path

    from src import difficulty as D
    from src import request as R
    from src import review_store as rs
    from src import simulate as S
    from src.generation import generate as G
    from src.verification import verify as V

    texts = {"orta": ["Elitizm yakınsamayı neden hızlandırır?", "Turnuva boyutu seçilim baskısını nasıl değiştirir?",
                      "Rulet çarkı negatif uygunlukta neden bozulur?"],
             "kolay": ["Mutasyon oranı nedir?"], "hatalı": ["Çaprazlama noktası kaç tanedir?"]}

    def item(text: str, **kw) -> dict:
        return {"unit": "T1", "model": "vertex/gemini-3.8-flash", "chunk_ids": ["c1"], "doc": "d",
                "q": {"question": text, "type": "multiple_choice", "options": list("abcd"), "answer_index": 0,
                      "difficulty": "medium"}, "check": {"status": "passed_checks", "rejected": [], "evidence_page": 1},
                **kw}

    calls, medium_patterns = [], []

    def fake_generate(spec, language, difficulty, worked=False, role=None, patterns=None):
        # kalıp yalnızca açık düzenekte atanır: ortada ASSIGN_MEDIUM (kart 6, kapalı), zorda ASSIGN_PATTERNS (kapalı)
        assert (patterns is not None) == ((difficulty == "medium" and R.ASSIGN_MEDIUM)
                                          or (difficulty == "hard" and R.ASSIGN_PATTERNS))
        if patterns:
            medium_patterns.extend(x for unit in patterns for x in unit)
        calls.append([n for _, n, _ in spec])
        batch = ([texts["orta"][0], texts["kolay"][0], texts["hatalı"][0]] if len(calls) == 1
                 else texts["orta"][1:])
        return [item(t) for t in batch[: sum(n for _, n, _ in spec)]]

    def fake_verify(it, chunks, light=False, **kw):
        if it["q"]["question"] == "PATLA":
            raise ValueError("beklenmeyen hata")
        if it["q"]["question"] in texts["hatalı"]:
            return {"label": "needs_review", "option_verdicts": {"A": "incorrect", "B": "correct", "C": "", "D": ""}}
        return {"label": "verified"}

    def fake_apply(items):
        for it in items:
            t = it["q"]["question"]
            it["q"]["difficulty"] = "easy" if t in texts["kolay"] else "hard" if t.startswith("Zor") else "medium"
        return items

    tmp = Path(tempfile.mkdtemp())
    chunks = {"c1": {"id": "c1", "doc": "d", "page": 1, "text": "Elitizm en iyi bireyi korur."}}
    saved = (R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks, G.generate_request, G.repair_request, G.evolve_request,
             V.verify_item, S.run_effort, S.run_cue, S.run, D.apply, R.combo_items)
    R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks = tmp, tmp, lambda: {}, lambda: chunks
    typed_hard, R.TYPED_HARD = R.TYPED_HARD, False  # zor istekte v3 yolu: malzeme haritası çıkarılmasın (API)
    G.generate_request = fake_generate
    G.repair_request = lambda its, lang, target, role=None: [item("Tek noktalı çaprazlamada kaç kesim yapılır?",
                                                                   repaired_from=rs.question_id(its[0]))]
    G.evolve_request = lambda pairs, lang, target, worked=False, role=None: [item("İki kez mutasyon olasılığı nedir?")]
    V.verify_item = fake_verify
    S.run_effort = S.run_cue = S.run = lambda *a, **k: []
    D.apply = fake_apply
    R.combo_items = lambda req, plan, chunks: []

    def request(n: int, difficulty: str) -> dict:
        req = {"id": f"t-{n}-{difficulty}", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": difficulty,
                                                       "kinds": ["multiple_choice"], "n": n, "language": "tr"},
               "sources": {"T1": [{"doc": "d", "page": 1, "chunk": "c1", "distance": 0.1}]},
               "pool_ids": [], "missing": {"T1": n}, "new_ids": [], "status": "generating", "progress": ""}
        R.save(req)
        try:
            R.run(req["id"])
        except ValueError:  # işçi hatası, istek kapandıktan SONRA günlüğe yükselir
            assert difficulty == "hard"
        return R.load(req["id"])

    try:
        R.ASSIGN_MEDIUM = True  # sistemde kapalı (kart 6, ölçüldü); düzenek deney için çalışmalı
        try:
            req = request(4, "medium")
        finally:
            R.ASSIGN_MEDIUM = False
        assert calls[:2] == [[3], [2]]  # 4 eksik + %20 fazla = 5 soru, iki parça aynı anda
        assert sorted(medium_patterns[:5]) == sorted(R.MEDIUM_PATTERNS[i % 3] for i in range(5))  # sırayla, parçalara
        assert req["status"] == "done" and len(req["new_ids"]) >= 4
        assert "düzeltilerek" in req["progress"] or "zorlaştırılarak" in req["progress"]
        lines = (tmp / "istek_tr.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(lines) >= 6  # ilk 5 + en az bir ikinci tur; hepsi havuza yazılır
        # "Zor" istendi (eksiğin 2 katı üretilir: 8 soru, 3 parça), 1 zor + 2 orta çıkar, bir işçi patlıyor: zorda
        # zorlaştırma yok; eksik, aynı istekte orta ölçülenlerle dolar
        calls.clear()
        G.generate_request = lambda spec, *a, **k: calls.append(k["patterns"]) or [
            item("PATLA"), item("Zor: iki adımlı seçilim hesabı?"), item(texts["orta"][2]), item(texts["orta"][1])]
        R.ASSIGN_PATTERNS = True  # sistemde kapalı (ölçüldü, kötüleştirdi); düzenek deney için çalışmalı
        R.ROUND2_S = 0  # ikinci tur aşağıda ayrıca denenir
        try:
            req = request(4, "hard")
        finally:
            R.ASSIGN_PATTERNS, R.ROUND2_S = False, 240
        ask = math.ceil(4 * R.HARD_ASK)  # zorda eksiğin HARD_ASK katı
        assert len(calls) == math.ceil(ask / R.GEN_PART) and req["status"] == "done" and len(req["new_ids"]) == 3
        # Kalıplar kodla, bütün parçalara sırayla: HARD_PATTERNS sırayla, yanılgılı öncül yok
        flat = sorted(x for pats in calls for unit in pats for x in unit)
        assert flat == sorted(R.HARD_PATTERNS[i % len(R.HARD_PATTERNS)] for i in range(ask))
        assert "zor yetmediği için 2 orta soruyla tamamlandı" in req["progress"]
        assert "istenen 4 sorudan 3 tanesi hazır" in req["progress"]
        # İkinci üretim turu: ilk tur yalnızca kolay getirdi (zorda tamamlamaya da girmez) → eksik kadar bir tur daha; süre
        # sınırı geçtiyse tur yok, sınav eksik kalır
        for limit, want_calls, want_new in ((240, 4, 2), (0, 2, 0)):
            calls.clear()
            G.generate_request = lambda spec, *a, **k: calls.append(1) or (
                [item("Mutasyon oranı nedir?")] if len(calls) <= 2 else
                [item("Zor: üç adımlı seçilim zinciri nedir?"), item("Zor: elitizm ile turnuva birlikte nasıl işler?")])
            R.ROUND2_S = limit
            try:
                req = request(2, "hard")
            finally:
                R.ROUND2_S = 240
            assert len(calls) == want_calls and len(req["new_ids"]) == want_new, (limit, calls, req["progress"])
            assert ("ikinci üretim turuyla" in req["progress"]) == bool(want_new)
        # Pencere sınavın soru sayısıyla büyür
        assert R._round2_window(5) == R._round2_window(10) == R.ROUND2_S and R._round2_window(20) == 2 * R.ROUND2_S
        # "Orta" istendi, 2 orta + 1 zor çıkar (öbür parça aynı soruları getirir: tekrar, elenir): eksik zorla dolar
        G.generate_request = lambda spec, *a, **k: [item(texts["orta"][0]), item(texts["orta"][1]),
                                                    item("Zor: üç adımlı seçilim zinciri?")]
        req = request(3, "medium")
        assert req["status"] == "done" and len(req["new_ids"]) == 3
        assert "orta yetmediği için 1 zor soruyla tamamlandı" in req["progress"] and "istenen" not in req["progress"]
        # Kombinasyon: 3 soruluk sınavda en çok 1 (iki tane kuruldu, ikincisi havuza kalır)
        G.generate_request = lambda spec, *a, **k: [item(texts["orta"][0]), item(texts["orta"][1])]
        built = [item(f"{t} ile ilgili yargılardan hangileri doğrudur?") for t in ("Elitizm", "Turnuva seçimi")]
        for it in built:
            it["q"]["pattern"] = "combo_statements"
        R.combo_items = lambda req, plan, chunks: copy.deepcopy(built)
        assert R._combo_plan({"params": {"difficulty": "medium", "kinds": ["multiple_choice"], "n": 3},
                              "missing": {"T1": 3}}) == {"T1": 2}
        req = request(3, "medium")
        lines = [json.loads(x) for x in (tmp / "istek_tr.jsonl").read_text(encoding="utf-8").splitlines()]
        new = {rs.question_id(x): x for x in lines}
        assert sum(str(new[i]["q"].get("pattern")).startswith("combo") for i in req["new_ids"]) == 1
        # Modelin yazdığı öncüllü sorular da aynı sınıra sayılır: 3 soruluk sınavda en çok 1 öncüllü
        R.combo_items = lambda req, plan, chunks: []

        def premise_item(text: str) -> dict:
            it = item(text)
            it["q"]["options"] = ["Yalnız I", "I ve II", "II ve III", "I, II ve III"]
            return it

        G.generate_request = lambda spec, *a, **k: [
            premise_item("Elitizm korunduğunda yargılardan hangileri doğrudur?"),
            premise_item("Turnuva boyutu büyürse hangileri gerçekleşir?"),
            premise_item("Rulet çarkında negatif uygunlukta hangileri olur?")] + [item(t) for t in texts["orta"]]
        req = request(3, "medium")
        assert req["status"] == "done" and len(req["new_ids"]) == 3
        lines = [json.loads(x) for x in (tmp / "istek_tr.jsonl").read_text(encoding="utf-8").splitlines()]
        new = {rs.question_id(x): x for x in lines}
        assert sum(R.premise_style(new[i]["q"]) for i in req["new_ids"]) <= 1
        # Sınır son çare olarak aşılır: yalnızca öncüllü soru çıkarsa sınav yine dolar (katı sınır 6/10 bırakıyordu)
        G.generate_request = lambda spec, *a, **k: [
            premise_item("Seçilim baskısı artınca yargılardan hangileri doğrudur?"),
            premise_item("Mutasyon olasılığı düşerse hangileri gerçekleşir?"),
            premise_item("Popülasyon küçülürse hangileri beklenir?")]
        req = request(3, "medium")
        assert req["status"] == "done" and len(req["new_ids"]) == 3 and "istenen" not in req["progress"]
        # Karışık = dengeli: 10 → 3 kolay, 4 orta, 3 zor; her düzey kendi akışında, üçü aynı anda; sınav kolaydan zora
        assert R.mix_counts(10) == {"easy": 3, "medium": 4, "hard": 3} and R.mix_counts(5) == {"easy": 1, "medium": 3,
                                                                                                 "hard": 1}
        R.combo_items = lambda req, plan, chunks: []
        seen_levels = []
        # tekrar denetimi (mark_duplicates) benzer metinleri eler: her soru bambaşka bir cümle
        sentences = iter(["mutasyon oranı yükselince popülasyonda ne değişir", "elitizm en iyi bireyi nasıl korur",
                          "turnuva boyutu büyüdükçe seçilim baskısı neden artar", "rulet çarkında olasılık neye göre",
                          "tek noktalı çaprazlamada kesim yeri nasıl seçilir", "ikili kodlamada bit sayısı nasıl bulunur",
                          "erken yakınsama hangi belirtiyle anlaşılır", "uygunluk fonksiyonu negatifse ne yapılır",
                          "çeşitlilik kaybı aramayı nasıl etkiler", "nesil sayısı arttıkça maliyet nasıl değişir",
                          "kromozom uzunluğu hassasiyete nasıl bağlıdır", "sıralama seçimi rulete göre neden kararlı",
                          "durdurma ölçütü olarak hangi koşullar kullanılır", "kısıt ihlali ceza terimiyle nasıl işlenir",
                          "gerçel kodlamada mutasyon nasıl uygulanır", "çok amaçlı problemde pareto önü nedir",
                          "başlangıç popülasyonu rastgele mi kurulur", "aynı bireyin iki kez seçilmesi mümkün mü"])

        def by_level(spec, language, difficulty, *a, **k):
            seen_levels.append(difficulty)
            stem = {"easy": "Kolay", "medium": "Orta", "hard": "Zor:"}[difficulty]
            return [item(f"{stem} {next(sentences)}?") for _, n, _ in spec for _ in range(n)]

        G.generate_request = by_level
        D.apply = lambda items: [it["q"].update(difficulty="easy" if it["q"]["question"].startswith("Kolay") else
                                                "hard" if it["q"]["question"].startswith("Zor") else "medium") or it
                                 for it in items]
        R.all_items = lambda: {rs.question_id(x): {**x, "id": rs.question_id(x)} for x in
                               D.apply([json.loads(l) for l in (tmp / "istek_tr.jsonl").read_text(
                                   encoding="utf-8").splitlines()])}
        req = {"id": "t-karisik", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": None, "mixed": True,
                                             "kinds": ["multiple_choice"], "n": 5, "language": "tr"},
               "sources": {"T1": [{"doc": "d", "page": 1, "chunk": "c1", "distance": 0.1}]}, "pool_ids": [],
               "missing": {"T1": 5}, "level_missing": {"easy": {"T1": 1}, "medium": {"T1": 3}, "hard": {"T1": 1}},
               "new_ids": [], "status": "generating", "progress": ""}
        R.save(req)
        R.run(req["id"])
        req = R.load(req["id"])
        assert set(seen_levels) == {"easy", "medium", "hard"} and req["status"] == "done"
        assert len(req["new_ids"]) == 5 and req["progress"].startswith("Karışık sınav: havuzdan 0, yeni 5")
        levels = [it["q"]["difficulty"] for it in R.items_of(req)]  # karışık sırada (istek kimliğiyle sabit)
        assert sorted(levels) == ["easy", "hard", "medium", "medium", "medium"] and levels == [
            it["q"]["difficulty"] for it in R.items_of(req)], levels
    finally:
        (R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks, G.generate_request, G.repair_request, G.evolve_request,
         V.verify_item, S.run_effort, S.run_cue, S.run, D.apply, R.combo_items) = saved
        R.TYPED_HARD = typed_hard


def test_premise_select() -> None:
    """Öncüllü soru sınırı havuzdan seçimde de: sınavın en çok üçte biri (COMBO_SHARE); önce öncülsüz sorular girer, sınırı
    aşan öncüllü yalnızca başka uygun soru yoksa (sınır yüzünden üretim yapılmaz). API çağırmaz."""
    import time

    from src import request as R

    def it(i: int, premise: bool) -> dict:
        return {"id": f"q{i}", "doc": "d", "check": {"status": "passed_checks", "evidence_page": 1},
                "verification": {"label": "verified"},
                "q": {"question": f"soru {i}", "type": "multiple_choice", "difficulty": "hard",
                      "options": ["Yalnız I", "I ve II", "II ve III", "I, II ve III"] if premise else list("abcd")}}

    items = {x["id"]: x for x in [it(i, i < 4) for i in range(6)]}  # 4 öncüllü + 2 düz zor soru
    assert R.premise_style(items["q0"]["q"]) and not R.premise_style(items["q5"]["q"])
    assert R.premise_style({"pattern": "combo_statements", "options": list("abcd")})
    def select(quota: int) -> tuple[dict, dict]:
        ctx = {"items": items, "blocked": set(), "kinds": ["multiple_choice"], "types": {"multiple_choice"},
               "hist": {}, "now": time.time(), "chosen": [], "backup": [], "skip": set(), "reviews_left": 2,
               "premise_left": 2}  # 6 soruluk sınavda 2
        return R._select({"T1": [{"doc": "d", "page": 1}]}, {"T1": quota}, "hard", ctx), ctx

    # 2026-12-21 (STRICT_POOL): zorda sınırı aşan öncüllü havuzdan girmez, eksik üretilir; son yedek (spare)
    missing, ctx = select(4)  # 2 düz + 2 öncüllü; fazla 2 öncüllü son yedekte
    assert missing == {} and sum(R.premise_style(items[i]["q"]) for i in ctx["chosen"]) == 2
    assert sum(R.premise_style(items[i]["q"]) for i in ctx["spare"]) == 2
    missing, ctx = select(6)  # başka soru yok: 2 soru üretilir, sınırı aşanlar üretim yetmezse son yedek
    assert missing == {"T1": 2} and len(ctx["chosen"]) == 4 and len(set(ctx["spare"])) == 2
    R.STRICT_POOL = False
    try:  # eski yol: sınır havuzda son çare olarak aşılır, üretim istenmez
        missing, ctx = select(4)
        assert missing == {} and sum(R.premise_style(items[i]["q"]) for i in ctx["backup"]) == 2
        missing, ctx = select(6)
        assert missing == {} and len(ctx["chosen"]) == 6
    finally:
        R.STRICT_POOL = True
    # Öncüllü yeri: orta 10'da 5, zor ve karışıkta 3
    assert [R.premise_room(10, lv) for lv in ("medium", "hard", None, "easy")] == [5, 3, 3, 3]


def _pool_item(i: str, level: str, pattern: str = "", page: int = 1, material: str | None = None) -> dict:
    return {"id": i, "doc": "d", "check": {"status": "passed_checks", "evidence_page": page},
            "verification": {"label": "verified"}, **({"material": material} if material else {}),
            "q": {"question": f"soru {i}", "type": "multiple_choice", "difficulty": level, "pattern": pattern,
                  "options": list("abcd")}}


def test_matching_cap_select() -> None:
    """Eşleştirme sınırı havuzdan seçimde katı. Sınırı aşan eşleştirme ne sınava ne yedeğe girer, eksik kalır.
    2026-11-21'den zorda öbür çeşitlerin sınırı da katı. API çağırmaz."""
    import time
    from collections import Counter

    from src import request as R

    # e0 ile e1 aynı kümeden
    items = {x["id"]: x for x in [_pool_item(f"e{i}", "hard", "matching", material=f"d:t{i}:matching") for i in range(4)]
             + [_pool_item(f"t{i}", "hard", "reverse_inference") for i in range(3)]}
    items["e1"]["material"] = items["e0"]["material"]
    ctx = {"items": items, "blocked": set(), "kinds": ["multiple_choice"], "types": {"multiple_choice"}, "hist": {},
           "now": time.time(), "chosen": [], "backup": [], "skip": set(), "reviews_left": 2, "premise_left": 2,
           "type_used": Counter(), "type_cap": 2}
    missing = R._select({"T1": [{"doc": "d", "page": 1}]}, {"T1": 7}, "hard", ctx)
    chosen = [items[i]["q"]["pattern"] for i in ctx["chosen"]]
    # 2 eşleştirme + 2 ters çıkarım (sınırı aşan üçüncüsü girmez); 2 eşleştirme dışarıda → 3 eksik üretilir
    assert missing == {"T1": 3} and chosen.count("matching") == 2 and chosen.count("reverse_inference") == 2
    assert not ctx["backup"]
    mats = [items[i]["material"] for i in ctx["chosen"] if items[i]["q"]["pattern"] == "matching"]
    # aynı kümeden ikinci eşleştirme yok; sınavın kümeleri küme kimliğiyle (eşleştirme ve hikâye ortak, H.set_key)
    assert len(set(mats)) == len(mats) and {R.H.set_key(m) for m in mats} == ctx["matching_mats"]


def test_cue_pairs() -> None:
    """Cevabı veren çift: doğrulayıcının bulduğu çiftte cevabı verilen soru sıradaki yedekle değişir (sınavda zaten olan
    yedek atlanır); yedek yoksa soru kalır (sınav eksik kalmaz); aralık dışı ya da bozuk çift yok sayılır. API
    çağırmaz."""
    from src import request as R
    from src.verification import verify as V

    def q(i: str) -> dict:
        return {"id": i, "q": {"question": f"soru {i}", "type": "multiple_choice", "options": list("abcd"),
                               "answer_index": 0}}

    items = {i: q(i) for i in ("p1", "n1", "n2", "f1", "b1", "b2")}
    seen = []
    reply = {"pairs": [{"from": 2, "gives": 3, "why": "kök cevabı söylüyor"}, {"from": 9, "gives": 1}, {"from": "a"}]}
    orig_items, orig_judge = R.all_items, V._judge
    R.all_items = lambda: items
    V._judge = lambda role, prompt, max_tokens, keys: (seen.append(prompt), (None, reply))[1]
    try:
        pool, good, fill = ["p1"], ["n1", "n2"], ["f1"]
        swaps = R._split_cues([pool, good, fill], ["n1", "b1", "b2"])
        assert swaps == [("n2", "b1", "kök cevabı söylüyor")] and good == ["n1", "b1"]
        assert pool == ["p1"] and fill == ["f1"]
        assert "### 2." in seen[0] and "Correct: A" in seen[0] and "### 4." in seen[0]
        good2 = ["n1", "n2"]
        assert R._split_cues([["p1"], good2, ["f1"]], []) == [] and good2 == ["n1", "n2"]
        reply = {"pairs": "yok"}  # bozuk yanıt: çift yok
        assert R._split_cues([["p1"], ["n1", "n2"], []], ["b1"]) == []
    finally:
        R.all_items, V._judge = orig_items, orig_judge


def test_missing_check() -> None:
    """Eksik veri kontrolü: iki değer iki ayrı cevap vermiyorsa ya da itiraz titizlikse soru tamdır; kodla kurulan,
    öncüllü, görselli ve hocanın sorusu sorulmaz. API çağırmaz."""
    from types import SimpleNamespace

    from src.request import repairable
    V, asked, first, second = _V, [], {}, {"verdict": "valid"}

    def judge(role, prompt, max_tokens, keys):
        asked.append(prompt)
        return SimpleNamespace(model="m"), first if keys == ("complete",) else second

    it = {"model": "vertex/gemini-3.8-flash", "chunk_ids": [], "check": {"status": "passed_checks", "rejected": []},
          "q": {"type": "multiple_choice", "question": "Booth'ta A=0000, Q=0011 iken bir çevrim sonra?", "options": list("abcd"), "answer_index": 0}}
    saved = (V._judge, V.missing_check, V.verify_item)
    V._judge, V.missing_check = judge, _MISSING
    V.verify_item = lambda *a, **k: {"label": "verified", "option_verdicts": {"A": "correct"}}
    try:
        first = {"complete": "no", "missing": "M", "value_1": "0101", "answer_1": "x", "value_2": "1101", "answer_2": "y"}
        v = V.verify_new(it, {})
        assert v["label"] == "needs_review" and "M" in v["why"] and len(asked) == 2 and "Objection" in asked[1]
        assert "Booth" in asked[0] and "D) d" in asked[0] and repairable({**it, "verification": v})  # verisi eklenerek düzeltilir
        second = {"verdict": "pedantic"}
        assert V.verify_new(it, {}) == {"label": "verified", "option_verdicts": {"A": "correct"}, "complete": True}
        second, first = {"verdict": "valid"}, {**first, "answer_2": " X "}  # iki cevap aynı: eksik kanıtlanmadı
        assert V.verify_new(it, {})["complete"]
        first = {}  # yanıt yok: soru bekletilmez
        assert V.verify_new(it, {})["complete"]
        asked.clear()
        for extra in ({"slot_type": "code_chain"}, {"q": {**it["q"], "pattern": "combo_statements"}}, {"q": {**it["q"], "figure": {"page": 1}}},
                      {"q": {**it["q"], "pattern": "own_question"}}, {"q": {**it["q"], "type": "true_false"}}):
            assert V.verify_new({**it, **extra}, {})["label"] == "verified" and not asked
        V.verify_item = lambda *a, **k: {"label": "rejected"}
        assert V.verify_new(it, {}) == {"label": "rejected"} and not asked  # zaten elenen soruya para harcanmaz
    finally:
        V._judge, V.missing_check, V.verify_item = saved


def test_pool_fill() -> None:
    """Eksiği havuzdaki orta sorularla doldurma: üretim yok; zor sınav → orta (FILL_FROM). Eksik konuda orta yoksa öbür
    konununki girer, havuzda yetmeyen eksik kalır. API çağırmaz."""
    import tempfile
    from pathlib import Path

    from src import request as R

    items = {x["id"]: x for x in [_pool_item("z1", "hard"), _pool_item("z2", "hard"), _pool_item("o1", "medium"),
                                  _pool_item("o2", "medium", page=2), _pool_item("k1", "easy"),
                                  _pool_item("o3", "medium", page=9)]}  # o3 sınavın konularının sayfasında değil
    saved = (R.all_items, R.blocked_ids, R.REQ_DIR)
    R.all_items, R.blocked_ids, R.REQ_DIR = (lambda: items), set, Path(tempfile.mkdtemp())

    def request(n: int, missing: dict) -> dict:
        return {"id": f"t-doldur-{n}", "params": {"docs": ["d"], "topics": ["T1", "T2"], "difficulty": "hard",
                                                  "kinds": ["multiple_choice"], "n": n, "language": "tr"},
                "sources": {"T1": [{"doc": "d", "page": 1}], "T2": [{"doc": "d", "page": 2}]},
                "pool_ids": ["z1", "z2"], "new_ids": [], "missing": missing, "status": "partial",
                "premise_left": 1, "type_used": {}}

    try:
        req = request(4, {"T1": 2})
        assert R.pool_fill(req) == 2 and req["status"] == "partial" and req["pool_ids"] == ["z1", "z2"]  # önizleme
        assert R.pool_fill(req, apply=True) == 2  # T1'de o1, T2'den o2; kolay ve konu dışı girmez
        assert req["status"] == "ready" and req["missing"] == {} and set(req["pool_fill"]) == {"o1", "o2"}
        assert [x["q"]["difficulty"] for x in R.items_of(R.load(req["id"]))] == ["hard", "hard", "medium", "medium"]
        req = request(5, {"T1": 3})  # havuzda 2 orta: 1 soru eksik kalır (üretilebilir)
        assert R.pool_fill(req, apply=True) == 2 and req["status"] == "partial" and req["missing"] == {"T1": 1}
    finally:
        R.all_items, R.blocked_ids, R.REQ_DIR = saved


def test_fill_mixed() -> None:
    """Karışık sınavın eksiği hemen tamamlanır: zor → orta, yetmezse kolay; kolaylar yarıyı aşacaksa ya da tek düzey
    seçildiyse dokunulmaz. unfill eski hâline döndürür. API çağırmaz."""
    import tempfile
    from pathlib import Path

    from src import request as R

    items = {x["id"]: x for x in [_pool_item(f"o{i}", "medium", page=i) for i in (1, 2)] + [_pool_item(f"k{i}", "easy", page=i) for i in (1, 2, 3)]}
    saved = (R.all_items, R.blocked_ids, R.REQ_DIR)
    R.all_items, R.blocked_ids, R.REQ_DIR = (lambda: items), set, Path(tempfile.mkdtemp())

    def request(n: int, have: list[str], hard: int, **kw) -> dict:
        miss = {"T1": hard}
        return {"id": "t-karisik", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": None, "mixed": True,
                                              "kinds": ["multiple_choice"], "n": n, "language": "tr", **kw},
                "sources": {"T1": [{"doc": "d", "page": p} for p in (1, 2, 3)]}, "pool_ids": have, "new_ids": [], "missing": miss,
                "level_missing": {"hard": miss}, "status": "partial", "premise_left": 1, "type_used": {}, "backup_ids": ["k2", "k3"]}

    try:
        req = request(4, ["k1", "o1"], 2)  # bir orta kaldı, bir de kolay girer
        assert R.fill_mixed(req) and req["status"] == "ready" and req["missing"] == {}
        assert "o2" in req["pool_ids"] and len(R.items_of(R.load("t-karisik"))) == 4
        assert req["before_fill"]["level_missing"] == {"hard": {"T1": 2}} and R.reused(req) == 0  # "yedekten" ayrıca sayılmaz
        R.unfill(req)
        assert req["status"] == "partial" and req["pool_ids"] == ["k1", "o1"] and req["missing"] == {"T1": 2}
        assert req["backup_ids"] == ["k2", "k3"] and "pool_fill" not in req
        req = request(3, ["k1"], 2)
        items.pop("o1"), items.pop("o2")
        assert not R.fill_mixed(req) and req["status"] == "partial" and req["pool_ids"] == ["k1"]  # hepsi kolay olurdu
        assert not R.fill_mixed(request(4, ["k1"], 1, mixed=False))
    finally:
        R.all_items, R.blocked_ids, R.REQ_DIR = saved


def test_hard_min() -> None:
    """Zor sınavda zorun en az payı: zor az kaldıysa orta yedek eksiği kapatmaz, ikinci tur zor dener (_Flow.short).
    Havuzdan gelen zorlar düşülür; karışık sınavın zor payında ve öbür düzeylerde yok. Sayılar HARD_MIN'den. API
    çağırmaz."""
    from types import SimpleNamespace

    from src import request as R

    want = math.ceil(R.HARD_MIN * 10)
    items = {"z1": {"q": {"difficulty": "hard"}}, "o1": {"q": {"difficulty": "medium"}}}
    saved = R.all_items
    R.all_items = lambda: items

    def flow(difficulty: str, pool: list[str], parent=None):
        req = {"id": "t-zor-payi", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": difficulty,
                                              "kinds": ["multiple_choice"], "n": 10, "language": "tr"},
               "pool_ids": pool, "missing": {"T1": 10 - len(pool)}, "new_ids": []}
        return R._Flow(req, {}, parent=parent)

    try:
        f = flow("hard", ["z1", "o1"])  # havuzda 1 zor (+1 orta: pool_fill): want - 1 yeni zor gerekir
        assert f.hard_min == want - 1 and f.need == 8
        f.good, f.fill = ["a", "b"], [(f"m{i}", False, "x") for i in range(6)]
        assert f.short() == want - 3  # sınav dolu (2 zor + 6 orta) ama zor 3/10: eksik zor kadar daha denenir
        f.over = [("c", False), ("d", True)]  # çeşit sınırını aşan zor sayılır, eşleştirme sınırını aşan sayılmaz
        assert f.short() == want - 4
        assert flow("medium", []).hard_min == 0 and flow("hard", [], parent=SimpleNamespace(facts=R._Facts())).hard_min == 0
    finally:
        R.all_items = saved


def test_fact_repeat() -> None:
    """Sınav içi bilgi tekrarı: aynı malzeme öğesi ya da bir alıntısı öbürününkini içeren soru, havuzdan seçimde de yeni
    sorularda da son çare; başka uygun soru yoksa girer (sınav eksik kalmaz). Kısa liste öğesi ("C-Osmoz") bilgi
    sayılmaz. API çağırmaz."""
    import tempfile
    import time
    from pathlib import Path

    from src import request as R

    mikro = "0.2 mikrometre ya da 200 nanometreden daha küçük olan ayrıntıları ayırt edemez."

    def item(i: str, quotes: list[str], material: str | None = None, level: str = "hard") -> dict:
        it = _pool_item(i, level, material=material)
        it["q"].update(evidence_quote=quotes[0], evidence_quotes=quotes)
        return it

    a = item("a", ["Işık mikroskobu " + mikro])               # yargılı soru
    b = item("b", [mikro, "Kolesterol zar akışkanlığını düzenler."])  # kural sorusu: a'nın alıntısını içeriyor
    c = item("c", ["Lizozomlar hücre içi sindirimi sağlayan enzimleri taşır.", "C-Osmoz"])
    d = item("d", ["Ozmoz suyun seçici geçirgen zardan geçişidir.", "C-Osmoz"])  # c ile yalnızca kısa öğe ortak
    e = item("e", ["Golgi proteinleri paketler."], material="d:t4:story")
    g = item("g", ["Pasif taşınmada enerji harcanmaz."], material="d:t4:multi_definition")  # e ile aynı küme
    items = {x["id"]: x for x in (a, b, c, d, e, g)}
    F = {k: R.facts(v) for k, v in items.items()}
    assert R.same_fact(F["a"], F["b"]) and not R.same_fact(F["c"], F["d"]) and R.same_fact(F["e"], F["g"])
    assert F["c"][1] == [c["q"]["evidence_quote"]] and F["e"][0] == "d:t4"

    def select(quota: int) -> tuple[dict, list[str]]:
        ctx = {"items": items, "blocked": set(), "kinds": ["multiple_choice"], "types": {"multiple_choice"},
               "hist": {}, "now": time.time(), "chosen": [], "backup": [], "skip": set(), "reviews_left": 0,
               "premise_left": 0, "type_used": R.Counter(), "type_cap": 10}
        return R._select({"T1": [{"doc": "d", "page": 1}]}, {"T1": quota}, "hard", ctx), ctx["chosen"]

    for _ in range(5):  # sıra rastgele (random.shuffle): her seferinde a / b ve e / g ikilisinden biri
        missing, chosen = select(4)
        assert missing == {} and {"c", "d"} <= set(chosen) and len({"a", "b"} & set(chosen)) == 1
        assert len({"e", "g"} & set(chosen)) == 1
    # 2026-12-21 (STRICT_POOL): başka soru yok: tekrar havuzdan girmez, 2 soru üretilir; tekrarlar son yedek
    missing, chosen = select(6)
    assert missing == {"T1": 2} and len(chosen) == 4
    R.STRICT_POOL = False
    try:  # eski yol: tekrar son çare olarak girer, üretim istenmez
        missing, chosen = select(6)
        assert missing == {} and set(chosen) == set(items) and set(chosen[-2:]) in ({"a", "e"}, {"a", "g"},
                                                                                     {"b", "e"}, {"b", "g"})
    finally:
        R.STRICT_POOL = True

    # Yeni sorular (finish): bilgisi sınavda geçen zor soru (again), komşu düzeydeki (orta) tekrarsız sorudan sonra gelir
    saved = (R.all_items, R.REQ_DIR, R.CUE_CHECK)
    R.all_items, R.REQ_DIR, R.CUE_CHECK = (lambda: items), Path(tempfile.mkdtemp()), False
    try:
        req = {"id": "t-tekrar", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": "hard",
                                            "kinds": ["multiple_choice"], "n": 4, "language": "tr"},
               "pool_ids": ["a"], "missing": {"T1": 3}, "new_ids": [], "sources": {}}
        f = R._Flow(req, {})
        assert f.facts.repeats(F["b"]) and not f.facts.repeats(F["c"])
        f.good, f.again = ["c"], ["b"]
        f.fill = [("d", False, "x"), ("e", False, "y")]
        f.facts.exam.append(F["c"])
        f.facts.of.update(F)
        f.finish()  # eksik 2: önce tekrarsız ortalar (d, e); b yalnızca onlar yetmeseydi
        assert req["new_ids"] == ["c", "d", "e"] and "fact_repeats" not in req
        f2 = R._Flow({**req, "id": "t-tekrar2", "new_ids": []}, {})
        f2.good, f2.again, f2.fill = ["c"], ["b"], [("d", False, "x")]
        f2.facts.exam.append(F["c"])
        f2.facts.of.update(F)
        f2.finish()  # orta yetmedi: tekrar eden zor soru son çare olarak girer, kayda geçer
        assert f2.req["new_ids"] == ["c", "b", "d"] and f2.req["fact_repeats"] == ["b"]
        assert "bilgiyi yeniden soruyor" in f2.req["progress"]
        # havuzun son yedeği (spare_ids): üretim yetmeyince sınavı tamamlar, yeni soru sayılmaz
        f3 = R._Flow({**req, "id": "t-tekrar3", "new_ids": [], "spare_ids": ["g"]}, {})
        f3.good, f3.again, f3.fill = ["c"], [], [("d", False, "x")]
        f3.facts.exam.append(F["c"])
        f3.facts.of.update(F)
        f3.finish()
        assert f3.req["new_ids"] == ["c", "g", "d"] and "1 soru yeni üretim yetmediği için havuzdan" in f3.req["progress"]
        assert f3.req["progress"].startswith("1 yeni soru doğrulandı")
    finally:
        R.all_items, R.REQ_DIR, R.CUE_CHECK = saved


def test_angles() -> None:
    """4.1: kalıplar şablona eşlenir; kişinin yeni sınavı önce hiç görmediği bilgiye, sonra gördüğü bilginin görmediği
    açısına (şablon + düzey) gider; aynı bilgi aynı açıdan (aynı soru dahil) son çare, üretim istemez. ANGLE_STRICT:
    sınava girmez, yedek olur, eksik üretilir. Kaydı olmayan kişide etkisiz. API çağırmaz."""
    import time

    from src import request as R
    from src.generation import templates as T

    assert T.template_of({"pattern": "story"}) == "eslestirme" and T.template_of({"pattern": "combo_statements"}) == "yargilar"
    assert T.template_of({"compute": {"x": 1}}) == "kural" and T.template_of({}) == "tanima"
    assert T.template_of({"template": "hata_bulma", "pattern": "matching"}) == "hata_bulma"
    assert T.angle({"pattern": "reverse_inference", "difficulty": "hard"}) == ("geriye", "hard")
    assert set(T._FROM_PATTERN.values()) <= set(T.TEMPLATES) and "hard" not in T.LEVELS["tanima"]

    ozmoz = "Ozmoz suyun seçici geçirgen zardan geçişidir."

    def item(i: str, quote: str, pattern: str, level: str = "medium") -> dict:
        it = _pool_item(i, level, pattern=pattern)
        it["q"].update(evidence_quote=quote, evidence_quotes=[quote])
        return it

    items = {x["id"]: x for x in [
        item("gordu", ozmoz, "reverse_inference"),             # kişinin gördüğü: ozmoz, geriye çıkarım, orta
        item("ayni_aci", ozmoz, "reverse_inference"),          # aynı bilgi aynı açı: yedek
        item("yeni_aci", ozmoz, "causal_chain"),               # aynı bilgi, sonuç bulma: ikinci sıra
        item("yeni_bilgi", "Lizozomlar hücre içi sindirimi sağlayan enzimleri taşır.", "reverse_inference"),
        item("bos", "", "")]}                                  # kanıtı yok, kişi görmüş: aynı soru sayılır
    hist = {"gordu": {"wrong": 0, "ok": True, "t": 1.0}, "bos": {"wrong": 0, "ok": True, "t": 1.0}}
    saved = R.history
    R.history = lambda user: hist if user == "u" else {}
    R.STRICT_POOL = False  # açı mantığı; aynı bilgi kuralı (STRICT_POOL) test_fact_repeat'te
    try:
        seen = R.seen_angles("u", ["d"], items)
        assert seen["ids"] == {"gordu", "bos"} and R.seen_angles("yeni", ["d"], items) is None
        assert [R._tier(items[i], seen) for i in ("yeni_bilgi", "yeni_aci", "ayni_aci", "bos")] == [0, 1, 2, 2]

        def select(quota: int, user: str) -> tuple[dict, dict]:
            pool = {k: v for k, v in items.items() if k != "gordu"}
            ctx = {"items": pool, "blocked": set(), "kinds": ["multiple_choice"], "types": {"multiple_choice"},
                   "hist": {}, "now": time.time(), "chosen": [], "backup": [], "skip": set(), "reviews_left": 0,
                   "premise_left": 0, "seen": R.seen_angles(user, ["d"], items)}
            return R._select({"T1": [{"doc": "d", "page": 1}]}, {"T1": quota}, "medium", ctx), ctx

        missing, ctx = select(2, "u")  # önce yeni bilgi, sonra yeni açı
        assert ctx["chosen"] == ["yeni_bilgi", "yeni_aci"] and missing == {}
        assert set(ctx["backup"]) == {"ayni_aci", "bos"}
        missing, ctx = select(4, "u")  # başka soru yok: aynı açı son çare olarak girer, üretim istenmez
        assert missing == {} and ctx["chosen"][:2] == ["yeni_bilgi", "yeni_aci"]
        assert set(ctx["chosen"][2:]) == {"ayni_aci", "bos"}
        R.ANGLE_STRICT = True  # katı: aynı açı sınava girmez, 2 eksik üretilir, yedekte kalır
        missing, ctx = select(4, "u")
        assert missing == {"T1": 2} and set(ctx["chosen"]) == {"yeni_bilgi", "yeni_aci"}
        assert set(ctx["backup"]) == {"ayni_aci", "bos"}
        R.ANGLE_STRICT = False
        missing, ctx = select(4, "yeni")  # kaydı olmayan kişi: bugünkü gibi
        assert missing == {} and len(ctx["chosen"]) == 4
    finally:
        R.history, R.ANGLE_STRICT, R.STRICT_POOL = saved, False, True


def test_weak_last() -> None:
    """Kart 4: orta sınavda havuzdan önce güçlü kalıplar (yanılgılı yargılar, zincir); çıkarım sınırı, kalıpsız düz soru ve
    tipli orta deneme sıranın sonunda, güçlü soru yetmezse girer (üretim istenmez). Zor sınavda ve hesap sorusunda
    etkisiz. API çağırmaz."""
    import time

    from src import request as R

    items = {x["id"]: x for x in [_pool_item("y", "medium", "misconception_premises"), _pool_item("z", "medium", "chain"),
                                  _pool_item("c", "medium", "inference_limit"), _pool_item("d", "medium"),
                                  _pool_item("t", "medium", "error_finding"), _pool_item("h", "medium")]}
    items["t"].update(requested_difficulty="medium", slot_type="error_finding")
    items["h"]["q"]["compute"] = {"expr": "2*3"}  # hesap sorusu kalıpsız ama zayıf sayılmaz
    assert [R.weak_medium(items[i]) for i in "yzcdth"] == [False, False, True, True, True, False]
    assert R.weak_medium(_pool_item("n", "medium", "own_question"))  # notun kendi sorusu: düzeyi ölçülmemiş

    def select(quota: int, level: str = "medium") -> tuple[dict, list[str]]:
        pool = {k: {**v, "q": {**v["q"], "difficulty": level}} for k, v in items.items()}
        ctx = {"items": pool, "blocked": set(), "kinds": ["multiple_choice", "computed"], "types": {"multiple_choice"},
               "hist": {}, "now": time.time(), "chosen": [], "backup": [], "skip": set(), "reviews_left": 0,
               "premise_left": 10, "type_used": R.Counter(), "type_cap": 10}
        return R._select({"T1": [{"doc": "d", "page": 1}]}, {"T1": quota}, level, ctx), ctx["chosen"]

    for _ in range(5):  # sıra rastgele: güçlüler her seferinde önce
        missing, chosen = select(3)
        assert missing == {} and set(chosen) == {"y", "z", "h"}
    missing, chosen = select(6)  # güçlü yetmedi: zayıflar son çare olarak girer
    assert missing == {} and set(chosen[3:]) == {"c", "d", "t"}


def test_rule_hard_cap() -> None:
    """Kart 7: zor sınavda kuralla zor (eşleştirme, hikâye, 5 yargılı kombinasyon) en çok RULE_HARD_MAX soru zor sayılır;
    havuzdan seçimde fazlası girmez, akışta zor payına (hard_min) sayılmaz. Orta sınavda etkisiz. API çağırmaz."""
    import time

    from src import request as R

    items = {x["id"]: x for x in [_pool_item(f"k{i}", "hard", "combo_statements") for i in range(3)]
             + [_pool_item(f"c{i}", "hard", "reverse_inference") for i in range(2)]}
    for i in range(3):
        items[f"k{i}"]["difficulty"] = {"level": "hard", "source": "kural"}
    assert R.rule_hard(items["k0"]) and not R.rule_hard(items["c0"])

    def select(quota: int, level: str = "hard") -> list[str]:
        pool = {k: {**v, "q": {**v["q"], "difficulty": level}} for k, v in items.items()}
        ctx = {"items": pool, "blocked": set(), "kinds": ["multiple_choice"], "types": {"multiple_choice"},
               "hist": {}, "now": time.time(), "chosen": [], "backup": [], "skip": set(), "reviews_left": 0,
               "premise_left": 10, "type_used": R.Counter(), "type_cap": 10}
        R._select({"T1": [{"doc": "d", "page": 1}]}, {"T1": quota}, level, ctx)
        return ctx["chosen"]

    for _ in range(5):  # sıra rastgele: 2 cetvelle zor + 1 kuralla zor önce
        chosen = select(3)
        assert sum(i.startswith("k") for i in chosen) == 1 and {"c0", "c1"} <= set(chosen)
    chosen = select(5)  # başka soru yok: fazla kuralla zor yine girmez (eksik üretilir)
    assert len(chosen) == 3 and sum(i.startswith("k") for i in chosen) == 1
    assert sum(i.startswith("k") for i in select(3, "medium")) >= 1  # ortada sınır yok (kural yalnız zorda)

    saved = R.all_items
    R.all_items = lambda: items
    try:
        req = {"id": "t-kural", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": "hard",
                                           "kinds": ["multiple_choice"], "n": 10, "language": "tr"},
               "pool_ids": ["k0", "k1", "c0"], "missing": {"T1": 7}, "new_ids": []}
        f = R._Flow(req, {})
        # havuzdan sayılan: 1 cetvelle zor + en çok 1 kuralla zor (2 değil) → HARD_MIN payından 2 eksik yeni zor
        assert f.rule_hard == 2 and f.hard_min == math.ceil(R.HARD_MIN * 10) - 2
    finally:
        R.all_items = saved


def test_strong_only() -> None:
    """Zor üretim yalnızca güçlü modellerle. Zincirde Flash yok; geçici yoğunlukta aynı zincir beklenip yeniden denenir
    (_Flow._strong), olmazsa parça boş döner, birim başına üreticiye (qwen) düşülmez. Ortada eski yol aynen (yeniden
    deneme yok, qwen yedeği). API çağırmaz."""
    from src import request as R
    from src.generation import generate as G
    from src.llm.models import APPROVED
    from src.llm.router import AllModelsExhausted

    # 2026-11-23 D2b: Argon önde (okumada %79, Pro %50), Pro yedek; Argon yoğunsa router._shared_busy beklemeden geçer
    assert list(APPROVED["generate_hard"]) == ["vertex/gemini-4-argon", "vertex/gemini-3.1-pro-preview"]
    assert not any("flash" in m for m in APPROVED["generate_hard"])

    saved = R.all_items, R.STRONG_WAITS, G.generate_request, G.generate_unit
    R.all_items, R.STRONG_WAITS = (lambda: {}), (0, 0)
    calls, units = [], []

    def run(difficulty: str, fails: int, kinds: list[str]) -> tuple[list, list[str]]:
        calls.clear(), units.clear()

        def fake_generate(spec, language, diff, worked=False, role=None, patterns=None):
            calls.append(diff)
            if len(calls) <= fails:
                raise AllModelsExhausted("yoğun", kinds)
            return [{"q": "x"}]

        G.generate_request = fake_generate
        G.generate_unit = lambda *a, **k: units.append(1) or []
        req = {"id": "t-guclu", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": difficulty,
                                           "kinds": ["multiple_choice"], "n": 10, "language": "tr"},
               "pool_ids": [], "missing": {"T1": 10}, "new_ids": []}
        f, got, said = R._Flow(req, {}), [], []
        f.say, f.take = said.append, got.append
        f.generate([({"topic": "T1"}, 3, ["multiple_choice"])], worked=False)
        return got, said

    try:
        got, said = run("hard", 2, ["minute"])  # iki kez yoğun, üçüncüde geldi
        assert got == [[{"q": "x"}]] and len(calls) == 3 and not units and len(said) == 2
        got, said = run("hard", 9, ["busy"])  # hep yoğun: bekleme adımları bitince boş, qwen'e düşmez
        assert got == [[]] and len(calls) == 1 + len(R.STRONG_WAITS) and not units
        assert "Zor soruları şu an üretilemiyor" in said[-1]
        got, _ = run("hard", 9, ["daily"])  # kalıcı (kota): beklemeden boş, qwen'e düşmez
        assert got == [[]] and len(calls) == 1 and not units
        got, said = run("medium", 9, ["minute"])  # orta: yeniden deneme yok, birim başına üreticiye
        assert len(calls) == 1 and len(units) == 1 and not said
    finally:
        R.all_items, R.STRONG_WAITS, G.generate_request, G.generate_unit = saved


def test_topic_pages_level_caps() -> None:
    """2026-11-24 (kullanıcı, ders_7: "barda 5 zor var, sınav 4 getiriyor"; "karışıkta zor eksik diyor"): (1) konunun
    soruları aramanın getirdiği sayfalarla sınırlı değil: konu haritasındaki sayfalar (topic_pages) ve o konu için
    üretilmiş sorular (unit) da adaydır; haritada da adı da olmayan girmez. (2) Karışıkta çeşit sayacı düzeye göre
    ayrı: orta soruların çeşidi zorun hakkını (sınır 1) bitirmez; istekte saklanan type_used yalnızca zorun. API
    çağırmaz."""
    import time

    from src import request as R

    h1 = _pool_item("h1", "hard", page=8)                       # konunun haritasında, aramada yok
    h2 = {**_pool_item("h2", "hard", page=60), "unit": "T1"}    # notun soru slaytında, T1 için üretilmiş
    h3 = _pool_item("h3", "hard", page=99)                      # hiçbir yerde: girmez
    items = {x["id"]: x for x in (h1, h2, h3)}

    def ctx_of(pool: dict, **kw) -> dict:
        return {"items": pool, "blocked": set(), "kinds": ["multiple_choice"], "types": {"multiple_choice"},
                "hist": {}, "now": time.time(), "chosen": [], "backup": [], "skip": set(), "reviews_left": 0,
                "premise_left": 0, "type_used": R.Counter(), "type_cap": 10, **kw}

    src = {"T1": [{"doc": "d", "page": 26}]}
    ctx = ctx_of(items)  # eski davranış: yalnızca aramanın sayfaları
    assert R._select(src, {"T1": 3}, "hard", ctx) == {"T1": 3} and ctx["chosen"] == []
    ctx = ctx_of(items, topic_pages={"T1": {("d", 8)}}, docs={"d"})
    assert R._select(src, {"T1": 3}, "hard", ctx) == {"T1": 1} and set(ctx["chosen"]) == {"h1", "h2"}

    m1 = _pool_item("m1", "medium", pattern="reverse_inference")
    h4 = _pool_item("h4", "hard", pattern="reverse_inference")
    pool = {"m1": m1, "h4": h4}
    for level_split, want in ((True, {"T1": 0}), (False, {"T1": 1})):
        ctx = ctx_of(pool, type_cap=1, **({"type_level": "hard"} if level_split else {}))
        src1 = {"T1": [{"doc": "d", "page": 1}]}
        assert R._select(src1, {"T1": 1}, "medium", ctx) == {}
        miss = R._select(src1, {"T1": 1}, "hard", ctx)
        assert miss.get("T1", 0) == want["T1"], (level_split, miss)
        if level_split:  # karışık: zor girdi, saklanan sayaç yalnızca zorun
            assert "h4" in ctx["chosen"] and dict(ctx["type_used"]) == {"reverse_inference": 1}
            assert dict(ctx["type_used_other"]["medium"]) == {"reverse_inference": 1}


if __name__ == "__main__":
    test_all()
    test_repair()
    test_new_note_units()
    test_parts()
    test_flow()
    test_premise_select()
    test_matching_cap_select()
    test_cue_pairs()
    test_missing_check()
    test_pool_fill()
    test_fill_mixed()
    test_hard_min()
    test_fact_repeat()
    test_angles()
    test_weak_last()
    test_rule_hard_cap()
    test_strong_only()
    test_topic_pages_level_caps()
    print("pipeline: tüm testler geçti")
