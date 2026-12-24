"""Zor soru çeşitleri: malzeme haritası (src/generation/material.py), eşleştirme (matching.py), çeşit kataloğu ve plan
(hard_types.py), tipli üretim (generate.generate_typed), notun kendi soruları (own_questions.py), sınav akışındaki
çeşit sınırı (request). API çağırmaz. Çalıştırma: python -m tests.test_hard_types"""

import json
import math
import random
import re

from src import request as _R
from src.generation import hard_types as H
from src.generation import material as M
from src.generation import matching
from src.generation import own_questions as OQ

_R.CHAIN_HARD = False  # zincir yolu kendi testinde (test_chain_model); buradaki akışlar öbür kaynakları sınar

# Bağlantı ağırlıkları (hard_types._weight) testte gerçek kütüphanenin parçalarına bağlı olmasın: her sözcük 0,5
H._IDF.clear()
H._IDF[""] = 0.5
_R.CUE_CHECK = False  # sınav kapanışındaki çift denetimi doğrulayıcı çağırır (§4j); akış testleri onsuz
from src.verification import verify as _V  # noqa: E402

_V.missing_check = lambda q, role: {"missing": ""}  # API çağırır (§4l); testi test_pipeline.test_missing_check
# Bir ders notunun 4 sayfası (ders_1_sunum s.22-24'e benzer)
CHUNKS = {
    "d:p022:1": {"id": "d:p022:1", "doc": "d", "page": 22,
                 "text": "Devre anahtarlamada iletişim için kaynak ayrılır. Paket anahtarlamada veri birimleri ortak "
                         "bağlantı kapasitesini zaman içinde paylaşır. Tampon bekleyen paketleri tutan bellektir; "
                         "kuyruk gönderilmeyi bekleyen paket düzenidir. Aynı anda gereken çıkış hizmeti kapasiteyi "
                         "aşarsa bekleme, tampon dolarsa kayıp oluşabilir."},
    "d:p023:1": {"id": "d:p023:1", "doc": "d", "page": 23,
                 "text": "Gecikme, paketin gönderilmesi ile hedefe varması arasında geçen süredir. Jitter gecikmenin "
                         "paketten pakete değişmesidir."},
    "d:p040:1": {"id": "d:p040:1", "doc": "d", "page": 40,
                 "text": "Paket gecikmeleri A akışında 50, 50 ms; B akışında 20, 80 ms'dir. Bu iki akış için hangi "
                         "ifade doğrudur?\nA) Ortalamalar farklıdır.\nB) Ortalamalar eşittir; B'nin gecikme değişimi "
                         "daha yüksektir.\nC) A'nın değişimi daha yüksektir.\nD) İkisinde de değişim yoktur.\n"
                         "E) B'nin ortalaması A'nın iki katıdır."},
    "d:p041:1": {"id": "d:p041:1", "doc": "d", "page": 41,
                 "text": "Yanıt 04\nB) Ortalamalar eşittir; B'nin gecikme değişimi daha yüksektir.\nHer iki akışın "
                         "ortalama gecikmesi 50 ms'dir."},
}
DC = sorted(CHUNKS.values(), key=lambda c: (c["page"], c["id"]))
TERMS = [("Devre anahtarlama", "İletişim için kaynağın baştan ayrıldığı ve başka akışa verilemediği yöntem",
          "Devre anahtarlamada iletişim için kaynak ayrılır", "Paket anahtarlama"),
         ("Paket anahtarlama", "Veri birimlerinin ortak bağlantı kapasitesini zaman içinde paylaştığı yöntem",
          "Paket anahtarlamada veri birimleri ortak bağlantı kapasitesini zaman içinde paylaşır", "Devre anahtarlama"),
         ("Tampon", "Gönderilmeyi bekleyen paketlerin tutulduğu bellek", "Tampon bekleyen paketleri tutan bellektir",
          "Kuyruk"),
         ("Kuyruk", "Gönderilmeyi bekleyen paketlerin oluşturduğu düzen", "kuyruk gönderilmeyi bekleyen paket düzenidir",
          "Tampon"),
         ("Yoğunluk", "Aynı anda istenen çıkış hizmetinin kapasiteyi aşması",
          "Aynı anda gereken çıkış hizmeti kapasiteyi aşarsa bekleme", "Gecikme")]
RAW = {"term_sets": [{"topic": "Anahtarlama", "terms": [
    {"term": t, "definition": d, "quote": q, "page": 22, "confusable_with": c} for t, d, q, c in TERMS] + [
    {"term": "Bellek", "definition": "Bekleyen paketleri tutan bellek", "quote": "Tampon bekleyen paketleri tutan bellektir",
     "page": 22, "confusable_with": ""},  # tanım kendi terimini taşıyor ("bellek"): atılır
    {"term": "Uydurma", "definition": "Notta olmayan bir kavram", "quote": "Bu cümle notta yok", "page": 22}],
    "outside_terms": [{"term": "Gecikme", "definition": "Gönderme ile varış arasında geçen süre",
                       "quote": "Gecikme, paketin gönderilmesi ile hedefe varması arasında geçen süredir", "page": 23,
                       "confusable_with": "Yoğunluk"}]}],
    "chains": [{"topic": "Yoğunluk", "steps": [
        {"claim": "Talep kapasiteyi aşar", "quote": "Aynı anda gereken çıkış hizmeti kapasiteyi aşarsa bekleme", "page": 22},
        {"claim": "Paketler tamponda bekler", "quote": "Tampon bekleyen paketleri tutan bellektir", "page": 22},
        {"claim": "Tampon dolunca kayıp olur", "quote": "tampon dolarsa kayıp oluşabilir", "page": 22}]},
        {"topic": "Kopuk", "steps": [{"claim": "a", "quote": "notta olmayan", "page": 22},
                                     {"claim": "b", "quote": "Tampon bekleyen paketleri tutan bellektir", "page": 22},
                                     {"claim": "c", "quote": "tampon dolarsa kayıp oluşabilir", "page": 22}]}],
    "rules": [{"topic": "Gecikme", "rule": "Jitter, gecikmenin değişimidir; ortalama değil", "kind": "condition",
               "trap": "Ortalamalar eşitse jitter de eşit sanmak", "quote": "Jitter gecikmenin paketten pakete değişmesidir",
               "page": 23}],
    "contrasts": [{"topic": "Anahtarlama", "concepts": ["Devre anahtarlama", "Paket anahtarlama"],
                   "difference": "Devrede kaynak ayrılır, pakette paylaşılır",
                   "quote": "Devre anahtarlamada iletişim için kaynak ayrılır", "page": 22},
                  {"topic": "x", "concepts": ["Tek"], "difference": "y", "quote": "Tampon bekleyen paketleri", "page": 22}]}


def test_material() -> None:
    m, dropped = M.clean(RAW, DC)
    s = m["term_sets"][0]
    assert [t["term"] for t in s["terms"]] == [t for t, *_ in TERMS]  # "Bellek" (kendi terimi) ve "Uydurma" atıldı
    assert dropped["terms"] == 2 and s["outside_terms"][0]["term"] == "Gecikme" and s["id"] == "t1"
    assert all(t["chunk"] and t["page"] == 22 for t in s["terms"])
    assert len(m["chains"]) == 1 and dropped["chains"] == 1  # ilk halkası notta olmayan zincir kopar (< 3 halka)
    assert m["rules"][0]["kind"] == "condition" and m["rules"][0]["page"] == 23
    assert len(m["contrasts"]) == 1 and dropped["contrasts"] == 1  # tek kavramlı ayrım atılır
    # Tanım başka bir terimin sözcüğünü taşıyabilir ("paketlerin" — "Paket anahtarlama" kümede): ele vermez
    assert not M._leaks("Gönderilmeyi bekleyen paketlerin tutulduğu bellek", "Tampon")
    assert M._leaks("Bekleyen paketleri tutan bellek", "Bellek") and M._leaks("ISP erişim sağlar", "ISP")
    # Notun yalnızca adını andığı iki terim birbirinden ayrılamaz: ikisi de atılır; tek yalın terim kalır
    bare = [{"term": "Shapiro-Wilk Testi", "quote": "•Shapiro-Wilk Testi"}, {"term": "Epidemiyoloji", "quote": "1.Epidemiyoloji"}]
    told = [{"term": "Zayıflama", "quote": "Zayıflama sinyalin küçülmesidir"}, {"term": "+2M", "quote": "011 | +2M katsayısı"}]
    assert M._told(bare + told) == told and M._told(bare[:1] + told) == bare[:1] + told


