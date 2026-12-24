"""Zorluk: üretecin iddiası değil, ölçüm.

Etiketi eldeki en güvenilir katman verir, kaynağı yanında saklanır (arayüz "ölçüldü / tahmin" diye gösterebilir):
  1. Gerçek öğrenci — çözüm kayıtlarından (attempts.jsonl; her kişinin soruyu ilk görüşü, fresh_attempts) Elo;
     yeterli kayıt varsa (MIN_REAL: soru başına 5 farklı kişi).
  2. Cetvel — src/simulate.effort: çoktan seçmeli sorunun NOTSUZ dikkatli çözümündeki düşünme token'ı (Vertex Gemini
     3.5 Flash, models.APPROVED['measure']). TurkishMMLU'da gerçek öğrenciyle ayarlı: ≥ THINK_HARD_CETVEL (600) →
     zor; altında "zor" iddiası orta'ya iner (kolay ile orta çabaca ayrışmıyor: iddia kalır). 2026-10-16'dan: notlu
     çözümün çabası da eşiği geçmeli (cetvel_hard). Benzetimden önce gelir: Gemma'dan daha iyi izliyor (ρ −0,45 /
     −0,39) ve hızlı. 2b. Benzetilmiş öğrenci (cetvel yoksa) — src/simulate.py: bir model sınıfının hızlı-cevap
     doğru oranı (p). Yalnızca sınıf yanıldığında söz sahibi (alt sınır); hepsi doğruysa (tavan) bilgi vermez.
     Dikkatli çözümün düşünme token'ı (çaba) yalnızca çoktan seçmelide ve TurkishMMLU'da ayarlanmış eşiklerle alt
     sınır olur (sim_level).
  3. Üretecin kendi etiketi — önbellekteki ham yanıttan (sınav isteğinde kod eskiden etiketi zorla yazıyordu).
Bunlara her soruda kodla (kota yok) açıklanabilir bir **tavan** uygulanır: ör. cevabı kaynak cümlede aynen yazılı ve
o cümleyi tekrar eden soru "kolay"dan zor olamaz; hatırlama düzeyindeki soru ve tek kökte birden çok ayrı şey soran
(bileşik) soru "zor" olamaz. Gerçek öğrenci verisi
tavanla kısılmaz (ölçümün kendisi).

Ölçümler data/review/difficulty.jsonl'de (soru kimliğine bağlı, yalnızca eklenir); soru dosyalarına yazılmaz —
yüklenirken bindirilir (apply). Alan tek tip (her PDF): özellikler dil ve konudan bağımsız (örtüşme, Bloom,
işlem sayısı, çeldirici yakınlığı), ölçüm de öğrenci benzetimi.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
from contextlib import closing
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

from src import config
from src.textnorm import normalize_for_match as norm

LOG = config.DATA_DIR / "review" / "difficulty.jsonl"
ATTEMPTS = config.DATA_DIR / "review" / "attempts.jsonl"
LEVELS = ("easy", "medium", "hard")
RANK = {lvl: i for i, lvl in enumerate(LEVELS)}
MIN_REAL = 5            # gerçek öğrenci etiketi için en az taze ilk deneme (= farklı kişi) sayısı
# Doğru oranı eşikleri: gerçek öğrencide p ≥ 0,75 kolay, < 0,40 zor; benzetimde p < 0,40 zor (sim_level).
P_EASY, P_HARD = 0.75, 0.40
# Çaba eşikleri, YALNIZCA çoktan seçmeli: TurkishMMLU'da (180 lise sorusu, gerçek öğrenci doğru oranı,
# eval/sonuclar_turkishmmlu.md) dikkatli çözüm ≥ 600 token → %85 orta ya da zor (taban %67); ≥ 1200 → %70 zor
# (taban %31), %94 orta ya da zor. Doğru/yanlışta kalibrasyon yok (sözel pilotta çaba soru tipini ölçtü).
THINK_MEDIUM_MC, THINK_HARD_MC = 600, 1200
# Cetvel eşiği (Vertex Gemini 3.5 Flash, notsuz dikkatli çözüm; eval/sonuclar_olcer.md, 182 TurkishMMLU sorusu):
# gerçekten zor soruların çaba medyanı. Ayar verisinde ≥ 713'ün %72'si gerçekten zor, %90'ı orta ya da zor (taban
# %30). AYAR DIŞI: ρ −0,28; ≥ 713'ün %38'i gerçekten zor (taban %30), %92'si orta ya da zor → cetvelin "zor"u
# gerçekte "kolay değil" demek, "gerçekten zor" için zayıf bir sinyal. Kolay ve orta çabaca neredeyse ayrışmıyor
# (medyan 427 / 456) → cetvel yalnızca "zor mu değil mi"ye karar verir. 2026-10-17: 713 → 600. Ayar dışı 718 soruda
# eşik taraması: kesinlik 525-800 arasında düz (%37-42, gürültü), duyarlılık 525'te %51, 600'de %39, 713'te ~%21 →
# 713 kesinlik kazandırmıyor, gerçekten zorların üçte ikisini kaçırıyordu (182 ayar sorusunda seçilmişti: aşırı
# uyum). 600'de orta ya da zor kesinliği %89 (713'te %91). 550 (F1 en yüksek) bizde çoğunlukla orta eklerdi. Eski
# pilot raporları 713'le yeniden üretilir (THINK_HARD_CETVEL_1015).
THINK_HARD_CETVEL = 600
THINK_HARD_CETVEL_1015 = 713


# Kuralla zor. KAPALI: bu biçimlerde zincir yok, ders_5'in iki zor isteğinde okumada 0/5 kombinasyon, 0/3
# eşleştirme-hikâye zor. Artık öbür sorular gibi ölçülür (cetvel). Düzenek duruyor (effective; request.rule_hard /
# RULE_HARD_MAX).
RULE_HARD = False
# 5 öncüllü yargı sorusu yeniden zor. Mutlak sözcük kestirmesi olan geçmez. Kaynak "öncül": eşleştirme / hikâyenin
# tek soruluk sınırına (request.RULE_HARD_MAX) girmez, öncüllü payıyla sınırlı (request.COMBO_SHARE, 10 soruda 3).
COMBO_RULE_HARD = True
# Zincirin "gerçek" adımları: "yapı" zoru adım sayısına bakıyordu; ders_8 zor sınavında 3 adımlı iki soru (tablodan
# okuma + yazıya dökme; iki toplama) okumada kolay / ortaydı. Gerçek adım = iki değişkenli çarpma / bölme, min / max
# / log gibi hesap ya da büyüklük karşılaştırması; değer okuma, eşitlikle tablo bakma, verilen değeri ekleme /
# çıkarma ve sabitle işlem (yarıya bölme, birim çevirme) önemsiz. Yapı zoru için en az 2 gerçek adım (real_steps).
# KAPALI: önceden yazılan kuralı geçmedi: orta / kolayın 16/22'si düşüyor ama zor / zorcanın da 34/53'ü (sınır %10).
# Zor zincirlerin çoğu tek gerçek işlem + sabitle çarpma; zorluk kodun biçiminde değil, hangi kuralın uygulanacağını
# seçmekte. Ayrım zayıf (≥2 gerçek adım: zorda %36, orta / kolayda %27).
REAL_STEPS = False
_REAL_CALLS = {"min", "max", "log", "log2", "log10", "sqrt", "exp", "ceil", "floor", "pow"}


def real_steps(code: str | None) -> int | None:
    """Zincir programının (chain_model, step_1..step_n) gerçek adım sayısı; kod yalnızca ayrıştırılır, çalıştırılmaz.
    Adımın çağırdığı yardımcı fonksiyonlar (step_ olmayan) adımın içinde sayılır. Kod yoksa / bozuksa None."""
    import ast

    if not code:
        return None
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    funcs = {f.name: f for f in tree.body if isinstance(f, ast.FunctionDef)}
    steps = sorted((n for n in funcs if re.fullmatch(r"step_\d+", n)), key=lambda n: int(n[5:]))
    if not steps:
        return None

    def const(x: ast.AST) -> bool:
        return isinstance(x, ast.Constant) and isinstance(x.value, (int, float))

    def name(f: ast.AST) -> str:
        return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""

    def real(fn: ast.FunctionDef, seen: set[str]) -> bool:
        for x in ast.walk(fn):
            if isinstance(x, ast.BinOp) and isinstance(x.op, (ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)) \
                    and not const(x.left) and not const(x.right):
                return True
            if isinstance(x, ast.Compare) and any(isinstance(o, (ast.Lt, ast.Gt, ast.LtE, ast.GtE)) for o in x.ops):
                return True
            if isinstance(x, ast.Call):
                n = name(x.func)
                if n in _REAL_CALLS:
                    return True
                if n in funcs and not n.startswith("step_") and n not in seen and real(funcs[n], seen | {n}):
                    return True
        return False

    return sum(real(funcs[n], {n}) for n in steps)


def cetvel_hard(e: dict) -> bool:
    """Cetvele göre zor mu: notsuz çaba ≥ eşik VE (ölçüldüyse) notlu çaba ≥ eşik. Notsuz çaba, notta yazan bir sayıyı
    bilmeyen modeli de uzun düşündürüyor (ENERJİ: notsuz 1000-1500, notlu 420-630 → notu okuyan için hatırlama);
    notlu çaba da yüksekse zorluk akıl yürütmeden geliyor. Notlu ölçüm yalnızca notsuz eşiği geçende yapılır
    (simulate.effort); 2026-10-16'dan önceki kayıtlarda yoktur ("think_open" alanı yok) → yalnızca notsuz."""
    if (e.get("think") or 0) < THINK_HARD_CETVEL:
        return False
    return "think_open" not in e or (e["think_open"] or 0) >= THINK_HARD_CETVEL

