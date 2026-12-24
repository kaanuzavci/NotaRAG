"""Zincirli soru modeli: kod zinciri kurar ve denetler. API çağırmaz (program elle yazılmış). Çalıştırma: python -m
tests.test_chain_model"""

import random

from src.generation import chain_model as C

C.UNITS = False  # birim dönüşümü ayrı sınanır (tests.test_units); buradaki beklenen kökler notun birimleriyle

# Seri aktarım zinciri: yararlı veri hızı → çerçeveli hat hızı (bayt başına çerçeve biti, duruma göre) → başlık
# eklenmiş toplam hız. 2026-11-24'ten önceki örnek (r / 8, r × 10) sahte adım denetimine takılır: sabit çarpanlar.
GOOD = {
    "params": {"msg": {"min": 200, "max": 900, "step": 50}, "sec": {"choices": [2, 4, 5]},
               "frame": {"choices": [10, 11]}, "ovh": {"choices": [100, 200, 300]}},
    "code": ("def step_1(p):\n    return p['msg'] * 8 / p['sec']\n\n"
             "def step_2(p, r):\n    return r / 8 * p['frame']\n\n"
             "def step_3(p, r):\n    return r + p['ovh']\n\n"
             "def valid(p):\n    return (p['msg'] * 8) % p['sec'] == 0\n\n"
             "def wrong_1(p):\n    return step_3(p, step_2(p, p['msg'] / p['sec']))\n\n"
             "def wrong_2(p):\n    return step_2(p, step_1(p)) * 9\n\n"
             "def wrong_3(p):\n    return step_1(p)\n\n"
             "def explain(p):\n    a = step_1(p)\n    b = step_2(p, a)\n"
             "    return [f'Yararlı veri {a} bit/s.', f'Saniyede {b} bayt.', f'Hat hızı {step_3(p, b)} bit/s.']"),
    "stem": "8N1 biçiminde boşluksuz seri aktarımda {msg} baytlık mesaj {sec} saniyede ulaşıyor. Hat hızı kaç bit/s'dir?",
    "unit": "bit/s", "wrong_steps": [1, 3, 3], "trap_notes": ["a", "b", "c"], "evidence_quotes": ["x", "y", "z"]}


def test_good_chain() -> None:
    r = C.cases(GOOD, "t1")
    assert r["ok"] and r["steps"] == 3 and r["cases"], r.get("error")
    c = r["cases"][0]
    p = c["p"]
    line = p["msg"] * 8 / p["sec"] / 8 * p["frame"] + p["ovh"]
    assert c["options"][0] == C.IM.value_text(line, "bit/s", "tr") and len(set(c["options"])) == 4
    assert len(c["mid"]) == 2 and r["unchained"] == 0


def test_unchained() -> None:
    """step_2 önceki sonucu kullanmıyor → zincir değil, durum yok."""
    bad = {**GOOD, "code": GOOD["code"].replace("def step_2(p, r):\n    return r / 8 * p['frame']",
                                                "def step_2(p, r):\n    return p['msg'] / p['sec']")}
    r = C.cases(bad, "t2")
    assert not r["ok"] and r["unchained"] > 0 and "bağlı değil" in r["error"], r


def test_scaling() -> None:
    """Sahte adım: sabitle ölçekleyen adım sayılmaz; gerçek adım 2'den azsa program reddedilir. Çarpanı duruma bağlı adım
    (r / 8 × frame) sayılır."""
    unit = {**GOOD, "code": GOOD["code"].replace("return r / 8 * p['frame']", "return r / 1000")
            .replace("return r + p['ovh']", "return r * 60")}
    r = C.cases(unit, "t7")
    assert not r["ok"] and r["scaling"] == 2 and "ölçekliyor" in r["error"], r
    one = {**GOOD, "code": GOOD["code"].replace("return r + p['ovh']", "return r * 60")}  # 3 adımdan 1'i sahte
    r = C.cases(one, "t8")
    assert r["ok"] and r["scaling"] == 1 and r["steps"] == 2, r
    assert C.cases(GOOD, "t9")["scaling"] == 0


