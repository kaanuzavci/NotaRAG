"""Kombinasyon soruları: "aşağıdakilerden hangileri …?" (I-V maddeler, şıklar "I, III ve IV" gibi). PROMPTS.md §2f.

Neden: düz sorularda zorluğun önündeki asıl engel modelin uydurduğu çeldiriciler ("tamamen", "daima": bu soruların
%82'si kolay). Üç öncüllü biçim kavramsal notlarda kolay oranını %68'den %12'ye indirdi, kural notlarında zor
oranını %17'den %35'e çıkardı. Burada model soru YAZMAZ: not başına bir kez bilgi yapısı çıkarır (gruplar ve
üyeleri; doğru yargılar ve her birinin tek ayrıntısı değiştirilmiş yanlış sürümü), her alıntıyı kod notta arar.
Soruyu, madde sayısını, doğru/yanlış dağılımını ve şıkları kod kurar:
  - liste sorusu: grubun gerçek üyeleri + AYNI notun başka bir grubunun üyeleri (uydurma değil, gerçek kavram);
  - yargı sorusu: notun doğru yargıları + tek ayrıntısı değiştirilmiş yanlış sürümler.
Şıklar doğru kombinasyonun bir iki madde farklı komşuları; doğru şık şıkların "ortası" ya da çoğunluk oyu olamaz
(sınav kurnazlığıyla bulunmasın). Doğrulama öncül öncül (§4h, `pattern` "combo_…" → verify.verify_mcq).
"""

from __future__ import annotations

import itertools
import json
import random
import re

from rapidfuzz import fuzz

from src import config
from src import review_store as rs
from src.generation.generate import LANG_NAMES, _render
from src.generation.schema import Question
from src.llm.router import call, parse_json
from src.prompts import load_prompt
from src.textnorm import normalize_for_match as norm
from src.verification.checks import check, locate_evidence

DIR = config.DATA_DIR / "structure"
NUMS = ["I", "II", "III", "IV", "V"]


# ---------------------------------------------------------------- bilgi yapısı (not başına bir LLM çağrısı)

def _doc_chunks(doc: str, chunks: dict[str, dict]) -> list[dict]:
    return sorted((c for c in chunks.values() if c["doc"] == doc and not c.get("recap")), key=lambda c: (c["page"], c["id"]))


def structure(doc: str, language: str = "tr", chunks: dict | None = None, role: str = "generate_batch") -> dict:
    """{lists: [{category, members: [{name, quote, page, chunk}]}], facts: [{statement, false_version, changed,
    quote, page, chunk}], model}. Alıntısı notta bulunmayan üye/yargı atılır (model uydurmuş olabilir). Önbellek
    data/structure/<belge>_<dil>.json; yanıt ayrıca llm.sqlite'ta (aynı istem yeniden ödenmez)."""
    path = DIR / f"{doc}_{language}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    chunks = chunks or rs.load_chunks()
    dc = _doc_chunks(doc, chunks)
    prompt = (load_prompt("2f").replace("{output_language}", LANG_NAMES.get(language, language))
              .replace("{context}", _render(dc)))
    r = call(role, prompt, json_mode=True, max_tokens=32000, temperature=0.2,
             think=(config.GEN_THINK_BULK or None) if role == "generate_batch" else None)  # config.GEN_THINK_BULK
    raw = parse_json(r.text)

    def anchor(x: dict) -> dict | None:
        kind, c = locate_evidence(str(x.get("quote", "")), dc)
        return {**x, "page": c["page"], "chunk": c["id"]} if kind else None

    lists = []
    for g in raw.get("lists") or []:
        members = [m for m in (anchor(m) for m in g.get("members") or [] if isinstance(m, dict)) if m and m.get("name")]
        if len(members) >= 3:
            lists.append({"category": str(g.get("category", "")).strip(), "members": members})
    facts = [f for f in (anchor(f) for f in raw.get("facts") or [] if isinstance(f, dict))
             if f and f.get("statement") and f.get("false_version")
             and norm(f["statement"]) != norm(f["false_version"])]
    out = {"doc": doc, "language": language, "model": r.model, "lists": lists, "facts": facts,
           "dropped": {"lists": len(raw.get("lists") or []) - len(lists), "facts": len(raw.get("facts") or []) - len(facts)}}
    DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


# ---------------------------------------------------------------- şıklar

def label(s: frozenset[int]) -> str:
    """{0, 2, 3} → "I, III ve IV"; {1} → "Yalnız II" (verify._premise_parts bu biçimi okur)."""
    names = [NUMS[i] for i in sorted(s)]
    return f"Yalnız {names[0]}" if len(names) == 1 else ", ".join(names[:-1]) + " ve " + names[-1]