def test_material_sections() -> None:
    """Uzun notta bölüm bölüm de çıkarım: tüm-not isteği aynen kalır; 15 sayfadan uzun notta en çok 15 sayfalık eşit
    bölümler de sorulur, malzemesi tekrarsız eklenir; hata veren bölüm atlanır (tüm-not sonucu kaybolmaz); kısa
    notta bölüm yok. Gerçek haritalara dokunmaz (geçici klasör)."""
    import tempfile
    from pathlib import Path
    from types import SimpleNamespace
    pages = {p: f"Sayfa {p}: kural {p} der ki basınç {p} artınca hacim {p} azalır ve sıcaklık {p} sabit kalır."
             for p in range(1, 31)}
    quotes = {1: "kapalı kapta basınç artınca hacim azalır", 5: "sıcaklık sabitken yoğunluk basınçla artar",
              20: "ısıtılan gaz genleşerek pistonu iter"}
    for p, q in quotes.items():
        pages[p] = f"Sayfa {p}: {q}."
    chunks = {f"u:p{p:03d}:1": {"id": f"u:p{p:03d}:1", "doc": "u", "page": p, "text": t} for p, t in pages.items()}
    assert M._sections([c for c in chunks.values() if c["page"] <= 15]) == []
    assert [len({c["page"] for c in s}) for s in M._sections([c for c in chunks.values() if c["page"] <= 20])] == [10, 10]
    secs = M._sections(list(chunks.values()))
    assert [sorted({c["page"] for c in s}) for s in secs] == [list(range(1, 16)), list(range(16, 31))]

    says = {1: "Kapalı kapta basınç artınca hacim azalır", 5: "Sıcaklık sabitken gazın yoğunluğu basınçla artar",
            20: "Isıtılan gaz genleşerek pistonu iter"}

    def rule(p: int) -> dict:
        return {"topic": "gaz", "rule": says[p], "kind": "condition",
                "trap": "tersini sanmak", "quote": quotes[p], "page": p}

    calls = []

    def fake(role, prompt, **kw):
        if '"repeats"' in prompt:  # §2m tekrar ayıklaması: bu testte tekrar yok
            return SimpleNamespace(text='{"repeats": []}', model="m")
        seen = sorted(int(x) for x in re.findall(r"Sayfa (\d+):", prompt))
        calls.append(seen)
        if len(seen) == 30:  # tüm-not isteği: 1 ve 20. sayfanın kuralı
            body = {"rules": [rule(1), rule(20)]}
        elif seen[0] == 1:   # ilk bölüm: 1 tekrar, 5 yeni
            body = {"rules": [rule(1), rule(5)]}
        else:                # ikinci bölüm: hata
            raise RuntimeError("kota")
        return SimpleNamespace(text=json.dumps(body, ensure_ascii=False), model="m")

    orig_call, orig_dir = M.call, M.DIR
    with tempfile.TemporaryDirectory() as tmp:
        M.call, M.DIR = fake, Path(tmp)
        try:
            m = M.extract("u", "tr", chunks, refresh=True)
            # eski (bölümsüz) harita: add_sections yalnızca bölüm öğelerini sona ekler, eski kimlikler aynen kalır
            old = {**m, "rules": [dict(m["rules"][0], id="r1"), dict(m["rules"][1], id="r2")]}
            del old["sections"], old["section_added"]
            M.path_of("u").write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
            calls.clear()
            again = M.add_sections("u", "tr", chunks)
            assert len(calls) == 2 and [(r["id"], r["page"]) for r in again["rules"]] == [("r1", 1), ("r2", 20),
                                                                                          ("r3", 5)]
            assert M.add_sections("u", "tr", chunks) == again and len(calls) == 2  # ikinci kez: dokunmaz
        finally:
            M.call, M.DIR = orig_call, orig_dir
    assert m["sections"] == 2 and m["section_added"] == {"term_sets": 0, "chains": 0, "rules": 1, "contrasts": 0}
    # tüm-not öğeleri önde, bölümden gelen sonda
    assert [(r["id"], r["page"]) for r in m["rules"]] == [("r1", 1), ("r2", 20), ("r3", 5)]
    # birleştirme: aynı küme (terimlerin yarısı), aynı zincir (iki halka), aynı ayrım (iki kavram) eklenmez
    base, _ = M.clean(RAW, DC)
    again, _ = M.clean(RAW, DC)
    assert M.merge(base, again) == {"term_sets": 0, "chains": 0, "rules": 0, "contrasts": 0}
    # gerçek bölüm tekrarları (Halk, hücre, Fizik haritaları): başka biçimde adlandırılmış ya da alıntısı aynı ayrım
    assert M._same_name("Kişiye Yönelik", "Kişiye Yönelik Koruyucu Hizmetler")
    assert M._same_name("Ökaryotik hücreler", "Ökaryotik hücre")
    assert not M._same_name("Hücre", "Hücre zarı") and not M._same_name("Birincil Korunma", "İkincil Korunma")
    have = {"term_sets": [], "chains": [], "rules": [], "contrasts": [
        {"concepts": ["su dolu kılcal boru", "cıva dolu kılcal boru"], "quote": "su boru içinde yükselir, cıvada azalır"}]}
    twins = [{"concepts": ["su yüzeyi", "cıva yüzeyi"], "quote": "su boru içinde yükselir"},
             {"concepts": ["Su Dolu Kılcal Borular", "Cıva dolu kılcal boru"], "quote": "başka bir cümle burada"},
             {"concepts": ["adezyon", "kohezyon"], "quote": "tanecikler arasında çekim"}]
    assert M.merge(have, {"term_sets": [], "chains": [], "rules": [], "contrasts": twins})["contrasts"] == 1


def test_drop_repeats() -> None:
    """Başka sözle tekrar: yalnızca yeni öğe atılır; aynısı eski ya da kendinden ÖNCE gelen yeni öğe olmalı (grubun ilki
    kalır); türler arası (kural = ayrım) da; hata → hiçbir şey atılmaz."""
    from types import SimpleNamespace

    def rule(t: str) -> dict:
        return {"rule": t, "page": 1}

    def mat() -> dict:
        return {"term_sets": [], "chains": [],
                "rules": [rule("RFC standart değildir"), rule("Ağ alanına göre sınıflanır"),
                          rule("Numaralı belge kendiliğinden standart olmaz"), rule("Gecikme ile jitter farklıdır"),
                          rule("Jitter gecikmelerin oynamasıdır"), rule("Yeni bir kural")],
                "contrasts": [{"concepts": ["LAN", "WAN"], "difference": "kapsadığı alan", "page": 2}]}
    before = {"term_sets": 0, "chains": 0, "rules": 2, "contrasts": 0}
    reply = {"repeats": [{"item": "N1", "same_as": "E1"},   # eski kuralın tekrarı → atılır
                         {"item": "N3", "same_as": "N2"},   # önceki yeni öğenin tekrarı → atılır (N2 kalır)
                         {"item": "N4", "same_as": "N5"},   # SONRAKİ öğeye gönderme → geçersiz
                         {"item": "N5", "same_as": "E2"},   # ayrım, eski kuralın bilgisi → atılır
                         {"item": "E1", "same_as": "E2"},   # eski öğe atılamaz
                         {"item": "N9", "same_as": "E1"}]}  # olmayan öğe
    prompts = []
    orig = M.call
    try:
        M.call = lambda role, prompt, **kw: prompts.append(prompt) or SimpleNamespace(text=json.dumps(reply), model="m")
        m = mat()
        assert M._drop_repeats(m, before, "r") == {"rules": 2, "contrasts": 1}
        assert [r["rule"] for r in m["rules"]] == ["RFC standart değildir", "Ağ alanına göre sınıflanır",
                                                   "Gecikme ile jitter farklıdır", "Yeni bir kural"]
        assert m["contrasts"] == []
        assert "E2 (p.1) Rule: Ağ alanına göre" in prompts[0] and "N5 (p.2) Contrast: LAN / WAN: kapsadığı alan" in prompts[0]

        def broken(role, prompt, **kw):
            raise RuntimeError("kota")
        M.call = broken
        m = mat()
        assert M._drop_repeats(m, before, "r") == {} and len(m["rules"]) == 6
        assert M._drop_repeats(mat(), {"term_sets": 0, "chains": 0, "rules": 6, "contrasts": 1}, "r") == {}  # yeni yok
    finally:
        M.call = orig


