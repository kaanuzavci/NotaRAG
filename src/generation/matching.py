"""Eşleştirme soruları: notun birlikte tanımladığı 4-5 kavram ve tanımları; şıklarda eşleşmeler karıştırılır, yalnızca
birinde hepsi doğrudur. Soruyu model yazmaz: malzeme haritasının (src/generation/material.py, PROMPTS §2h) kavram
kümesinden kod kurar, her tanımın alıntısı notta bulunmuştur.

Biçimler:
  - "terms": kökte kavramlar (I-V) ve tanımlar (a-e); şık "I-b, II-a, III-d, IV-c" gibi bir eşleştirme;
  - "named": kökte yalnızca konu ve tanımlar (I-V); şık tanımların sırasıyla kavram adları; iki şıkta kümenin
    dışından, kolay karışan gerçek bir kavram yer alır ("çelişkiye düşürmeyi de hedefleyerek");
  - "cases": kökte tanım yerine her kavram için YENİ bir örnek durum (model yazar, PROMPTS §2k: write_cases); şıklar
    "named" gibi. İlk iki biçim ölçümde orta / kolay çıktı: kökteki tanım notun tanım cümlesinin başka sözcüklerle
    yazılışıydı, öğrenci tanıyordu ("kimyasal ajanlarla sağlanan savunma" → İlaçla koruma). Durum notun o kavram
    satırının ayırt edici sözcüklerini taşımaz. Üç kavramlı kümede dört durum, ortadaki kavram iki kez.

Şıklar 2×2 düzeninde: doğru eşleşme, karışan bir çift (en kolay karışanlar: tampon ↔ kuyruk), başka bir çift ya da
dış kavram, ikisi birden. Her tanımın doğru kavramı şıkların tam yarısında geçer: "çoğunlukta geçeni seç" kurnazlığı
ve şıkların "ortası" anahtarı vermez; öğrenci iki ayrı eşleşmeyi bilmelidir. Gerçek öğrenci verisinde eşleştirme /
sınıflandırma ortalamada zor değil (TurkishMMLU: sınıflandırma +2,7 puan, çok değerli şık −0,7; eval/sonuclar_zor_cesit.md):
zorluk ancak birbirine benzeyen tanımlardan gelir; düzey her soruda ölçülür (cetvel + şık testi).

  - hikâyeli eşleştirme (zor, kuralla): kavramların çalışma mantığı bir hikâyenin 1-2-3 numaralı bölümlerinde
    anlatılır (model yazar, PROMPTS §2l: write_stories), şık "1-Jitter, 2-Gecikme, 3-Zamanındalık" gibi (build_story);
  - boşluk doldurma (orta): metinde üç kavramın tanımı, her tanımın sonunda boşluk; şık boşluklara sırasıyla gelecek
    kavramlar (build_cloze; kodla, LLM yok).
"""

from __future__ import annotations

import random
import re

from rapidfuzz import fuzz

from src import review_store as rs
from src.generation.schema import Question
from src.textnorm import normalize_for_match as norm
from src.verification.checks import check

NUMS = ["I", "II", "III", "IV", "V"]
LETTERS = "abcde"
VARIANTS = ("named", "terms")  # kodla (LLM yok); "cases" ayrıca write_cases ister


def _cap(term: str) -> str:
    """Terimin ilk harfi büyük, Türkçe kurala göre ("iletim" → "İletim", "ışık" → "Işık"); kısaltma olduğu gibi."""
    term = term.strip()
    return ({"i": "İ", "ı": "I"}.get(term[:1]) or term[:1].upper()) + term[1:] if term else term


def _same(a: str, b: str) -> bool:
    return norm(a) == norm(b) or fuzz.ratio(norm(a), norm(b)) >= 85


def _pairs(terms: list[dict]) -> list[tuple[int, int]]:
    """Kolay karışan çiftler (dizin): önce modelin "confusable_with" dediği, sonra tanımları en çok benzeyen."""
    marked = {tuple(sorted((i, j))) for i, t in enumerate(terms) for j, u in enumerate(terms)
              if i != j and t.get("confusable_with") and _same(t["confusable_with"], u["term"])}
    rest = sorted(((fuzz.token_set_ratio(norm(t["definition"]), norm(u["definition"])), (i, j))
                   for i, t in enumerate(terms) for j, u in enumerate(terms) if i < j and (i, j) not in marked),
                  reverse=True)
    return sorted(marked) + [p for _, p in rest]


