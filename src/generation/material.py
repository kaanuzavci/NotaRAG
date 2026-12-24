"""Zor soru malzeme haritası (PROMPTS.md §2h): bir notun zor soru çeşitlerine yarayan malzemesi, not başına bir istek.

Neden: model kalıbı kendisi seçince kavramsal notta zor sınav çoğunlukla I-II-III'lü öncül sorusu oluyordu, kalıbı
kod körlemesine atayınca kalıp malzemeye uymuyordu (%11). Burada model soru YAZMAZ, malzemeyi çıkarır; her alıntıyı
kod notta arar (bulunamayan atılır). Zor plan (src/generation/hard_types.py) her yuvaya bir çeşit ve bir malzeme
verir; eşleştirme sorusunu kod kurar (src/generation/matching.py), öbür çeşitleri üretici malzemeyle yazar (§2j).

  - term_sets: birlikte tanımlanan 3-6 kavram (terim + terimsiz tanım + en kolay karışan terim; kümenin dışından
    karışabilecek gerçek terimler): eşleştirme ve "birden çok tanımı birlikte uygulama";
  - chains: 3-4 halkalı neden-sonuç zinciri: nedensel zincir, ters çıkarım;
  - rules: yeni duruma / sayıya uygulanabilen kural, formül, eşik, sınıflandırma ölçütü + tipik yanlış uygulama:
    kuralı uygulama, çıkarım sınırı;
  - contrasts: notun ayırdığı, kolay karışan kavramlar + farkları: senaryoda ayırt etme.

Önbellek data/material/<belge>_<dil>.json; yanıt ayrıca llm.sqlite'ta (aynı istem yeniden ödenmez).
Kullanım: python -m src.generation.material <belge> [--dil tr] [--yeniden | --bolum (eski haritaya yalnızca bölümler)]
"""

from __future__ import annotations

import json
import re
import sys

from rapidfuzz import fuzz

from src import config
from src import review_store as rs
from src.generation.combo import _doc_chunks, _stems
from src.generation.generate import LANG_NAMES, _render
from src.llm.router import call, parse_json
from src.prompts import load_prompt
from src.textnorm import normalize_for_match as norm
from src.verification.checks import locate_evidence

DIR = config.DATA_DIR / "material"
KINDS = ("formula", "threshold", "condition", "classification")
# "Kavram | Tanım" tablosu başlığı (slaytlarda: "Kavram Tanım ve basit örnek", "Kavram İşlev"). Notun tamamı tek
# istekte verilince model bu tabloların bir kısmını atlıyordu: kümesi çıkmayan tablo sayfaları için odaklı ikinci
# istek.
TABLE = re.compile(r"(?im)^\s*(kavram|terim)(lar)?\b[^\n]{0,30}\b(tanım|işlev|anlam|açıklama)")
MAX_TABLE_PAGES = 8  # odaklı istek en çok bu kadar sayfa (sayfa başına ~0,005 $)
# Uzun notta bölüm bölüm de çıkarım: tek istekte model uzun notun malzemesini az çıkarıyordu (hücre notu 83 slayt: 2
# küme, 4 kural, 2 zincir; atılan 0-2), ince haritada aynı öğe birden çok çeşitte kullanılıp aynı sınavda bir soru
# öbürünün cevabını veriyordu. Tüm-not isteği AYNEN kalır (iki bölüme yayılan zincir kaybolmasın); SECTION_MIN'den
# uzun notta ayrıca en çok SECTION_PAGES sayfalık eşit bölümler sorulur, sonuçlar tekrarsız birleşir. Öğe sayısı not
# uzunluğuyla artmıyordu (Fizik 20 sayfa: 9 öğe, hücre 71 sayfa: 11) → eşik 15.
SECTION_PAGES = 15
SECTION_MIN = 15  # bu kadar sayfa ve altı: yalnızca tüm-not isteği (tek bölüm tüm notun aynısı olurdu)


