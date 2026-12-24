"""Çalıştırma: python -m tests.test_item_model (API yok)"""

from src.generation import item_model as M
from src.generation.schema import Question

# Ethernet kayıt oranı (ders_2'nin kuralı ve tuzağı): oran = mesaj / (mesaj + TCP 20 + IPv4 20 + Ethernet 14);
# tuzak 1: FCS'yi (4 bayt) katmak; tuzak 2: Ethernet başlığını unutmak; tuzak 3: payda yalnızca başlıklar
ORAN = {
    "params": {"msg": {"min": 20, "max": 600, "step": 2}},
    "code": ("def total(p):\n    return p['msg'] + 20 + 20 + 14\n\n"
             "def solve(p):\n    return round(100 * p['msg'] / total(p), 1)\n\n"
             "def trap_1(p):\n    return round(100 * p['msg'] / (total(p) + 4), 1)\n\n"
             "def trap_2(p):\n    return round(100 * p['msg'] / (p['msg'] + 40), 1)\n\n"
             "def trap_3(p):\n    return round(100 * p['msg'] / 54, 1)\n\n"
             "def valid(p):\n    return p['msg'] < 54 or p['msg'] > 60\n\n"
             "def steps(p):\n    return [f\"Kayıt boyu {p['msg']} + 20 + 20 + 14 = {total(p)} bayt.\", "
             "f\"Oran {p['msg']} / {total(p)} = %{solve(p)}.\"]\n"),
    "stem": "Bir uygulama TCP üzerinden {msg} baytlık bir mesaj gönderiyor. Ethernet kaydının yüzde kaçı uygulama verisidir?",
    "unit": "%",
    "trap_notes": ["FCS alanını kayda kattın.", "Ethernet başlığını unuttun.", "Paydaya mesajı koymadın."],
    "evidence_quotes": ["Kayıt boyu 62 + 20 + 20 + 14 = 116 bayttır.", "İstenen oran 62/116"],
}


def test_validate() -> None:
    assert M.validate(ORAN["code"]) is None
    bad = {
        "import os\ndef solve(p): return 1": "izinsiz yapı",
        "def solve(p):\n    return p.__class__": "izinsiz",
        "def solve(p):\n    while True:\n        pass": "izinsiz yapı",
        "def solve(p):\n    f = lambda x: x\n    return 1": "izinsiz yapı",
        "def solve(p):\n    return 2 ** 1000": "üs",
        "def _gizli(p):\n    return 1": "izinsiz ad",
        "def solve(p):\n    return sorted([1], cmp=1)": "anahtar kelime",
        "def solve(p):\n    return 1": "trap_1 işlevi yok",
        "class A:\n    pass": "üst düzeyde",
    }
    for code, want in bad.items():
        got = M.validate(code)
        assert got and want in got, (code, got)


def test_format() -> None:
    assert M.number_text(116.0) == "116" and M.number_text(53.4482) == "53,45" and M.number_text(0.53448) == "0,534"
    assert M.number_text(123.456, "en") == "123.5"
    # programın metin döndürdüğü sayı Türkçe yazılır; sürüm numarası gibi yalın verilen değişmez
    assert [M.value_text(x) for x in ("28.0j", "-14.0 + 14.0j", "-21.21", "S=0, R=1")] == ["28j", "-14 + 14j", "-21,21", "S=0, R=1"]
    assert M.render("d = {d}, HTTP {v}", {"d": "0.75λ", "v": "1.1"}) == "d = 0,75λ, HTTP 1.1"
    assert M.value_text(53.45, "%") == "%53,45" and M.value_text(33, ". gün") == "33. gün"
    assert M.value_text(116, "bayt") == M.value_text(116, " bayt") == "116 bayt" and M.value_text("+−−+") == "+−−+"
    assert M.value_text("x" * (M.MAX_STR + 1)) is None and M.value_text("x" * M.MAX_STR) is not None and M.value_text(float("nan")) is None and M.value_text({"a": 1}) is None
    assert M.render("{msg} bayt, {x}", {"msg": 62, "x": 0.5}) == "62 bayt, 0,5"
    assert M.render("{yok} bayt", {"msg": 1}) is None
    # Sayıdan sonraki ek okunuşa uyar; yazı değerine ve İngilizceye dokunulmaz
    assert M.render("{a}'tür. %{b}'i, %{c}'i ve {b}'lık", {"a": 56, "b": 40, "c": 20}) == "56'dır. %40'ı, %20'si ve 40'lık"
    assert M.render("{a}'tür", {"a": "ABC"}) == "ABC'tür" and M.render("{a}'s", {"a": 3}, "en") == "3's"


def test_cases() -> None:
    res = M.cases(ORAN, "deneme")
    assert res["ok"], res
    assert res["four"] > 50 and len(res["cases"]) == M.KEEP  # bir modelden çok sayıda farklı durum (kapasite)
    for c in res["cases"]:
        assert len({o.casefold() for o in c["options"]}) == 4 and c["options"][0].startswith("%")
        assert "{" not in c["question"] and str(c["p"]["msg"]) in c["question"]
        total = c["p"]["msg"] + 54
        assert c["options"][0] == M.value_text(round(100 * c["p"]["msg"] / total, 1), "%")  # anahtar = doğru işlem
        assert c["steps"][0].startswith(f"Kayıt boyu {c['p']['msg']}")  # çözüm aynı değerlerden
    again = M.cases(ORAN, "deneme")
    assert [c["p"] for c in again["cases"]] == [c["p"] for c in res["cases"]]  # aynı tohum aynı durumlar


def test_cases_failures() -> None:
    same = {**ORAN, "code": ORAN["code"].replace("(total(p) + 4)", "total(p)")}  # tuzak 1 = anahtar
    r = M.cases(same, "x")
    assert not r["ok"] and "dört ayrı" in r["error"]
    leak = {**ORAN, "stem": ORAN["stem"] + " (cevap %{cevap})", "code": ORAN["code"] + "\ndef given(p):\n    return {'cevap': solve(p)}\n"}
    assert not M.cases(leak, "x")["ok"]  # anahtar kökte yazılıysa durum alınmaz
    runtime = {**ORAN, "code": ORAN["code"].replace("return round(100 * p['msg'] / 54, 1)", "return open('a')")}
    r = M.cases(runtime, "x")
    assert not r["ok"] and "NameError" in r["error"]  # izinsiz yerleşik işlev ad alanında yok
    old, M.TIMEOUT = M.TIMEOUT, 3
    try:
        loop = {**ORAN, "code": ORAN["code"].replace("return p['msg'] < 54 or p['msg'] > 60",
                                                     "for i in range(10 ** 12):\n        pass\n    return True")}
        r = M.cases(loop, "x")
        assert not r["ok"] and "sn içinde bitmedi" in r["error"]
    finally:
        M.TIMEOUT = old
    assert "reddedildi" in M.cases({**ORAN, "code": "import os"}, "x")["error"]


def test_question() -> None:
    case = M.cases(ORAN, "deneme")["cases"][0]
    raw = M.raw_question(ORAN, case)
    q = Question(**raw)
    assert q.options[q.answer_index] == case["options"][0] and q.option_notes[0] == "" and len(q.evidence_quotes) == 2
    assert q.solution == case["steps"] and q.difficulty == "hard" and q.pattern == "rule_application"


if __name__ == "__main__":
    test_validate()
    test_format()
    test_cases()
    test_cases_failures()
    test_question()
    print("item_model: tüm testler geçti")