def _center(terms: list[dict]) -> int:
    """Üç kavramlı kümede ortadaki kavram: en kolay karışan iki çiftin ortak üyesi (simplex / half / full → half)."""
    pairs = _pairs(terms)
    return (set(pairs[0]) & set(pairs[1])).pop()


# Ayırt edici sözcük sayılmayan sık sözcükler (5 harflik kökleriyle karşılaştırılır). 2026-10-22: "yalnız", "sadece"
# gibi sıradan sözcükler de yasaklanınca üçlü kümelerin durumları düşüyor, küme kurulamıyordu.
_COMMON = {norm(w)[:5] for w in (
    "veya", "gibi", "olan", "için", "daha", "kadar", "olarak", "ancak", "sonra", "önce", "aynı", "başka", "örneğin",
    "yalnız", "sadece", "değil", "diğer", "durum", "olur", "kullanan", "eden", "yapan", "sağlar", "gelen", "giden",
    "veri", "bilgi")}


def _own_words(t: dict, terms: list[dict]) -> list[str]:
    """Notun bu kavram satırının (alıntı) ayırt edici sözcükleri: kümenin öbür kavramlarının alıntı ve tanımlarında kökü
    geçmeyenler. Durum bunları taşırsa öğrenci kavramı uygulamadan sözcükten tanır: 2026-10-21 denemesinde not
    "görüntülü görüşme", durum "görüntülü toplantı" diyordu (ağ hizmeti)."""
    from src.generation.combo import _stems
    others = set().union(*(_stems(f"{u['quote']} {u['definition']}") for u in terms if u is not t))
    own_name, seen, out = _stems(t["term"]), set(), []
    for w in re.findall(r"\w+", t["quote"]):
        st = norm(w)[:5]
        if len(norm(w)) >= 4 and st not in _COMMON and st not in others | own_name | seen:
            seen.add(st)
            out.append(w)
    return out


def _disjoint(pairs: list[tuple[int, int]], k: int) -> list[list[tuple[int, int]]]:
    """Birbirinden ayrık k çift seçenekleri (sırayla: önce en kolay karışanlar)."""
    out = []
    for i, a in enumerate(pairs):
        if k == 1:
            out.append([a])
            continue
        out += [[a, b] for b in pairs[i + 1:] if not set(a) & set(b)]
    return out


def design(n_terms: int, f1: tuple, f2: tuple, key: list[int] | None = None) -> list[list[int]]:
    """2×2 şık düzeni: her şık tanım yuvası → terim dizini (dış terim: -1). f = ("swap", i, j) ya da ("out", i);
    sıra: doğru, f1, f2, ikisi birden. key: doğru eşleşme (yoksa yuva k → terim k; üç kavramda [0, 1, 2, 0])."""
    def apply(a: list[int], f: tuple) -> list[int]:
        a = list(a)
        if f[0] == "swap":
            a[f[1]], a[f[2]] = a[f[2]], a[f[1]]
        else:
            a[f[1]] = -1
        return a
    key = list(key) if key is not None else list(range(n_terms))
    return [key, apply(key, f1), apply(key, f2), apply(apply(key, f1), f2)]


def cue_free(options: list[list[int]], key: int) -> bool:
    """Her yuvada doğru terim şıkların çoğunluğunda değil (en çok yarısında) ve şıkların uzaklık toplamı eşit (doğru
    şık "orta" değil)."""
    k = options[key]
    for s in range(len(k)):
        same = sum(o[s] == k[s] for o in options)
        if same == len(options):
            continue  # hiç değişmeyen yuva bilgi taşımaz
        if same > len(options) // 2:
            return False
    dist = [sum(sum(a != b for a, b in zip(o, p)) for p in options) for o in options]
    return len(set(dist)) == 1


