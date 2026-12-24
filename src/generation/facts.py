"""Bilgi envanteri: notun sorulabilir cümleleri ve havuzun onlara dokunması.

Neden: tekrar, aynı örneğe yığılma ve kapsama tek kökten geliyordu. Üretim konunun parçalarından gider; aynı konu
adı aynı parçaları getirir (request.retrieve), paralel parçalar birbirini görmez ve model her seferinde notun en
göze çarpan cümlesini seçer (ders_2 orta 10: "send / TCP ACK / ödeme" üç soruda, "uzak hedefte ARP ağ geçidini
sorar" üç soruda). Adım 0: havuz hücre notunun %46'sına, ders_1'in %57'sine dokunuyor; Fizik'te 22 soru tek cümlede.
Çare: üretimin her parçasına o sayfaların havuzda ÇOK SORULMUŞ cümleleri ("anahtar yapma") ve sınavda zaten bulunan
bilgiler (yasak) yazılır; orta ve kolayda ayrıca AZ SORULMUŞ, birbirinden FARKLI cümleler odak olur (zorda değil:
sorulmamış cümlelerin çoğu tanım, zoru kolaylaştırır). request._focus, generate.focus_lines. API yok.

Bilgi = notun cümlesi ya da madde satırı (en az MIN_WORDS içerik sözcüğü; başlık, kısa satır ve yinelenen satır
ayıklanır). Soru bir cümleye, kanıt alıntılarından biri o cümleyle örtüşüyorsa dokunur (partial_ratio ≥ TOUCH)."""

from __future__ import annotations

import re
from collections import Counter

from rapidfuzz import fuzz

from src.textnorm import normalize_for_match as norm

MIN_WORDS = 4
MIN_CHARS = 25
TOUCH = 88  # Adım 0'daki eşik
# Havuzda bu kadar ve daha çok soruya dokunan cümle "çok sorulmuş": anahtar yapılmaz (adım olabilir). ders_2'de notun
# ana dersi ("send() dönüşü, TCP onayı ve 'ödeme tamamlandı' farklı başarı sınırlarıdır") 15 soruda, aynı notta hiç
# sorulmamış 11 cümle vardı.
OVERUSED = 5
TABLE_WORDS = 8  # bitiş noktalaması olmayan, bundan az sözcüklü satır tablo hücresi / başlığı sayılır
_SPLIT = re.compile(r"\n+|(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9\"“(])")
_BULLET = re.compile(r"^[\s•\-–*▪●◦·>]+")
_WORD = re.compile(r"\w{3,}")
_STOP = set("ve veya ile bir bu şu için gibi göre olan olarak ise daha çok kadar ancak sonra önce aynı başka her "
            "the and for with that this are from".split())


def sentences(text: str) -> list[str]:
    """Parça metninden sorulabilir cümleler (sırası korunur, yinelenen yok)."""
    out, seen = [], set()
    for raw in _SPLIT.split(text):
        s = _BULLET.sub("", raw).strip()
        if len(s) < MIN_CHARS or s.endswith((":", "?")) or (s.upper() == s and any(c.isalpha() for c in s)):
            continue  # kısa satır, başlık, notun kendi sorusu
        if not s.endswith((".", "!", ";", ")")) and len(s.split()) < TABLE_WORDS:
            continue  # tablo hücresi / başlığı ("Katman Temel soru Veri birimi / örnek")
        if sum(w.lower() not in _STOP for w in _WORD.findall(s)) < MIN_WORDS:
            continue
        key = norm(s)
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def quotes_of(it: dict) -> list[str]:
    q = it["q"]
    return [x for x in dict.fromkeys([q.get("evidence_quote")] + list(q.get("evidence_quotes") or []))
            if x and len(norm(x)) >= 15]


def touches(sentence: str, quotes: list[str]) -> bool:
    s = norm(sentence)
    return any(fuzz.partial_ratio(s, norm(x)) >= TOUCH for x in quotes)


def usage(cands: list[str], items: list[dict]) -> Counter:
    """Her aday cümleye dokunan havuz sorusu sayısı."""
    qs = [quotes_of(it) for it in items]
    return Counter({s: sum(touches(s, x) for x in qs if x) for s in cands})


def focus(cands: list[str], used: Counter, avoid: list[str], taken: set[str], k: int) -> list[str]:
    """En az sorulmuş k cümle: sınavdaki bilgilere (avoid) dokunanlar ve başka parçaya verilmişler (taken) hariç;
    eşitlikte notun sırası."""
    ok = [s for s in cands if s not in taken and not touches(s, avoid)]
    return sorted(ok, key=lambda s: used[s])[:k]


def overused(cands: list[str], used: Counter, k: int = 4) -> list[str]:
    """Havuzda en çok sorulmuş (≥ OVERUSED) cümleler, en çok sorulan önce."""
    return [s for s, n in used.most_common() if n >= OVERUSED and s in cands][:k]