def _cue_free(opts: list[frozenset], key: frozenset, n: int) -> bool:
    """Doğru şık sınav kurnazlığıyla bulunamıyor mu: (1) şıklara en yakın ("orta") şık tek başına doğru şık değil,
    (2) şıkların çoğunda (≥ 3/4) geçen maddeler doğru kümeyi vermiyor."""
    dist = [sum(len(a ^ b) for b in opts) for a in opts]
    medoid = [o for o, d in zip(opts, dist) if d == min(dist)]
    majority = frozenset(i for i in range(n) if sum(i in o for o in opts) >= 3)
    return not (medoid == [key]) and majority != key


def spread_ok(opts: list[frozenset], n: int) -> bool:
    """Her madde en az bir şıkta ve hiçbir madde bütün şıklarda değil. Bütün şıklarda geçen maddeye ya da hiç geçmeyene
    bakmadan cevap bulunur: öğrenci o maddeyi okumak zorunda kalmaz. Havuzdaki öncüllü soruların %56'sı böyleydi
    (221 / 398)."""
    return all(1 <= sum(i in o for o in opts) <= len(opts) - 1 for i in range(n))


def combo_options(truth: list[bool], rnd: random.Random) -> tuple[list[str], int] | None:
    """Doğru kombinasyon + 3 çeldirici; şıklar (uzunluk, numara) sırasıyla dizilir (sınavlardaki gibi; konum ipucu yok).
    Kesin kurallar: her madde şıklara dengeli dağılır ve doğru şık kurnazlıkla bulunmaz (_cue_free). Tercih:
    çeldiriciler doğrudan az farklı (1-2 madde; en az biri tek madde). Önceden yakınlık kesin kuraldı, dağılıma hiç
    bakılmıyordu: 5 maddede üç yakın çeldirici beş maddenin hepsine dokunamıyor (en çok 4 değişiklik), yani dengeli
    üçlü yakınlık kuralıyla hiç kurulamıyor (biri 3 madde farklı olur). Üçlü yoksa None."""
    n = len(truth)
    key = frozenset(i for i, t in enumerate(truth) if t)
    if not key:
        return None
    subsets = [frozenset(c) for k in range(1, n + 1) for c in itertools.combinations(range(n), k)]
    scored = []
    for t in itertools.combinations([s for s in subsets if s != key], 3):
        if not spread_ok([key, *t], n) or not _cue_free([key, *t], key, n):
            continue
        d = [len(s ^ key) for s in t]
        scored.append(((sum(max(0, x - 2) for x in d), 1 not in d, sum(d)), t))
    if not scored:
        return None
    best = min(s for s, _ in scored)
    opts = sorted([key, *rnd.choice([t for s, t in scored if s == best])], key=lambda s: (len(s), sorted(s)))
    return [label(s) for s in opts], opts.index(key)


def _notes(opts: list[str], key: int, wrong_why: dict[str, str], truth: list[bool]) -> list[str]:
    """Her şık için geri bildirim: doğru şık boş; çeldiricide eksik bırakılan doğru ve eklenen yanlış maddeler."""
    from src.verification.verify import _premise_parts
    sets = _premise_parts({"options": opts, "question": "\n".join(f"{n}. x" for n in NUMS[:len(truth)])
                                                        + "\nhangileri doğrudur?"})[0]
    keyset = sets[key]
    out = []
    for i, s in enumerate(sets):
        if i == key:
            out.append("")
            continue
        parts = [f"{n} de doğru" for n in sorted(keyset - s, key=NUMS.index)]
        parts += [f"{n} yanlış: {wrong_why.get(n, '')}".rstrip(": ") for n in sorted(s - keyset, key=NUMS.index)]
        out.append("; ".join(parts))
    return out