_STOP = set("ve veya ile bir bu şu da de mi mu mü için gibi göre olan olarak ise ki en daha çok ne nedir hangi hangisi "
            "hangisidir kaç kaçtir aşağıdakilerden the a an of to in is are and or for which what how".split())
_NEG = re.compile(r"değildir|yanlıştır|olmayan|olamaz|hariç|\bnot\b|\bexcept\b", re.I)
_OPS = re.compile(r"\*\*|binomial|factorial|sqrt|log|sin|cos|tan|Abs|[+\-*/]")
_LITERAL = re.compile(r"\s*(?:Integer|Rational|Float)?\(?\s*-?[\d.\s/,]+\)?\s*")
# Bileşik soru: tek kökte birden çok ayrı şey soruluyor ("kaç kromozom seçilir VE 10110'un onluk karşılığı nedir?").
# Cetvelin çabası parçaların toplamını ölçer, öğrencinin zorlanması toplanmaz: havuzdaki 31 "zor"un 22'si bileşikti,
# parçalarının her biri kolay. Şıkkın parçaları ";" ya da " — " ile, sayılı cevaplarda virgülle ayrılır; "bu nedenle
# …" gibi gerekçe ayrı cevap değildir. Parantez içi (koordinat, açıklama) ve LaTeX tek parça sayılır.
_PART_SEP = re.compile(r";|\s[—–]\s")
_REASON = re.compile(r"\s*(bu nedenle|bu yüzden|dolayısıyla|çünkü|yani|therefore|because|so)\b", re.I)


