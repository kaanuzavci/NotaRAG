"""Zor soru çeşitleri kataloğu ve zor sınav planı.

Ama bunu iyi bir sistemsel hale getirmeliyiz: gerektiğinde birbirini tekrarlamayan tiplerde zor sorular." Önceki iki
yol tutmadı: model kalıbı kendisi seçince kavramsal notta sınav çoğunlukla I-II-III'lü öncül oldu (%17-44 zor),
kalıbı kod körlemesine atayınca kalıp malzemeye uymadı (%11). Burada her yuva notun malzeme haritasından
(src/generation/material.py, PROMPTS §2h) çeşide UYAN bir malzemeyle gelir; malzemesi olmayan çeşit atanmaz; bir
sınavda bir çeşit en çok TYPE_SHARE kadar (10 soruda 2).

Çeşitler (öncelik sırası: kendi ölçümlerimizde zor ya da zorca okunan 33 sorunun düzeneği + gerçek öğrenci verisi):
  multi_definition birden çok tanımı / ölçütü yeni bir durumda birlikte uygulama (bizde 8; kavramsal notun en iyisi)
  reverse_inference gözlemden nedene geri çıkarım (bizde 6; Fizik'te 6'nın 5'i) rule_application kuralı yeni
  sayılara / duruma uygulama, tuzaklı (bizde 2; "ortalama ↔ her paket") causal_chain 3-4 halkalı nedensel zincir
  (TurkishMMLU'da en güçlü zorlaştırıcı: sözel zincir −6,4 puan) matching eşleştirme discrimination notun ayırdığı,
  kolay karışan kavramları yeni bir senaryoda ayırt etme inference_limit verilenden ne çıkmaz (bizde 3) Hesap
  zinciri (bizde 8, formüllü notlarda) ayrı yoldan gelir (PROMPTS §2c, request._plan'ın hesap payı); kodla kurulan
  kombinasyon ve yanılgılı öncül öncüllü soru sınırına tabidir (request.COMBO_SHARE).
"""

from __future__ import annotations

import math
import random
import re
from collections import Counter
from functools import lru_cache

from src.textnorm import normalize_for_match as norm

TYPES = {
    "multi_definition": "Birden çok tanımı birlikte uygulama",
    "reverse_inference": "Ters çıkarım",
    "rule_application": "Kuralı yeni duruma uygulama",
    "causal_chain": "Nedensel zincir",
    "matching": "Eşleştirme",
    "story": "Hikâyeli eşleştirme",
    "discrimination": "Senaryoda ayırt etme",
    "inference_limit": "Çıkarım sınırı",
    "error_finding": "Hata bulma",  # deneme (PROMPTS §2n, generate.TRIAL_TYPES): ORDER'da yok, plan kurmaz
    "missing_info": "Eksik bilgi",  # deneme (§2n)
    # deneme: okumada zor çıkan 59 sorunun ortak biçimi: somut değerli durumda notun işlemi adım adım, bir adımda
    # bayraksız sınır, cevap son durum / değer (kısa değer şıklı zor istenmiş adaylar okumada %52 zor, cümle şıklılar
    # %14-26)
    "state_trace": "Durum izleme",
    # deneme: bağımlı 2-3 bilgiden zincir; ORDER'da yok
    "multi_hop": "Çok adımlı zincir",
}
# Zor plandaki çeşitler, verime göre: "senaryoda ayırt etme" çıkarıldı (bütün ölçümlerde 7 doğrulanmış soruda 0 zor,
# eşiğe yakını 1; ayırt etmeyi üç kavramlı eşleştirme yapıyor). Kod ve tarif duruyor (TYPES, §2j). "story":
# kavramların çalışma mantığı üç bölümlü bir hikâyede, bölümler kavramlarla eşleştirilir (matching.write_stories /
# build_story); eşleştirme gibi kuralla zor. 2026-11-23: okumada hiç zor çıkmayan biçimler zor plandan çıkarıldı:
# çoklu tanım, eşleştirme, hikâye. Kod ve tarifler duruyor; eşleştirme ve hikâye orta planda da yok (oraya eklemek
# ayrı ölçüm ister). Önceki sıra: ORDER_1022.
ORDER = ["inference_limit", "reverse_inference", "rule_application", "causal_chain"]
ORDER_1022 = ["inference_limit", "multi_definition", "reverse_inference", "rule_application", "causal_chain", "matching",
              "story"]