def test_material_tables() -> None:
    """Model "Kavram | Tanım" tablosunu atlarsa (ders_1_sunum s.22) kümesi çıkmayan her tablo sayfası tek başına
    sorulur; yalnızca kümeleri alınır, terimlerinin yarısı zaten bir kümede olan eklenmez, kimlikler yeniden sıralanır."""
    import tempfile
    from pathlib import Path
    from types import SimpleNamespace

    table = {"id": "d:p030:1", "doc": "d", "page": 30,
             "text": "Kavram İşlev\nIETF Internet protokollerini geliştirir.\nRFC numaralı teknik belgedir.\n"
                     "ISO uluslararası standart kuruluşudur."}
    chunks = {**CHUNKS, table["id"]: table}
    focused = {"term_sets": [{"topic": "Kuruluşlar", "terms": [
        {"term": "IETF", "definition": "Internet protokollerini geliştiren topluluk",
         "quote": "IETF Internet protokollerini geliştirir", "page": 30},
        {"term": "RFC", "definition": "Numaralı teknik belge dizisi", "quote": "RFC numaralı teknik belgedir", "page": 30},
        {"term": "ISO", "definition": "Uluslararası standart kuruluşu", "quote": "ISO uluslararası standart kuruluşudur",
         "page": 30}]}]}
    calls = []

    def fake(role, prompt, **kw):
        calls.append(prompt)
        body = RAW if len(calls) == 1 else focused
        return SimpleNamespace(text=json.dumps(body), model="m")

    saved = M.call, M.DIR
    M.call, M.DIR = fake, Path(tempfile.mkdtemp())
    try:
        m = M.extract("d", "tr", chunks, refresh=True)
    finally:
        M.call, M.DIR = saved
    assert len(calls) == 2 and "[s.30]" in calls[1] and "[s.22]" not in calls[1]  # yalnızca kümesiz tablo sayfası
    assert m["table_pages"] == [30] and [s["id"] for s in m["term_sets"]] == ["t1", "t2"]
    assert [t["term"] for t in m["term_sets"][1]["terms"]] == ["IETF", "RFC", "ISO"]


def _expected_named(q: dict) -> str:
    defs = [re.sub(r"^[IV]+\.\s*", "", line).rstrip(".") for line in q["question"].split("\n")[1:-1]]
    by_def = {d.rstrip("."): t for t, d, *_ in TERMS}
    return ", ".join(by_def[d] for d in defs)


def test_matching() -> None:
    from src import difficulty as D
    m, _ = M.clean(RAW, DC)
    s = m["term_sets"][0]
    for variant in matching.VARIANTS:
        for seed in ("a", "b", "c"):
            it = matching.build(s, variant, CHUNKS, "vertex/gemini-3.8-flash", seed=seed)
            assert it and it["check"]["status"] == "passed_checks", (variant, it and it["check"])
            q = it["q"]
            assert q["pattern"] == "matching" and len(set(q["options"])) == 4 and q["option_notes"][q["answer_index"]] == ""
            assert all(q["option_notes"][i] for i in range(4) if i != q["answer_index"])
            if variant == "named":
                assert q["options"][q["answer_index"]] == _expected_named(q)
                assert sum("Gecikme" in o for o in q["options"]) == 2  # dış kavram iki şıkta (çelişki)
            else:
                lines = q["question"].split("\n")
                terms = [re.sub(r"^[IV]+\.\s*", "", x) for x in lines if re.match(r"^[IV]+\. ", x)]
                defs = [re.sub(r"^[a-e]\.\s*", "", x).rstrip(".") for x in lines if re.match(r"^[a-e]\. ", x)]
                by_term = {t: d for t, d, *_ in TERMS}
                want = ", ".join(f"{matching.NUMS[k]}-{matching.LETTERS[defs.index(by_term[t])]}" for k, t in enumerate(terms))
                assert q["options"][q["answer_index"]] == want, (q["options"], want)
            # eşleştirme bileşik sayılmaz (tek cevap: tam eşleşme), yapı tavanı zora izin verir
            assert not D.compound(q) and D.cap(q, D.features(q, it["check"]))[0] == "hard"
    # 2×2 düzen kurnazlığa kapalı: her yuvada doğru terim şıkların en çok yarısında; şıklar eşit uzaklıkta
    opts = matching.design(5, ("swap", 0, 1), ("out", 3))
    assert matching.cue_free(opts, 0) and len({tuple(o) for o in opts}) == 4
    assert not matching.cue_free([[0, 1, 2], [1, 0, 2], [0, 2, 1], [2, 1, 0]], 0)  # tek değişimler: anahtar ortada
    # 3 terimli küme yalnızca dış kavramla kurulur ("sözdizimi / anlam / zamanlama" gibi en iyi kümeler 3 terimli)
    three = {"topic": "x", "terms": s["terms"][:3], "outside_terms": s["outside_terms"]}
    assert matching.build({"terms": s["terms"][:3]}, "named", CHUNKS, "m", seed="x") is None
    assert matching.build(three, "terms", CHUNKS, "m", seed="x") is None
    it = matching.build(three, "named", CHUNKS, "m", seed="x")
    assert it and it["check"]["status"] == "passed_checks" and sum("Gecikme" in o for o in it["q"]["options"]) == 2


def test_matching_cases() -> None:
    """Örnek durumlu eşleştirme: kökte tanım yerine her kavram için yeni durum; kendi teriminin adını taşıyan durum atılır,
    durumu olmayan terim soruya girmez; şıklar ve anahtar "named" gibi."""
    from types import SimpleNamespace
    m, _ = M.clean(RAW, DC)
    s = m["term_sets"][0]
    cases = {"Devre anahtarlama": "Bir telefon görüşmesi boyunca hat sessiz kalsa da başka bir akış o hattı kullanamıyor.",
             "Paket anahtarlama": "Farklı akışlardan gelen parçalar aynı çıkışı sırayla kullanıyor ve hat hiç boş beklemiyor.",
             "Tampon": "Çıkış hattı meşgulken gelen üç parça cihazda saklanıyor ve hat boşalınca sırayla gönderiliyor.",
             "Kuyruk": "Bir kuyruk oluşuyor: veri birimleri gönderilmek için geliş sırasına göre dizilmiş bekliyor.",  # adı var
             "Yoğunluk": "Bir saniyede gelen talepler hattın taşıyabileceğinden fazla oluyor ve paketler sıra bekliyor."}
    seen = {}

    def write(sets: list[dict], given: list[tuple[str, str]]) -> dict:
        def fake(role, prompt, **kw):
            seen.update(role=role, prompt=prompt)
            body = {"sets": [{"set": "S1", "cases": [{"term": t, "case": c} for t, c in given]}]}
            return SimpleNamespace(text=json.dumps(body), model="vertex/gemini-4-argon")

        import src.llm.router as router
        orig, router.call = router.call, fake
        try:
            return matching.write_cases(sets, "tr", CHUNKS)
        finally:
            router.call = orig

    got = write([s], list(cases.items()))
    assert seen["role"] == "generate_hard" and "### S1" in seen["prompt"] and "easily confused with: Kuyruk" in seen["prompt"]
    from src.textnorm import normalize_for_match as norm
    assert set(got["t1"]) == {norm(t) for t in cases} - {norm("Kuyruk")}  # kendi adını taşıyan durum atıldı
    # notun o kavram satırının ayırt edici sözcüğü (Tampon: "tutan bellek") istemde yasak, taşıyan durum atılır
    assert "avoid the words: tutan, bellektir" in seen["prompt"]
    echo = write([s], [("Tampon", "Hat meşgulken gelen paketler cihazın belleğinde bir süre tutulup sonra gönderiliyor.")])
    assert echo["t1"] == {}
    it = matching.build(s, "cases", CHUNKS, "m", seed="c", cases=got["t1"])
    assert it and it["check"]["status"] == "passed_checks" and it["matching_variant"] == "cases"
    q = it["q"]
    assert "Kuyruk" not in q["question"] and "kuyruk" not in " ".join(q["options"]).lower()  # durumu olmayan terim yok
    by_case = {c.rstrip("."): t for t, c in cases.items()}
    lines = [re.sub(r"^[IV]+\.\s*", "", x).rstrip(".") for x in q["question"].split("\n")[1:-1]]
    assert q["options"][q["answer_index"]] == ", ".join(by_case[x] for x in lines)
    # dış kavram yok (iki cevaplılık: "Kapasite" = "Nominal hız"), 4 kavram → kuralla zor
    assert q["bloom_level"] == "apply" and "Gecikme" not in " ".join(q["options"]) and it["rule_hard"]
    # zorluk kararı: kural (cetvel ne derse desin); şık testi şıklardan çözdüyse kural uygulanmaz; öğrenci verisi önce
    from src import difficulty as D
    item = {**it, "id": it["id"]}
    # 2026-11-23: kuralla zor kapalı (düzey tanımı: zincirleme kural); düzenek açılınca eski davranış
    assert not D.RULE_HARD and D.effective(item, effort={"think": 300})["source"] == "cetvel"
    D.RULE_HARD = True
    try:
        assert D.effective(item, effort={"think": 300})["level"] == "hard" and D.effective(item)["source"] == "kural"
        assert D.effective(item, effort={"think": 300}, cue={"cue": True})["source"] == "cetvel"
    finally:
        D.RULE_HARD = False
    assert D.effective(item, real={"n": 30, "level": "medium", "p": 0.6})["level"] == "medium"
    # Üç kavram: dört durum, ortadaki kavram iki kez; dış kavram yine yok. Ortadaki kavramın ikinci durumu yoksa
    # kurulmaz.
    three = {"topic": "x", "id": "t9", "terms": s["terms"][:3], "outside_terms": s["outside_terms"]}
    assert matching.build(three, "cases", CHUNKS, "m", seed="c", cases=got["t1"]) is None
    mid = three["terms"][matching._center(three["terms"])]["term"]
    second = {"Devre anahtarlama": "İki şube arasındaki hat, görüşme bitene kadar başka hiçbir akışa verilmiyor.",
              "Paket anahtarlama": "Üç bilgisayarın parçaları aynı hattı sırayla kullanıyor; hat hiç boş beklemiyor.",
              "Tampon": "Yoğun saatte gelen parçalar cihazda saklanıyor, hat boşalınca sırayla gönderiliyor."}[mid]
    tri = write([three], [(t["term"], cases[t["term"]]) for t in three["terms"]] + [(mid, second)])
    assert seen["prompt"].count("(write TWO different situations):") == 1 and len(tri["t9"][norm(mid)]) == 2
    it = matching.build(three, "cases", CHUNKS, "m", seed="c", cases=tri["t9"])
    assert it and it["check"]["status"] == "passed_checks" and it["rule_hard"]
    q = it["q"]
    lines = [re.sub(r"^[IV]+\.\s*", "", x).rstrip(".") for x in q["question"].split("\n")[1:-1]]
    by_case = {**{c.rstrip("."): t for t, c in cases.items()}, second.rstrip("."): mid}
    assert len(lines) == 4 and "Bir kavram birden fazla durumu açıklayabilir" in q["question"]
    assert q["options"][q["answer_index"]] == ", ".join(by_case[x] for x in lines)
    # her şıkta aynı kavramlar aynı sayıda (sayarak bulunmaz), ortadaki iki kez
    assert len({tuple(sorted(o.split(", "))) for o in q["options"]}) == 1 and q["options"][0].count(mid) == 2
    opts = matching.design(3, ("swap", 0, 1), ("swap", 2, 3), key=[0, 1, 2, 0])
    assert matching.cue_free(opts, 0)


