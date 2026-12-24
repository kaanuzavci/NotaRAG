"""Yazarak cevaplama: hangi kartın cevabı yazılabilir ve yazılan cevap doğru mu (LLM yok).

Birim yazdırılmaz, tablodan seçtirilir (yazım farkı hata sayılmasın) ve tabloda bütün birimler durur (yalnızca doğru
birim gösterilse cevabı ele verirdi). Soru birimi zaten söylüyorsa ("kaç ms sürer?") birim sorulmaz.

    spec(q)   → {"k": "num" | "bits" | "term", "unit": "ask" | "kHz" | "", "words": 2} ya da None (yazmaya uygun değil)
    judge(q, metin, birim) → (sonuç, not): "good" doğru · "near" neredeyse · "bad" yanlış

"Neredeyse" kararı öğrenciye bırakır (ekran iki cevabı yan yana gösterir): bir iki harf fark, eksik kelime, doğru sayı ama
başka birim, yuvarlama. Emin olunamayan hiçbir cevap "doğru" sayılmaz: "denetimsiz öğrenme" bulanık karşılaştırmada
"denetimli öğrenme"ye %90'dan çok benziyordu ve sınavda doğru sayılıyordu (grading.grade_short; aynı kuralları kullanır).
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from rapidfuzz.distance import OSA

from src.textnorm import normalize_for_match

# ---------------------------------------------------------------- birimler
# Tablo: sütun = büyüklük, hücre = (simge, aynı sütundaki ortak birime çarpanı ya da None: çevrilmez, metinlerdeki adları)
UNITS: list[tuple[str, list[tuple[str, float | None, str]]]] = [
    ("Süre", [("ns", 1e-9, "nanosaniye"), ("μs", 1e-6, "µs us mikrosaniye"), ("ms", 1e-3, "milisaniye"), ("s", 1, "sn saniye"),
              ("dk", 60, "dakika"), ("sa", 3600, "saat"), ("gün", 86400, ""), ("yıl", None, "")]),
    ("Frekans", [("Hz", 1, "hertz"), ("kHz", 1e3, "kilohertz"), ("MHz", 1e6, "megahertz"), ("GHz", 1e9, "gigahertz")]),
    ("Veri", [("bit", 1, ""), ("kbit", 1e3, "kb kilobit"), ("Mbit", 1e6, "Mb megabit"), ("Gbit", 1e9, "Gb gigabit"),
              ("bayt", 8, "B byte"), ("KB", 8e3, "kB kilobayt kilobyte"), ("MB", 8e6, "megabayt megabyte"),
              ("GB", 8e9, "gigabayt gigabyte")]),
    ("Veri hızı", [("bit/s", 1, "bps bit/sn"), ("kbit/s", 1e3, "kbps kb/s"), ("Mbit/s", 1e6, "Mbps Mb/s"),
                   ("Gbit/s", 1e9, "Gbps Gb/s"), ("MB/s", 8e6, ""), ("sembol/s", None, "baud"), ("örnek/s", None, ""),
                   ("bit/sembol", None, "")]),
    ("Elektrik", [("mV", 1e-3, "milivolt"), ("V", 1, "volt"), ("mA", None, "miliamper"), ("A", None, "amper"),
                  ("Ω", None, "Ω ohm"), ("kΩ", None, "kΩ kiloohm")]),
    ("Güç", [("mW", 1e-3, "miliwatt"), ("W", 1, "watt"), ("kW", 1e3, "kilowatt"), ("dB", None, "desibel"), ("dBm", None, "")]),
    ("Uzunluk", [("nm", 1e-9, "nanometre"), ("μm", 1e-6, "µm um mikrometre"), ("mm", 1e-3, "milimetre"), ("cm", 1e-2, "santimetre"),
                 ("m", 1, "metre"), ("km", 1e3, "kilometre")]),
    ("Alan, hacim", [("cm²", 1e-4, "cm2 santimetrekare"), ("m²", 1, "m2 metrekare"), ("mL", None, "ml mililitre"),
                     ("L", None, "l lt litre"), ("cm³", None, "cm3 santimetreküp"), ("m³", None, "m3 metreküp")]),
    ("Kütle", [("mg", 1e-6, "miligram"), ("g", 1e-3, "gr gram"), ("kg", 1, "kilogram"), ("ton", 1e3, ""), ("mol", None, "")]),
    ("Hareket", [("m/s", 1, "m/sn"), ("km/sa", 1 / 3.6, "km/h"), ("m/s²", None, "m/s2"), ("N", None, "newton"),
                 ("J", None, "joule"), ("Pa", None, "pascal")]),
    ("Oran, sıcaklık", [("%", None, "yüzde"), ("kat", None, "katı katına"), ("°", None, "derece"), ("°C", None, "santigrat"),
                        ("K", None, "kelvin")]),
]
_FACT = {u: (title, f) for title, col in UNITS for u, f, _ in col}
_NAMES = {a: u for _, col in UNITS for u, _, names in col for a in (u, *names.split())}
_LOOSE = {}  # küçük harfe indirilmiş adlar; iki birime birden uyan ('mb': Mbit / MB) alınmaz
for _a, _u in _NAMES.items():
    _LOOSE[_a.lower()] = _u if _LOOSE.get(_a.lower(), _u) == _u else None
_COUNT = {"tane", "adet", "farklı", "sayı"}  # sayma kelimeleri birim değildir
_ALIAS = "|".join(re.escape(a) for a in sorted(_NAMES, key=len, reverse=True))
# "kaç ms sürer", "kaç bittir", "kaç Hz'dir", "kaç saniyede"
_ASKED = re.compile(rf"\bkaç\s+({_ALIAS})(?=$|[\s.,?!'’)]|[dt][ıiuü]r|[dt][ea]\b|l[ıiuü]k)")


def unit_of(text: str) -> str | None:
    """Metindeki birimin tablodaki simgesi ('saniye' → 's', 'kbps' → 'kbit/s'); tabloda yoksa None."""
    t = re.sub(r"\s*/\s*", "/", str(text or "").strip().rstrip("."))
    return _NAMES.get(t) or _LOOSE.get(t.lower())


def asked_unit(question: str) -> str:
    """Sorunun kendisinin söylediği birim ("kaç ms sürer?" → "ms"); söylemiyorsa boş."""
    if re.search(r"yüzde kaç|yüzdesi kaç", question or "", re.I):
        return "%"
    m = _ASKED.search(question or "")
    return _NAMES[m.group(1)] if m else ""


# ---------------------------------------------------------------- sayı

_NUM = r"[+\-]?\d[\d.,]*(?:\s*/\s*\d+)?"


def numbers(text: str) -> set[float]:
    """Yazılan sayının olası değerleri. '5.000' hem 5000 (Türkçe binlik) hem 5 olabilir → ikisi de; '0.890' yalnızca 0,89.
    Sayı değilse boş küme."""
    s = re.sub(r"\s+", "", str(text or "").replace("−", "-").replace("–", "-")).lstrip("≈~").rstrip(".")
    if m := re.fullmatch(r"([+\-]?\d+)/(\d+)", s):
        return {int(m[1]) / int(m[2])} if int(m[2]) else set()
    if not re.fullmatch(r"[+\-]?\d[\d.,]*", s) or len(s) > 24:
        return set()
    out, plain = set(), s.lstrip("+-")
    if re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+(,\d+)?", plain):  # 17.000 · 1.234,5
        out.add(float(s.replace(".", "").replace(",", ".")))
    if re.fullmatch(r"\d+([.,]\d+)?", plain):  # 0.890 · 2,5 · 5.000 (ondalık okuma)
        out.add(float(s.replace(",", ".")))
    return out


def quantity(text: str) -> tuple[set[float], str | None] | None:
    """'200 kHz' → ({200}, 'kHz'); '%20' → ({20}, '%'); '300 tane' → ({300}, ''). Sayı + tanınan birim değilse None."""
    s = str(text or "").strip().replace("−", "-").lstrip("≈~ ").rstrip(".")
    s = re.sub(r"^yaklaşık\s+", "", s, flags=re.I)
    if m := re.fullmatch(rf"%\s*({_NUM})", s):
        return (numbers(m[1]), "%") if numbers(m[1]) else None
    m = re.match(_NUM, s)
    if not m or not (vals := numbers(m[0])):
        return None
    rest = s[m.end():].strip()
    if not rest or rest.lower() in _COUNT:
        return vals, ""
    unit = unit_of(rest)
    return (vals, unit) if unit else None


def _near(a: float, b: float, tol: float = 1e-9) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-300)


def judge_number(expected: str, text: str, unit: str = "", question: str = "", value: str | None = None) -> tuple[str, str]:
    """Sayı cevabı. expected: beklenen metin ('200 kHz'); value: kodun hesapladığı değer (varsa kesin değer odur)."""
    exp, got = quantity(expected), quantity(text)
    if not exp:
        return "bad", ""
    if not got:
        return "bad", "Sayı okunamadı."
    asked = asked_unit(question)
    eu, gu = exp[1] or asked, unit or got[1] or asked
    want = (numbers(value) if value else set()) or exp[0]
    ef, gf = _FACT.get(eu, ("", None)), _FACT.get(gu, ("", None))
    scale = gf[1] / ef[1] if gu != eu and gf[0] == ef[0] and gf[1] and ef[1] else 1.0
    pairs = [(w, g) for w in want for g in got[0]]
    same_unit = gu == eu or not eu or (scale != 1.0)
    if any(_near(w, g * scale) for w, g in pairs):
        if same_unit:
            return "good", "" if gu == eu or not eu else f"{text.strip()} {gu} aynı değer."
        return "near", "Sayı doğru, birim farklı." if gu else "Sayı doğru, birimi eksik."
    if any(_near(w, g) for w, g in pairs):  # 200 kHz yerine 200 MHz
        return "near", "Sayı doğru, birim farklı."
    if same_unit:
        for w, g in pairs:
            g *= scale
            if w and g and _near(w, -g):
                return "bad", "İşareti ters."
            if (w % 1 or g % 1) and _near(w, g, 0.01):
                return "near", "Yuvarlama farkı var."
        for w, g in pairs:
            r = abs(g * scale / w) if w else 0
            if r and any(_near(r, 10.0 ** k) for k in (-6, -3, -2, -1, 1, 2, 3, 6)):
                return "bad", "Basamağı kaymış."
    return "bad", ""


# ---------------------------------------------------------------- terim

_SUFFIX = re.compile(r"(y?[iu]|s[iu]|l[ae]r([iu](n[iu])?)?|n?[iu]n|[dt][iu]r|y?l[ae])$")  # çekim eki (sade harflerle)
_GENERIC = {"islemi", "islem", "yontemi", "fonksiyonu", "fonksiyon", "kavrami", "ozelligi", "protokolu", "olayi", "teknigi",
            "denir", "adi", "terimi", "hatasi", "yasasi", "ilkesi", "bir"}
_PRIVATIVE = re.compile(r"(l[iu]|s[iu]z)(k|g[iu])?$")

# Birkaç harfle ayrılan ama karşıt olan ön ekler ve çiftler
_PAIRS = [("mikro", "makro"), ("hiper", "hipo"), ("endo", "ekzo"), ("intra", "inter"), ("intra", "extra"), ("mitoz", "mayoz"),
          ("adsorb", "absorb"), ("adsorp", "absorp"), ("anyon", "katyon"), ("homo", "hetero")]


def fold(text: str) -> str:
    """Karşılaştırma biçimi: küçük harf, noktalamasız ve Türkçe harfler sade ('Modülasyon' = 'modulasyon': İngilizce
    klavyeyle yazan da doğru yazmış sayılır)."""
    s = unicodedata.normalize("NFKD", normalize_for_match(str(text or "").replace("_", " ")))
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).split())


def forms(expected: str) -> list[str]:
    """Beklenen cevabın kabul edilen yazılışları: 'Devriği (Transpozu)' → devrigi transpozu, devrigi, transpozu;
    'os.rmdir()' → os rmdir, rmdir."""
    s = str(expected or "")
    out = [s, re.sub(r"\([^)]*\)", " ", s), *re.findall(r"\(([^)]{3,})\)", s)]
    if re.fullmatch(r"\w+(\.\w+)+\(?\)?", s.strip()):
        out.append(s.strip().rstrip("()").split(".")[-1])
    elif " / " in s:
        out += s.split(" / ")
    return list(dict.fromkeys(f for x in out if (f := fold(x))))


def _same_word(a: str, b: str) -> bool:
    """Aynı kelime: eşit ya da biri ötekinin çekim eki almış hali ('devre' = 'devreler')."""
    if a == b:
        return True
    a, b = sorted((a, b), key=len)
    return len(a) >= 4 and b.startswith(a) and bool(_SUFFIX.fullmatch(b[len(a):]))


def _opposite(a: str, b: str) -> bool:
    """Yazım hatası değil, başka anlam: -li / -siz çifti ('denetimli' ↔ 'denetimsiz') ya da karşıt ön ek ('mikro' ↔ 'makro')."""
    if any(a.startswith(x) and b.startswith(y) or a.startswith(y) and b.startswith(x) for x, y in _PAIRS):
        return True
    ma, mb = _PRIVATIVE.search(a), _PRIVATIVE.search(b)
    return bool(ma and mb) and ma[1][0] != mb[1][0] and a[:ma.start()][:4] == b[:mb.start()][:4]


def typo(a: str, b: str, limit: int | None = None) -> bool:
    """b yerine a yazılmış olabilir mi (yazım hatası)? Kısa kelimede hiç, 5+ harfte bir, 9+ harfte iki harf; ilk harf aynı
    ('senkron' / 'asenkron' yazım hatası değil), -li / -siz çifti değil."""
    n = min(len(a), len(b))
    k = (0 if n < 5 else 1 if n < 9 else 2) if limit is None else (limit if n >= 7 else 0)
    return a[:1] == b[:1] and not _opposite(a, b) and OSA.distance(a, b, score_cutoff=k) <= k


def judge_term(expected: str, text: str, vocab: frozenset[str] = frozenset()) -> tuple[str, str]:
    """Terim cevabı. vocab: nottaki kelimeler (fold biçiminde); yazılan kelime notta geçen BAŞKA bir kelimeyse yazım hatası
    sayılmaz ('nitrit' / 'nitrat')."""
    got = fold(text)
    if not got:
        return "bad", ""
    best = ("bad", "")
    for want in forms(expected):
        g, w = got.split(), want.split()
        if got.replace(" ", "") == want.replace(" ", "") or sorted(g) == sorted(w):
            return "good", ""
        left, extra = list(w), []
        for x in g:
            hit = next((y for y in left if _same_word(x, y)), None)
            left.remove(hit) if hit else extra.append(x)
        if not left and all(x in _GENERIC for x in extra):
            return "good", ""
        if left and len(left) == len(extra):  # aynı sayıda kelime: kalanlar yazım hatası mı, başka kelime mi?
            left_over = [next((y for y in left if typo(x, y)), None) for x in extra]
            if all(left_over) and not any(x in vocab for x in extra):
                best = ("near", "Yazımı biraz farklı.")
                continue
            if any(x in vocab for x in extra) or any(_opposite(x, y) for x in extra for y in left):
                best = best if best[0] == "near" else ("bad", "Bu başka bir terim.")
        elif left and not extra and best[0] != "near":
            best = ("near", "Eksik kaldı.")
    return best


@lru_cache(maxsize=64)
def vocab(doc: str) -> frozenset[str]:
    """Notun kelimeleri (fold biçiminde)."""
    from src.generation.generate import _load
    return frozenset(w for c in _load("chunks.jsonl") if c.get("doc") == doc for w in fold(c.get("text", "")).split())


# ---------------------------------------------------------------- hangi kart yazılabilir

_BITS = re.compile(r"[01]{3,}")
# Bir şeyin adını soran kök ("… ne ad verilir?")
_NAMING = re.compile(r"ne ad verilir|ne denir|adı nedir|hangi (terim|kavram|isim|ad)(le|la)?\b|(terim|kavram|isim)(le|la)? (nedir|hangisidir)|"
                     r"adlandırılır|olarak bilinir|kimdir|kısaltması nedir", re.I)
# Tek kelimelik cevapta bir varlığı soran kök ("… protokol hangisidir?"); durum, neden, evet / hayır soranlar yazılmaz
_THING = re.compile(r"(hangisidir|nedir)\?\s*$|\bhangi \w+", re.I)
_VAGUE = re.compile(r"nasıl|ne şekilde|kimin|birini yaz|\bm[ıiuü](d[ıiuü]r)?\?|durumu|statüsü|karşılığı|nedeni|ne tür|\bneden\b|birimi nedir", re.I)
# Kök ek istiyor ("hangi özelliğini") → cevabın yazılışı eke bağlı kalır
_CASED = re.compile(r"([^\W\d_]{3,}(n[ıiuü]n|[ıiuü]n[ıiuüae]|s[ıiuü]n[ıiuüae]|[dt][ıiuü]r|[ğ][ıiuü]|[a-zçğıöşü]mış|miş)|evet|hayır|azalır|artar)$", re.I)


def spec(q: dict) -> dict | None:
    """Kartın cevabı yazılabilir mi, nasıl? None: yalnızca çevrilen kart."""
    from src.cards import card_answer
    ans, text = card_answer(q).strip(), str(q.get("question", ""))
    if _BITS.fullmatch(ans.replace(" ", "")):
        return {"k": "bits", "unit": "", "words": 1}
    if qt := quantity(ans):
        asked = asked_unit(text)
        if not qt[1]:
            return {"k": "num", "unit": asked, "words": 1}
        return {"k": "num", "unit": asked if asked == qt[1] else "ask", "words": 1}
    if re.search(r"\d", ans) or not re.fullmatch(r"[^\W\d][\w.\-]*(\(\))?( [^\W\d][\w.\-]*){0,2}( ?\([^()\d]{3,}\))?|__\w+__\(\)", ans):
        return None
    words = len(re.sub(r"\([^)]*\)", " ", ans).split())
    if len(ans) > 36 or " ve " in ans or _VAGUE.search(text) or not (_NAMING.search(text) or words == 1 and _THING.search(text)):
        return None
    if _CASED.search(ans) and not _NAMING.search(text) or re.search(r"[dt][ıiuü]r$", ans) and len(ans) > 5:
        return None
    return {"k": "term", "unit": "", "words": words}


def check(it: dict, text: str, unit: str = "") -> tuple[str, str]:
    """judge'ın soru öğesiyle kullanımı: notun kelimeleri ve kodun hesapladığı değer öğeden alınır."""
    value = (it.get("check", {}).get("computed") or {}).get("value") if it["q"].get("compute") else None
    return judge(it["q"], text, unit, vocab(it.get("doc", "")), value)


def judge(q: dict, text: str, unit: str = "", vocab: frozenset[str] = frozenset(), value: str | None = None) -> tuple[str, str]:
    """Yazılan cevabın sonucu: ("good" | "near" | "bad", kısa not)."""
    from src.cards import card_answer
    ans, text, sp = card_answer(q).strip(), str(text or "")[:80].strip(), spec(q)
    if not sp or not text:
        return "bad", ""
    if sp["k"] == "bits":  # '0010' ile '10' aynı şey değil: rakam rakam
        a, b = re.sub(r"[\s.,]", "", ans), re.sub(r"[\s.,]", "", text)
        return ("good", "") if a == b else ("bad", "Baştaki sıfırlar da sayılır." if a.lstrip("0") == b.lstrip("0") else "")
    if sp["k"] == "num":
        return judge_number(ans, text, unit, str(q.get("question", "")), value)
    return judge_term(ans, text, vocab)