# Orta sınavın tipli planı: şablonların ORTA tarifi (PROMPTS §2o): yeni durum, kavram / kural adı kökte yok, tek
# kural, en çok iki adım, bağlı bilgi yok. Neden: orta istemi 2026-10-16'nın eski zor metniydi (generate.HARD_1016),
# düzey ölçüme kalıyordu; orta sınavlarda okumada 10 sorudan ~3'ü kolay (%60 / %67 / %90 / %67 orta, hedef %75).
# Eşleştirme ve hikâye kuralla zor: ortada yok (orta biçimi boşluk doldurma).
MEDIUM_ORDER = ["discrimination", "rule_application", "reverse_inference", "causal_chain", "inference_limit",
                "missing_info", "error_finding"]
CODE_BUILT = {"matching", "story"}  # soruyu kod kurar (story'de bölümleri model yazar, şıkları ve anahtarı kod)
# Kavram kümesinden kurulan çeşitler: bir küme sınavda bir kez (eşleştirme ya da hikâye; set_key)
SET_TYPES = {"matching", "story"}
TYPE_SHARE = 1 / 5  # bir sınavda bir çeşit en çok (10 soruda 2); fazlası son çare (request._Flow)
NEAR = 3  # malzemenin sayfası sınavın konularından en çok bu kadar sayfa uzakta olabilir
LINKS = 3  # yuva başına bağlanacak bilgi adayı (_links): model en az birini malzemeyle bağlı adımlarda kullanır
# Bağlantı puanı = ortak sözcüklerin ağırlığı (_weight: kütüphanedeki bütün notların parçalarında ters belge sıklığı,
# 0-1; 1 = parçalarda hiç geçmeyen). En az LINK_MIN: tek başına notların her yerinde geçen bir sözcükle ("veri", ~0,25)
# gelen ilgisiz bilgi alınmaz. Sık işlev sözcükleri hiç sayılmaz (_STOP).
LINK_MIN = 0.45
# İlk kullanımda en iyi bağlantının bu katından zayıfı alınmaz: RFC kuralına "Internet-Draft / RFC" ayrımından sonra
# yalnızca "standart" sözcüğüyle ASCII geliyordu. İkinci kullanım (plan, again) sıradakileri eşiksiz alır.
LINK_REL = 0.5
_STOP = {norm(w)[:5] for w in ("olarak", "veya", "gibi", "için", "daha", "kadar", "ancak", "sonra", "önce", "aynı", "başka",
                         "olan", "değil", "göre", "arasında", "yalnız", "bile", "bütün", "birlikte", "şekilde", "olur",
                         "olmayan", "örneğin", "hangi", "nasıl", "neden", "ayrıca", "diğer", "biri", "üzere",
                         "tarafından", "sırasında", "yapılır", "edilir")}
_IDF: dict[str, float] = {}  # sözcük → ağırlık; süreç içinde bir kez, kütüphanenin parçalarından (_weight)


def cap(n: int) -> int:
    """n soruluk sınavda bir çeşidin en çok soru sayısı."""
    return max(1, round(n * TYPE_SHARE))


def set_key(mid: str) -> str:
    """Yuva kimliğinin ("<belge>:<öğe>:<çeşit>") malzeme öğesi ("<belge>:<öğe>"); zaten öğeyse kendisi. Kavram
    kümesinden kurulan iki çeşit (SET_TYPES) aynı kümeyi bir sınavda bir kez kullanır: aynı üç kavramın eşleştirmesi
    ve hikâyesi aynı ayrımı iki kez sorardı."""
    head, _, tail = mid.rpartition(":")
    return head if head and tail in TYPES else mid


def type_of(q: dict, qid: str = "") -> str:
    """Sorunun çeşit anahtarı (sınır ve çeşitlilik için): kalıbı, hesap sorusunda "hesap". Notun kendi soruları ve
    kalıbı bilinmeyen (eski toplu üretim) sorular sınıra girmez (her biri ayrı): hocanın soruları zaten farklı
    biçimlerde; kalıpsız eski zor sorular tek çeşit sayılsaydı havuzda varken yeniden üretim (kredi) gerekirdi."""
    pat = str(q.get("pattern") or "")
    if pat == "own_question":
        return f"own:{qid}"
    if q.get("chain_id"):  # kodla kurulan soru: her program ayrı çeşit (2026-11-24; aynı
        return f"chain:{q['chain_id']}"        # programın durumları bir sınavda en çok sınır kadar)
    if pat.startswith("combo"):
        return "combo"
    return pat or ("hesap" if q.get("compute") else f"düz:{qid}")