def _parts(option: str) -> int:
    """Şıkkın kaç ayrı cevaptan oluştuğu ("280 ton gübre, 100 ton tahıl verimi" → 2)."""
    o = re.sub(r"\([^()]*\)", "", re.sub(r"\$[^$]*\$", "X", option))
    segs = [s for s in _PART_SEP.split(o) if s.strip() and not _REASON.match(s)]
    if len(segs) == 1:  # virgülle ayrılmış, her biri sayı + sözcük taşıyan cevaplar ("195 tür, 85.000 litre su")
        numbered = [s for s in re.split(r",\s", o) if re.search(r"\d", s) and re.search(r"[^\W\d_]{3,}", s)]
        return max(1, len(numbered))
    return len(segs)


def _tok(s: str) -> list[str]:
    return re.findall(r"\w+(?:[.,]\d+)*|[^\w\s]", s.lower())


def _independent_slots(options: list[str], key: int) -> bool:
    """Şıklar ortak bir kalıpta İKİ BAĞIMSIZ yerde mi değişiyor? Noktalamasız bileşiği yakalar ("68.000 litre artarken
    nitrat yükü azalır"): bir çeldirici yalnızca sayıyı, bir başkası yalnızca yönü değiştiriyorsa soru iki ayrı şey
    soruyordur: iki çeldiricinin her biri anahtarı TEK bir yerde değiştiriyor ve bu iki yerin arasında ikisinin de
    koruduğu bir sözcük var. Birlikte değişen yuvalar ("3 doğru ve 2 yanlış" — toplamı sabit) tek cevaptır: o
    çeldiriciler iki yeri birden değiştirir. Şıklar ortak kalıp değilse (anahtarla ortak token payı < yarı) atlanır."""
    k = _tok(options[key])
    if len(k) < 4:
        return False
    # sözcük: ≥ 3 harf; kesme işaretinden sonraki ek ("0.75'ten") değil
    word = lambda j: re.search(r"[^\W\d_]{3,}", k[j]) and not (j and k[j - 1] in "'’")
    places = []  # anahtarı tek bir yerde değiştiren çeldiricilerin o yeri (anahtarın token konumlarında)
    for i, o in enumerate(options):
        if i == key:
            continue
        sm = SequenceMatcher(None, k, _tok(o), autojunk=False)
        if sum(b.size for b in sm.get_matching_blocks()) < 0.5 * len(k):
            continue
        spans = [(i1, i2) for tag, i1, i2, _, _ in sm.get_opcodes() if tag != "equal"]
        if spans and not any(word(j) for j in range(spans[0][1], spans[-1][0])):
            places.append((spans[0][0], spans[-1][1]))
    return any(any(word(j) for j in range(a2, b1)) for (_, a2) in places for (b1, _) in places)


def _partition(options: list[str]) -> bool:
    """Her şık tam iki sayı taşıyor ve toplamları hepsinde aynı ("2 kaçırma, 3 isabet" / "4 kaçırma, 1 isabet"): sayılar
    birbirine bağlı, tek cevaptır (5 erişimin bölünüşü). 2026-10-17 uçtan uca denemede virgüllü bölünüş bileşik
    sayılmış, cetvelin zor dediği (915 / 940) önbellek sorusu orta'ya inmişti."""
    sums, pairs = set(), set()
    for o in options:
        nums = re.findall(r"\d+(?:[.,]\d+)?", re.sub(r"\$[^$]*\$", "X", o))
        if len(nums) != 2:
            return False
        pairs.add(tuple(sorted(nums)))  # sırasız: "Görev 2 … Görev 1" de aynı etiket çifti
        sums.add(round(sum(float(n.replace(",", ".")) for n in nums), 6))
    # sayılar şıktan şıka değişmeli: "Görev 1 …; Görev 2 …" gibi etiket numaraları bölünüş değildir (bileşik kalır)
    return len(sums) == 1 and len(pairs) > 1