def test_plan() -> None:
    m, _ = M.clean(RAW, DC)
    m["model"] = "vertex/gemini-3.8-flash"
    sources = {"Anahtarlama": [{"doc": "d", "page": 22, "chunk": "d:p022:1"}],
               "Gecikme": [{"doc": "d", "page": 23, "chunk": "d:p023:1"}]}
    assert H.cap(10) == 2 and H.cap(3) == 1 and H.cap(5) == 1
    slots = H.plan({"d": m}, sources, ask=20, n_exam=10, seed="r1")
    kinds = {s["type"] for s in slots}
    # malzemesi olan çeşitler: eşleştirme + birden çok tanım (küme), zincir + ters çıkarım (zincir), kural uygulama +
    # çıkarım sınırı + ters çıkarım (kural), ayırt etme (ayrım). Tek kavram kümesi eşleştirmeye gitti: hikâye aynı kümeyi
    # kullanmaz
    assert kinds == set(H.ORDER) - {"story"}, kinds
    assert all(sum(s["type"] == t for s in slots) <= 2 * H.cap(10) for t in H.ORDER)
    assert len({s["mid"] for s in slots}) == len(slots)  # aynı yuva iki kez yok
    assert all(s["topic"] in sources for s in slots)
    # havuzda kullanılmış malzeme sona kalır: ilk eşleştirme yuvası başka malzemeyle gelmez (tek küme) ama sırası geriler
    used = {s["mid"] for s in slots if s["type"] == "matching"}
    again = H.plan({"d": m}, sources, ask=6, n_exam=10, used=used, seed="r1")
    assert all(s["type"] != "matching" for s in again)  # 6 yuva kullanılmamış malzemeyle doldu
    assert "discrimination" not in H.ORDER  # zor planda yok
    # bu sınavda kullanılmış yuva (havuzdan gelen eşleştirmenin kümesi, ilk turun yuvaları) hiçbir aşamada alınmaz
    assert all(s["type"] != "matching" for s in H.plan({"d": m}, sources, ask=20, n_exam=10, seed="r1", banned=used))
    # sınavın konularından uzak malzeme aday olmaz
    far = H.plan({"d": m}, {"Uzak": [{"doc": "d", "page": 60, "chunk": "x"}]}, ask=10, n_exam=10)
    assert far == []
    # malzeme metni: alıntı + sayfa; zincir halkaları sırayla; ardından bağlanacak bilgiler; bağlam onların sayfalarını
    # da alır
    text, anchors = H.material_text("chain", m["chains"][0], m)
    assert text.startswith("Chain") and "[s.22] «tampon dolarsa kayıp oluşabilir»" in text
    assert anchors[:3] == m["chains"][0]["steps"] and 3 < len(anchors) <= 3 + H.LINKS
    assert "Statements to LINK" in text and "- Kuyruk: " in text and text.count("«Tampon bekleyen paketleri") == 1
    links = H._links(m, [m["rules"][0]], "Jitter gecikmenin değişimidir; paketten pakete değişen gecikme")
    assert all(x["quote"] != m["rules"][0]["quote"] for x in links)
    # Malzeme yetmezse aynı malzeme aynı çeşitte ikinci kez, sıradaki bağlı bilgilerle; eşleştirme ikinci kez kurulmaz;
    # ikinci kullanıma bağlı bilgi kalmazsa yuva kurulmaz
    big = H.plan({"d": m}, sources, ask=20, n_exam=10, seed="r1")
    again = [s for s in big if s["mid"].endswith(":2")]
    assert again and all(s["link_skip"] == H.LINKS and s["type"] != "matching" for s in again)
    first = anchors[3:]
    text2, refs2 = H.material_text("chain", m["chains"][0], m, skip=H.LINKS)
    assert (text2 == "" and refs2 == []) or (refs2[:3] == m["chains"][0]["steps"] and not any(x in refs2 for x in first))
    assert H.type_of({"pattern": "own_question"}, "abc") == "own:abc" and H.type_of({"compute": "x"}) == "hesap"
    assert H.type_of({"pattern": "combo_list"}) == "combo"


STORY = {  # kavram → hikâyenin o kavramı anlatan bölümü (kavram adı, kökü ve notun ayırt edici sözcükleri yok)
    "Devre anahtarlama": "Ayşe iki şehir arasında bir görüşme başlatınca hattın tamamı ona veriliyor; sustuğu "
                         "dakikalarda bile o hat başka hiç kimseye açılmıyor ve boşta bekliyor.",
    "Paket anahtarlama": "Akşam aynı hat üç ailenin mesajlarını taşıyor; her mesaj küçük parçalara bölünüyor ve "
                         "parçalar sırası gelince hattı kullanıyor, hat hiç boş kalmıyor.",
    "Tampon": "Hat doluyken gelen parçalar santraldeki bir saklama alanında biraz duruyor, hat boşalınca oradan "
              "alınıp yollanıyor ve hiçbiri kaybolmuyor.",
    "Kuyruk": "Santralde bekleyen parçalar geliş sırasıyla diziliyor; önce gelen önce yollanıyor, sonra gelen "
              "dizinin sonuna ekleniyor ve sırasını bekliyor.",
    "Yoğunluk": "Bayram sabahı herkes hep birlikte mesaj atınca istenen iletim hattın taşıyabileceğini aşıyor, "
                "mesajlar gecikiyor ve sistem yavaşlıyor.",
}


def _write_stories(sets: list[dict], by_term: dict[str, str]) -> tuple[dict, str]:
    """write_stories, sahte model yanıtıyla: istemdeki "Order:" satırına göre bölümleri verir."""
    from types import SimpleNamespace
    seen = {}

    def fake(role, prompt, **kw):
        seen.update(role=role, prompt=prompt)
        out = []
        for k, block in enumerate(prompt.split("### S")[1:]):
            order = [x.split("→")[1].strip() for x in block.split("Order: ")[1].split("\n")[0].split(";")]
            out.append({"set": f"S{k + 1}", "passages": [f"{i + 1}. {by_term[t]}" for i, t in enumerate(order)]})
        return SimpleNamespace(text=json.dumps({"sets": out}, ensure_ascii=False), model="vertex/gemini-4-argon")

    import src.llm.router as router
    orig, router.call = router.call, fake
    try:
        return matching.write_stories(sets, "tr", CHUNKS, seed="r1"), seen.get("prompt", "")
    finally:
        router.call = orig


