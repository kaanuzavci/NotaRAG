"""Soru şablonları kataloğu ve bir sorunun açısı.


Açı = (şablon, düzey). 4.1: not tükenince aynı bilgi o öğrencinin görmediği bir açıyla sorulur; aynı bilgi aynı
açıdan yalnızca son çare (request.py, öğrencinin gördükleri). Düzey sorunun etkin düzeyidir (ölçüm;
difficulty.apply): öğrencinin karşılaştığı düzey üreticinin iddiası değil.
"""

from __future__ import annotations

TEMPLATES = {
    "tanima": "Tanıma",
    "eslestirme": "Eşleştirme",
    "siniflandirma": "Sınıflandırma ve ayırt etme",
    "kural": "Kuralı uygulama",
    "sonuc": "Sonuç bulma",
    "geriye": "Geriye çıkarım",
    "yargilar": "Yargılar",
    "cikarim_siniri": "Çıkarım sınırı",
    "eksik_bilgi": "Eksik bilgi",
    "hata_bulma": "Hata bulma",
}
# Tarifi olan düzeyler: tanımanın zoru (tek bilgi, tek karar) ve çıkarım sınırının kolayı (olumsuz kökle tanıma) yok
LEVELS = {t: ("easy", "medium", "hard") for t in TEMPLATES} | {"tanima": ("easy", "medium"),
                                                                "cikarim_siniri": ("medium", "hard")}

# Bugünkü kalıplar → şablon. Kalıpsız sorular (belge yüklenirken üretilenler, eski toplu üretim) tanıma sayılır.
# Eski deney kalıpları da eşlenir: hidden_method (yöntemi söylenmeyen kural), multi_condition (koşulları sağlayan durum).
_FROM_PATTERN = {
    "own_question": "tanima", "cloze": "tanima",
    "matching": "eslestirme", "story": "eslestirme",
    "discrimination": "siniflandirma", "multi_definition": "siniflandirma", "multi_condition": "siniflandirma",
    "rule_application": "kural", "hidden_method": "kural",
    "causal_chain": "sonuc", "chain": "sonuc",
    "reverse_inference": "geriye",
    "misconception_premises": "yargilar",
    "inference_limit": "cikarim_siniri",
    "missing_info": "eksik_bilgi",
    "error_finding": "hata_bulma",
}


def template_of(q: dict) -> str:
    """Sorunun şablonu: kendi "template" alanı (yeni sorular), yoksa kalıbından; kodla kurulan kombinasyon (combo_*)
    yargılar, hesap sorusu kuralı uygulama, kalıpsız soru tanıma."""
    if q.get("template") in TEMPLATES:
        return q["template"]
    pat = str(q.get("pattern") or "")
    if pat.startswith("combo"):
        return "yargilar"
    if pat in _FROM_PATTERN:
        return _FROM_PATTERN[pat]
    return "kural" if q.get("compute") else "tanima"


def angle(q: dict) -> tuple[str, str]:
    """Sorunun açısı: (şablon, etkin düzey)."""
    return template_of(q), q.get("difficulty") or "?"