def compound(q: dict) -> bool:
    """Çoktan seçmeli soru birden çok ayrı şey mi soruyor: şıkların en az üçü "(1) … (2) …" diye bölünmüş ya da birden çok
    cevaptan oluşuyor, ya da şıklar ortak kalıpta iki bağımsız yerde değişiyor. Elle etiketli 31 zor soruda: 22
    bileşiğin 22'si yakalandı, 1 yanlış pozitif ("3 doğru tahmin; 2 kez yanlış yol": tek iz). "(1) … (2)" kökte
    değil şıklarda aranır: kökte verilen bilgiyi numaralandıran öncül sorusu bileşik değildir."""
    if q.get("type") != "multiple_choice" or not q.get("options") or q.get("answer_index") is None:
        return False
    # eşleştirmenin, hikâyeli eşleştirmenin ve boşluk doldurmanın cevabı tek bir eşleşme / sıra (src/generation/matching.py)
    if q.get("pattern") in ("matching", "story", "cloze"):
        return False
    options = [str(o) for o in q["options"]]
    if sum(bool(re.search(r"\(1\).*\(2\)", o, re.S)) for o in options) >= 3:
        return True
    if _partition(options):
        return False
    return sum(_parts(o) >= 2 for o in options) >= 3 or _independent_slots(options, q["answer_index"])


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"\w+", norm(str(s or ""))) if len(w) >= 3 and w not in _STOP}


def answer_text(q: dict) -> str:
    """Doğru cevabın metni (çoktan seçmelide doğru şık; kısa cevapta cevap; D/Y'de boş — ifade sorunun kendisi)."""
    if q.get("type") == "multiple_choice" and q.get("options") and q.get("answer_index") is not None:
        return str(q["options"][q["answer_index"]])
    return str(q.get("answer", "")) if q.get("type") == "short_answer" else ""


_FEATURES: dict[tuple, dict] = {}  # süreç içi bellek: aynı soru metni → aynı özellikler


def features(q: dict, check: dict | None = None) -> dict:
    """Kodla ölçülen yapısal zorluk özellikleri (kota yok; dil ve konudan bağımsız). check: kod kontrolünün sonucu —
    'facts' = notta bulunan ayrı kanıt alıntısı sayısı (sorunun birleştirdiği bilgi/kural sayısı; eski sorularda 1).
    Sonuç yalnızca sorunun içeriğine bağlı → bellekte tutulur."""
    key = (q.get("type"), str(q.get("question", "")), tuple(map(str, q.get("options") or ())), q.get("answer_index"),
           str(q.get("answer", "")), str(q.get("evidence_quote") or ""), str(q.get("compute") or ""),
           len(q.get("solution") or []), q.get("bloom_level"), (check or {}).get("facts"))
    if key not in _FEATURES:
        _FEATURES[key] = _features(q, check)
    return dict(_FEATURES[key])


def _features(q: dict, check: dict | None = None) -> dict:
    src = str(q.get("evidence_quote") or "")
    tq = _tokens(q.get("question", ""))
    na, ns = norm(answer_text(q)), norm(src)
    compute = str(q.get("compute") or "")
    facts = (check or {}).get("facts")
    f = {"facts": facts if facts is not None else (1 if src else 0),
         "overlap": round(len(tq & _tokens(src)) / max(1, len(tq)), 2),  # sorunun kaynak cümleden gelen payı
         "answer_in_source": bool(len(na) >= 3 and ns and fuzz.partial_ratio(na, ns) >= 90),
         "bloom": q.get("bloom_level") or "remember",
         "steps": len(q.get("solution") or []),
         "ops": len(_OPS.findall(compute)) if compute and not _LITERAL.fullmatch(compute) else None,
         "negation": bool(_NEG.search(str(q.get("question", "")))),
         "compute": bool(compute),
         "compound": compound(q)}
    if q.get("type") == "multiple_choice" and q.get("options") and q.get("answer_index") is not None:
        key = norm(q["options"][q["answer_index"]])
        others = [norm(o) for i, o in enumerate(q["options"]) if i != q["answer_index"]]
        f["distractor_sim"] = round(max(fuzz.token_set_ratio(key, o) for o in others) / 100, 2)  # en yakın çeldirici
    return f


def cap(q: dict, f: dict | None = None) -> tuple[str, str]:
    """Yapının izin verdiği en yüksek düzey ve nedeni (kural tabanlı, açıklanabilir). "Zor"un yapısal koşulu: en az iki
    ayrı bilgi/kural ya da çok adımlı hesap."""
    f = f or features(q)
    if not f["compute"] and q.get("type") != "true_false" and f["answer_in_source"] and f["overlap"] >= 0.5:
        return "easy", "cevap kaynak cümlede aynen yazılı ve soru o cümleyi büyük ölçüde tekrar ediyor"
    if q.get("type") == "true_false" and f["overlap"] >= 0.75:
        return "easy", "ifade kaynak cümlenin neredeyse aynısı"
    if f["compute"] and f["ops"] is not None and f["ops"] <= 1:
        return "easy", "tek formül / tek işlem"
    if q.get("pattern") == "own_question":
        return "medium", "notun kendi sorusu: kolay ve orta havuzuna"
    if f.get("compound"):
        return "medium", "bileşik soru: tek kökte birden çok ayrı şey soruluyor (uzunluk zorluk değildir)"
    multi_step = f["compute"] and f["steps"] >= 3 and (f["ops"] or 0) >= 3
    if f["facts"] <= 1 and not multi_step:
        return "medium", "tek bilgi ya da kurala dayanıyor: zor için en az iki ayrı bilgi ya da çok adımlı hesap gerekir"
    if f["bloom"] == "remember" and not f["compute"]:
        return "medium", "hatırlama düzeyi: bilgiyi birleştirme ya da uygulama yok"
    return "hard", ""