def balance(q: dict) -> dict:
    """Öncüllü sorunun ("I, II ve III" şıklı) şıkları spread_ok değilse en az sayıda çeldiriciyi değiştirir; doğru şık
    yerinde kalır. Güvenli: anahtardan başka her kombinasyon yanlıştır (öncüllerin doğruluğu anahtarla belli), yani
    cevap ve doğrulama sonucu değişmez. Yeni çeldirici doğru kümeye yakın (1-2 madde farklı) ve kurnazlıkla doğru şıkkı
    vermeyen (_cue_free) adaylardan seçilir; seçim soru metnine bağlı (her okunuşta aynı). Değişen şıkkın notu kodla
    yazılır (eksik / fazla maddeler; varsa eski notlardaki "IV yanlış: …" gerekçesi). Model üretiminde (generate.
    _postprocess) ve havuz okunurken (review_store.load_set, request.all_items) çağrılır: kayıt dosyası değişmez.
    Öncüllü değilse ya da düzeltme gerekmiyorsa q olduğu gibi döner."""
    from src.verification.verify import _STATEMENT, option_set
    opts = q.get("options") or []
    if q.get("type") != "multiple_choice" or len(opts) != 4:
        return q
    sets = [option_set(o) for o in opts]
    nums = list(dict.fromkeys(m.group(1) for m in _STATEMENT.finditer(q.get("question", ""))))
    if None in sets or len(nums) < 2 or not set().union(*sets) <= set(nums) or not all(x in NUMS for x in nums):
        return q
    idx = {x: NUMS.index(x) for x in nums}
    n_all = max(idx.values()) + 1
    cur = [frozenset(idx[x] for x in s) for s in sets]
    k = q.get("answer_index", 0)
    key, n = cur[k], len(nums)
    if len(set(cur)) < 4 or _spread(cur, idx) or not key:
        return q
    pool = [frozenset(c) for r in range(1, n + 1) for c in itertools.combinations(sorted(idx.values()), r)]
    pool = [s for s in pool if s != key]
    rnd = random.Random(q.get("question", ""))
    slots = [i for i in range(4) if i != k]
    best = None
    for r in range(1, 4):  # en az değişiklik
        for change in itertools.combinations(slots, r):
            keep = [cur[i] for i in range(4) if i not in change]
            for new in itertools.combinations([s for s in pool if s not in keep], r):
                opts_new = list(cur)
                for i, s in zip(change, new):
                    opts_new[i] = s
                if not _spread(opts_new, idx):
                    continue
                far = sum(max(0, len(s ^ key) - 2) + (len(s ^ key) > 1) * .1 for s in new)  # yakın çeldirici
                score = (not _cue_free(opts_new, key, n_all), far, rnd.random())
                if best is None or score < best[0]:
                    best = (score, opts_new, change)
        if best:
            break
    if best is None:
        return q
    _, opts_new, change = best
    why = {}
    for note in q.get("option_notes") or []:  # eski notlardaki gerekçeler ("IV yanlış: …"), combo._notes biçimi
        for m in re.finditer(r"\b(V|IV|I{1,3}) yanlış: ([^;]+)", note or ""):
            why.setdefault(m.group(1), m.group(2).strip())
    q = dict(q)
    q["options"] = [label(s) if i in change else o for i, (s, o) in enumerate(zip(opts_new, opts))]
    notes = list(q.get("option_notes") or [""] * 4)
    for i in change:
        miss = [NUMS[j] for j in sorted(key - opts_new[i])]
        extra = [NUMS[j] for j in sorted(opts_new[i] - key)]
        parts = ([f"{', '.join(miss)} de cevaba girer"] if miss else []) + \
                [f"{x} cevaba girmez" + (f" ({why[x]})" if x in why else "") for x in extra]
        notes[i] = "; ".join(parts) + "."
    q["option_notes"] = notes
    return q


def _spread(opts: list[frozenset], idx: dict[str, int]) -> bool:
    """spread_ok, kökteki madde numaralarıyla (I, II, IV gibi atlamalı olabilir)."""
    return all(1 <= sum(i in o for o in opts) <= len(opts) - 1 for i in idx.values())


# ---------------------------------------------------------------- sorular

def _item(stem: str, items: list[str], truth: list[bool], quotes: list[tuple[str, str]], wrong_why: dict[str, str],
          pattern: str, unit: str, model: str, chunks: dict[str, dict], rnd: random.Random) -> dict | None:
    built = combo_options(truth, rnd)
    if built is None:
        return None
    opts, key = built
    text = stem + "\n" + "\n".join(f"{NUMS[i]}. {x}" for i, x in enumerate(items))
    chunk_ids = list(dict.fromkeys(c for _, c in quotes))
    q = Question(question=text, type="multiple_choice", options=opts, answer_index=key, answer=opts[key],
                 evidence_quote=quotes[0][0], evidence_quotes=[x for x, _ in quotes], bloom_level="understand",
                 difficulty="hard" if len(items) >= 5 else "medium", pattern=pattern,
                 option_notes=_notes(opts, key, wrong_why, truth))
    ctx = [chunks[c] for c in chunk_ids]
    it = {"unit": unit, "pages": sorted({c["page"] for c in ctx}), "model": model, "chunk_ids": chunk_ids,
          "q": q.model_dump(), "check": check(q, ctx)}
    it["id"] = rs.question_id(it)
    return it


def _split(n: int, rnd: random.Random) -> int:
    """n maddeden kaçı doğru: 5 → 2-3, 4 → 2-3 (hepsi ya da biri değil: tahmin kolaylaşır), 3 → 2 (tek doğruda
    kurnazlık süzgecinden geçen şık üçlüsü yok: combo_options None döner)."""
    return 2 if n == 3 else rnd.choice([2, 3])