def write_cases(sets: list[dict], language: str, chunks: dict[str, dict], role: str = "generate_hard") -> dict:
    """Kümelerin her kavramı için yeni bir örnek durum (PROMPTS §2k; bütün kümeler tek istekte); üç kavramlı kümede
    ortadaki kavram için iki durum (build: dört durum). Dönen: küme kimliği → {norm(terim): [durum, …]}. Atılan durum:
    kendi teriminin adını / kökünü taşıyan (material._leaks), notun o kavram satırının ayırt edici bir sözcüğünü
    taşıyan (_own_words; istemde "avoid the words" diye de verilir), çok kısa ya da çok uzun."""
    from src.generation.combo import _stems
    from src.generation.generate import LANG_NAMES, _render
    from src.generation.material import _leaks
    from src.llm.router import call, parse_json
    from src.prompts import load_prompt

    blocks, avoid = [], {}
    for k, s in enumerate(sets):
        lines = [f"### S{k + 1} — topic: {s.get('topic', '')}"]
        center = _center(s["terms"]) if len(s["terms"]) == 3 else None
        for i, t in enumerate(s["terms"]):
            mate = f" (easily confused with: {t['confusable_with']})" if t.get("confusable_with") else ""
            twice = " (write TWO different situations)" if i == center else ""
            words = _own_words(t, s["terms"])
            avoid[(k, norm(t["term"]))] = _stems(" ".join(words))
            lines.append(f"- {t['term']}{mate}{twice}: {t['definition']} [s.{t['page']}] «{t['quote']}»"
                         + (f" — avoid the words: {', '.join(words)}" if words else ""))
        ctx = sorted({t["chunk"] for t in s["terms"] if t["chunk"] in chunks}, key=lambda c: (chunks[c]["page"], c))
        blocks.append("\n".join(lines) + "\nContext:\n" + _render([chunks[c] for c in ctx]))
    prompt = (load_prompt("2k").replace("{output_language}", LANG_NAMES.get(language, language))
              .replace("{sets}", "\n\n".join(blocks)))
    r = call(role, prompt, json_mode=True, max_tokens=max(16000, 1500 * len(sets) + 4000), temperature=0.4)
    out = {}
    for x in parse_json(r.text).get("sets") or []:
        try:
            k = int(str(x.get("set", "")).strip().lstrip("Ss")) - 1
        except ValueError:
            continue
        if not 0 <= k < len(sets):
            continue
        got: dict[str, list[str]] = {}
        for c in x.get("cases") or []:
            term, case = str(c.get("term", "")), str(c.get("case", "")).strip()
            match = next((t["term"] for t in sets[k]["terms"] if _same(t["term"], term)), None)
            if (match and 8 <= len(case.split()) <= 45 and not _leaks(case, match)
                    and not _stems(case) & avoid[(k, norm(match))] and case not in got.get(norm(match), [])):
                got.setdefault(norm(match), []).append(case)
        out[sets[k]["id"]] = got
    return out