def premises(q: dict) -> int:
    """Öncüllü sorunun kökündeki öncül sayısı (satır başında "I.", "II." …); öncül sorusu değilse 0."""
    from src.verification.verify import _STATEMENT, _premise_parts
    if q.get("type") != "multiple_choice" or not _premise_parts(q):
        return 0
    return len({m.group(1) for m in _STATEMENT.finditer(q.get("question", ""))})


def absolute_cue(q: dict) -> bool:
    """Öncüllü soruda (I-II-III; model yazımı ya da combo.py) "mutlak sözcüklü öncül yanlış, gerisi doğru" kestirmesi
    anahtarı tam veriyor mu? Şık testi (§6b) bunu göremez: şıklar yalnızca "I ve III". Öncül sorusu değilse ya da
    kökte öncül bulunamazsa False."""
    from src.verification.checks import _ABSOLUTE
    from src.verification.verify import _STATEMENT, _premise_parts

    parts = _premise_parts(q) if q.get("type") == "multiple_choice" else None
    if not parts or q.get("answer_index") is None:
        return False
    sets, nums, want_true = parts
    text = q.get("question", "")
    found = list(_STATEMENT.finditer(text))
    ends = [m.start() for m in found[1:]] + [len(text)]
    body = {m.group(1): text[m.start():end].split("\n")[0] for m, end in zip(found, ends)}
    absolute = frozenset(n for n in nums if _ABSOLUTE.search(body.get(n, "")))
    if not absolute:
        return False
    guess = frozenset(nums) - absolute if want_true else absolute  # kurnaz tahmin: mutlak olanlar yanlış
    return guess == sets[q["answer_index"]]


def measurable(q: dict) -> bool:
    """Benzetilmiş öğrenci bu soruda ölçüm verebilir mi? Yalnızca sözel ve nesnel puanlanan sorular (çoktan seçmeli,
    doğru/yanlış). Hesap sorusu: Gemma 4 lise matematiğinde doyuyor. Sözel kısa cevap: puanlama metin eşleşmesi,
    anlamı yakalamıyor (pilotta doğru cevap "verimlerinin önemli bir kısmını kaybetme" yanlış sayıldı → sahte p=0)."""
    return not q.get("compute") and q.get("type") in ("multiple_choice", "true_false")


def sim_level(p: float, think: float | None = None, qtype: str | None = None) -> str | None:
    """Benzetim → düzeyin alt sınırı; ikisinden zor olanı:
    - doğru oranı: sınıf yanıldıysa p < 0,40 zor, öbür durumda orta; hepsi doğruysa (tavan) bilgi yok. 2026-10-06
      pilotu: ölçülebilir 14 sözel sorunun 14'ünde p = 1 (Gemma 4 açık kitapta öğrenciden çok güçlü).
    - çaba, yalnızca çoktan seçmeli (qtype): ≥ THINK_MEDIUM_MC orta, ≥ THINK_HARD_MC zor (TurkishMMLU'da soru tipi
      sabitken çaba gerçek zorluğun en güçlü tek sinyaliydi, ρ = −0,42). Doğru/yanlışta kullanılmaz: sözel pilotta
      çaba soru tipini ölçtü (D/Y 221-269, ÇS 365-545 token).
    İkisi de bilgi vermiyorsa None: iddia + yapı tavanı geçerli."""
    by_p = None if p >= 1.0 else ("hard" if p < P_HARD else "medium")
    by_t = None
    if qtype == "multiple_choice" and think:
        by_t = "hard" if think >= THINK_HARD_MC else ("medium" if think >= THINK_MEDIUM_MC else None)
    found = [x for x in (by_p, by_t) if x]
    return max(found, key=RANK.get) if found else None


# ---------------------------------------------------------------- kayıtlar

_RECORD_LOCK = threading.Lock()  # sınav isteği soruları paralel ölçer (request._Flow.settle): satırlar karışmasın


def record(entry: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with _RECORD_LOCK, LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({**entry, "t": time.time()}, ensure_ascii=False) + "\n")


def measurements(path: Path | None = None) -> dict[str, dict]:
    """Soru kimliği → son benzetim ölçümü {p, think, k, level}."""
    path = path or LOG
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                if e.get("kind") == "sim":
                    out[e["id"]] = {**e, "level": sim_level(e["p"], e.get("think"))}
    return out


def efforts(path: Path | None = None) -> dict[str, dict]:
    """Soru kimliği → son cetvel ölçümü {think, ok, model} (kind='effort', src/simulate.effort)."""
    path = path or LOG
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and '"effort"' in line:
                e = json.loads(line)
                if e.get("kind") == "effort":
                    out[e["id"]] = e
    return out


