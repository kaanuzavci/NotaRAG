"""Zor biçimler: değişim yönü, gereklilik, sıralama. API çağırmaz (program ve adlar elle). Çalıştırma: python -m
tests.test_hard_forms"""

import random

from src.generation import hard_forms as HF

# ders_8'in paket varış programının kopyası: iletim süresi → toplam gecikme → varış anı
PROG = {
    "params": {"packet_bits": {"choices": [40000, 80000, 120000, 160000]}, "speed_mbps": {"choices": [1, 2, 4, 5, 8]},
               "links": {"min": 3, "max": 6}, "prop_ms": {"min": 5, "max": 20}, "wait_ms": {"min": 2, "max": 15},
               "send_time_ms": {"min": 100, "max": 500}},
    "code": ("def step_1(p):\n    return p['packet_bits'] // (p['speed_mbps'] * 1000)\n\n"
             "def step_2(p, r):\n    return p['links'] * r + p['links'] * p['prop_ms'] + (p['links'] - 1) * p['wait_ms']\n\n"
             "def step_3(p, r):\n    return p['send_time_ms'] + r\n\n"
             "def wrong_1(p):\n    return step_3(p, step_2(p, p['packet_bits'] // p['speed_mbps']))\n\n"
             "def wrong_2(p):\n    return step_3(p, step_2(p, step_1(p)) + p['wait_ms'])\n\n"
             "def wrong_3(p):\n    return step_2(p, step_1(p))\n\n"
             "def explain(p):\n    return ['a', 'b', 'c']"),
    "stem": ("Boyutu {packet_bits} bit olan bir paket, {send_time_ms}. ms'de gönderilmeye başlanıyor. Paket, hızı "
             "{speed_mbps} Mbit/s ve yayılma süresi {prop_ms} ms olan {links} ardışık bağlantıdan geçiyor; her ara "
             "cihazda {wait_ms} ms bekliyor. Paketin varış anı kaçıncı ms'dir?"),
    "unit": "ms", "evidence_quotes": ["İletim süresi paket boyutunun bağlantı hızına bölümüdür."]}
NAMES = {"params": {"packet_bits": "paketin boyutu", "speed_mbps": "bağlantıların hızı", "links": "bağlantı sayısı",
                    "prop_ms": "bir bağlantının yayılma süresi", "wait_ms": "ara cihazdaki bekleme süresi",
                    "send_time_ms": "gönderimin başladığı an"},
         "steps": ["paketin bir bağlantıdaki iletim süresi", "paketin toplam gecikmesi", "paketin varış anı"],
         "meaningful": [True, True, True]}
REC = {"mid": "t:k1>k2>k3:code_chain", "model": PROG, "llm": "vertex/gemini-3.1-pro-preview"}
CHUNK = {"id": "t:1", "doc": "t", "page": 1, "text": "İletim süresi paket boyutunun bağlantı hızına bölümüdür. Yayılma "
                                                     "süresi bağlantının uzunluğuna bağlıdır."}
CHUNKS = {CHUNK["id"]: CHUNK}


def test_effects() -> None:
    eff = HF.effects(PROG, "t1")
    assert not eff.get("error"), eff.get("error")
    assert eff["steps"] == 3 and len(eff["cases"]) == HF.SAMPLES
    s = eff["signs"]
    # iletim süresi: boyutla artar, hızla azalır, bağlantı sayısından ve gönderim anından bağımsız
    assert s["packet_bits|up"][0] == [1] and s["speed_mbps|up"][0] == [-1]
    assert s["links|inc"][0] == [0] and s["send_time_ms|up"][0] == [0]
    # toplam gecikme gönderim anına bağlı değil; varış anı ona bağlı
    assert s["send_time_ms|up"][1] == [0] and s["send_time_ms|up"][2] == [1]
    assert s["links|dec"][2] == [-1]
    assert "Paketin varış anı" not in HF._scenario(eff["cases"][0]["scenario"])


def test_direction_and_need() -> None:
    eff = HF.effects(PROG, "t2")
    made = [HF.direction_question(REC, NAMES, eff, k, random.Random(k), CHUNKS, [CHUNK], want=w)
            for k in range(3) for w in (1, -1)]
    made = [it for it in made if it]
    assert made, "hiç değişim yönü sorusu kurulamadı"
    for it in made:
        q = it["q"]
        assert q["pattern"] == "combo_direction" and len(q["options"]) == 4 and len(set(q["options"])) == 4
        assert "ayrı ayrı yapıldığında" in q["question"] and "tek başına" not in q["question"]
        assert it["check"]["status"] == "passed_checks", it["check"]
    need = [HF.need_question(REC, NAMES, eff, k, random.Random(k), CHUNKS, [CHUNK]) for k in range(3)]
    need = [it for it in need if it]
    assert need, "hiç gereklilik sorusu kurulamadı"
    first = next((it for it in need if "iletim süresi hesaplanırken" in it["q"]["question"]), None)
    if first:  # iletim süresi: yalnızca boyut ve hız kullanılır
        lines = first["q"]["question"].splitlines()
        key = set(first["q"]["options"][first["q"]["answer_index"]].replace("Yalnız ", "").replace(" ve ", ", ").split(", "))
        used = {ln.split(". ", 1)[0] for ln in lines if ln.split(". ", 1)[-1] in ("Paketin boyutu", "Bağlantıların hızı")}
        assert key == used, (key, used)


def test_order_options() -> None:
    for n in (4, 5):
        for seed in range(10):
            built = HF.order_options(n, random.Random(seed))
            assert built
            opts, k = built
            assert len(set(opts)) == 4 and opts[k] == tuple(range(n))
            # hiçbir konum dört şıkta birden doğru değil; 2. tur: tek şıkta da değil (bir konumu bilen anahtarı bulamaz)
            assert all(2 <= sum(o[i] == i for o in opts) <= 3 for i in range(n))


def test_order_question() -> None:
    seq = {"title": "devre anahtarlamalı iletişimin aşamaları",
           "steps": ["Bağlantı kurulur", "Kaynak ayrılır", "Veri aktarılır", "Bağlantı sonlandırılır", "Kaynak serbest bırakılır"],
           "quotes": ["İletim süresi paket boyutunun bağlantı hızına bölümüdür."] * 5, "chunks": ["t:1"] * 5, "pages": [1] * 5}
    keys = []
    for seed in range(12):
        it = HF.order_question(seq, random.Random(seed), CHUNKS, "m")
        assert it and it["q"]["pattern"] == "ordering" and it["check"]["status"] == "passed_checks", it and it["check"]
        q = it["q"]
        # anahtar şık gerçekten doğru sıra: harfleri adımlara çevir
        letters = {ln[0]: ln[3:] for ln in q["question"].splitlines() if ln[:1] in HF.LETTERS_ORDER and ln[1:3] == ". "}
        order = [letters[x] for x in q["options"][q["answer_index"]].split(" – ")]
        assert order == seq["steps"], order
        keys.append(q["answer_index"])
    assert len(set(keys)) > 1, "anahtar hep aynı şıkta"


if __name__ == "__main__":
    test_effects()
    test_direction_and_need()
    test_order_options()
    test_order_question()
    print("hard_forms: tüm testler geçti")