def _stems(s: str) -> set[str]:
    """İçerik sözcüklerinin 5 harflik kökleri (Türkçe ekler: 'mutasyonu' = 'mutasyon'), 4 harften kısalar atılır."""
    return {t[:5] for t in norm(s).split() if len(t) >= 4}


def _fits(m: dict, target: list[dict]) -> bool:
    """Başka gruptan gelen aday yanlış madde olabilir mi?
    - Hedef üyelerle ortak içerik sözcüğü yok: 'Mutasyon' ↔ 'Mutasyon gerçekleştirme', 'Rulet tekerleği seçimi' ↔
      'Seçim gerçekleştirme' aynı kavramdı; iki savunulabilir cevap çıkıyordu.
    - Uzunluğu hedef üyelerinkine yakın (sözcük sayısı en az−1 … en çok+1): doğrular isim, yanlışlar cümle olunca
      ("İklim değişikliğini hafifletir") cevap biçimden bulunuyordu (aynı okumada 12 liste sorusunun 4'ü)."""
    if any(_stems(m["name"]) & _stems(t["name"]) or fuzz.ratio(norm(m["name"]), norm(t["name"])) >= 80
           for t in target):
        return False
    words = [len(t["name"].split()) for t in target]
    return min(words) - 1 <= len(m["name"].split()) <= max(words) + 1


def list_question(st: dict, g: int, n: int, rnd: random.Random, chunks: dict[str, dict]) -> dict | None:
    """st['lists'][g] grubu: gerçek üyeler + aynı notun başka gruplarının üyeleri (_fits: aynı kavram değil, biçimce
    benzer)."""
    target = st["lists"][g]
    pool = [m for j, o in enumerate(st["lists"]) if j != g for m in o["members"] if _fits(m, target["members"])]
    k = _split(n, rnd)
    if len(target["members"]) < k or len(pool) < n - k:
        return None
    true_m = rnd.sample(target["members"], k)
    false_m = rnd.sample(pool, n - k)
    order = rnd.sample([(m, True) for m in true_m] + [(m, False) for m in false_m], n)
    other = {norm(m["name"]): o["category"] for o in st["lists"] for m in o["members"]}
    wrong = {NUMS[i]: f"“{other.get(norm(m['name']), 'başka bir grup')}” grubundandır"
             for i, (m, t) in enumerate(order) if not t}
    stem = f"Aşağıdakilerden hangileri {target['category'].rstrip('.')} arasında yer alır?"
    return _item(stem, [m["name"] for m, _ in order], [t for _, t in order],
                 [(m["quote"], m["chunk"]) for m, _ in order], wrong, "combo_list", target["category"], st["model"],
                 chunks, rnd)


def statement_question(facts: list[dict], n: int, rnd: random.Random, chunks: dict[str, dict], topic: str,
                       model: str, pages: set[int] | None = None) -> dict | None:
    """Yargı sorusu: n yargı (aynı konunun sayfalarından), k'si doğru, kalanı tek ayrıntısı değişmiş yanlış sürüm. pages:
    konunun kendi sayfaları; yargılardan biri bunların dışındaysa (yakın sayfadan, request.combo_items) kökte konu
    adı yazılmaz."""
    if len(facts) < n:
        return None
    chosen = rnd.sample(facts, n)
    k = _split(n, rnd)
    truth = [True] * k + [False] * (n - k)
    rnd.shuffle(truth)
    items = [f["statement"] if t else f["false_version"] for f, t in zip(chosen, truth)]
    wrong = {NUMS[i]: f["changed"] for i, (f, t) in enumerate(zip(chosen, truth)) if not t}
    named = pages is None or all(f["page"] in pages for f in chosen)
    stem = (f"{topic} ile ilgili aşağıdaki" if named else "Aşağıdaki") + " yargılardan hangileri doğrudur?"
    return _item(stem, items, truth, [(f["quote"], f["chunk"]) for f in chosen], wrong, "combo_statements", topic,
                 model, chunks, rnd)


def plain_false(f: dict) -> bool:
    """Yanlış sürüm içerikten mi yanlış? Asıl yargıda olmayan bir mutlak sözcük eklenerek kurulmuşsa ("Sağlık hizmetlerinde
    halkın katılımına gerek duyulmaksızın SADECE uzmanlar …") sınav kurnazı onu notu bilmeden eler."""
    from src.verification.checks import _ABSOLUTE
    return not ({m.lower() for m in _ABSOLUTE.findall(f["false_version"])}
                - {m.lower() for m in _ABSOLUTE.findall(f["statement"])})


def topic_facts(st: dict, pages: set[int]) -> list[dict]:
    """Konunun (aramayla bulunan) sayfalarındaki yargılar."""
    return [f for f in st["facts"] if f["page"] in pages]