def path_of(doc: str, language: str = "tr"):
    return DIR / f"{doc}_{language}.json"


def load(doc: str, language: str = "tr") -> dict | None:
    """Önbellekteki harita (yoksa None: çıkarılmamış). Eski haritalardaki ayırt edilemeyen terimler burada da elenir."""
    p = path_of(doc, language)
    if not p.exists():
        return None
    m = json.loads(p.read_text(encoding="utf-8"))
    sets = [{**s, "terms": _told(s["terms"])} for s in m.get("term_sets") or []]
    return {**m, "term_sets": [s for s in sets if len(s["terms"]) >= 3]}


def _bare(t: dict) -> bool:
    """Not terimin yalnızca adını mı anıyor: alıntıda terimden (ve madde numarasından) başka sözcük yok."""
    return not {w for w in norm(t["quote"]).split() if not w.isdigit()} - set(norm(t["term"]).split())


def _told(terms: list[dict]) -> list[dict]:
    """Kümede adından başka bir şey söylenmeyen iki ya da daha çok terim varsa onlar atılır: tanımlarını model kendi
    bilgisinden yazar, nota göre birbirinden ayrılamazlar. Tek yalın terim kalır: öbürlerinin tanımı notta olduğu
    için o da ayrılır."""
    bare = [t for t in terms if _bare(t)]
    return [t for t in terms if t not in bare] if len(bare) >= 2 else terms


def _leaks(definition: str, term: str) -> bool:
    """Tanım kendi terimini ele veriyor mu: terimin bir içerik sözcüğünün kökü (5 harf) ya da kısaltması tanımda
    geçiyor. Eşleştirmede böyle bir tanım cevabı kendisi söyler. Başka bir terimin sözcüğü geçebilir ("tampon: bekleyen
    paketleri tutan bellek" — "paket" kümenin başka terimi): o cevabı ele vermez, karıştırır."""
    if _stems(term) & _stems(definition):
        return True
    words = set(norm(definition).split())
    return any(len(w) >= 2 and w.isupper() and w.lower() in words for w in str(term).split())


def _clean_terms(raw: list, dc: list[dict]) -> list[dict]:
    out = []
    for t in raw or []:
        if not isinstance(t, dict) or not str(t.get("term", "")).strip() or not str(t.get("definition", "")).strip():
            continue
        kind, c = locate_evidence(str(t.get("quote", "")), dc)
        if not kind:
            continue
        out.append({"term": str(t["term"]).strip(), "definition": str(t["definition"]).strip(),
                    "quote": t["quote"], "page": c["page"], "chunk": c["id"],
                    "confusable_with": str(t.get("confusable_with") or "").strip(),
                    "leak": _leaks(t["definition"], t["term"])})
    return out


