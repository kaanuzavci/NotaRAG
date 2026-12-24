"""Zincirli hesap sorularında birim dönüşümü.

Programın kök şablonunda birim zaten yazılı ("{prop_ms} ms", "{speed_mbps} Mbit/s", "{packet_bits} bit"). Kod, bir
durumda verilen değerlerden en çok DONUSUM_EN_COK tanesini aynı ailenin başka birimiyle yazar (40000 bit → 5000 bayt,
20 ms → 20000 µs, 4 Mbit/s → 4000 kbit/s); isterse cevabı da başka birimde sorar ("kaç ms" → "kaç s", dört şık
birlikte çevrilir). Program her zaman ÖZGÜN değerlerle çalışır: anahtar dönüşümden etkilenmez, yalnızca öğrencinin
önündeki sayı ve birim değişir (LLM çağrısı yok, anahtar kurgu gereği doğru kalır).

Kurallar (yanlış ya da tuhaf soru çıkmasın diye):
  - yalnızca tablodaki birimler; MB / KB gibi 1000 ↔ 1024 belirsizliği olanlar çevrilmez;
  - yeni sayı ekranda tam yazılabilmeli (number_text geri okununca aynı değer), 0,001 ile 10.000.000 arasında;
  - "{t}. ms" gibi sıra bildiren yazım ("kaçıncı ms") çevrilmez; aynı alan kökte iki kez geçiyorsa çevrilmez;
  - birimin ardından gelen ek: zaman / hız / frekans birimlerinin hepsi aynı sesle biter (saniye, hertz), kesme
    işaretli ek ("ms'de") korunur; veri birimlerinde (bit ↔ bayt) ek uyumu bozulacağı için yalnızca boşluk / noktalama.
Bu modül işçi süreçte de çalışır (chain_model._chain_worker): yalnızca saf işlevler."""

from __future__ import annotations

import math
import re

DONUSUM_EN_COK = 2      # bir soruda en çok kaç verilen değer başka birimle yazılır
DONUSUM_PAYI = 0.75     # durumların bu payında dönüşüm denenir (kalanı notun birimleriyle kalır)
CEVAP_PAYI = 0.35       # dönüşümlü sorularda cevabın da başka birimde sorulma olasılığı
# yeni sayı ders kitabındaki gibi doğal kalsın: 0,1 ≤ değer < 100.000, en çok 6 karakter (ilk sınamada "8000000 ns",
# "2000000 kHz", "0,008 Gbit/s" çıkmıştı); bit ve bayt tam sayı ("her sembol 0,625 bayt" anlamsız)
EN_KUCUK, EN_BUYUK, EN_UZUN = 0.1, 1e5, 6
_TAM = {"bit", "bayt"}

# aile → biçim → [(birim, tabana katsayı)], küçükten büyüğe
AILELER: dict[str, dict[str, list[tuple[str, float]]]] = {
    "zaman": {"kısa": [("ns", 1e-9), ("µs", 1e-6), ("ms", 1e-3), ("s", 1.0)],
              "uzun": [("nanosaniye", 1e-9), ("mikrosaniye", 1e-6), ("milisaniye", 1e-3), ("saniye", 1.0)]},
    "hız": {"kısa": [("bit/s", 1.0), ("kbit/s", 1e3), ("Mbit/s", 1e6), ("Gbit/s", 1e9)],
            "bps": [("bps", 1.0), ("kbps", 1e3), ("Mbps", 1e6), ("Gbps", 1e9)]},
    "veri": {"kısa": [("bit", 1.0), ("bayt", 8.0), ("kbit", 1e3), ("Mbit", 1e6)]},
    "frekans": {"kısa": [("Hz", 1.0), ("kHz", 1e3), ("MHz", 1e6), ("GHz", 1e9)]},
    "uzunluk": {"kısa": [("m", 1.0), ("km", 1e3)], "uzun": [("metre", 1.0), ("kilometre", 1e3)]},
}
_ESLER = {"μs": "µs"}  # aynı birimin başka yazımı (Yunanca mu)
TABLO = {u: (aile, bicim, k) for aile, b in AILELER.items() for bicim, us in b.items() for u, k in us}
_EK_UYUMLU = {"zaman", "hız", "frekans"}  # birim adları aynı sesle biter: ek değişmez
_HARF = "a-zçğıöşüA-ZÇĞİÖŞÜ"
_BIRIMLER = sorted(list(TABLO) + list(_ESLER), key=len, reverse=True)
_BIRIM_RE = "|".join(re.escape(u) for u in _BIRIMLER)
# "{alan} birim" — ardından ek / noktalama / satır sonu; "{alan}. birim" (sıra) eşleşmez
_ALAN_RE = re.compile(rf"\{{(\w+)\}}( +)({_BIRIM_RE})(?=$|[\s.,;:?!)’']|[{_HARF}])")
_SORU_RE = re.compile(rf"(\bkaç +)({_BIRIM_RE})(?=$|[\s.,;:?!)’']|[{_HARF}])")