def _quote(x: dict) -> str:
    return f'[s.{x["page"]}] «{x["quote"]}»'


def _statements(m: dict) -> list[dict]:
    """Malzemenin bütün cümleleri (bağlanacak bilgi adayları): {page, chunk, quote, line (istem satırı), body}."""
    out = [{**r, "line": f'- Rule: {r["rule"]} {_quote(r)}', "body": r["rule"]} for r in m["rules"]]
    out += [{**s, "line": f'- Fact: {s["claim"]} {_quote(s)}', "body": s["claim"]} for c in m["chains"] for s in c["steps"]]
    out += [{**t, "line": f'- {t["term"]}: {t["definition"]} {_quote(t)}', "body": f'{t["term"]} {t["definition"]}'}
            for s in m["term_sets"] for t in s["terms"]]
    out += [{**x, "line": f'- {" / ".join(x["concepts"])}: {x["difference"]} {_quote(x)}',
             "body": f'{" ".join(x["concepts"])} {x["difference"]}'} for x in m.get("contrasts") or []]
    return out


def _tokens(s: str) -> set[str]:
    """Bağlantı puanının sözcükleri: içerik sözcüklerinin 5 harflik kökleri (4 harften kısalar ve _STOP atılır) +
    kısaltmalar (LAN, MAN, RFC, IEEE). Kısaltmalar 2026-10-22'ye kadar 4 harften kısa diye hiç sayılmıyordu: "LAN,
    MAN, WAN" diye sınıflandıran kurala MAN / WAN / LAN tanımları değil "Bağlantı" tanımı bağlanıyordu."""
    from src.generation.combo import _stems
    return (_stems(s) - _STOP) | {norm(a) for a in re.findall(r"\b[A-ZÇĞİÖŞÜ]{2,6}\b", s)}


def _weights(chunks: list[dict]) -> dict[str, float]:
    """Sözcük → ağırlık (0-1): parçaların kaçında geçtiğinin ters belge sıklığı (log), hiç geçmeyenin ağırlığına
    bölünmüş. Parçalarda hiç geçmeyen sözcük (malzeme haritasının kendi anlatımı) bir parçada geçmiş sayılır ("").
    Parça yoksa (boş kurulum) her sözcük 0,5."""
    n, df = len(chunks), Counter(t for c in chunks for t in _tokens(c["text"]))
    if not n:
        return {"": 0.5}
    top = math.log((n + 1) / 0.5)
    return {"": math.log((n + 1) / 1.5) / top} | {t: math.log((n + 1) / (d + 0.5)) / top for t, d in df.items()}


def _weight(t: str) -> float:
    """Sözcüğün bağlantı ağırlığı: kütüphanedeki BÜTÜN notların parçalarına göre. Önceden yalnızca bu notun bilgilerindeki
    sıklıktı (1 / kaç bilgide geçtiği): kısa tanımlarda bir kez geçen "olduğu", "doğrudan", "dizisi", "standart" en
    ağır sayılıyordu. Genel sözcükler her derste geçer (hafif), konuya özgüler ("mesh", "RFC", "tampon") az notta
    (ağır)."""
    if not _IDF:
        from src import review_store as rs
        try:
            _IDF.update(_weights(list(rs.load_chunks().values())))
        except FileNotFoundError:
            _IDF.update(_weights([]))
    return _IDF.get(t, _IDF[""])


# Aynı alıntılar bir sınavda yüz binlerce kez karşılaştırılıyor
_norm = lru_cache(maxsize=20000)(norm)


@lru_cache(maxsize=20000)
def _tri(s: str) -> frozenset[str]:
    return frozenset(s[i:i + 3] for i in range(len(s) - 2))


def _may_match(a: str, b: str) -> bool:
    """a, b'nin bir parçasına %90 benzeyebilir mi (partial_ratio)? Ucuz ön eleme, sonucu değiştirmez: %90 benzerlikte iki
    parçanın farkı en çok 0,2 x uzunluk harftir ve her fark en çok üç üçlüyü bozar; kalan üçlüler b'de olmak zorunda."""
    return len(_tri(a) & _tri(b)) >= len(_tri(a)) - 0.6 * len(a)


def _same_fact(a: str, b: str) -> bool:
    """İki alıntı aynı bilgi mi: biri öbürünü içeriyor ya da neredeyse aynı (kısa parçada bulanık karşılaştırma yok)."""
    a, b = sorted((_norm(a), _norm(b)), key=len)
    if a in b:
        return True
    if len(a) < 15 or not (_may_match(a, b) or (len(a) == len(b) and _may_match(b, a))):
        return False
    from rapidfuzz import fuzz
    return fuzz.partial_ratio(a, b, score_cutoff=90) >= 90