def test_story() -> None:
    """Hikâyeli eşleştirme: kümenin en çok karışan üç kavramı, çalışma mantıkları bir hikâyenin 1-2-3 numaralı
    bölümlerinde; şık bölüm → kavram eşleştirmesi. Kavram adı ya da notun ayırt edici sözcüğü geçen bölüm hikâyeyi
    düşürür. Kuralla zor; şık testi çözerse kural uygulanmaz."""
    from src import difficulty as D
    m, _ = M.clean(RAW, DC)
    s = m["term_sets"][0]
    stories, prompt = _write_stories([s], STORY)
    story = stories[s["id"]]
    assert "### S1" in prompt and "Order: passage 1 → " in prompt and "avoid the words: iletişim, kaynak, ayrılır" in prompt
    picked = [t["term"] for t in story["terms"]]
    assert len(set(picked)) == 3 and story["passages"][0] == STORY[picked[0]] and story["model"] == "vertex/gemini-4-argon"
    assert {"Devre anahtarlama", "Paket anahtarlama"} <= set(picked)  # notun "karışır" dediği çift üçlüde
    # bölümde kümenin bir kavramının adı (ya da notun o kavrama özgü sözcüğü) geçerse hikâye atılır
    named = {**STORY, picked[1]: STORY[picked[1]] + " Buna paket anahtarlama da denir."}
    assert _write_stories([s], named)[0] == {}
    echo = {**STORY, "Tampon": "Hat doluyken gelen parçaları tutan bellek onları biraz bekletip sonra gönderiyor ve "
                               "hiçbiri kaybolmuyor, hepsi sırayla çıkıyor."}
    if "Tampon" in picked:
        assert _write_stories([s], echo)[0] == {}
    it = matching.build_story(s, story, CHUNKS)
    assert it and it["check"]["status"] == "passed_checks" and it["rule_hard"] and it["model"] == "vertex/gemini-4-argon"
    q = it["q"]
    assert q["pattern"] == "story" and len(set(q["options"])) == 4 and q["option_notes"][q["answer_index"]] == ""
    assert q["options"][q["answer_index"]] == ", ".join(f"{k + 1} - {t}" for k, t in enumerate(picked))
    assert all(sorted(re.sub(r"\d - ", "", x) for x in o.split(", ")) == sorted(picked) for o in q["options"])
    assert "\n\n1. " in q["question"] and "\n\n3. " in q["question"]  # bölümler ayrı paragraf (arayüz)
    # zorluk: kural; şık testi şıklardan çözdüyse kural uygulanmaz; bileşik değil
    assert D.effective(it, effort={"think": 300})["source"] == "cetvel"
    D.RULE_HARD = True
    try:
        assert D.effective(it, effort={"think": 300}) == {**D.effective(it), "level": "hard", "source": "kural"}
        assert D.effective(it, effort={"think": 300}, cue={"cue": True})["source"] == "cetvel"
    finally:
        D.RULE_HARD = False
    assert not D.compound(q)
    # şık düzeni: her bölümün doğrusu şıkların en çok yarısında, şıklar eşit uzaklıkta
    idx = matching._swap_design(story["terms"])
    assert idx and matching.cue_free(idx, 0) and all(sorted(o) == [0, 1, 2] for o in idx)


def test_cloze() -> None:
    """Boşluk doldurma: üç kavramın tanımı, her tanımın sonunda boşluk; şık boşluklara sırasıyla gelecek kavramlar. Kodla
    (LLM yok); tanım başka bir kavramın adını taşırsa kurulmaz; kökte "metin" denmez (kod kontrolü nota gönderme
    sayardı). Orta istekte sınav başına en çok cap(n)."""
    from src import difficulty as D
    from src import request as R
    m, _ = M.clean(RAW, DC)
    s = m["term_sets"][0]
    assert matching._defined("Bekleyen paketleri tutan fiziksel saklama alanıdır.") == "Bekleyen paketleri tutan fiziksel saklama alanı"
    assert matching._defined("Kaynağın baştan ayrıldığı yöntem.") == "Kaynağın baştan ayrıldığı yöntem"
    assert matching._defined("Bir standart değildir.") is None
    it = matching.build_cloze(s, CHUNKS, "m", seed="x")
    assert it and it["check"]["status"] == "passed_checks" and it["requested_difficulty"] == "medium"
    q = it["q"]
    assert q["pattern"] == "cloze" and q["difficulty"] == "medium" and len(set(q["options"])) == 4
    assert all(f"({n}) …… olarak adlandırılır." in q["question"] for n in ("I", "II", "III"))
    from src.verification.checks import _CONTEXT_REF
    assert not _CONTEXT_REF.search(q["question"])  # "metinde" yok: kod kontrolü nota gönderme sayardı
    by_def = {matching._defined(t["definition"]): t["term"] for t in s["terms"]}
    blanks = re.findall(r"([^.]+?) \([IV]+\) ……", q["question"].split("\n\n")[1])
    assert q["options"][q["answer_index"]] == ", ".join(by_def[d.strip()] for d in blanks)
    assert not D.compound(q) and D.effective({**it, "id": "c"}, effort={"think": 300})["level"] == "medium"
    # bir tanım kümenin başka bir kavramını adıyla anarsa (cevabı verir) kurulmaz
    leak = {**s, "terms": [{**t, "definition": t["definition"].rstrip(".") + ", paket anahtarlamanın tersi."}
                           if t["term"] == "Devre anahtarlama" else t for t in s["terms"]]}
    assert matching.build_cloze(leak, CHUNKS, "m", seed="x") is None  # Devre ile Paket her zaman üçlüde (karışan çift)
    # orta istekte sınav başına en çok cap(n) küme; zor istekte yok; haritası olmayan notta yok
    req = {"id": "r", "params": {"difficulty": "medium", "kinds": ["multiple_choice"], "docs": ["d"], "language": "tr",
                                 "n": 10}, "sources": {"Anahtarlama": [{"doc": "d", "page": 22, "chunk": "d:p022:1"}]},
           "missing": {"Anahtarlama": 4}}
    orig = M.load
    M.load = lambda doc, lang="tr": {**m, "model": "m"} if doc == "d" else None
    try:
        assert [c["item"]["id"] for c in R._cloze_plan(req)] == [s["id"]]
        assert R._cloze_plan({**req, "params": {**req["params"], "difficulty": "hard"}}) == []
        assert R._cloze_plan({**req, "params": {**req["params"], "docs": ["yok"]}}) == []
        assert R._cloze_plan({**req, "missing": {"Anahtarlama": 0}}) == []  # sınav havuzdan doldu: kurulmaz
    finally:
        M.load = orig


def test_set_once() -> None:
    """Bir kavram kümesi sınavda bir kez: aynı kümenin eşleştirmesi ve hikâyesi aynı ayrımı iki kez sorardı. Plan iki
    çeşidi farklı kümelere verir; havuzdan seçimde aynı kümenin ikincisi girmez."""
    from src import request as R
    m, _ = M.clean(RAW, DC)
    s = m["term_sets"][0]
    two = {**m, "term_sets": [s, {**s, "id": "t2"}]}
    sources = {"Anahtarlama": [{"doc": "d", "page": 22, "chunk": "d:p022:1"}]}
    slots = H.plan({"d": two}, sources, ask=20, n_exam=10, seed="r1", types=["matching", "story"])
    sets = [H.set_key(x["mid"]) for x in slots]
    assert sorted(x["type"] for x in slots) == ["matching", "story"] and len(set(sets)) == 2
    # havuzdan gelen eşleştirmenin kümesi (banned'da küme kimliği) hikâyeye de gitmez
    again = H.plan({"d": two}, sources, ask=20, n_exam=10, seed="r1", types=["story"], banned={"d:t1"})
    assert [H.set_key(x["mid"]) for x in again] == ["d:t2"]
    assert H.set_key("d:t1:story") == H.set_key("d:t1:matching") == H.set_key("d:t1") == "d:t1"
    assert H.set_key("d:r1:rule_application:2") == "d:r1:rule_application:2"
    q = {"type": "multiple_choice", "options": ["a", "b", "c", "d"], "answer_index": 0}
    ctx = {"items": {"m1": {"q": {**q, "pattern": "matching"}, "material": "d:t1:matching"},
                     "s1": {"q": {**q, "pattern": "story"}, "material": "d:t1:story"},
                     "s2": {"q": {**q, "pattern": "story"}, "material": "d:t2:story"}},
           "premise_left": 3, "type_cap": 2}
    assert R._varied(["m1", "s1", "s2"], ctx, level="hard") == ["m1", "s2"]