def build(term_set: dict, variant: str, chunks: dict[str, dict], model: str, seed: str, n: int = 5,
          cases: dict[str, list[str] | str] | None = None) -> dict | None:
    """Kümeden bir eşleştirme sorusu (havuz öğesi biçiminde, kod kontrolünden geçmiş) ya da kurulamıyorsa None. n: en çok
    kavram sayısı (4-5; kümede daha azı varsa o kadar). variant "cases": cases = {norm(terim): [örnek durum, …]}
    (write_cases); durumu olmayan terim soruya girmez; dış kavram yok. Üç kavramda dört durum: ortadaki kavram
    (_center) iki durumda, iki ayrık karışan çift (orta, x) ve (y, orta); 3 terimli küme öbür biçimlerde yalnızca
    dış kavramla ("named"). "cases" sorusu kuralla zor sayılır."""
    rnd = random.Random(seed)
    cases = {k: [v] if isinstance(v, str) else list(v) for k, v in (cases or {}).items()}
    terms = [{**t, "term": _cap(t["term"])} for t in term_set["terms"]
             if variant != "cases" or cases.get(norm(t["term"]))]
    if len(terms) < 3:
        return None
    pairs = _pairs(terms)
    o = None
    if variant == "cases" and len(terms) == 3:
        # Üç kavram. Şıkların hepsinde aynı kavramlar aynı sayıda: sayarak bulunmaz; her durumun doğru kavramı şıkların
        # yarısında (cue_free).
        r = _center(terms)
        twice = cases[norm(terms[r]["term"])]
        if len(twice) < 2:
            return None
        x, y = (i for i in range(3) if i != r)
        picked = [terms[r], terms[x], terms[y]]
        lines = [twice[0], cases[norm(terms[x]["term"])][0], cases[norm(terms[y]["term"])][0], twice[1]]
        opts_idx = design(3, ("swap", 0, 1), ("swap", 2, 3), key=[0, 1, 2, 0])
        order = list(range(4))
        rnd.shuffle(order)  # durumların sırası: ortadaki kavram hep I. ve IV. olmasın
        opts_idx = [[a[i] for i in order] for a in opts_idx]
        lines = [lines[i] for i in order]
    else:
        outside = [{**x, "term": _cap(x["term"])} for x in term_set.get("outside_terms") or []
                   if not any(_same(x["term"], t["term"]) for t in terms)]
        plan = None
        # "cases" dış kavram kullanmaz: 2026-10-21 ölçümünde dış kavram notun eş anlamlısı / kapsayanı çıktı, 13 sorunun 2'si
        # iki cevaplı oldu ("Kapasite" = "Nominal hız"; koridor kablosu hem "ortak yol" hem "multipoint")
        if variant == "named" and outside:
            # Dış kavram EN KOLAY karıştığı terimin yerine (s.22: "Anahtarlama" → Devre'nin tanımına), karışan çift o
            # terimi içermeyenlerden (Tampon ↔ Kuyruk). Dış kavram ilgisiz bir tanıma konunca kolayca eleniyordu.
            for x in outside:
                r = next((i for i, t in enumerate(terms)
                          if x.get("confusable_with") and _same(x["confusable_with"], t["term"])), None)
                pair = next((pq for pq in pairs if r is not None and r not in pq), None)
                if pair:
                    plan = (pair, r, x)
                    break
            if plan is None:  # karıştığı terim kümede yok: ilk çift + çiftin dışındaki bir yuva
                (p, q), x = pairs[0], outside[0]
                plan = ((p, q), next(i for i in range(len(terms)) if i not in (p, q)), x)
        if plan is None:  # iki ayrık çift (named biçimde dış terim yoksa da)
            two = _disjoint(pairs, 2)
            if not two:
                return None
            (p, q), (r, s) = two[0]
            plan = ((p, q), (r, s), None)
        (p, q), second, o = plan
        used = sorted({p, q, *([second] if isinstance(second, int) else second)})
        # n'e tamamlamak için öbür terimlerden (değişmeyen yuvalar), rastgele
        extra = [i for i in range(len(terms)) if i not in used]
        rnd.shuffle(extra)
        chosen = used + extra[:max(0, min(n, len(terms)) - len(used))]
        rnd.shuffle(chosen)  # tanım sırası
        picked = [terms[i] for i in chosen]
        slot = {i: k for k, i in enumerate(chosen)}
        f1 = ("swap", slot[p], slot[q])
        f2 = ("out", slot[second]) if o is not None else ("swap", slot[second[0]], slot[second[1]])
        opts_idx = design(len(picked), f1, f2)
        lines = [cases[norm(t["term"])][0] if variant == "cases" else t["definition"] for t in picked]
    if not cue_free(opts_idx, 0):
        return None
    key_slots = opts_idx[0]  # her yuvanın (tanım / durum) doğru kavramı
    out_term = o["term"] if o is not None else None
    name = lambda i: out_term if i == -1 else picked[i]["term"]  # noqa: E731
    topic = term_set.get("topic", "").strip()
    where = f"{topic} konusundaki bazı" if topic else "Bazı"
    if variant == "named":
        stem = f"{where} kavramların tanımları aşağıda verilmiştir.\n"
        stem += "\n".join(f"{NUMS[k]}. {line.rstrip('.')}." for k, line in enumerate(lines))
        stem += "\nBu tanımlara karşılık gelen kavramlar sırasıyla hangi seçenekte doğru verilmiştir?"
        texts = [", ".join(name(i) for i in a) for a in opts_idx]
    elif variant == "cases":
        stem = f"{where} kavramlarla ilgili aşağıda birer durum verilmiştir.\n"
        stem += "\n".join(f"{NUMS[k]}. {line.rstrip('.')}." for k, line in enumerate(lines))
        stem += "\nBu durumlar sırasıyla hangi kavramlarla açıklanır?"
        if len(lines) > len(picked):
            stem += " (Bir kavram birden fazla durumu açıklayabilir.)"
        texts = [", ".join(name(i) for i in a) for a in opts_idx]
    else:  # terms: kavramlar I-V (karışık sırada), tanımlar a-e
        order = list(range(len(picked)))
        rnd.shuffle(order)  # kavramların kökteki sırası tanımlarınkinden ayrı
        stem = f"{where} kavramlar ve tanımlar aşağıda verilmiştir.\n"
        stem += "\n".join(f"{NUMS[k]}. {picked[i]['term']}" for k, i in enumerate(order))
        stem += "\n" + "\n".join(f"{LETTERS[k]}. {t['definition'].rstrip('.')}." for k, t in enumerate(picked))
        stem += "\nKavramlar tanımlarıyla doğru eşleştirildiğinde hangi seçenek elde edilir?"
        # şık: kavram (kökteki sırası) → o şıkta ona verilen tanımın harfi
        texts = [", ".join(f"{NUMS[k]}-{LETTERS[a.index(i)]}" for k, i in enumerate(order)) for a in opts_idx]
    if len({norm(t) for t in texts}) != 4:
        return None
    ranked = sorted(range(4), key=lambda i: norm(texts[i]))  # şık sırası metne göre: kuruluş sırası ipucu olmasın
    options = [texts[i] for i in ranked]
    key = ranked.index(0)
    notes = []
    for i in ranked:
        a = opts_idx[i]
        if i == 0:
            notes.append("")
            continue
        wrong = []
        for k, right in enumerate(key_slots):
            if a[k] == right:
                continue
            if a[k] == -1:
                what = "durum" if variant == "cases" else "tanım"
                wrong.append(f"{out_term} bu {what}lardan birinin kavramı değil; {LETTERS[k] if variant == 'terms' else NUMS[k]}."
                             f" {what} {picked[right]['term']} kavramınındır")
            else:
                lo, hi = sorted((right, a[k]))
                wrong.append(f"{picked[lo]['term']} ile {picked[hi]['term']} karışmış")
        notes.append("; ".join(dict.fromkeys(wrong)))
    tag = LETTERS if variant == "terms" else NUMS
    if variant == "cases":  # çözüm: durum → kavram ve notun tanımı
        solution = [f"{NUMS[k]}. durum: {t['term']}: {t['definition'].rstrip('.')} (s.{t['page']})"
                    for k, t in enumerate(picked[i] for i in key_slots)]
    else:
        solution = [f"{tag[k]}. tanım: {t['term']} (s.{t['page']})" for k, t in enumerate(picked)]
    quotes = [t["quote"] for t in picked] + ([o["quote"]] if o is not None else [])
    chunk_ids = list(dict.fromkeys([t["chunk"] for t in picked] + ([o["chunk"]] if o is not None else [])))
    q = Question(question=stem, type="multiple_choice", options=options, answer_index=key, answer=options[key],
                 evidence_quote=quotes[0], evidence_quotes=quotes,
                 bloom_level="apply" if variant == "cases" else "understand", difficulty="hard",
                 pattern="matching", option_notes=notes, solution=solution)
    ctx = [chunks[c] for c in chunk_ids if c in chunks]
    it = {"unit": topic or "Eşleştirme", "pages": sorted({c["page"] for c in ctx}), "model": model,
          "chunk_ids": chunk_ids, "q": q.model_dump(), "check": check(q, ctx), "requested_difficulty": "hard",
          "matching_variant": variant}
    if variant == "cases" and o is None:
        it["rule_hard"] = True  # kuralla zor
    it["id"] = rs.question_id(it)
    return it