def _links(m: dict, anchors: list[dict], text: str, k: int = LINKS, again: bool = False) -> list[dict]:
    """Malzemeye BAĞLANACAK başka bilgiler. Aday: notun öbür kuralları, zincir halkaları, tanımları, ayrımları; malzemenin
    bilgisini tekrarlayan alınmaz (_same_fact: "RFC" tanımının alıntısı RFC kuralınınkini içeriyordu). Puan: ortak
    sözcüklerin ağırlığı (_tokens, _weight); LINK_MIN altı alınmaz. Sıra: yakın sayfadakiler (en çok NEAR), sonra
    notun başka sayfalarındakiler; her grupta puanı yüksek olan önce. İlk kullanımda en iyinin LINK_REL katından
    zayıfı alınmaz; again (aynı malzemenin ikinci kullanımı): ilk kullanımın bağlantıları atlanır, sıradakiler
    eşiksiz. Neden: tek malzemeli yuvada model tek adımlı soru yazıyordu; kayıtlardaki 429 zor adayda 4+ adımlı
    çözümlerin %32'si zor ölçüldü, adımsızların %4'ü. İlgisiz bağlantıyı model tek soruya yapıştırıyordu ("belge
    RFC'dir ve 0x41 'A'dır"; hedefli denemede 9 sorunun 3'ü, §11)."""
    rows = [s for s in _statements(m) if not any(_same_fact(s["quote"], a["quote"]) for a in anchors)]
    rows = list({s["quote"]: s for s in rows}.values())
    want, page = _tokens(text), anchors[0]["page"]
    scored = []
    for s in rows:
        score = sum(_weight(t) for t in _tokens(s["body"]) & want)
        if score >= LINK_MIN:
            far = min(abs(s["page"] - a["page"]) for a in anchors) > NEAR
            scored.append((far, -score, abs(s["page"] - page), s["line"], s))
    ranked = sorted(scored, key=lambda x: x[:4])
    best = max((-x[1] for x in ranked), default=0)
    first = [x[-1] for x in ranked if -x[1] >= LINK_REL * best][:LINKS]
    if again:
        return [x[-1] for x in ranked if x[-1] not in first][:k]
    return first[:k]


def material_text(kind: str, item: dict, m: dict, skip: int = 0, link: bool = True,
                  slot_type: str = "") -> tuple[str, list[dict]]:
    """Yuvanın istem metni (§2j'nin "Material" bloğu: malzeme + bağlanacak bilgiler, _links) ve dayandığı alıntılar
    (sayfa / parça: bağlam bunlardan; bağlanan bilgilerin sayfaları da). skip: malzemenin aynı çeşitte ikinci
    kullanımı (plan, again; 0 değilse): ilk kullanımın bağlı bilgileri atlanır, sıradakiler alınır; geriye bağlı bilgi
    kalmazsa ("", []): yuva kurulmaz. link=False (orta, §2o): bağlanacak bilgi yok, soru tek kurala dayanır.
    slot_type "discrimination" ve kavram kümesi: tanımlar birlikte uygulanmaz, durumda biri işler."""
    if kind == "terms" and slot_type == "discrimination":
        lines = ["Concepts the notes define (exactly one of them is at work in the case):"]
        lines += [f"- {t['term']}: {t['definition']} {_quote(t)}" for t in item["terms"]]
        return "\n".join(lines), item["terms"]
    if kind == "chain":
        lines = ["Chain (each step's result is the next step's cause or condition):"]
        lines += [f"{i + 1}. {s['claim']} {_quote(s)}" for i, s in enumerate(item["steps"])]
        anchors = item["steps"]
    elif kind == "rule":
        lines = [f"- Rule ({item['kind']}): {item['rule']} {_quote(item)}"]
        if item.get("trap"):
            lines.append(f"- Typical wrong application (the trap): {item['trap']}")
        anchors = [item]
    elif kind == "contrast":
        lines = [f"- Concepts the notes distinguish: {' / '.join(item['concepts'])}",
                 f"- What tells them apart: {item['difference']} {_quote(item)}"]
        anchors = [item]
    else:  # terms: birlikte uygulanacak 2-3 tanım
        lines = ["Definitions or criteria to apply together:"]
        lines += [f"- {t['term']}: {t['definition']} {_quote(t)}" for t in item["terms"]]
        anchors = item["terms"]
    if not link:
        return "\n".join(lines), anchors
    links = _links(m, anchors, "\n".join(lines), again=bool(skip))
    if skip and not links:
        return "", []
    if links:
        lines += ["Statements to LINK with it (nearest pages first; use one only if the single answer depends on it; "
                  "otherwise build on two statements of the material):"] + [s["line"] for s in links]
    return "\n".join(lines), anchors + links