def _birim(u: str) -> str:
    return _ESLER.get(u, u)


def _ek_uygun(aile: str, stem: str, end: int, uzun: bool) -> bool:
    """Birimin ardındaki karakter bu ailede korunabilir mi?"""
    nxt = stem[end:end + 1]
    if not nxt or nxt.isspace() or nxt in ".,;:?!)":
        return True
    if nxt in "’'":
        return aile in _EK_UYUMLU
    return aile == "zaman" and uzun  # "milisaniyelik" → "saniyelik": yalnızca "saniye" ile biten uzun adlar


def sayi_metni(v: float, number_text) -> str | None:
    """Ekranda tam yazılabiliyorsa metni (yuvarlanıp başka sayıya dönmesin)."""
    if v == 0 or not (EN_KUCUK <= abs(v) < EN_BUYUK):
        return None
    v = float(f"{v:.12g}")
    t = number_text(int(v) if v.is_integer() else v)
    try:
        back = float(t.replace(",", "."))
    except ValueError:
        return None
    return t if math.isclose(back, v, rel_tol=1e-9) and len(t.lstrip("-")) <= EN_UZUN else None


def cevir(v: float, kaynak: str, hedef: str) -> float:
    return float(f"{v * TABLO[kaynak][2] / TABLO[hedef][2]:.12g}")