def test_leak() -> None:
    """Ara sonuç (yararlı veri hızı) kökte gösteriliyor → durum atılır."""
    leak = {**GOOD, "code": GOOD["code"] + "\n\ndef given(p):\n    return {'rate': int(step_1(p))}\n",
            "stem": "8N1 aktarımında yararlı veri hızı {rate} bit/s ({msg} bayt, {sec} sn). Hat hızı kaç bit/s'dir?"}
    r = C.cases(leak, "t3")
    assert not r["ok"] and r["leak"] > 0, r


def test_validate() -> None:
    assert "step_2 işlevi yok" in C.cases({**GOOD, "code": "def step_1(p):\n    return 1\n"}, "t4")["error"]
    assert "import" in C.cases({**GOOD, "code": "import os\n" + GOOD["code"]}, "t5")["error"].lower() or \
        "izinsiz" in C.cases({**GOOD, "code": "import os\n" + GOOD["code"]}, "t5")["error"]


def test_build() -> None:
    note = "8N1 biçiminde her bayt on bit sürer."
    made = {"model": {**GOOD, "evidence_quotes": [note[:-1]]}, "result": C.cases(GOOD, "t6"), "llm": "vertex/gemini-4-argon"}
    unit = {"pages": [72], "text": f"[s.72] {note}", "title": "8N1",
            "chunks": [{"id": "d:p072:1", "page": 72, "text": note, "doc": "d"}]}
    it = C.build({"unit": unit, "mid": "d:zincir1:code_chain"}, made)
    assert it and it["check"]["status"] == "passed_checks"
    assert it["structure"]["steps"] == 3 and it["structure"]["chained"] and it["slot_type"] == "code_chain"
    assert it["q"]["pattern"] == "chain" and len(it["q"]["solution"]) == 3 and len(it["structure"]["mid_results"]) == 2
    key = it["q"]["options"][it["q"]["answer_index"]]
    assert key == made["result"]["cases"][0]["options"][0]  # karıştırmadan sonra da anahtar doğru şıkta


def test_note_quotes_and_order() -> None:
    """Kanıt yerine kuralın özeti yazılmışsa notun cümlesi konur; durum sırası."""
    note = "8N1 biçiminde her bayt on bit sürer."
    text = f"Chain of statements:\n1. Rule (formula): Bir baytın hattaki süresi on bitlik süredir. [s.72] «{note}»\n   Typical wrong application (the trap): sekiz bit"
    assert C.note_quotes(["Bir baytın hattaki süresi on bitlik süredir"], text) == [note]
    assert C.note_quotes([note, "Bambaşka bir cümle"], text) == [note, "Bambaşka bir cümle"]  # uymayan aynen kalır, denetim reddeder
    assert C.note_quotes(["x"], "") == ["x"]
    unit = {"pages": [72], "text": f"[s.72] {note}", "title": "8N1",
            "chunks": [{"id": "d:p072:1", "page": 72, "text": note, "doc": "d"}]}
    made = {"model": {**GOOD, "evidence_quotes": ["Bir baytın hattaki süresi on bitlik süredir"]},
            "result": C.cases(GOOD, "t6"), "llm": "vertex/gemini-4-argon"}
    slot = {"unit": unit, "mid": "d:zincir1:code_chain"}
    assert C.build(slot, made)["check"]["status"] == "rejected"  # malzemesiz: özet notta yok
    assert C.build({**slot, "material_text": text}, made)["check"]["status"] == "passed_checks"
    cs = [{"options": ["5", "1"]}, {"options": ["5", "2"]}, {"options": ["7", "Hiçbiri"]}, {"options": ["8", "3"]}]
    for seed in range(6):
        o = C.case_order(cs, random.Random(seed))
        assert sorted(o) == [0, 1, 3] and o[-1] in (0, 1)  # "Hiçbiri" şıklı yok; aynı cevabın ikincisi en sonda
    # Yalnızca tırnak içindeki adı değişen cevap da aynıdır
    cs = [{"options": [f"t.scatter('{a}', 'y')", "x"]} for a in "abc"] + [{"options": ["t.plot('a', 'y')", "x"]}]
    for seed in range(6):
        assert 3 in C.case_order(cs, random.Random(seed))[:2]