def cues(path: Path | None = None) -> dict[str, dict]:
    """Soru kimliği → son yalnızca-şıklar testi {cue, pick, model} (kind='cue', src/simulate.cue)."""
    path = path or LOG
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and '"cue"' in line:
                e = json.loads(line)
                if e.get("kind") == "cue":
                    out[e["id"]] = e
    return out


_claims_memo: dict = {"key": None, "map": {}}


def claims_from_cache(db: Path | None = None) -> dict[str, str]:
    """Üretecin ham yanıtlarındaki kendi zorluk etiketi: normalize soru metni → etiket. Sınav isteğinde kod etiketi
    eskiden zorla yazıyordu (TYT 'zor' isteği: Gemini 17 sorudan 14'üne 'orta' demişti); gerçek iddia önbellekte."""
    db = db or config.DATA_DIR / "llm.sqlite"
    if not db.exists():
        return {}
    key = (str(db), db.stat().st_mtime)
    if _claims_memo["key"] == key:
        return _claims_memo["map"]
    out: dict[str, str] = {}
    with closing(sqlite3.connect(db)) as c:  # 'with connect()' bağlantıyı kapatmaz (Windows'ta dosya kilitli kalır)
        rows = c.execute("SELECT response FROM cache WHERE response LIKE '%\"difficulty\"%'").fetchall()
    for (resp,) in rows:
        try:
            d = json.loads(resp)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(d, dict):
            continue
        for g in [d] if "questions" in d else d.get("units", []):
            for q in g.get("questions", []) if isinstance(g, dict) else []:
                if isinstance(q, dict) and q.get("question") and q.get("difficulty") in RANK:
                    out[norm(q["question"])] = q["difficulty"]
    _claims_memo.update(key=key, map=out)
    return out


def elo(attempts: list[dict], prior: dict[str, float] | None = None) -> dict[str, dict]:
    """Gerçek öğrenci ilk denemelerinden Elo (Pelánek 2016): madde zorluğu d ve öğrenci yeteneği θ birlikte güncellenir;
    adım küçülür (K = 1 / (1 + 0.05·n)). prior: benzetimden başlangıç zorluğu (logit). Sorunun zorluğu herkesin
    denemelerinden ortak, yetenek θ kişi başına ("user" alanı; yoksa tek öğrenci)."""
    prior = prior or {}
    d: dict[str, float] = {}
    n: dict[str, int] = {}
    theta: dict[str | None, float] = {}
    n_student: dict[str | None, int] = {}
    for a in attempts:
        if a.get("retry"):
            continue
        qid, u = a["id"], a.get("user")
        d.setdefault(qid, prior.get(qid, 0.0))
        th = theta.get(u, 0.0)
        p = 1 / (1 + math.exp(-(th - d[qid])))
        y = 1.0 if a.get("correct") else 0.0
        d[qid] -= (y - p) / (1 + 0.05 * n.get(qid, 0))
        theta[u] = th + (y - p) / (1 + 0.05 * n_student.get(u, 0))
        n[qid] = n.get(qid, 0) + 1
        n_student[u] = n_student.get(u, 0) + 1
    return {q: {"d": round(d[q], 3), "n": n[q], "p": round(1 / (1 + math.exp(d[q])), 2)} for q in d}


def _epoch(a: dict) -> float:
    if a.get("t"):
        return a["t"]
    try:
        return time.mktime(time.strptime(a["time"], "%Y-%m-%d %H:%M:%S"))
    except (KeyError, ValueError):
        return 0.0


def fresh_attempts(rows: list[dict], legacy: str | None = None,
                   card_seen: dict[tuple[str | None, str], float] | None = None) -> list[dict]:
    """Ölçüme giren denemeler: kişinin soruyu İLK görüşü. Sayılmayanlar: ikinci denemeler (yalnızca yanlışlar,
    retry), aynı kişinin aynı soruyu yeniden çözmesi ("Baştan çöz", soru başka sınavda yine çıktı) ve önce kartta
    cevabı görülmüş soru. Aksi halde aynı kişinin tekrarları doğru oranını şişirirdi.
    legacy: kişi alanı olmayan eski satırların sahibi; card_seen: cards.first_seen()."""
    seen, out = set(), []
    for a in rows:
        if a.get("retry"):
            continue
        key = (a.get("user") or legacy, a["id"])
        if key in seen:
            continue
        seen.add(key)
        t_card = (card_seen or {}).get(key)
        if t_card is not None and t_card < _epoch(a):
            continue
        out.append({**a, "user": key[0]})
    return out


def real_attempts() -> list[dict]:
    """attempts.jsonl'den taze ilk denemeler (madde analizi ve Elo bunları kullanır)."""
    from src import cards, jsonl
    from src.accounts import legacy_owner
    return fresh_attempts(jsonl.read(ATTEMPTS), legacy_owner(), cards.first_seen())


# Makine tahmininden Elo başlangıç zorluğu (logit; θ = 0 öğrencide doğru olasılığı ≈ 0,75 / 0,55 / 0,30). Sektördeki
# "jump-start" (Duolingo [53]): yeni maddenin zorluğu önce tahminle başlar, gerçek cevaplarla güncellenir; birkaç
# denemede tek bir şanslı/şanssız cevap etiketi savurmasın.
PRIOR_LOGIT = {"easy": -1.1, "medium": -0.2, "hard": 0.85}


