"""Birim dönüşümü. API çağırmaz. Çalıştırma: python -m tests.test_units"""

import random

from src.generation import chain_model as C
from src.generation import item_model as IM
from src.generation import units as U

NT = IM.number_text

# Paket iletimi: paket başına iletim (ms) → n paket → + yayılma. Kökte birimler yazılı (bit, Mbit/s, ms).
PROG = {
    "params": {"L": {"choices": [8000, 16000, 24000, 40000]}, "R": {"choices": [1, 2, 4, 8]},
               "n": {"choices": [2, 3, 4, 5]}, "d": {"min": 5, "max": 20}},
    "code": ("def step_1(p):\n    return p['L'] / (p['R'] * 1000)\n\n"
             "def step_2(p, r):\n    return r * p['n']\n\n"
             "def step_3(p, r):\n    return r + p['d']\n\n"
             "def wrong_1(p):\n    return step_3(p, step_1(p))\n\n"
             "def wrong_2(p):\n    return step_2(p, step_1(p))\n\n"
             "def wrong_3(p):\n    return step_3(p, step_2(p, step_1(p) / 8))\n\n"
             "def explain(p):\n    return ['iletim', 'toplam', 'yayılma']"),
    "stem": ("Her biri {L} bit olan {n} paket {R} Mbit/s hızındaki bir bağlantıdan art arda gönderiliyor; yayılma süresi "
             "{d} ms'dir. Son paketin alıcıya ulaşması toplam kaç ms sürer?"),
    "unit": "ms", "wrong_steps": [2, 3, 1], "trap_notes": ["a", "b", "c"], "evidence_quotes": ["x"]}


def _key(p) -> float:
    return p["L"] / (p["R"] * 1000) * p["n"] + p["d"]


def test_candidates() -> None:
    """Birimiyle yazılı alanlar aday; sıra bildiren "{t}. ms" ve belirsiz MB aday değil; ek uyumu."""
    stem = ("Boyutu {L} bit olan paket {R} Mbit/s hızla {t}. ms'de gönderiliyor; yayılma {d} ms'dir. "
            "Dosya {F} MB. Toplam kaç ms sürer?")
    shown = {"L": 40000, "R": 4, "t": 100, "d": 20, "F": 5}
    assert {a["alan"] for a in U.adaylar(stem, shown, NT)} == {"L", "R", "d"}
    assert not U.adaylar("Paket {L} baytlık.", {"L": 1000}, NT)        # bayt + ek: uyum bozulur
    assert not U.adaylar("Paket {L} bit'lik.", {"L": 1000}, NT)
    assert U.adaylar("Süre {d} ms'lik.", {"d": 20}, NT)                 # ms → µs / s: ek aynı ("saniye")
    assert U.adaylar("Oturum {d} milisaniyelik.", {"d": 120}, NT)
    assert not U.adaylar("Hız {b} sembol/s.", {"b": 2000}, NT)          # "s" ama sembol/s değil
    assert not U.adaylar("{L} bit ve {L} bit.", {"L": 8000}, NT)        # alan iki kez geçiyor


def test_targets() -> None:
    """Hedef birim: ekranda tam ve doğal yazılan sayı (0,1 ≤ değer < 100.000; bit / bayt tam sayı)."""
    t = {u: v for u, v, _ in U.hedefler(40000, "bit", NT)}
    assert t == {"bayt": 5000, "kbit": 40}                              # 0,04 Mbit: çok küçük
    assert "bayt" not in {u for u, _, _ in U.hedefler(3, "bit", NT)}    # 0,375 bayt anlamsız
    assert {u for u, _, _ in U.hedefler(20, "ms", NT)} == {"µs"}        # 20000 µs; 0,02 s çok küçük
    assert {u for u, _, _ in U.hedefler(2.5, "GHz", NT)} == {"MHz"}
    assert U.cevir(15000, "bayt", "kbit") == 120 and U.cevir(125, "ms", "s") == 0.125
    assert U.sayi_metni(0.125, NT) == "0,125" and U.sayi_metni(0.05, NT) is None and U.sayi_metni(250000, NT) is None