def test_links() -> None:
    """Bağlanacak bilgiler: kısaltmalar sayılır, malzemenin bilgisini tekrarlayan alınmaz, ilk kullanımda en iyinin
    LINK_REL katından zayıfı alınmaz; ikinci kullanım (again) ilkinin bağlantılarını atlar, sıradakileri alır."""
    rule = {"id": "r1", "rule": "Bir ağın LAN, MAN veya WAN sınıfı yerleşkelerin coğrafi kapsamına göre belirlenir",
            "kind": "classification", "trap": "Sınıfı hıza göre belirlemek", "page": 21,
            "quote": "Ağ sınıfı coğrafi kapsama göre belirlenir"}
    terms = [("WAN", "Farklı şehirlerdeki yerleşkeleri birleştiren geniş coğrafi altyapı", "WAN: şehirler arası"),
             ("MAN", "Bir kentin içindeki yerleşkeleri birleştiren coğrafi altyapı", "MAN: şehir içi yerleşkeler"),
             # kuralın alıntısını tekrarlıyor: bağlantı olmaz
             ("Ağ sınıfı", "Coğrafi kapsamın belirlediği yerleşke türü", "Ağ sınıfı coğrafi kapsama göre belirlenir."),
             # malzemeyle tek ortak sözcüğü var ("sınıf"): en iyinin yarısından zayıf
             ("ASCII", "Karakterleri sayılarla eşleyen tablo; harf sınıfı tutar", "ASCII karakter tablosu")]
    m = {"rules": [rule], "chains": [], "contrasts": [], "term_sets": [{"id": "t1", "terms": [
        {"term": t, "definition": d, "quote": q, "page": 21} for t, d, q in terms]}]}
    assert {"lan", "man", "wan"} <= H._tokens(rule["rule"])  # 4 harften kısa kısaltmalar da sayılır
    assert H._same_fact(rule["quote"], terms[2][2]) and not H._same_fact(rule["quote"], terms[0][2])
    assert sorted(s["term"] for s in H._links(m, [rule], rule["rule"])) == ["MAN", "WAN"]
    assert [s["term"] for s in H._links(m, [rule], rule["rule"], again=True)] == ["ASCII"]
    text, anchors = H.material_text("rule", rule, m)
    assert "- WAN: " in text and "- ASCII: " not in text and len(anchors) == 3
    text2, _ = H.material_text("rule", rule, m, skip=H.LINKS)
    assert "- ASCII: " in text2 and "- WAN: " not in text2


def test_generate_typed() -> None:
    from types import SimpleNamespace

    from src.generation import generate as G
    m, _ = M.clean(RAW, DC)
    unit = {"title": "Yoğunluk", "chunks": [CHUNKS["d:p022:1"]], "text": "[s.22] " + CHUNKS["d:p022:1"]["text"],
            "pages": [22]}
    text, _ = H.material_text("chain", m["chains"][0], m)
    slot = {"type": "causal_chain", "mid": "d:c1:causal_chain", "unit": unit, "material_text": text}
    seen = {}
    out = {"units": [{"unit": "U1", "questions": [{
        "question": "Bir anahtarlayıcının çıkışına aynı anda çok sayıda paket gelirse sonunda ne olur?",
        "type": "multiple_choice", "options": ["Kayıp oluşabilir", "Gecikme azalır", "Hiçbir şey değişmez",
                                                "Kapasite artar"], "answer_index": 0, "answer": "Kayıp oluşabilir",
        "evidence_quote": "tampon dolarsa kayıp oluşabilir",
        "evidence_quotes": ["tampon dolarsa kayıp oluşabilir", "Tampon bekleyen paketleri tutan bellektir"],
        "pattern": "causal_chain", "difficulty": "hard", "bloom_level": "apply"}]}]}

    def fake(role, prompt, **kw):
        seen.update(role=role, prompt=prompt)
        return SimpleNamespace(text=json.dumps(out), model="vertex/gemini-4-argon")

    orig, G.call = G.call, fake
    try:
        items = G.generate_typed([slot], "tr")
    finally:
        G.call = orig
    p = seen["prompt"]
    assert seen["role"] == "generate_hard" and "type causal_chain" in p and '"causal_chain": the material is a chain' in p
    assert "«tampon dolarsa kayıp oluşabilir»" in p and G.PLAIN_FALSE in p and "Generate at most 1 (per unit)" in p
    assert G.HARD_MECHANISMS in p  # kart 8: zor düzenekler tipli istemde de
    # 2026-11-23: düz yazının istediği alanlar JSON şablonunda da (Pro yalnız şablonu izliyordu, çözüm yazmıyordu)
    assert G.HARD_FIELDS in p and p.count('"solution": ["step", "step", "step", "step"]') == 1
    assert len(items) == 1 and items[0]["material"] == "d:c1:causal_chain" and items[0]["slot_type"] == "causal_chain"
    assert items[0]["requested_difficulty"] == "hard" and items[0]["check"]["status"] == "passed_checks"


def test_own_questions() -> None:
    assert OQ.question_pages("d", CHUNKS) == [40]
    qa = {40, 41}
    x = {"page": 40, "number": "04", "question": "Paket gecikmeleri A akışında 50, 50 ms; B akışında 20, 80 ms'dir. Bu iki "
         "akış için hangi ifade doğrudur?",
         "options": ["Ortalamalar farklıdır.", "Ortalamalar eşittir; B'nin gecikme değişimi daha yüksektir.",
                     "A'nın değişimi daha yüksektir.", "İkisinde de değişim yoktur.", "B'nin ortalaması A'nın iki katıdır."],
         "answer_letter": "B", "answer_stated": True, "answer_page": 41,
         "explanation": "Her iki akışın ortalama gecikmesi 50 ms'dir.",
         "support_quote": "Jitter gecikmenin paketten pakete değişmesidir", "support_page": 23, "least_plausible": "E"}
    it = OQ.item_of(x, DC, qa)
    q = it["q"]
    assert it["model"] == "belge" and q["pattern"] == "own_question" and len(q["options"]) == 4
    assert q["options"][q["answer_index"]].startswith("Ortalamalar eşittir") and "katıdır" not in " ".join(q["options"])
    assert it["own"]["answer_stated"] and len(it["own"]["original_options"]) == 5
    assert it["verification"]["label"] == "verified"  # hocanın yazılı anahtarı: doğrulayıcıya gitmez
    assert it["chunk_ids"] == ["d:p022:1", "d:p023:1"] and 40 not in it["pages"]  # bağlam ders sayfalarından
    assert it["check"]["status"] == "passed_checks", it["check"]
    # yazılı cevap cevap sayfasında yoksa (yalnızca açıklama) yazılı sayılmaz; yine de doğrulayıcıya gitmez (kullanıcı)
    weak = OQ.item_of(dict(x, answer_letter="C", answer_stated=True), DC, qa)
    assert not weak["own"]["answer_stated"] and weak["verification"]["label"] == "verified"
    assert "açıklamasından" in weak["verification"]["why"]
    # düzeyi en çok orta (cetvel zor dese de): "kolay ve ortaya aktarırız"
    from src import difficulty as D
    assert D.cap(q, D.features(q, it["check"]))[0] == "medium"
    # metinde olmayan soru ya da şık (model uydurmuş / düzeltmiş) alınmaz; anahtar çıkarılamaz
    assert OQ.item_of(dict(x, question="Notta olmayan bambaşka bir soru metni burada yazıyor?"), DC, qa) is None
    assert OQ.item_of(dict(x, options=x["options"][:4] + ["Uydurma şık"]), DC, qa) is None
    assert OQ._drop(x["options"], 1, "B") != 1 and OQ._drop(x["options"], 1, "E") == 4