def _real(prior: dict[str, float] | None = None) -> dict[str, dict]:
    rows = real_attempts()
    if not rows:
        return {}
    out = elo(rows, prior)
    for r in out.values():
        r["level"] = "easy" if r["p"] >= P_EASY else ("medium" if r["p"] >= P_HARD else "hard")
    return out


# ---------------------------------------------------------------- bindirme

@lru_cache(maxsize=16384)
def _norm_question(text: str) -> str:
    """Üretecin iddiasını önbellekte bulmak için soru metninin normal hâli (her çizimde yeniden hesaplanmasın)."""
    return norm(text)


def recalled(it: dict) -> bool:
    """Yüklemede yazılmış, hesap istemeyen, "hatırla / anla" türünde kalıpsız soru. Üreticinin buradaki "orta"sı okumada
    tutmadı: 121 ortanın 111'i kolaydı; hesap sorularında 28'de 0."""
    q = it["q"]
    return (q.get("bloom_level") in ("remember", "understand") and not q.get("pattern") and not q.get("compute")
            and not it.get("requested_difficulty") and not it.get("origin"))


def effective(it: dict, sim: dict | None = None, real: dict | None = None, claims: dict | None = None,
              effort: dict | None = None, cue: dict | None = None) -> dict:
    q = it["q"]
    claim = ((claims or {}).get(_norm_question(str(q.get("question", "")))) or q.get("difficulty_claim")
             or q.get("difficulty") or "medium")
    f = features(q, it.get("check"))
    top, why = cap(q, f)
    if real and real["n"] >= MIN_REAL:
        return {"level": real["level"], "source": "öğrenci", "claim": claim, "n": real["n"], "p": real["p"]}
    if it.get("level_by") == "kullanıcı" and it.get("set_level") in RANK:
        # Kullanıcının (öğrenci gözüyle) koyduğu düzey: zor biçim denemesinin soruları. Bariz kolaylar kolay / orta kaldı.
        # Gerçek öğrenci verisi bunu da ezer (yukarıda).
        level = it["set_level"]
        if it.get("origin") == "ortak_soru":  # iki notu birleştiren sorular: biçimin bugünkü düzeyi (dosyadaki eski olabilir)
            from src.generation.cross import LEVELS
            level = LEVELS.get(it.get("form"), level)
        return {"level": level, "source": "kullanıcı", "claim": claim, "why": it.get("level_why") or ""}
    if it.get("level_by") == "okuma" and it.get("set_level") in RANK:  # tek tek okunup düzeltilen (review_store.fix_level)
        return {"level": it["set_level"], "source": "okuma", "claim": claim, "why": it.get("level_why") or ""}
    if RULE_HARD and it.get("rule_hard") and q.get("pattern") in ("matching", "story") and not (cue and cue.get("cue")):
        # Kuralla zor: örnek durumlu eşleştirme, aynı kümenin birbirine karışan en az 4 kavramı, dış kavram yok
        # (matching.build). Gerçek öğrenci verisi bunu ezer (yukarıda); şık testi cevabı yalnızca şıklardan bulduysa kural
        # uygulanmaz (ölçüm geçerli). 2026-10-22: hikâyeli eşleştirme de.
        why = "hikâyeli eşleştirme" if q.get("pattern") == "story" else "eşleştirme"
        return {"level": "hard", "source": "kural", "claim": claim, "why": f"{why}: kolay karışan kavramlar"}
    if COMBO_RULE_HARD and not RULE_HARD and q.get("pattern") == "combo_statements" and premises(q) >= 5 \
            and not absolute_cue(q):
        return {"level": "hard", "source": "öncül", "claim": claim, "why": "5 öncüllü yargı (dengeli şıklar)"}
    if RULE_HARD and q.get("pattern") == "combo_statements" and premises(q) >= 5 and not absolute_cue(q):
        # Kuralla zor: kodla kurulan 5 yargılı kombinasyon (combo.py: yanlış yargılar içerikten yanlış, şıklar kurnazlığa
        # kapalı). Şık testi zaten uygulanmıyor (şans).
        return {"level": "hard", "source": "kural", "claim": claim, "why": "5 yargılı kombinasyon"}
    if it.get("requested_difficulty") == "medium" and it.get("slot_type") in ("code_chain", "code_model") \
            and q.get("type") == "multiple_choice":
        # Orta sınav için kodla kurulan soru: tek kural + bir bağlı bilgi (§2p; Kasım kör okumasında 16 soruda 9 orta, 6
        # zorca, 0 kolay) ya da karar adımı az zincir (24 programda 14 orta, 8 zor, 2 kolay). Cetvel kolay ile ortayı
        # ayıramadığı için ölçülmez.
        return {"level": "medium", "source": "yapı", "claim": claim, "why": "kodla kurulan kural uygulaması"}
    st = it.get("structure") or {}
    real = real_steps((it.get("item_model") or {}).get("code")) if REAL_STEPS and st.get("chained") else None
    if st.get("chained") and (st.get("steps") or 0) >= 2 and q.get("type") == "multiple_choice" \
            and (real is None or real >= 2):
        # Yapıca zor: soruyu kod kurdu ve zinciri denetledi (chain_model: her adım önceki adımın sonucunu kullanıyor, ara
        # sonuç kökte yok, her çeldirici bir adım hatası). Ön denemede okumada 8 sorunun 6'sı zor. Mutlak sözcük kestirmesi
        # bir düzey indirir. Şık testi zincir sorusunda UYGULANMAZ: ders_5 / ders_7 kör okumalarında şık testinin "orta"ya
        # düşürdüğü 5 zincir sorusunun 5'i zor ya da zorcaydı (değer şıklarında model şıklardan geriye hesaplayıp doğruyu
        # buluyor, öğrenci bulamıyor); sınavda da artık ölçülmüyor.
        level, out = "hard", {"level": "hard", "source": "yapı", "claim": claim, "steps": st.get("steps")}
        if real is not None:
            out["real_steps"] = real
        if absolute_cue(q):
            level = {"hard": "medium", "medium": "easy"}[level]
            out.update(level=level, absolute=True)
        return out
    if effort and effort.get("think") is not None and q.get("type") == "multiple_choice":
        # Cetvel: zor mu değil mi. Değilse "zor" iddiası orta'ya iner; kolay/orta iddiası kalır (cetvel ayıramıyor)
        level = "hard" if cetvel_hard(effort) else ("medium" if claim == "hard" else claim)
        out = {"level": level, "source": "cetvel", "claim": claim, "think": effort["think"]}
        if level == "medium" and recalled(it):  # nottaki bilgiyi tanıma: ölçüm zor demediyse kolay
            level = "easy"
            out.update(level=level, recalled=True)
        if "think_open" in effort:
            out["think_open"] = effort["think_open"]
        # Kodla kurulan kombinasyon sorusunda (combo.py) şık testi anlamsız: şıklar "I, III ve IV" gibi kombinasyon,
        # ipucusuzluğu kod sağlıyor (combo._cue_free) ve test şans düzeyinde "bulunuyor" diyordu (%37,
        # eval/sonuclar_kombinasyon.md). 2026-10-19 yeni belge ölçümünde 5 yargılı iki soruyu kolaya indirmişti.
        combo = str(q.get("pattern") or "").startswith("combo")
        if level != "easy" and cue and cue.get("cue") and not combo:
            # Cevap yalnızca şıklardan bulunuyor: çeldiriciler inandırıcı değil → bir düzey aşağı
            level = {"hard": "medium", "medium": "easy"}[level]
            out.update(level=level, cue=True)
        if level != "easy" and absolute_cue(q):  # mutlak sözcük kestirmesi: bir düzey aşağı (şık testiyle aynı ilke)
            level = {"hard": "medium", "medium": "easy"}[level]
            out.update(level=level, absolute=True)
        if RANK[level] > RANK[top]:
            out.update(level=top, capped_from=level, cap_why=why)
        return out
    if not measurable(q):
        sim = None  # hesap ve sözel kısa cevap benzetilmez (measurable): yapı + iddia
    level, source = claim, "üretici"
    if level == "hard" and not sim and q.get("type") == "short_answer" and recalled(it):
        level = "medium"  # kısa cevap ölçülmüyor: ölçülmemiş "zor" iddiası zor sayılmaz (kartlarda görünür)
    lower = sim_level(sim["p"], sim.get("think"), q.get("type")) if sim else None
    if lower:  # sınıf yanıldı ya da çözüm çaba istedi: düzey en az ölçülen kadar (alt sınır)
        level, source = max(claim, lower, key=RANK.get), "benzetim"
    out = {"level": level, "source": source, "claim": claim}
    if sim:
        out.update(p=sim["p"], think=sim.get("think"), sim_ceiling=not lower)
    if level != "easy" and absolute_cue(q):
        out.update(level={"hard": "medium", "medium": "easy"}[level], absolute=True)
        level = out["level"]
    if RANK[level] > RANK[top]:
        out.update(level=top, capped_from=level, cap_why=why)
    return out


def apply(items: list[dict]) -> list[dict]:
    """Yüklenen sorulara etkin zorluğu bindir: q["difficulty"] = etkin düzey, q["difficulty_claim"] = üretecin
    etiketi, it["difficulty"] = {level, source, ...}. Bütün arayüz ve sınav kodu q["difficulty"]'yi okur."""
    sims, claims, eff, cue = measurements(), claims_from_cache(), efforts(), cues()
    # Önce makine tahmini (öğrencisiz) → Elo başlangıcı; sonra gerçek denemelerle güncellenen etiket
    machine = [effective(it, sims.get(it.get("id")), None, claims, eff.get(it.get("id")), cue.get(it.get("id")))
               for it in items]
    real = _real({it["id"]: PRIOR_LOGIT[m["level"]] for it, m in zip(items, machine) if it.get("id")})
    for it, m in zip(items, machine):
        qid = it.get("id")
        d = effective(it, sims.get(qid), real.get(qid), claims, eff.get(qid), cue.get(qid)) if qid in real else m
        it["difficulty"] = d
        it["q"]["difficulty_claim"] = d["claim"]
        it["q"]["difficulty"] = d["level"]
    return items