def test_flow_and_level() -> None:
    """Sınav akışı (request._Flow.chains_from): eksik program yazılıp depoya kaydedilir, program başına bir soru take'e
    gider; düzey "yapı" (difficulty.effective), şık testi şıklardan çözdüyse orta."""
    from types import SimpleNamespace

    from src import difficulty as D
    from src import request as R
    note = "8N1 biçiminde her bayt on bit sürer."
    unit = {"pages": [72], "text": f"[s.72] {note}", "title": "8N1",
            "chunks": [{"id": "d:p072:1", "page": 72, "text": note, "doc": "d"}]}
    slots = [{"doc": "d", "mid": f"d:r{k}>r9:code_chain", "chain": [f"r{k}", "r9"], "material_text": "x", "unit": unit}
             for k in (1, 2)]
    saved, taken, asked = [], [], []
    model = {**GOOD, "evidence_quotes": [note[:-1]]}
    orig = (R._chain_slots, C.load_store, C.ask, C.save_rec)
    orig_read, C.read_class = C.read_class, lambda rec, lang="tr": "A"  # API yok
    R._chain_slots = lambda req, chunks, extract, limit=None: slots
    C.load_store = lambda doc, lang="tr": {}
    C.ask = lambda s, lang, role, seed: asked.append(s["mid"]) or {"model": model, "result": C.cases(model, seed),
                                                                    "llm": "vertex/gemini-4-argon"}
    C.save_rec = lambda doc, rec, lang="tr": saved.append(rec)
    flow = SimpleNamespace(p={"docs": ["d"], "language": "tr"}, req={"id": "r-test"}, chunks={}, need=5,
                           _strong=lambda fn, *a, **k: fn(*a, **k), say=lambda *a: None, take=taken.extend, _await_programs=lambda: None)
    try:
        R._Flow.chains_from(flow)
        # 2026-11-24: eksik + CHAIN_SPARE soru, programlar sırayla, her programdan farklı durumlar; aynı programın iki durumu
        # "aynı bilgi" sayılmaz
        assert sorted(asked) == sorted(s["mid"] for s in slots) and len(saved) == 2 and all(r["ok"] for r in saved)
        assert len(taken) == 5 + R.CHAIN_SPARE and flow.chain_cap == 2
        assert [it["material"] for it in taken[:4]] == [slots[0]["mid"], slots[1]["mid"]] * 2
        same = [it for it in taken if it["material"] == slots[0]["mid"]]
        assert len({str(it["case"]) for it in same}) == len(same)
        assert not R.same_fact(R.facts(same[0]), R.facts(same[1])) and R.same_fact(R.facts(same[0]), R.facts(same[0]))
        from src.generation import hard_types as H
        assert H.type_of(same[0]["q"]) == f"chain:{slots[0]['mid']}" != H.type_of(taken[1]["q"])  # program başına çeşit
        C.load_store = lambda doc, lang="tr": {s["mid"]: {"ok": True, "model": model} for s in slots}
        # 2026-12-21: zor sınavda 5 öncüllü kombinasyona ayrılan yer (combo_seats) zincirden istenmez
        old = taken[:]
        taken.clear()
        flow.combo_seats = 3
        R._Flow.chains_from(flow)
        assert len(taken) == 5 - 3 + R.CHAIN_SPARE
        del flow.combo_seats
        R.CHAIN_FIRST = False
        taken.clear()
        taken.clear()
        R._Flow.chains_from(flow)  # eski yol: program başına bir soru
        assert len(taken) == 2
        taken[:] = old
    finally:
        R._chain_slots, C.load_store, C.ask, C.save_rec = orig
        C.read_class = orig_read
        R.CHAIN_FIRST = True
    it = {**taken[0], "id": "x"}
    e = D.effective(it, effort={"think": 100})  # cetvel kolay dese de yapı zor
    assert e["level"] == "hard" and e["source"] == "yapı" and e["steps"] == 3
    assert D.effective(it, effort={"think": 100}, cue={"cue": True})["level"] == "hard"  # şık testi uygulanmaz