def clean(raw: dict, dc: list[dict]) -> tuple[dict, dict]:
    """Modelin yanıtı → alıntıları notta bulunan, kullanılabilir malzeme (+ atılan sayıları). Kurallar:
    - her öğenin alıntısı notta bulunmalı (locate_evidence; birebir ya da çok yakın);
    - term_sets: tanımı terimi ele vermeyen (_leaks) en az 3 terim; dış terimler de aynı denetimden;
    - chains: alıntısı bulunan en az 3 halka (bulunamayan halka zinciri koparır: zincir o halkada biter);
    - rules / contrasts: alıntısı bulunan; contrasts en az iki ayrı kavram."""
    dropped = {"term_sets": 0, "terms": 0, "chains": 0, "rules": 0, "contrasts": 0}
    sets = []
    for s in raw.get("term_sets") or []:
        if not isinstance(s, dict):
            continue
        good = [t for t in _clean_terms(s.get("terms"), dc) if not t["leak"]]
        good = [t for i, t in enumerate(good) if norm(t["term"]) not in {norm(x["term"]) for x in good[:i]}]
        good = _told(good)
        dropped["terms"] += len(s.get("terms") or []) - len(good)
        outside = [t for t in _clean_terms(s.get("outside_terms"), dc)
                   if not t["leak"] and norm(t["term"]) not in {norm(x["term"]) for x in good}]
        if len(good) < 3:
            dropped["term_sets"] += 1
            continue
        sets.append({"topic": str(s.get("topic", "")).strip(), "terms": good, "outside_terms": outside})
    chains = []
    for ch in raw.get("chains") or []:
        steps = []
        for st in (ch.get("steps") or []) if isinstance(ch, dict) else []:
            kind, c = locate_evidence(str(st.get("quote", "")) if isinstance(st, dict) else "", dc)
            if not kind or not str(st.get("claim", "")).strip():
                break  # zincir bulunamayan halkada kopar
            steps.append({"claim": str(st["claim"]).strip(), "quote": st["quote"], "page": c["page"], "chunk": c["id"]})
        if len(steps) >= 3:
            chains.append({"topic": str(ch.get("topic", "")).strip(), "steps": steps})
        else:
            dropped["chains"] += 1
    rules = []
    for r in raw.get("rules") or []:
        kind, c = locate_evidence(str(r.get("quote", "")) if isinstance(r, dict) else "", dc)
        if not kind or not str(r.get("rule", "")).strip():
            dropped["rules"] += 1
            continue
        rules.append({"topic": str(r.get("topic", "")).strip(), "rule": str(r["rule"]).strip(),
                      "kind": r.get("kind") if r.get("kind") in KINDS else "condition",
                      "trap": str(r.get("trap") or "").strip(), "quote": r["quote"], "page": c["page"], "chunk": c["id"]})
    contrasts = []
    for x in raw.get("contrasts") or []:
        kind, c = locate_evidence(str(x.get("quote", "")) if isinstance(x, dict) else "", dc)
        concepts = list(dict.fromkeys(str(k).strip() for k in (x.get("concepts") or []) if str(k).strip())) \
            if isinstance(x, dict) else []
        if not kind or len(concepts) < 2 or not str(x.get("difference", "")).strip() or \
                any(fuzz.ratio(norm(a), norm(b)) >= 90 for i, a in enumerate(concepts) for b in concepts[i + 1:]):
            dropped["contrasts"] += 1
            continue
        contrasts.append({"topic": str(x.get("topic", "")).strip(), "concepts": concepts[:3],
                          "difference": str(x["difference"]).strip(), "quote": x["quote"], "page": c["page"],
                          "chunk": c["id"]})
    out = {"term_sets": sets, "chains": chains, "rules": rules, "contrasts": contrasts}
    for kind, items in out.items():  # kimlik: plan ve havuz hangi malzemenin kullanıldığını bilsin (tekrar olmasın)
        for i, it in enumerate(items):
            it["id"] = f"{kind[0]}{i + 1}"
    return out, dropped


def _same_quote(a: str, b: str) -> bool:
    a, b = norm(a), norm(b)
    return a in b or b in a or (min(len(a), len(b)) >= 15 and fuzz.partial_ratio(a, b) >= 90)


def _same_word(a: str, b: str) -> bool:
    """Aynı sözcük ya da eklisi ("hücre" / "hücreler"); harf benzerliği değil: "birincil" / "ikincil" ayrı."""
    short, long_ = sorted((a, b), key=len)
    return a == b or (len(short) >= 4 and long_.startswith(short))


def _same_name(a: str, b: str) -> bool:
    """Aynı kavram adı (sözcükler _same_word ile): kısa adın her sözcüğü uzununda var ("Kişiye Yönelik" / "Kişiye
    Yönelik Koruyucu Hizmetler", "Ökaryotik hücre" / "Ökaryotik hücreler"). Tek sözcüklü ad yalnızca tek sözcüklüyle:
    "Hücre" / "Hücre zarı" ayrı kavram."""
    ta, tb = norm(a).split(), norm(b).split()
    small, big = sorted((ta, tb), key=len)
    if not small or (len(small) == 1 and len(big) > 1):
        return False
    return all(any(_same_word(w, v) for v in big) for w in small)


