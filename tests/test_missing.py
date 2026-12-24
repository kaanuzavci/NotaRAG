"""Eksik bilgi sorusu (src/generation/missing.py): kod kanıtı. API yok.  python -m tests.test_missing"""

from __future__ import annotations

from src.generation import missing as X

# MIPS = frekans / CPI; süre gereksiz. Frekans çıkarılınca çözülemez; komut sayısı bilinse çözülebilir (tuzak nicelik).
MODEL = {
    "params": {"mhz": {"choices": [1000, 1200, 1500, 2000, 2400, 3000]}, "cpi": {"choices": [2, 3, 4, 5]},
               "sec": {"choices": [5, 7, 9, 11]}},
    "code": ("def step_1(p):\n    return p['mhz'] / p['cpi'] * p['sec']\n\ndef step_2(p, r):\n    return round(r / p['sec'], 1)\n\n"
             "def wrong_1(p):\n    return p['mhz'] * p['cpi']\n\ndef wrong_2(p):\n    return p['mhz'] / p['sec']\n\n"
             "def wrong_3(p):\n    return p['mhz'] / (p['cpi'] + 1)\n\n"
             "def explain(p):\n    return ['MIPS frekansın CPI değerine bölümüdür.']"),
    "stem": "Bir işlemci {mhz} MHz'de çalışıyor, ortalama CPI değeri {cpi} ve program {sec} saniye sürüyor. MIPS değeri kaçtır?",
    "unit": "MIPS", "trap_notes": ["çarptın", "süreye böldün", "CPI'yı bir fazla aldın"], "evidence_quotes": ["x"]}
EXTRA = {
    "target": "mhz", "target_name": "işlemcinin saat frekansı",
    "stem_missing": "Bir işlemcinin ortalama CPI değeri {cpi} ve program {sec} saniye sürüyor. MIPS değeri kaçtır?",
    "others": [{"name": "programın dakika cinsinden süresi", "why": "Süreden bulunur."},
               {"name": "saat çevrimi başına komut sayısı", "why": "CPI değerinin tersidir."}],
    "code": ("def other_1(p):\n    return p['sec'] / 60\n\ndef other_2(p):\n    return 1 / p['cpi']\n\n"
             "def skip_1(p):\n    return 1000 / p['cpi']\n\ndef skip_2(p):\n    return 1000 / p['sec']"),
    "skip_notes": ["Frekansı 1 GHz saydın.", "Süreye böldün."], "why_missing": "Frekans olmadan bulunamaz."}
REC = {"mid": "d:r1>r2:code_chain", "model": MODEL, "llm": "test"}


def test_removable():
    got = X.removable(MODEL, "t")
    assert "mhz" in got and "cpi" in got and "sec" not in got, got  # süre cevabı değiştirmez


def test_cases_and_question():
    res = X.cases(MODEL, EXTRA, "t")
    assert res["cases"], res
    c = res["cases"][0]
    assert str(c["p"]["mhz"]) not in c["part"] and str(c["p"]["mhz"]) in c["full"]
    a, b = X.question(REC, EXTRA, c, True), X.question(REC, EXTRA, c, False)
    for q in (a, b):  # biçim cevabı ele vermesin: her soruda 2 + 2
        assert sum(o.startswith("Çözülemez") for o in q["options"]) == 2 and len(set(q["options"])) == 4
    assert "saat frekansı" in a["options"][0] and b["options"][0].endswith(c["key"])
    assert all(a["option_notes"][1:]) and all(b["option_notes"][1:])


def test_second_key_rejected():
    """Komut sayısı frekansın yerini tutar (iki doğru şık): işlev çıkarılan veriyi okuduğu için reddedilir."""
    bad = {**EXTRA, "code": EXTRA["code"].replace("return p['sec'] / 60", "return p['mhz'] / p['cpi'] * p['sec']")}
    assert not X.cases(MODEL, bad, "t")["cases"]


def test_bad_answers():
    assert not X.cases(MODEL, {**EXTRA, "stem_missing": MODEL["stem"]}, "t")["cases"]
    assert not X.cases(MODEL, {**EXTRA, "target": "sec", "stem_missing": MODEL["stem"].replace("{sec}", "birkaç")}, "t")["cases"]
    over = {**EXTRA, "code": EXTRA["code"] + "\n\ndef step_2(p, r):\n    return 1"}
    assert "yeniden yazılmış" in X.cases(MODEL, over, "t")["error"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("tamam", name)