def test_sources_and_rules() -> None:
    """Tek yordamın adımları zincir değil; hesaplanabilir kurallar notta aranır, bulunmayan alıntı atılır, kayıtlar malzeme
    haritası kural biçiminde."""
    import json as _j
    import tempfile
    from pathlib import Path
    from types import SimpleNamespace

    import src.llm.router as router
    assert not C.distinct(["c1.2", "c1.3", "c1.4"]) and C.distinct(["c1.2", "r3"]) and C.distinct(["k1", "k2"])
    chunks = [{"id": "f:p003:1", "doc": "f", "page": 3, "heading": "Hız", "text": "Ortalama hız yerdeğiştirmenin süreye oranıdır: v = Δx / Δt."},
              {"id": "f:p007:1", "doc": "f", "page": 7, "heading": "İvme", "text": "Sabit ivmede son hız v = v0 + a t bağıntısıyla bulunur."}]
    reply = {"rules": [{"rule": "v = Δx/Δt", "quote": "v = Δx / Δt", "page": 3, "trap": "yol ile karıştırmak", "kind": "formula"},
                       {"rule": "v = v0 + at", "quote": "son hız v = v0 + a t", "page": 7, "trap": "işaret", "kind": "formula"},
                       {"rule": "uydurma", "quote": "notta hiç geçmeyen bir cümle burada", "page": 9, "trap": "", "kind": "formula"}]}
    orig, saved_store = router.call, C.STORE
    router.call = lambda *a, **k: SimpleNamespace(text=_j.dumps(reply, ensure_ascii=False), model="m")
    C.STORE = Path(tempfile.mkdtemp())
    try:
        rules = C.extract_rules("f", chunks, "generate_hard")
        assert [r["id"] for r in rules] == ["k1", "k2"] and rules[1]["page"] == 7 and rules[1]["chunk"] == "f:p007:1"
        assert rules[0]["topic"] == "Hız" and (C.STORE / "f_kurallar_tr.json").exists()
        router.call = lambda *a, **k: (_ for _ in ()).throw(AssertionError("ikinci kez model çağrıldı"))
        assert C.extract_rules("f", chunks, "generate_hard") == rules  # dosyadan
        # "Geçen hafta" sayfası: eski dosyadaki kuralı verilmez, yeni istemde sayfası yok
        recap = [{**chunks[0], "recap": True}, chunks[1]]
        assert [r["id"] for r in C.extract_rules("f", recap, "generate_hard")] == ["k2"]
        seen = []
        router.call = lambda role, prompt, **k: (seen.append(prompt), SimpleNamespace(text=_j.dumps(reply, ensure_ascii=False)))[1]
        assert [r["page"] for r in C.extract_rules("g", recap, "generate_hard")] == [7] and "[s.3]" not in seen[0]
    finally:
        router.call, C.STORE = orig, saved_store
    from src.generation import multihop as MH
    text, anchors = MH.material_text({"steps": ["k1", "k2"], "carries": ["hız"], "case": "araç", "final": "süre"},
                                     {"rules": rules})
    assert "v = Δx / Δt" in text and anchors[1]["chunk"] == "f:p007:1"