def _shared(names: list[str], others: list[str]) -> int:
    """names'ten kaçı others'ta (_same_name ile) var."""
    return sum(any(_same_name(n, o) for o in others) for n in names)


def merge(material: dict, extra: dict) -> dict[str, int]:
    """Bölüm isteğinin malzemesini (clean'den geçmiş) haritaya ekler; zaten olanı eklemez. Aynı sayılan: küme →
    terimlerinin yarısı zaten bir kümede; zincir → iki halkasının alıntısı bir zincirde; kural → alıntısı aynı bilgi
    ya da cümlesi neredeyse aynı (ratio ≥ 90); ayrım → iki kavramı zaten bir ayrımda ya da alıntısı aynı. Adlar
    _same_name ile. Dönen: türe göre eklenen sayısı. Kimlikleri çağıran yeniler."""
    added = {"term_sets": 0, "chains": 0, "rules": 0, "contrasts": 0}
    names = [t["term"] for s in material["term_sets"] for t in s["terms"]]
    for s in extra["term_sets"]:
        terms = [t["term"] for t in s["terms"]]
        if 2 * _shared(terms, names) < len(terms):
            material["term_sets"].append(s)
            names += terms
            added["term_sets"] += 1
    for c in extra["chains"]:
        if not any(sum(any(_same_quote(st["quote"], o["quote"]) for o in d["steps"]) for st in c["steps"]) >= 2
                   for d in material["chains"]):
            material["chains"].append(c)
            added["chains"] += 1
    for r in extra["rules"]:
        # cümle benzerliği bütün cümleyle (ratio): token_set_ratio sözcükleri öbürünü kapsayan farklı kuralı yutuyordu
        if not any(_same_quote(r["quote"], o["quote"]) or fuzz.ratio(norm(r["rule"]), norm(o["rule"])) >= 90
                   for o in material["rules"]):
            material["rules"].append(r)
            added["rules"] += 1
    for x in extra["contrasts"]:
        if not any(_shared(x["concepts"], o["concepts"]) >= 2 or _same_quote(x["quote"], o["quote"])
                   for o in material["contrasts"]):
            material["contrasts"].append(x)
            added["contrasts"] += 1
    return added