def _definition_group(s: dict, rnd: random.Random) -> list[dict]:
    """Birlikte uygulanacak 2-3 tanım: kolay karışan bir çift + (varsa) bir tane daha."""
    terms = s["terms"]
    for t in terms:
        mate = next((u for u in terms if u is not t and t.get("confusable_with")
                     and t["confusable_with"].lower() in u["term"].lower()), None)
        if mate:
            rest = [u for u in terms if u is not t and u is not mate]
            return [t, mate] + rnd.sample(rest, min(1, len(rest)))
    return rnd.sample(terms, min(3, len(terms)))


def _confusion(s: dict) -> float:
    """Eşleştirme kümesinin sırası (küçük önce): kavramlar birbirine ne kadar karışır. Önce üç kavramlı kümeler (bu
    notlarda klasik karışanlar üçlü: simplex / half / full, LAN / MAN / WAN, syntax / semantics / timing), sonra
    tanımları en çok benzeyen. 2026-10-22 denemesi: üçlü syntax / semantics / timing zorca okundu, dört topoloji
    kolay (kavramlar birbirine benzemiyor). Tanım benzerliği tek başına yetmiyor (topoloji tanımları da sözcük
    paylaşıyor)."""
    import itertools

    from rapidfuzz import fuzz
    sims = [fuzz.token_set_ratio(norm(a["definition"]), norm(b["definition"]))
            for a, b in itertools.combinations(s["terms"], 2)]
    return (len(s["terms"]) != 3) - (sum(sims) / len(sims) / 100 if sims else 0)


def candidates(materials: dict[str, dict], sources: dict[str, list], rnd: random.Random,
               types: list[str] | None = None) -> dict[str, list[dict]]:
    """Çeşit → aday yuvalar. Her aday: {type, doc, mid, topic, kind, item, distance}. Malzemenin sayfası sınavın
    bir konusunun bulunan sayfalarına en çok NEAR uzaktaysa aday olur; konu en yakın olandır. types: istenen çeşitler
    (verilmezse zor plan, ORDER)."""
    out = {t: [] for t in types or ORDER}
    for doc, m in materials.items():
        tops = {t: [r["page"] for r in refs if r["doc"] == doc] for t, refs in sources.items()}
        tops = {t: p for t, p in tops.items() if p}
        if not tops:
            continue

        def place(pages: list[int]) -> tuple[str, int] | None:
            best = min(((min(abs(p - q) for p in pages for q in tp), t) for t, tp in tops.items()), default=None)
            return (best[1], best[0]) if best and best[0] <= NEAR else None

        def add(kind_t: str, kind: str, item: dict, mid: str, pages: list[int], rank: float = 0) -> None:
            spot = place(pages)
            if spot and kind_t in out:  # planda olmayan çeşit (ORDER) aday olmaz
                out[kind_t].append({"type": kind_t, "doc": doc, "mid": f"{doc}:{mid}:{kind_t}", "topic": spot[0],
                                    "distance": spot[1], "kind": kind, "item": item, "material": m, "rank": rank})

        for s in m.get("term_sets") or []:
            pages = [t["page"] for t in s["terms"]]
            # 3 kavram: dört durum. Önce karışan kümeler (_confusion)
            add("matching", "set", s, s["id"], pages, rank=_confusion(s))
            add("story", "set", s, s["id"], pages, rank=_confusion(s))
            group = _definition_group(s, rnd)
            add("multi_definition", "terms", {"terms": group, "id": s["id"]}, s["id"], [t["page"] for t in group])
            add("discrimination", "terms", {"terms": group, "id": s["id"]}, s["id"], [t["page"] for t in group])
        for c in m.get("chains") or []:
            pages = [st["page"] for st in c["steps"]]
            add("causal_chain", "chain", c, c["id"], pages)
            add("reverse_inference", "chain", c, c["id"], pages)
        for r in m.get("rules") or []:
            if r.get("trap"):
                add("rule_application", "rule", r, r["id"], [r["page"]])
                add("error_finding", "rule", r, r["id"], [r["page"]])
                add("state_trace", "rule", r, r["id"], [r["page"]])
            add("inference_limit", "rule", r, r["id"], [r["page"]])
            add("missing_info", "rule", r, r["id"], [r["page"]])  # kural, eşik ya da sınıflandırma ölçütü
            if r["kind"] in ("condition", "formula"):
                add("reverse_inference", "rule", r, r["id"], [r["page"]])
        for x in m.get("contrasts") or []:
            add("discrimination", "contrast", x, x["id"], [x["page"]])
    for t in out:
        rnd.shuffle(out[t])
    return out