# ---------------------------------------------------------------- üç kavramlı çeşitler

def _triad(terms: list[dict]) -> list[int]:
    """Kümenin birbirine en çok karışan üç kavramı (dizin): en kolay karışan çift + o çiftin bir üyesiyle en kolay
    karışan üçüncü kavram; üç kavramlı kümede üçü de."""
    if len(terms) <= 3:
        return list(range(len(terms)))
    pairs = _pairs(terms)
    a, b = pairs[0]
    c = next(j for p in pairs[1:] if len(set(p) & {a, b}) == 1 for j in p if j not in (a, b))
    return [a, b, c]


def _swap_design(picked: list[dict]) -> list[list[int]] | None:
    """Üç yuvalı şıklar (yuva k'nin doğrusu picked[k]): doğru sıra, en kolay karışan iki çiftin değişimi, ikisi birden
    (üçlü döngü). Her şıkta üç kavram birer kez (sayarak bulunmaz); her yuvanın doğrusu şıkların en çok yarısında,
    şıklar birbirine eşit uzaklıkta (cue_free). Bedeli: iki çiftin ortak üyesinin (öbür ikisiyle de karışan kavram)
    yuvası yalnızca anahtarda doğru; onu ayırt eden anahtarı bulur, ama ayırt etmesi en zor olan da o. Yuvalar
    birbirinden bağımsız seçilseydi (üç tekli değişim) anahtar şıkların "ortası" olurdu."""
    p1, p2 = _pairs(picked)[:2]
    opts = design(3, ("swap", *p1), ("swap", *p2))
    return opts if cue_free(opts, 0) and len({tuple(o) for o in opts}) == 4 else None