def test_diverse_and_prepare() -> None:
    """Önce birbirinden farklı kurallı zincirler (ortak kural, aynı yordamın başka adımı → sona); yüklemedeki hazırlık
    işaret dosyası koyar ve kaldırır, kapasiteyi döndürür."""
    import tempfile
    from pathlib import Path

    from src import request as R
    S = lambda mid, ch: {"doc": "d", "mid": mid, "chain": ch}  # noqa: E731
    slots = [S("a", ["k1", "k2", "k3"]), S("b", ["k3", "k4"]), S("c", ["c1.1", "k5"]), S("e", ["c1.2", "k6"]),
             S("f", ["k7", "k8"]), S("g", ["k9", "r1"])]
    store = {m: {"ok": m != "g"} for m in "abcefg"}
    first, rest = R.diverse(slots, store)
    assert [s["mid"] for s in first] == ["a", "c", "f"] and [s["mid"] for s in rest] == ["b", "e"]  # g programsız
    seen = {}
    orig = (R._chain_slots, R._write_programs, C.STORE)
    C.STORE = Path(tempfile.mkdtemp())

    def slots_fn(req, chunks, strong, limit=None):
        seen["mark"] = C.preparing("d")
        seen["pages"] = [r["page"] for r in req["sources"]["_"]]
        return slots

    R._chain_slots, R._write_programs = slots_fn, lambda s, lang, strong: store
    try:
        out = R.prepare_chains("d", "tr", {"x1": {"doc": "d", "page": 3}, "x2": {"doc": "d", "page": 1},
                                           "y": {"doc": "z", "page": 9}})
    finally:
        R._chain_slots, R._write_programs, C.STORE = orig
    assert seen == {"mark": True, "pages": [1, 3]} and out["chains"] == 6 and out["programs"] == 5 \
        and out["capacity"] == 3 and out["medium"] == 0


def test_three_steps_first() -> None:
    """2026-11-25 (zor etiketi incelemesi: okumada 3 adımlı 6/6 zor, 2 adımlı 12/22): zor sınavda önce 3 adımlı programlar,
    program başına en çok çeşit sınırı (type_cap) kadar; kalan yer 2 adımlılardan. API çağırmaz."""
    from types import SimpleNamespace

    from src import request as R
    slots = [{"doc": "d", "mid": m, "chain": [m]} for m in ("iki", "uc_a", "uc_b")]
    steps = {"iki": 2, "uc_a": 3, "uc_b": 3}
    taken = []
    orig = (R._chain_slots, C.load_store, C.cases, C.build)
    R._chain_slots = lambda req, chunks, strong, limit=None: slots
    C.load_store = lambda doc, lang="tr": {s["mid"]: {"ok": True, "model": {"mid": s["mid"]}} for s in slots}
    C.cases = lambda model, seed, lang="tr": {"cases": [{"p": i} for i in range(20)], "steps": steps[model["mid"]]}
    C.build = lambda s, made, k: {"material": s["mid"], "k": k}
    try:
        flow = SimpleNamespace(p={"docs": ["d"], "language": "tr"}, req={"id": "r3"}, chunks={}, need=10, type_cap=5,
                               _strong=lambda fn, *a, **k: fn(*a, **k), say=lambda *a: None, take=taken.extend, _await_programs=lambda: None)
        R._Flow.chains_from(flow)
    finally:
        R._chain_slots, C.load_store, C.cases, C.build = orig
    mats = [it["material"] for it in taken]
    # az program: 3'lük sınır (CHAIN_PER_PROGRAM) 14 soruya yetmiyor → çeşit sınırına (5) genişler
    assert len(taken) == 10 + R.CHAIN_SPARE and mats[:10].count("uc_a") == 5 and mats[:10].count("uc_b") == 5
    assert mats[10:] == ["iki"] * R.CHAIN_SPARE and mats[:2] == ["uc_a", "uc_b"]
    # çok program: program başına en çok 3, önce 3 adımlılar
    slots[:] = [{"doc": "d", "mid": m, "chain": [m]} for m in ("uc_a", "uc_b", "iki_a", "iki_b", "iki_c")]
    steps.update(iki_a=2, iki_b=2, iki_c=2)
    taken.clear()
    R._chain_slots, C.load_store, C.cases, C.build = (
        lambda req, chunks, strong, limit=None: slots,
        lambda doc, lang="tr": {s["mid"]: {"ok": True, "model": {"mid": s["mid"]}} for s in slots},
        lambda model, seed, lang="tr": {"cases": [{"p": i} for i in range(20)], "steps": steps[model["mid"]]},
        lambda s, made, k: {"material": s["mid"], "k": k})
    try:
        R._Flow.chains_from(flow)
    finally:
        R._chain_slots, C.load_store, C.cases, C.build = orig
    mats = [it["material"] for it in taken]
    assert len(mats) == 14 and max(mats.count(m) for m in set(mats)) == R.CHAIN_PER_PROGRAM
    assert mats[:6].count("uc_a") == 3 and mats[:6].count("uc_b") == 3