def test_flow_type_cap() -> None:
    """Zor istekte bir çeşit en çok cap(n): aynı kalıptan üçüncü zor soru son çareye (over) kalır; başka soru yoksa
    sınav yine dolar."""
    import copy
    import tempfile
    from pathlib import Path

    from src import difficulty as D
    from src import request as R
    from src import review_store as rs
    from src import simulate as S
    from src.generation import generate as G
    from src.verification import verify as V

    def item(text: str, pattern: str) -> dict:
        return {"unit": "T1", "model": "m", "chunk_ids": ["d:p022:1"], "doc": "d",
                "q": {"question": text, "type": "multiple_choice", "options": list("abcd"), "answer_index": 0,
                      "difficulty": "hard", "pattern": pattern},
                "check": {"status": "passed_checks", "rejected": [], "evidence_page": 22}}

    texts = ["Zor: kapasite aşılınca tampon neden dolar", "Zor: kuyruk uzayınca gecikme nasıl değişir",
             "Zor: devre ayrılınca boş kapasite neden kullanılamaz", "Zor: jitter ortalamadan neden ayrılır",
             "Zor: paket kaybı hangi koşulda başlar"]
    saved = (R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks, G.generate_request, V.verify_item, S.run_effort,
             S.run_cue, S.run, D.apply, R.combo_items, R.TYPED_HARD)
    tmp = Path(tempfile.mkdtemp())
    R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks = tmp, tmp, lambda: {}, lambda: CHUNKS
    R.TYPED_HARD = False  # v3 yolu: malzeme haritası çıkarılmasın (API)
    V.verify_item = lambda it, chunks, light=False, **kw: {"label": "verified"}
    S.run_effort = S.run_cue = S.run = lambda *a, **k: []
    D.apply = lambda items: [it["q"].update(difficulty="hard") or it for it in items]
    R.combo_items = lambda req, plan, chunks: []
    try:
        # çeşit sınırını aşan zor soru ortadan önce girer (çeşitlilik zor oranını düşürmesin)
        G.generate_request = lambda spec, *a, **k: [item(texts[0], "reverse_inference"), item(texts[1], "reverse_inference"),
                                                    item("Orta: jitter neyi ölçer", "inference_limit")]
        D.apply = lambda items: [it["q"].update(difficulty="medium" if it["q"]["question"].startswith("Orta")
                                                else "hard") or it for it in items]
        req = {"id": "t-cap-first", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": "hard",
                                               "kinds": ["multiple_choice"], "n": 2, "language": "tr"},
               "sources": {"T1": [{"doc": "d", "page": 22, "chunk": "d:p022:1"}]}, "pool_ids": [],
               "missing": {"T1": 2}, "new_ids": [], "status": "generating", "progress": ""}
        R.save(req)
        R.ROUND2_S = 0
        R.run(req["id"])
        req = R.load(req["id"])
        lines = [json.loads(x) for x in (tmp / "istek_tr.jsonl").read_text(encoding="utf-8").splitlines()]
        text = {rs.question_id(x): x["q"]["question"] for x in lines}
        assert sorted(text[i] for i in req["new_ids"]) == sorted(texts[:2]) and "orta" not in req["progress"]
        D.apply = lambda items: [it["q"].update(difficulty="hard") or it for it in items]
        for pats, want in ((["reverse_inference"] * 3 + ["causal_chain", "matching"], 2),
                           (["reverse_inference"] * 5, 5)):
            G.generate_request = lambda spec, *a, pats=pats, **k: [item(t, p) for t, p in zip(texts, pats)]
            req = {"id": f"t-cap-{want}", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": "hard",
                                                     "kinds": ["multiple_choice"], "n": 5, "language": "tr"},
                   "sources": {"T1": [{"doc": "d", "page": 22, "chunk": "d:p022:1"}]}, "pool_ids": [],
                   "missing": {"T1": 5}, "new_ids": [], "status": "generating", "progress": ""}
            R.save(req)
            R.ROUND2_S = 0
            R.run(req["id"])
            req = R.load(req["id"])
            lines = [json.loads(x) for x in (tmp / "istek_tr.jsonl").read_text(encoding="utf-8").splitlines()]
            pat = {rs.question_id(x): x["q"]["pattern"] for x in lines}
            got = [pat[i] for i in req["new_ids"]]
            # 5 soruluk sınavda çeşit sınırı 1: ters çıkarımdan biri sınır içinde, kalanı son çare
            assert len(got) == 5 and got.count("reverse_inference") == 5 - (len(set(pats)) - 1), got
    finally:
        (R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks, G.generate_request, V.verify_item, S.run_effort, S.run_cue,
         S.run, D.apply, R.combo_items, R.TYPED_HARD) = saved
        R.ROUND2_S = 240


def test_flow_open_miss() -> None:
    """Cetvelin notlu dikkatli çözümü anahtarı bulamayan soru sınava girmez, incelemeye kalır ve onarıma gitmez."""
    import tempfile
    from pathlib import Path

    from src import difficulty as D
    from src import request as R
    from src import review_store as rs
    from src import simulate as S
    from src.generation import generate as G
    from src.verification import verify as V

    def item(text: str) -> dict:
        return {"unit": "T1", "model": "m", "chunk_ids": ["d:p022:1"], "doc": "d",
                "q": {"question": text, "type": "multiple_choice", "options": list("abcd"), "answer_index": 0,
                      "difficulty": "hard", "pattern": "reverse_inference"},
                "check": {"status": "passed_checks", "rejected": [], "evidence_page": 22}}

    bad = "Zor: veri gönderirken karşıdan hiç veri alamayan uç hangi modda çalışır"
    repairs = []
    saved = (R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks, G.generate_request, G.repair_request, V.verify_item,
             S.run_effort, S.run_cue, S.run, D.apply, R.combo_items, R.TYPED_HARD)
    tmp = Path(tempfile.mkdtemp())
    R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks = tmp, tmp, lambda: {}, lambda: CHUNKS
    R.TYPED_HARD = False  # v3 yolu: malzeme haritası çıkarılmasın (API)
    G.generate_request = lambda spec, *a, **k: [item(bad), item("Zor: kapasite aşılınca tampon neden dolar")]
    G.repair_request = lambda *a, **k: repairs.append(1) or []
    V.verify_item = lambda it, chunks, light=False, **kw: {"label": "verified",
                                                           "option_verdicts": {"A": "correct", "B": "incorrect"}}
    S.run_effort = lambda items, *a, **k: [{"id": items[0]["id"], "think": 900, "ok": False, "think_open": 1400,
                                            "ok_open": items[0]["q"]["question"] != bad}]
    S.run_cue = S.run = lambda *a, **k: []
    D.apply = lambda items: [it["q"].update(difficulty="hard") or it for it in items]
    R.combo_items = lambda req, plan, chunks: []
    try:
        req = {"id": "t-open-miss", "params": {"docs": ["d"], "topics": ["T1"], "difficulty": "hard",
                                               "kinds": ["multiple_choice"], "n": 1, "language": "tr"},
               "sources": {"T1": [{"doc": "d", "page": 22, "chunk": "d:p022:1"}]}, "pool_ids": [],
               "missing": {"T1": 1}, "new_ids": [], "status": "generating", "progress": ""}
        R.save(req)
        R.ROUND2_S = 0
        R.run(req["id"])
        req = R.load(req["id"])
        lines = {rs.question_id(x): x for x in
                 (json.loads(y) for y in (tmp / "istek_tr.jsonl").read_text(encoding="utf-8").splitlines())}
        flagged = next(x for x in lines.values() if x["q"]["question"] == bad)
        assert flagged["verification"]["label"] == "needs_review" and flagged["verification"]["open_miss"]
        assert [lines[i]["q"]["question"] for i in req["new_ids"]] == ["Zor: kapasite aşılınca tampon neden dolar"]
        assert not repairs and not R.repairable(flagged)
    finally:
        (R.QDIR, R.REQ_DIR, R.all_items, rs.load_chunks, G.generate_request, G.repair_request, V.verify_item,
         S.run_effort, S.run_cue, S.run, D.apply, R.combo_items, R.TYPED_HARD) = saved
        R.ROUND2_S = 240


def test_plan_hard() -> None:
    """request._plan_hard: malzeme haritası varsa tipli yuvalar (+ hesap payı), yetmezse kalan v3; harita yoksa v3."""
    from src import request as R
    m, _ = M.clean(RAW, DC)
    m["model"] = "vertex/gemini-3.8-flash"
    req = {"id": "t-ph", "params": {"docs": ["d"], "topics": ["Anahtarlama"], "difficulty": "hard",
                                    "kinds": ["multiple_choice"], "n": 10, "language": "tr"},
           "sources": {"Anahtarlama": [{"doc": "d", "page": 22, "chunk": "d:p022:1", "distance": 0.1}]},
           "missing": {"Anahtarlama": 10}}
    saved = M.load
    M.load = lambda doc, lang="tr": m
    try:
        plain, worked, slots = R._plan_hard(req, CHUNKS)
    finally:
        M.load = saved
    total = math.ceil(10 * R.HARD_ASK)  # eksiğin HARD_ASK katı
    # 2026-10-25 (kart 7): yuvaların en çok TYPED_SHARE'i tipli, kalanı v3
    assert worked == [] and 0 < len(slots) <= math.ceil(total * R.TYPED_SHARE)
    model_slots = [s for s in slots if s["type"] not in H.CODE_BUILT]
    assert all(s["material_text"] and s["unit"]["chunks"] for s in model_slots)
    assert sum(k for _, k, _ in plain) == total - len(slots)  # malzeme yetmeyen kısım v3'ten
    M.load = lambda doc, lang="tr": None
    try:
        plain, worked, slots = R._plan_hard(req, CHUNKS)
    finally:
        M.load = saved
    assert slots == [] and sum(k for _, k, _ in plain) == 12  # harita yok: tamamen v3 (2 kat, konu başına en çok 12)