def _options(opts_idx: list[list[int]], picked: list[dict], text, slot) -> tuple[list[str], int, list[str]] | None:
    """Şık metinleri (metne göre sıralı: kuruluş sırası ipucu olmasın), anahtarın yeri ve şık notları ("2. bölüm
    Jitter olmalı (Gecikme değil)")."""
    texts = [text(a) for a in opts_idx]
    if len({norm(t) for t in texts}) != 4:
        return None
    ranked = sorted(range(4), key=lambda i: norm(texts[i]))
    notes = ["; ".join(f"{slot(k)} {picked[right]['term']} olmalı ({picked[got]['term']} değil)"
                       for k, (got, right) in enumerate(zip(opts_idx[i], opts_idx[0])) if got != right)
             for i in ranked]
    return [texts[i] for i in ranked], ranked.index(0), notes


def write_stories(sets: list[dict], language: str, chunks: dict[str, dict], seed: str = "",
                  role: str = "generate_hard") -> dict:
    """Hikâyeli eşleştirmenin hikâyeleri (PROMPTS §2l; bütün kümeler tek istekte). Kümenin üç kavramı (_triad) ve hangi
    bölümün hangisini anlatacağı kodla seçilir (tohumla karışık sıra), model yalnızca bölümleri yazar. Dönen: küme
    kimliği → {"terms": bölüm sırasıyla üç kavram, "passages": üç bölüm, "model"}. Bölümlerden biri kümenin üç
    kavramından birinin adını / kökünü / kısaltmasını (material._leaks), kendi kavramının notta ayırt edici bir
    sözcüğünü (_own_words) ya da nota gönderme ("metinde", "verilen değer": checks._CONTEXT_REF) taşıyorsa, çok kısa
    ya da çok uzunsa hikâye atılır: soru üç bölümle kurulur."""
    from src.generation.combo import _stems
    from src.generation.generate import LANG_NAMES, _render
    from src.generation.material import _leaks
    from src.llm.router import call, parse_json
    from src.prompts import load_prompt
    from src.verification.checks import _CONTEXT_REF

    plans, blocks = [], []
    for s in sets:
        terms = [{**t, "term": _cap(t["term"])} for t in s["terms"]]
        if len(terms) < 3:
            continue
        picked = [terms[i] for i in _triad(terms)]
        random.Random(f"{seed}|{s['id']}").shuffle(picked)  # bölüm sırası: kümedeki sıra ipucu olmasın
        avoid = [_own_words(t, terms) for t in picked]
        lines = [f"### S{len(plans) + 1} — topic: {s.get('topic', '')}"]
        for t, words in zip(picked, avoid):
            mate = f" (easily confused with: {t['confusable_with']})" if t.get("confusable_with") else ""
            lines.append(f"- {t['term']}{mate}: {t['definition']} [s.{t['page']}] «{t['quote']}»"
                         + (f" — avoid the words: {', '.join(words)}" if words else ""))
        lines.append("Order: " + "; ".join(f"passage {k + 1} → {t['term']}" for k, t in enumerate(picked)))
        ctx = sorted({t["chunk"] for t in picked if t["chunk"] in chunks}, key=lambda c: (chunks[c]["page"], c))
        blocks.append("\n".join(lines) + "\nContext:\n" + _render([chunks[c] for c in ctx]))
        plans.append((s, picked, [_stems(" ".join(w)) for w in avoid]))
    if not plans:
        return {}
    prompt = (load_prompt("2l").replace("{output_language}", LANG_NAMES.get(language, language))
              .replace("{sets}", "\n\n".join(blocks)))
    r = call(role, prompt, json_mode=True, max_tokens=max(16000, 1500 * len(plans) + 4000), temperature=0.5)
    out = {}
    for x in parse_json(r.text).get("sets") or []:
        try:
            k = int(str(x.get("set", "")).strip().lstrip("Ss")) - 1
        except ValueError:
            continue
        if not 0 <= k < len(plans):
            continue
        s, picked, avoid = plans[k]
        passages = [re.sub(r"^\s*\d+\s*[.)-]\s*", "", str(p)).strip() for p in x.get("passages") or []]
        if len(passages) == 3 and len(set(passages)) == 3 and all(
                15 <= len(p.split()) <= 90 and not any(_leaks(p, t["term"]) for t in picked)
                and not _stems(p) & bad and not _CONTEXT_REF.search(p) for p, bad in zip(passages, avoid)):
            out[s["id"]] = {"terms": picked, "passages": passages, "model": r.model}
    return out