def test_empty_reply() -> None:
    """2026-11-26 (Hafta_03): zincir çıkarmada model boş yanıt döndü, yakalanmayan JSONDecodeError yüklemedeki hazırlığı ve
    zor sınavı düşürdü. Şimdi bir kez yeniden denenir; yine boşsa boş liste, dosya yazılmaz. API çağırmaz."""
    import json as _j
    import tempfile
    from pathlib import Path
    from types import SimpleNamespace

    from src.generation import multihop as MH
    m = {"rules": [{"id": "r1", "rule": "a", "trap": "", "quote": "a", "page": 1, "chunk": "x:1", "kind": "formula"},
                   {"id": "r2", "rule": "b", "trap": "", "quote": "b", "page": 2, "chunk": "x:2", "kind": "formula"}]}
    good = _j.dumps({"chains": [{"steps": ["r1", "r2"], "carries": ["x"], "case": "c", "final": "f"}]})
    replies = []
    orig = (MH.call, MH.DIR)
    MH.call = lambda *a, **k: SimpleNamespace(text=replies.pop(0), model="m")
    MH.DIR = Path(tempfile.mkdtemp())
    try:
        replies[:] = ["", good]
        assert [c["steps"] for c in MH.extract_chains("x", m, "r", 4, "tr", "_t1")] == [["r1", "r2"]]
        replies[:] = ["", "   "]
        assert MH.extract_chains("x", m, "r", 4, "tr", "_t2") == [] and not (MH.DIR / "zincirler_x_t2_tr.json").exists()
    finally:
        MH.call, MH.DIR = orig


def test_chain_tier() -> None:
    """Güven kademesi: 3 adımlı < malzeme haritasından 2 adımlı < k kurallı 2 adımlı; depo kaydında capacity.steps okunur.
    2026-12-22: güçlü kalıplar (en az 2 karar adımı ya da okuyan model "B") hepsinden önce (0-2 ↔ 3-5)."""
    from src import request as R
    for reading, base in (("B", 0), ("A", 3), (None, 3)):
        made = lambda n: {"result": {"steps": n}, "reading": reading}  # noqa: E731, B023
        assert R.chain_tier({"chain": ["k1", "k4", "k5"]}, made(3)) == base
        assert R.chain_tier({"chain": ["r7", "r2"]}, made(2)) == base + 1
        assert R.chain_tier({"chain": ["c1.2", "r11"]}, made(2)) == base + 1
        assert R.chain_tier({"chain": ["k3", "k2"]}, made(2)) == base + 2
    rec = {"chain": ["k10", "k11"], "capacity": {"steps": 2}, "reading": "B"}
    assert R.chain_tier(rec, rec) == 2
    two = ("def pick(p):\n    return 1 if p['a'] > 2 else 0\n\ndef step_1(p):\n    return pick(p)\n\n"
           "def step_2(p, r):\n    return min(p['b'], r)\n\ndef step_3(p, r):\n    return r + 1")
    assert C.decision_steps(two) == 2 and C.strong_program({"model": {"code": two}})
    assert C.decision_steps(two.replace("min(p['b'], r)", "p['b'] + r")) == 1
    assert C.decision_steps("bozuk (") == 0 and C.decision_steps(None) == 0 and not C.strong_program({"reading": "A"})