def hedefler(v, kaynak: str, number_text) -> list[tuple[str, float, str]]:
    """Aynı aile ve biçimde, değeri ekranda tam yazılabilen öteki birimler → [(birim, yeni değer, metin)]."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or kaynak not in TABLO:
        return []
    aile, bicim, _ = TABLO[kaynak]
    out = []
    for u, _k in AILELER[aile][bicim]:
        if u == kaynak:
            continue
        nv = cevir(v, kaynak, u)
        if u in _TAM and not nv.is_integer():
            continue
        t = sayi_metni(nv, number_text)
        if t is not None:
            out.append((u, int(nv) if nv.is_integer() else nv, t))
    return out


def adaylar(stem: str, shown: dict, number_text) -> list[dict]:
    """Kökte birimiyle yazılı ve çevrilebilir alanlar."""
    out = []
    for m in _ALAN_RE.finditer(stem):
        alan, birim = m.group(1), _birim(m.group(3))
        if stem.count("{" + alan + "}") != 1 or alan not in shown:
            continue
        aile, bicim, _ = TABLO[birim]
        if not _ek_uygun(aile, stem, m.end(3), bicim == "uzun"):
            continue
        h = hedefler(shown[alan], birim, number_text)
        if h:
            out.append({"alan": alan, "birim": birim, "aile": aile, "span": m.span(3), "hedefler": h})
    return out


def soru_birimi(stem: str, unit: str) -> dict | None:
    """Kökte "kaç <birim>" bir kez geçiyor ve şıkların birimi o birimse cevap birimi çevrilebilir."""
    u = _birim((unit or "").strip())
    ms = list(_SORU_RE.finditer(stem))
    if u not in TABLO or len(ms) != 1 or _birim(ms[0].group(2)) != u:
        return None
    aile, bicim, _ = TABLO[u]
    if not _ek_uygun(aile, stem, ms[0].end(2), bicim == "uzun"):
        return None
    return {"birim": u, "span": ms[0].span(2), "aile": aile}


def plan(stem: str, shown: dict, unit: str, outs: list, rnd, number_text) -> dict | None:
    """Bir durum için dönüşüm planı: {"stem", "shown_extra", "unit", "outs" (cevap birimi değiştiyse yeni değerler),
    "donusumler": [{alan, kaynak, hedef, eski, yeni}], "cevap": {kaynak, hedef} | None}. Dönüşüm yoksa None."""
    if rnd.random() >= DONUSUM_PAYI:
        return None
    ad = adaylar(stem, shown, number_text)
    rnd.shuffle(ad)
    secilen, aileler = [], set()
    for a in ad:  # önce farklı ailelerden (aynı soruda iki ayrı dönüşüm daha öğretici)
        if len(secilen) < DONUSUM_EN_COK and a["aile"] not in aileler:
            secilen.append(a)
            aileler.add(a["aile"])
    if len(secilen) < min(DONUSUM_EN_COK, len(ad)) and rnd.random() < 0.5:
        secilen += [a for a in ad if a not in secilen][:DONUSUM_EN_COK - len(secilen)]
    cevap = None
    sb = soru_birimi(stem, unit)
    if sb and (not secilen or rnd.random() < CEVAP_PAYI):
        nums = [o for o in outs if not isinstance(o, bool) and isinstance(o, (int, float))]
        if len(nums) == len(outs):
            hs = hedefler(outs[0], sb["birim"], number_text)
            for u, _v, _t in rnd.sample(hs, k=len(hs)):
                yeni = [cevir(o, sb["birim"], u) for o in outs]
                if all(sayi_metni(y, number_text) for y in yeni):
                    cevap = {"kaynak": sb["birim"], "hedef": u, "span": sb["span"], "outs": yeni}
                    break
    if not secilen and not cevap:
        return None
    extra, donusumler, edits = {}, [], []
    for a in secilen:
        u, nv, _t = rnd.choice(a["hedefler"])
        edits.append((a["span"], u))
        extra[a["alan"]] = nv
        donusumler.append({"alan": a["alan"], "kaynak": a["birim"], "hedef": u, "eski": shown[a["alan"]], "yeni": nv})
    if cevap:
        edits.append((cevap["span"], cevap["hedef"]))
    new = stem
    for (s, e), u in sorted(edits, key=lambda x: -x[0][0]):
        new = new[:s] + u + new[e:]
    unit_out = unit
    if cevap:
        lead = unit[: len(unit) - len(unit.lstrip())]
        unit_out = lead + cevap["hedef"]
    return {"stem": new, "shown_extra": extra, "unit": unit_out, "outs": cevap["outs"] if cevap else None,
            "donusumler": donusumler, "cevap": {k: cevap[k] for k in ("kaynak", "hedef")} if cevap else None}


def aciklama(pl: dict, key, number_text) -> tuple[list[str], list[str]]:
    """Çözüm adımlarına eklenecek satırlar: (başa: birimleri eşitle, sona: sonucu istenen birime çevir)."""
    bas = [f"Birimleri eşitle: {number_text(d['yeni'])} {d['hedef']} = {number_text(d['eski'])} {d['kaynak']}."
           for d in pl["donusumler"]]
    son = []
    if pl.get("cevap") and isinstance(key, (int, float)) and not isinstance(key, bool):
        c = pl["cevap"]
        son.append(f"Sonucu istenen birime çevir: {number_text(key)} {c['kaynak']} = "
                   f"{number_text(cevir(key, c['kaynak'], c['hedef']))} {c['hedef']}.")
    return bas, son