def build_story(term_set: dict, story: dict, chunks: dict[str, dict]) -> dict | None:
    """Hikâyeli eşleştirme sorusu (havuz öğesi biçiminde, kod kontrolünden geçmiş) ya da kurulamıyorsa None. Kökte
    hikâyenin 1-2-3 numaralı bölümleri (boş satırla ayrı: arayüz her birini ayrı paragraf çizer), şıkta bölüm →
    kavram eşleştirmesi (_swap_design)."""
    picked, passages = story["terms"], story["passages"]
    opts_idx = _swap_design(picked)
    built = opts_idx and _options(opts_idx, picked, lambda a: ", ".join(f"{k + 1} - {picked[i]['term']}"
                                                                         for k, i in enumerate(a)),
                                  lambda k: f"{k + 1}. bölüm")
    if not built:
        return None
    options, key, notes = built
    topic = term_set.get("topic", "").strip()
    stem = (f"{topic + ' konusundaki üç' if topic else 'Üç'} kavramın çalışma mantığı aşağıdaki hikâyenin üç "
            "bölümünde anlatılmıştır.\n\n" + "\n\n".join(f"{k + 1}. {p}" for k, p in enumerate(passages))
            + "\n\nBölümler anlattıkları kavramlarla eşleştirildiğinde doğru eşleştirme aşağıdakilerden hangisidir?")
    solution = [f"{k + 1}. bölüm: {t['term']}: {t['definition'].rstrip('.')} (s.{t['page']})"
                for k, t in enumerate(picked)]
    quotes = [t["quote"] for t in picked]
    chunk_ids = list(dict.fromkeys(t["chunk"] for t in picked))
    q = Question(question=stem, type="multiple_choice", options=options, answer_index=key, answer=options[key],
                 evidence_quote=quotes[0], evidence_quotes=quotes, bloom_level="apply", difficulty="hard",
                 pattern="story", option_notes=notes, solution=solution)
    ctx = [chunks[c] for c in chunk_ids if c in chunks]
    it = {"unit": topic or "Hikâyeli eşleştirme", "pages": sorted({c["page"] for c in ctx}), "model": story["model"],
          "chunk_ids": chunk_ids, "q": q.model_dump(), "check": check(q, ctx), "requested_difficulty": "hard",
          "rule_hard": True}
    it["id"] = rs.question_id(it)
    return it