def _sections(dc: list[dict]) -> list[list[dict]]:
    """Uzun notun eşit bölümleri (en çok SECTION_PAGES sayfa, sayfa sırasıyla; 20 sayfa → 10 + 10, 15 + 5 değil);
    SECTION_MIN sayfa ve altında boş."""
    pages = sorted({c["page"] for c in dc})
    if len(pages) <= SECTION_MIN:
        return []
    k = -(-len(pages) // SECTION_PAGES)
    groups = [set(pages[i * len(pages) // k:(i + 1) * len(pages) // k]) for i in range(k)]
    return [[c for c in dc if c["page"] in g] for g in groups]


def _asker(language: str, role: str):
    """§2h isteği (verilen sayfalar için ham yanıt)."""
    def ask(context: list[dict]):
        prompt = (load_prompt("2h").replace("{output_language}", LANG_NAMES.get(language, language))
                  .replace("{context}", _render(context)))
        return call(role, prompt, json_mode=True, max_tokens=32000, temperature=0.2,
                    think=(config.GEN_THINK_BULK or None) if role == "generate_batch" else None)
    return ask


KIND_LABEL = {"term_sets": "Concept set", "chains": "Chain", "rules": "Rule", "contrasts": "Contrast"}


def _item_line(kind: str, it: dict) -> str:
    """§2m için öğenin tek satırı (sayfa + türü + içeriği)."""
    if kind == "term_sets":
        body, page = "; ".join(f"{t['term']}: {t['definition']}" for t in it["terms"]), it["terms"][0]["page"]
    elif kind == "chains":
        body, page = " -> ".join(st["claim"] for st in it["steps"]), it["steps"][0]["page"]
    elif kind == "rules":
        body, page = it["rule"], it["page"]
    else:
        body, page = f"{' / '.join(it['concepts'])}: {it.get('difference', '')}", it["page"]
    return f"(p.{page}) {KIND_LABEL[kind]}: {body}"


def _drop_repeats(material: dict, before: dict[str, int], role: str) -> dict[str, int]:
    """Bölümlerden eklenen (her türde before[tür]'den sonraki) öğelerden önceki bir öğenin AYNI bilgisini başka sözle
    ya da başka sayfadan veren atılır (§2m, not başına bir istek). Özetleyen notta sözcük benzerliği yakalamıyordu
    (ders_1: "RFC kendiliğinden standart değildir" üç kez). Yalnızca yeni öğe atılır, eskilerin kimliği kalır; hatada
    hiçbir şey atılmaz. Dönen: türe göre atılan."""
    old = [(k, it) for k in KIND_LABEL for it in material[k][:before[k]]]
    new = [(k, it) for k in KIND_LABEL for it in material[k][before[k]:]]
    if not new:
        return {}
    lines = [f"E{i + 1} {_item_line(k, it)}" for i, (k, it) in enumerate(old)]
    lines += [f"N{i + 1} {_item_line(k, it)}" for i, (k, it) in enumerate(new)]
    try:
        r = call(role, load_prompt("2m").replace("{items}", "\n".join(lines)), json_mode=True, max_tokens=8000,
                 temperature=0.0)
        repeats = parse_json(r.text).get("repeats") or []
    except Exception:  # noqa: BLE001 — ayıklama isteğe bağlı; birleştirme olduğu gibi kalır
        return {}
    labels = {f"E{i + 1}" for i in range(len(old))}
    drop = set()
    for rep in repeats:
        item, same = str(rep.get("item", "")), str(rep.get("same_as", ""))
        n = int(item[1:]) if item[:1] == "N" and item[1:].isdigit() else 0
        # aynısı eski bir öğe ya da kendinden ÖNCE gelen yeni öğe: bir grubun ilki hep kalır
        earlier = same in labels or (same[:1] == "N" and same[1:].isdigit() and 0 < int(same[1:]) < n)
        if 0 < n <= len(new) and earlier:
            drop.add(id(new[n - 1][1]))
    dropped = {}
    for k in KIND_LABEL:
        keep = [it for it in material[k] if id(it) not in drop]
        if len(keep) < len(material[k]):
            dropped[k] = len(material[k]) - len(keep)
        material[k] = keep
    return dropped


def _add_sections(material: dict, dc: list[dict], ask, role: str = "generate_batch") -> tuple[int, dict, dict]:
    """Uzun notta bölümler aynı anda sorulur, malzemesi tekrarsız SONA eklenir (var olan öğelerin kimliği değişmez:
    havuzdaki sorular kullandıkları öğeyi kimliğiyle saklar, "kullanılmış malzeme sona" kuralı ona bakar); başka sözle
    tekrar edenler §2m ile atılır. Dönen: (bölüm sayısı, türe göre eklenen, türe göre tekrar diye atılan)."""
    from concurrent.futures import ThreadPoolExecutor
    sections, added = _sections(dc), {}
    if not sections:
        return 0, added, {}
    before = {k: len(material[k]) for k in KIND_LABEL}

    def section(context: list[dict]) -> dict | None:
        """Bir bölümün malzemesi; hata (kota, bozuk yanıt) bölümü atlatır, tüm-not sonucu kaybolmaz."""
        try:
            return clean(parse_json(ask(context).text), dc)[0]
        except Exception:  # noqa: BLE001 — bölüm isteğe bağlı ek; hiçbir hatası çıkarımı düşürmemeli
            return None

    with ThreadPoolExecutor(4) as pool:
        extras = list(pool.map(section, sections))
    for extra in extras:
        for kind, k in (merge(material, extra) if extra else {}).items():
            added[kind] = added.get(kind, 0) + k
    repeats = _drop_repeats(material, before, role)
    for kind, k in repeats.items():
        added[kind] -= k
    for kind in KIND_LABEL:
        for i, it in enumerate(material[kind]):
            it["id"] = f"{kind[0]}{i + 1}"
    return len(sections), added, repeats


def extract(doc: str, language: str = "tr", chunks: dict | None = None, role: str = "generate_batch",
            refresh: bool = False) -> dict:
    """Notun malzeme haritası (önbellekten ya da bir istekle). Dönen: {doc, language, model, term_sets, chains,
    rules, contrasts, dropped}."""
    p = path_of(doc, language)
    if p.exists() and not refresh:
        return json.loads(p.read_text(encoding="utf-8"))
    chunks = chunks or rs.load_chunks()
    dc = _doc_chunks(doc, chunks)
    ask = _asker(language, role)
    r = ask(dc)
    material, dropped = clean(parse_json(r.text), dc)
    from concurrent.futures import ThreadPoolExecutor
    covered = {t["page"] for s in material["term_sets"] for t in s["terms"]}
    tables = sorted({c["page"] for c in dc if TABLE.search(c["text"])} - covered)[:MAX_TABLE_PAGES]
    if tables:
        # Kümesi çıkmayan "Kavram | Tanım" sayfaları: her biri TEK BAŞINA sorulur (aynı anda), yalnızca kümeleri alınır.
        # Birkaç sayfa birlikte verilince model s.22'yi yine atladı.
        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(lambda pg: ask([c for c in dc if c["page"] == pg]), tables))
        names = {norm(t["term"]) for s in material["term_sets"] for t in s["terms"]}
        for reply in replies:
            for s in clean(parse_json(reply.text), dc)[0]["term_sets"]:
                terms = {norm(t["term"]) for t in s["terms"]}
                if 2 * len(terms & names) < len(terms):  # yarısı zaten bir kümedeyse tekrardır; tek ortak terim olabilir
                    material["term_sets"].append(s)
                    names |= terms
        for i, s in enumerate(material["term_sets"]):
            s["id"] = f"t{i + 1}"
    # tablo sayfalarından sonra: bölüm öğeleri hep sonda (add_sections ile eski haritaya eklenen sırayla aynı)
    n_sections, added, repeats = _add_sections(material, dc, ask, role)
    out = {"doc": doc, "language": language, "model": r.model, **material, "dropped": dropped,
           "table_pages": tables, "sections": n_sections, "section_added": added, "section_repeats": repeats}
    DIR.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def add_sections(doc: str, language: str = "tr", chunks: dict | None = None, role: str = "generate_batch") -> dict:
    """Bölümsüz çıkarılmış haritaya yalnızca bölüm malzemesini ekler; tüm-not ve tablo öğeleri, kimlikleriyle, aynen kalır.
    Zaten bölümlüyse ya da not kısaysa dokunmaz."""
    p = path_of(doc, language)
    m = json.loads(p.read_text(encoding="utf-8"))
    if "sections" in m:
        return m
    dc = _doc_chunks(doc, chunks or rs.load_chunks())
    material = {k: m[k] for k in ("term_sets", "chains", "rules", "contrasts")}
    m["sections"], m["section_added"], m["section_repeats"] = _add_sections(material, dc, _asker(language, role), role)
    m.update(material)  # tekrar ayıklaması listeleri yeniler
    p.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    return m


def summary(m: dict) -> str:
    return (f"{len(m['term_sets'])} kavram kümesi ({sum(len(s['terms']) for s in m['term_sets'])} terim), "
            f"{len(m['chains'])} zincir, {len(m['rules'])} kural, {len(m['contrasts'])} ayrım")


if __name__ == "__main__":
    args = sys.argv[1:]
    lang = args[args.index("--dil") + 1] if "--dil" in args else "tr"
    m = (add_sections(args[0], lang) if "--bolum" in args else extract(args[0], lang, refresh="--yeniden" in args))
    print(summary(m), "· atılan:", m["dropped"])