def test_medium_from_programs() -> None:
    """2026-12-22: orta sınavın soruları hazır programlardan: güçlü zincir girmez, zayıf zincir ve tek kural programı
    dönüşümlü; kalıp başına çeşit sınırı kadar; düzey "yapı: orta", ölçülmez, onarılmaz. API çağırmaz."""
    import json as _j
    import tempfile
    from pathlib import Path
    from types import SimpleNamespace

    from src import difficulty as D
    from src import request as R
    from src.generation import hard_types as H
    from tests.test_item_model import ORAN as RULE
    note = "8N1 biçiminde her bayt on bit sürer."
    unit = {"pages": [72], "text": f"[s.72] {note}", "title": "8N1",
            "chunks": [{"id": "d:p072:1", "page": 72, "text": note, "doc": "d"}]}
    slot = lambda mid, ch: {"doc": "d", "mid": mid, "chain": ch, "material_text": "x", "unit": unit}  # noqa: E731
    weak, strong, one = "d:k1>k2:code_chain", "d:k3>k4:code_chain", "d:k5:code_model"
    chain = {**GOOD, "evidence_quotes": [note[:-1]]}
    saved = (R._chain_slots, R._rule_slots, C.STORE)
    C.STORE = Path(tempfile.mkdtemp())
    R._chain_slots = lambda *a, **k: [slot(weak, ["k1", "k2"]), slot(strong, ["k3", "k4"])]
    R._rule_slots = lambda *a: [slot(one, ["k5"])]
    taken = []
    try:
        C.save_rec("d", {"mid": weak, "ok": True, "model": chain, "reading": "A", "llm": "x"})
        C.save_rec("d", {"mid": strong, "ok": True, "model": chain, "reading": "B", "llm": "x"})
        C.save_rec("d", {"mid": one, "ok": True, "model": {**RULE, "evidence_quotes": [note[:-1]]}, "llm": "x"},
                   sub=C.RULE_DIR)
        assert set(C.load_store("d")) == {weak, strong} and set(C.load_store("d", sub=C.RULE_DIR)) == {one}
        assert R.weak_chains(["d"]) == {weak}
        flow = SimpleNamespace(p={"docs": ["d"], "language": "tr"}, req={"id": "r", "params": {"docs": ["d"]}}, chunks={},
                               need=5, type_cap=2, _strong=lambda fn, *a, **k: fn(*a, **k), take=taken.extend,
                               _await_programs=lambda: None)
        progs = R._Flow.medium_programs(flow)
        assert {s["mid"] for _, _, s, _ in progs} == {weak, one}
        R._Flow.medium_from(flow, progs)
        assert len(taken) == 4 and {it["material"] for it in taken} == {weak, one}  # kalıp başına 2
        for it in taken:
            _j.dumps(it)
            assert it["requested_difficulty"] == "medium" and it["q"]["difficulty"] == "medium"
            e = D.effective(it)
            assert e["level"] == "medium" and e["source"] == "yapı" and not R.repairable(it)
            assert H.type_of(it["q"]) == f"chain:{it['material']}" and not R.weak_medium(it)
        a, b = [it for it in taken if it["material"] == one]
        assert not R.same_fact(R.facts(a), R.facts(b))  # aynı programın başka durumu ayrı soru
        # İkiz kalıplar: aynı iki cümleye dayanan iki program tek çeşit, sınırı paylaşır
        two, twin = ["Her bayt on bit sürer.", "Hız bit/s ile ölçülür."], "d:k6:code_model"
        for mid in (one, twin):
            C.save_rec("d", {"mid": mid, "ok": True, "model": {**RULE, "evidence_quotes": two}, "llm": "x"}, sub=C.RULE_DIR)
        R._rule_slots = lambda *a: [slot(one, ["k5"]), slot(twin, ["k6"])]
        progs = R._Flow.medium_programs(flow)
        assert {s["mid"] for _, _, s, _ in progs} == {weak, one, twin} and progs[-1][2]["mid"] in (one, twin)
        assert len({s["type_id"] for _, _, s, _ in progs}) == 2
        taken.clear()
        flow.need = 9
        R._Flow.medium_from(flow, progs)
        assert sum(it["material"] in (one, twin) for it in taken) <= 2
    finally:
        R._chain_slots, R._rule_slots, C.STORE = saved