def test_plan_medium() -> None:
    """Orta istekte tipli plan: çeşitler MEDIUM_ORDER (eşleştirme / hikâye yok), bağlanacak bilgi yok, aynı malzeme aynı
    çeşitte ikinci kez yok; toplam eksiğin 1 + EXTRA katı. Ayırt etmede kavram kümesi "biri işler" diye yazılır
    (birlikte uygulanmaz). §2o istemi yüklenir. API çağırmaz."""
    from src import request as R
    from src.prompts import load_prompt
    m, _ = M.clean(RAW, DC)
    m["model"] = "vertex/gemini-3.8-flash"
    req = {"id": "t-pm", "params": {"docs": ["d"], "topics": ["Anahtarlama"], "difficulty": "medium",
                                    "kinds": ["multiple_choice"], "n": 10, "language": "tr"},
           "sources": {"Anahtarlama": [{"doc": "d", "page": 22, "chunk": "d:p022:1", "distance": 0.1}]},
           "missing": {"Anahtarlama": 10}}
    saved = M.load
    M.load = lambda doc, lang="tr": m
    try:
        plain, worked, slots = R._plan_hard(req, CHUNKS)
    finally:
        M.load = saved
    total = math.ceil(10 * (1 + R.EXTRA))
    assert slots and len(slots) + sum(k for _, k, _ in plain) == total
    assert {s["type"] for s in slots} <= set(H.MEDIUM_ORDER) and not any(s.get("link_skip") for s in slots)
    assert all("LINK" not in s["material_text"] and s["unit"]["chunks"] for s in slots)
    assert len({s["mid"] for s in slots}) == len(slots)
    terms = next(s for s in m["term_sets"])
    text, anchors = H.material_text("terms", {"terms": terms["terms"][:2]}, m, link=False, slot_type="discrimination")
    assert "exactly one of them is at work" in text and len(anchors) == 2
    assert "Target MEDIUM questions" in load_prompt("2o") and "TWO links later" in load_prompt("2o")
    hard = H.plan({"d": m}, req["sources"], ask=20, n_exam=10, seed="r1")  # zor plan değişmedi: ortanın çeşitleri yok
    assert not {s["type"] for s in hard} & {"discrimination", "missing_info", "error_finding"}


def test_multihop() -> None:
    """D2: çok adımlı zincir. Kimlikler (kural r1, zincir adımı c1.2, ayrım xc1); §2r yanıtından bilinmeyen kimlikli, 2-3
    dışı uzunlukta ve adımı tekrar eden zincirler elenir, sonuç dosyada saklanır (ikinci çağrı modele gitmez);
    malzeme metni adımları sırayla, tuzağı ve aktarılanı verir, kol B'de ilk iki adım; §2q yalnızca multi_hop yuvası
    varken istemde, düşünme düzeyi verilirse çağrıya geçer. API çağırmaz."""
    import tempfile
    from pathlib import Path
    from types import SimpleNamespace

    from src.generation import generate as G
    from src.generation import multihop as MH
    m, _ = M.clean(RAW, DC)
    st = MH.statements(m)
    rules = [k for k in st if re.fullmatch(r"r\d+", k)]
    steps = [k for k in st if re.fullmatch(r"c\d+\.\d+", k)]
    assert rules and steps and all(not k.startswith("c") or "." in k for k in st if k[0] in "cx")
    good = [rules[0], steps[0]] + ([rules[1]] if len(rules) > 1 else [])
    reply = {"chains": [{"steps": good, "carries": ["sınıf", "değer"], "case": "bir durum", "final": "son değer"},
                        {"steps": [rules[0], "r999"], "carries": ["x"]},  # bilinmeyen kimlik
                        {"steps": [rules[0]] * 2, "carries": ["x"]},  # tekrar
                        {"steps": [rules[0], steps[0], rules[0], steps[0]]}]}  # 4 adım
    calls = []

    def fake(role, prompt, **kw):
        calls.append((role, prompt, kw))
        return SimpleNamespace(text=json.dumps(reply), model="vertex/gemini-4-argon")

    orig_dir, orig_call = MH.DIR, MH.call
    with tempfile.TemporaryDirectory() as tmp:
        MH.DIR, MH.call = Path(tmp), fake
        try:
            chains = MH.extract_chains("d", m, "_d2_argon")
            assert len(chains) == 1 and chains[0]["steps"] == good and len(chains[0]["carries"]) == len(good) - 1
            assert MH.extract_chains("d", m, "_d2_argon") == chains and len(calls) == 1  # dosyadan, modele gitmez
            assert f"- {rules[0]} (rule" in calls[0][1] and "{statements}" not in calls[0][1]
        finally:
            MH.DIR, MH.call = orig_dir, orig_call
    text, anchors = MH.material_text(chains[0], m)
    assert text.startswith("Chain of statements") and len(anchors) == len(good) and "Hands on to step 2: sınıf" in text
    if st[rules[0]].get("trap"):
        assert "Typical wrong application (the trap)" in text
    text2, anchors2 = MH.material_text(chains[0], m, 2)
    assert len(anchors2) == 2 and "3. " not in text2

    unit = {"title": "T", "chunks": [], "text": "[s.1] metin", "pages": [1]}
    seen = {}

    def fake_gen(role, prompt, **kw):
        seen.update(role=role, prompt=prompt, think=kw.get("think"))
        return SimpleNamespace(text=json.dumps({"units": []}), model="vertex/gemini-4-carbon")

    orig = G.call
    G.call = fake_gen
    try:
        G.generate_typed([{"type": "multi_hop", "mid": "d:zincir1:multi_hop", "unit": unit, "material_text": text}],
                         "tr", role="_d2_carbon", think="medium")
        assert '"multi_hop": the material is a CHAIN' in seen["prompt"] and seen["think"] == "medium"
        assert seen["role"] == "_d2_carbon"
        G.generate_typed([{"type": "causal_chain", "mid": "d:c1:causal_chain", "unit": unit, "material_text": text}], "tr")
        assert '"multi_hop"' not in seen["prompt"] and seen["think"] is None  # sistemin zor istemi değişmedi
    finally:
        G.call = orig


def test_same_fact() -> None:
    """Ucuz ön eleme sonucu değiştirmez: ilk tanımla aynı cevap, bozulmuş alıntılarda da."""
    import random

    from rapidfuzz import fuzz

    def ilk(a: str, b: str) -> bool:
        a, b = H.norm(a), H.norm(b)
        return a in b or b in a or (min(len(a), len(b)) >= 15 and fuzz.partial_ratio(a, b) >= 90)

    rnd = random.Random(7)
    kok = ["Taşıyıcı dalganın genliği mesajla değişir.", "BPSK'de iki sembol arasındaki faz farkı 180 derecedir.",
           "Pipeline'da her aşama aynı saat vuruşunda çalışır ve komutlar örtüşür.", "Kısa söz.", "Bant genişliği 2 (sapma + mesaj)."]
    evet = 0
    for _ in range(4000):
        a, b = rnd.choice(kok), list(rnd.choice(kok) + " " + rnd.choice(kok))
        for _ in range(rnd.randrange(9)):  # harf değiştir, sil, ekle
            i = rnd.randrange(len(b))
            b[i:i + rnd.randrange(2)] = rnd.choice(["", "x", "e", "a "])
        b = "".join(b)[rnd.randrange(30):]
        assert H._same_fact(a, b) == ilk(a, b) == H._same_fact(b, a), (a, b)
        evet += ilk(a, b)
    assert 400 < evet < 3600  # iki cevap da bolca denendi


if __name__ == "__main__":
    test_multihop()
    test_same_fact()
    test_material()
    test_material_sections()
    test_drop_repeats()
    test_material_tables()
    test_matching()
    test_matching_cases()
    test_plan()
    test_links()
    test_story()
    test_cloze()
    test_set_once()
    test_generate_typed()
    test_own_questions()
    test_flow_type_cap()
    test_flow_open_miss()
    test_plan_hard()
    test_plan_medium()
    print("hard_types: tüm testler geçti")