def test_plan_answer_unit() -> None:
    """Cevap da başka birimde sorulabilir: "kaç ms" → "kaç µs", dört şık birlikte çevrilir."""
    stem = "Paket {L} bit. Toplam kaç ms sürer?"
    seen = None
    for s in range(200):
        pl = U.plan(stem, {"L": 8000}, " ms", [12, 30, 7, 9], random.Random(s), NT)
        if pl and pl["cevap"]:
            seen = pl
            break
    assert seen and seen["cevap"] == {"kaynak": "ms", "hedef": "µs"} and seen["unit"] == " µs"
    assert seen["outs"] == [12000, 30000, 7000, 9000] and "kaç µs sürer" in seen["stem"]


def test_worker_key_unchanged() -> None:
    """Program özgün değerlerle çalışır: dönüşümlü her durumda anahtar, kökteki sayılardan elle hesaplanan cevap;
    "birimi çevirmeyi unutan" şık, gösterilen sayı notun birimiyle kullanılınca çıkan sonuç."""
    r = C.cases(PROG, "birim", keep=200, units=True)
    assert r["ok"], r.get("error")
    conv = [c for c in r["cases"] if c.get("units")]
    assert conv and len(conv) < len(r["cases"])                         # hepsi değil (DONUSUM_PAYI)
    traps = 0
    for c in conv:
        u, p = c["units"], c["p"]
        key, unit = _key(p), "ms"
        if u["cevap"]:
            key, unit = U.cevir(key, "ms", u["cevap"]["hedef"]), u["cevap"]["hedef"]
        assert c["options"][0] == IM.value_text(key, unit, "tr"), c
        assert len(set(c["options"])) == 4
        for d in u["donusumler"]:
            assert f"{NT(d['yeni'])} {d['hedef']}" in c["question"]
            assert U.cevir(d["yeni"], d["hedef"], d["kaynak"]) == p[d["alan"]]
        assert c["steps"][0].startswith("Birimleri eşitle") or u["cevap"]
        if u["trap"]:
            traps += 1
            q = {**p, u["trap"]["alan"]: next(d["yeni"] for d in u["donusumler"] if d["alan"] == u["trap"]["alan"])}
            v = _key(q)
            if u["cevap"]:
                v = U.cevir(v, "ms", u["cevap"]["hedef"])
            assert c["options"][u["trap"]["index"]] == IM.value_text(v, unit, "tr")
    assert traps                                                        # bit ↔ bayt (×8) tuzağı kuruluyor
    off = C.cases(PROG, "birim", keep=200, units=False)
    assert not any(c.get("units") for c in off["cases"])


def test_build_trap_note() -> None:
    """Tuzaklı durumdan havuz kaydı: o şıkkın açıklaması ve wrong_steps "birim" olur; structure.units yazılır."""
    r = C.cases(PROG, "birim", keep=200, units=True)
    k = next(i for i, c in enumerate(r["cases"]) if c.get("units") and c["units"]["trap"])
    case = r["cases"][k]
    raw = C.raw_question(PROG, case)
    j = case["units"]["trap"]["index"]
    assert "çevrilmeden" in raw["option_notes"][j]
    note = "Her paket bağlantıdan art arda iletilir."
    unit = {"pages": [3], "text": f"[s.3] {note}", "title": "İletim",
            "chunks": [{"id": "d:p003:1", "page": 3, "text": note, "doc": "d"}]}
    it = C.build({"unit": unit, "mid": "d:a>b:code_chain"},
                 {"model": {**PROG, "evidence_quotes": [note[:-1]]}, "result": r, "llm": "x"}, k)
    assert it, "kayıt kurulamadı"
    assert it["structure"]["units"] == case["units"] and it["structure"]["wrong_steps"][j - 1] == "birim"


if __name__ == "__main__":
    test_candidates()
    test_targets()
    test_plan_answer_unit()
    test_worker_key_unchanged()
    test_build_trap_note()
    print("units: tüm testler geçti")