def plan(materials: dict[str, dict], sources: dict[str, list], ask: int, n_exam: int, used: set[str] = frozenset(),
         seed: str = "", per_type: int | None = None, types: list[str] | None = None,
         banned: set[str] = frozenset(), level: str = "hard") -> list[dict]:
    """Zor sınavın tipli yuvaları (en çok ask tane; level "medium": orta sınavın, types = MEDIUM_ORDER, bağlı bilgi yok,
    aynı malzeme aynı çeşitte ikinci kez kurulmaz). Çeşitler sırayla birer birer: her çeşitten en çok per_type aday
    (varsayılan 2 × cap: sınava cap kadarı girer, kalanı doğrulamada elenenlerin yerini tutar). Aynı malzeme bir
    planda bir kez; havuzda daha önce kullanılmış malzeme (used, sorunun "material" alanı) sona kalır: aynı nottan
    ikinci zor sınav başka malzemeye gider. Konular sırayla dolar (her çeşit aynı konuya yığılmasın). banned: bu
    sınavda zaten kullanılmış yuvalar (havuzdan seçilen eşleştirmeler, ilk turun yuvaları): hiçbir aşamada alınmaz.
    Kavram kümesinden kurulan çeşitlerde (SET_TYPES) küme de bir kez: eşleştirmesi kurulan ya da yasaklı (banned'da
    yuva ya da küme kimliği) küme hikâyeye gitmez, tersi de."""
    rnd = random.Random(seed)
    cands = candidates(materials, sources, rnd, types)
    per_type = per_type or 2 * cap(n_exam)
    slots, taken, seen_items, topic_load = [], Counter(), set(), Counter()
    banned_sets = {set_key(b) for b in banned}
    # Önce bütün çeşitlerde kullanılmamış malzeme, sonra (yetmezse) havuzda kullanılmış, en son aynı malzeme aynı çeşitte
    # ikinci kez, sıradaki bağlı bilgilerle (again; link_skip). Neden: ders_1'de 20 soruluk planın 50 adayının 19'u
    # malzeme bitince eski yola (v3) düşüyordu (5 kural, 1 zincir); bağlı bilgi farklı olunca soru da farklı. Eşleştirme
    # ikinci kez kurulmaz.
    phases = ((False, False), (True, False), (True, True)) if level == "hard" else ((False, False), (True, False))
    for allow_used, again in phases:
        progress = True
        while len(slots) < ask and progress:
            progress = False
            for t in types or ORDER:
                # eşleştirme ve hikâye kuralla zor sayılır (yedeğe gerek yok): sınava girecek kadar, en çok cap(n)
                if len(slots) >= ask or taken[t] >= (cap(n_exam) if t in CODE_BUILT else per_type):
                    continue
                have = {s["mid"] for s in slots}
                sets = {set_key(s["mid"]) for s in slots if s["type"] in SET_TYPES} | banned_sets
                if again:
                    fresh = [{**c, "mid": f"{c['mid']}:2", "link_skip": LINKS} for c in cands[t]
                             if t not in CODE_BUILT and c["mid"] in have and f"{c['mid']}:2" not in have]
                else:
                    fresh = [c for c in cands[t] if c["mid"] not in have and c["mid"] not in banned
                             and (allow_used or c["mid"] not in used)
                             and (t not in SET_TYPES or set_key(c["mid"]) not in sets)]
                if not fresh:
                    continue
                # aynı malzeme öğesi başka çeşitte kullanıldıysa ve başkası varsa onu seç; eşleştirmede karışan küme
                # önce (rank, _confusion); konular dengeli
                fresh.sort(key=lambda c: ((c["doc"], c["item"].get("id")) in seen_items, c.get("rank", 0),
                                          topic_load[c["topic"]], c["distance"]))
                c = fresh[0]
                slots.append(c)
                taken[t] += 1
                topic_load[c["topic"]] += 1
                seen_items.add((c["doc"], c["item"].get("id")))
                progress = True
    return slots