_COPULA = re.compile(r"(?<=\w)[dt][ıiuü]r$")  # tanımın sonundaki ek-fiil: "alanıdır" → "alanı"


def _defined(definition: str) -> str | None:
    """Tanımın, sonuna boşluk konacak hâli: sondaki nokta ve ek-fiil atılır ("…saklama alanıdır" → "…saklama alanı
    (I) …… olarak adlandırılır"). Olumsuz biten tanım ("…değildir") kullanılmaz."""
    d = definition.strip().rstrip(".").strip()
    return None if not d or norm(d).endswith(norm("değildir")) else _COPULA.sub("", d)


def build_cloze(term_set: dict, chunks: dict[str, dict], model: str, seed: str) -> dict | None:
    """Boşluk doldurma. Kümenin üç kavramı (_triad), sırası tohumla karışık; tanımlar malzeme haritasından (notun
    cümlesinin başka sözcüklerle yazılışı; terimin adını taşıyan tanım haritaya girmez: material._leaks). Bir tanım
    kümenin başka bir kavramını adıyla anıyorsa kurulmaz: cevabı verirdi. Şıklar _swap_design. Kodla kurulur (LLM
    yok); iddia orta, düzey ölçülür. Kökte "metin" denmez: checks._CONTEXT_REF nota gönderme sayıp reddederdi."""
    from src.generation.material import _leaks
    terms = [{**t, "term": _cap(t["term"])} for t in term_set["terms"]]
    if len(terms) < 3:
        return None
    picked = [terms[i] for i in _triad(terms)]
    random.Random(seed).shuffle(picked)  # boşlukların sırası: kümedeki sıra ipucu olmasın
    defs = [_defined(t["definition"]) for t in picked]
    if not all(defs) or any(_leaks(d, t["term"]) for d in defs for t in picked):
        return None
    opts_idx = _swap_design(picked)
    built = opts_idx and _options(opts_idx, picked, lambda a: ", ".join(picked[i]["term"] for i in a),
                                  lambda k: f"{NUMS[k]}. boşluk")
    if not built:
        return None
    options, key, notes = built
    topic = term_set.get("topic", "").strip()
    paragraph = " ".join(f"{d} ({NUMS[k]}) …… olarak adlandırılır." for k, d in enumerate(defs))
    stem = (f"Aşağıda {topic + ' konusundaki ' if topic else ''}üç kavramın tanımı verilmiş, her tanımın sonundaki "
            f"yer boş bırakılmıştır.\n\n{paragraph}\n\nBoşluklara sırasıyla gelmesi gereken kavramlar aşağıdakilerin "
            "hangisinde doğru verilmiştir?")
    solution = [f"{NUMS[k]}. boşluk: {t['term']} (s.{t['page']})" for k, t in enumerate(picked)]
    quotes = [t["quote"] for t in picked]
    chunk_ids = list(dict.fromkeys(t["chunk"] for t in picked))
    q = Question(question=stem, type="multiple_choice", options=options, answer_index=key, answer=options[key],
                 evidence_quote=quotes[0], evidence_quotes=quotes, bloom_level="understand", difficulty="medium",
                 pattern="cloze", option_notes=notes, solution=solution)
    ctx = [chunks[c] for c in chunk_ids if c in chunks]
    it = {"unit": topic or "Boşluk doldurma", "pages": sorted({c["page"] for c in ctx}), "model": model,
          "chunk_ids": chunk_ids, "q": q.model_dump(), "check": check(q, ctx), "requested_difficulty": "medium"}
    it["id"] = rs.question_id(it)
    return it