def test_chain_not_measured() -> None:
    """2026-11-25: kodla kurulan zincir sorusu sınavda ölçülmez (cetvel / şık testi / benzetim çağrılmaz); düzeyi yapı
    belirler, doğrulama yine yapılır. API çağırmaz."""
    import tempfile
    from pathlib import Path

    from src import request as R
    from src import simulate as S
    from src.verification import verify as V
    note = "8N1 biçiminde her bayt on bit sürer."
    unit = {"pages": [72], "text": f"[s.72] {note}", "title": "8N1",
            "chunks": [{"id": "d:p072:1", "page": 72, "text": note, "doc": "d"}]}
    model = {**GOOD, "evidence_quotes": [note[:-1]]}
    it = C.build({"unit": unit, "mid": "d:a>b:code_chain"}, {"model": model, "result": C.cases(model, "t10"), "llm": "x"})
    it.update(chunk_ids=["d:p072:1"], doc="d")
    measured, verified = [], []
    saved = (R.QDIR, R.REQ_DIR, R.all_items, V.verify_item, S.run_effort, S.run_cue, S.run)
    tmp = Path(tempfile.mkdtemp())
    R.QDIR, R.REQ_DIR, R.all_items = tmp, tmp, lambda: {}
    V.verify_item = lambda *a, **k: verified.append(1) or {"label": "verified"}
    S.run_effort = S.run_cue = S.run = lambda *a, **k: measured.append(1) or []
    try:
        req = {"id": "t-olcumsuz", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": "hard",
                                             "kinds": ["multiple_choice"], "n": 2, "language": "tr"},
               "sources": {"T1": [{"doc": "d", "page": 72, "chunk": "d:p072:1", "distance": 0.1}]},
               "pool_ids": [], "missing": {"T1": 2}, "new_ids": [], "status": "generating", "progress": ""}
        f = R._Flow(req, {})
        f.settle(it, "")
    finally:
        R.QDIR, R.REQ_DIR, R.all_items, V.verify_item, S.run_effort, S.run_cue, S.run = saved
    assert verified and not measured and len(f.good) == 1


def test_absurd() -> None:
    """Saçma çeldirici: ABSURD kattan uzak sayı durumu attırır; ×1000 birim hatası da atılır, ×8 (bit ↔ bayt) kalır; ikili
    sonuçlar (durum, değer) sayılarıyla karşılaştırılır."""
    assert C._absurd([48, 23, 1000023, 25])
    assert C._absurd([125, 120005, 145, 120])                 # ×1000 birim hatası: artık atılır
    assert not C._absurd([48, 384, 6, 25])                    # ×8: bit ↔ bayt, kalır
    assert not C._absurd([("Çalışır", 7.0), ("Çalışır", 12.0), ("Çalışmaz", 51.0), ("Çalışır", 17.0)])
    assert C._absurd([("Çalışır", 7.0), ("Çalışmaz", 9000.0), ("Çalışır", 1.0), ("Çalışır", 3.0)])
    assert not C._absurd([0, 5, 7, 9]) and not C._absurd(["a", "b", "c", "d"]) and not C._absurd([True, 1, 2, 3])


if __name__ == "__main__":
    test_empty_reply()
    test_chain_tier()
    test_medium_from_programs()
    test_chain_not_measured()
    test_three_steps_first()
    test_scaling()
    test_absurd()
    test_diverse_and_prepare()
    test_sources_and_rules()
    test_good_chain()
    test_unchained()
    test_leak()
    test_validate()
    test_build()
    test_note_quotes_and_order()
    test_flow_and_level()
    print("chain_model: tüm testler geçti")
