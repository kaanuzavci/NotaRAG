"""İki notu birleştiren sorular. Aynı ders klasöründeki iki not birlikte kullanılır: "eski" (önce işlenen) ve "yeni";
ardışık hafta olmaları gerekmez, iki ayrı dersin notu asla (same_course). Üç biçim:

  - zincir: bir haftanın kuralının sonucu öbür haftanın kuralına girdi (extract_chains, §2ze). Programı tek notluk
    zincirlerle aynı yol yazar (chain_model.ask, §2s): bağımlılığı, anahtarı ve çeldiricileri kod kanıtlar.
  - öncüllü: eski haftadan yargı + yeni haftadan yargı (ikisi de hazır, combo.structure) + ancak ikisi bir arada
    bilinince karar verilen köprü yargı (bridges, §2zf). Soruyu ve şıkları kod kurar (premise_question).
  - günlük hayat eşleştirmesi (write_everyday, §2zg): eski haftadan karışan bir çift + yeni haftadan karışan bir çift,
    dört kavram aynı günlük sahnede birbirine yakın örneklerle. Soruyu ve şıkları kod kurar (everyday_question).

Neden iki hafta: kullanıcı, eski haftanın unutulmasının da zorluk olduğunu söylüyor. Bunun karşılığı kodda
open_options: yalnızca bir haftayı bilen öğrencide en az iki şık açık kalmalı. Üretim sınav anında değil, not çifti
için önceden, okunup havuza eklenir; sınava girişi request.joint_ok (notların hepsi seçili ve aynı derste)."""

from __future__ import annotations

import hashlib
import json
import random

from src import config
from src import review_store as rs
from src.generation import chain_model as C
from src.generation import combo as CB
from src.generation import matching as MT
from src.generation import material as M
from src.generation import multihop as MH
from src.llm.router import call, parse_json
from src.prompts import load_prompt
from src.textnorm import normalize_for_match as norm
from src.verification.checks import locate_evidence

DIR = config.DATA_DIR / "iki_hafta"
SIDES = ("a", "b")  # a: eski hafta, b: yeni hafta (bilgi kimliğinin ön eki)
NAMES = {"a": "OLDER", "b": "NEWER"}
CONTEXT_MAX = 6000  # zincir programının bağlamı: iki notun ilgili sayfaları (request._unit wide ile aynı)
# Zincir yalnızca okumada hatasız çıkarsa.
LEVELS = {"oncul3": "medium", "oncul5": "hard", "gunluk": "medium", "zincir": "medium"}
UNITS = {"oncul3": "öncüllü", "oncul5": "öncüllü", "gunluk": "günlük hayat eşleştirmesi", "zincir": "zincir"}
NEAR_MAX = 4  # iki öncülde bundan çok ortak kök: aynı bilgi ya da biri öbürünü ele veriyor (premise_parts)
CALL_TOKENS = 32000  # 3.1 Pro'nun düşünmesi 16.000'i doldurup yanıtı kesiyordu


def pair_id(old: str, new: str) -> str:
    return f"{old}+{new}"


def same_course(old: str, new: str) -> bool:
    """İki not en az bir kişinin aynı ders klasöründe mi? Değilse birleştirilmez."""
    from src import appdb
    with appdb.connect() as con:
        return con.execute("SELECT 1 FROM folder_docs a JOIN folder_docs b ON a.folder_id = b.folder_id AND a.user_id = b.user_id "
                           "WHERE a.doc = ? AND b.doc = ?", (old, new)).fetchone() is not None


def stamp(it: dict, form: str) -> dict:
    """Havuza girecek soru: kullanıcının koyduğu düzey (LEVELS) ve okunur birim adı (zincirinki İngilizce olay cümlesiydi)."""
    out = {k: v for k, v in it.items() if k != "id"}
    out.update(level_by="kullanıcı", set_level=LEVELS[form], unit=f"İki not birlikte: {UNITS[form]}", origin="ortak_soru",
               form=form, level_why="iki notu birlikte isteyen soru")
    return out


def _path(kind: str, old: str, new: str):
    """Çiftin dosyası; uzun not adları kısaltılır, karışmasın diye sonuna özet eklenir."""
    tag = hashlib.sha1(pair_id(old, new).encode("utf-8")).hexdigest()[:6]
    return DIR / f"{kind}_{old[:20]}_{new[:20]}_{tag}.json"


def _ask_json(role: str, prompt: str, path, key: str) -> list[dict]:
    """İstek → yanıttaki liste; ham hâli dosyada (aynı çift için ikinci kez ödenmez). Okunamayan yanıt yazılmaz."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["items"]
    r = call(role, prompt, json_mode=True, max_tokens=CALL_TOKENS, temperature=0.4)
    got = parse_json(r.text)
    items = [x for x in (got.get(key) if isinstance(got, dict) else got) or [] if isinstance(x, dict)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"model": r.model, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    return items


def _model_of(path) -> str:
    return json.loads(path.read_text(encoding="utf-8"))["model"]


# ---------------------------------------------------------------- 1. zincir

def side(sid: str) -> str:
    """Bilgi kimliğinin haftası: "ar3", "ac1.2" → a; ayrımda baştaki x atlanır ("xbc4" → b)."""
    return sid.removeprefix("x")[:1]


def merged(old: dict, new: dict) -> dict:
    """İki notun malzeme haritası tek haritada; kimlikler haftasıyla ("r3" → "ar3" / "br3") çakışmaz."""
    out: dict[str, list] = {"rules": [], "chains": [], "contrasts": []}
    for s, m in zip(SIDES, (old, new)):
        for key in out:
            out[key] += [{**x, "id": f"{s}{x['id']}"} for x in m.get(key) or []]
    return out


def crosses(steps: list[str]) -> bool:
    return {side(s) for s in steps} == set(SIDES)


def extract_chains(old: str, new: str, m: dict, n: int = 10, role: str = "generate_hard") -> list[dict]:
    """İki notu birbirine bağlayan zincirler (§2ze): 2-3 adım, iki haftadan da en az biri, ayrı kaynaklardan."""
    st = MH.statements(m)
    listing = "\n".join(f"- {k} ({NAMES[side(k)]}, {v['kind_tr']}, p.{v['page']}): {v['text']}" for k, v in st.items())
    prompt = (load_prompt("2ze").replace("{older}", old).replace("{newer}", new).replace("{n}", str(n))
              .replace("{statements}", listing))
    path = _path("zincirler", old, new)
    out = []
    for c in _ask_json(role, prompt, path, "chains"):
        steps = [str(s) for s in c.get("steps") or []]
        if not (2 <= len(steps) <= 3 and len(set(steps)) == len(steps) and all(s in st for s in steps)):
            continue
        if crosses(steps) and C.distinct(steps):
            carries = [str(x) for x in c.get("carries") or []][: len(steps) - 1]
            out.append({"steps": steps, "carries": carries + [""] * (len(steps) - 1 - len(carries)),
                        "case": str(c.get("case") or ""), "final": str(c.get("final") or "")})
    return out


def chain_slot(old: str, new: str, chain: dict, m: dict, chunks: dict[str, dict]) -> dict:
    """Zincirin üretim yuvası (chain_model.ask / build): bağlam iki notun ilgili sayfaları, önce eski hafta."""
    from src.generation.generate import _render
    text, anchors = MH.material_text(chain, m)
    ids = list(dict.fromkeys(a["chunk"] for a in anchors))
    pages = {(chunks[i]["doc"], chunks[i]["page"]) for i in ids}
    size = sum(len(chunks[i]["text"]) for i in ids)
    for cid, c in chunks.items():  # aynı sayfaların öbür parçaları, sınıra kadar
        if (c["doc"], c["page"]) in pages and cid not in ids and not c.get("pending_vision") \
                and size + len(c["text"]) <= CONTEXT_MAX:
            ids.append(cid)
            size += len(c["text"])
    picked = {d: sorted((chunks[i] for i in ids if chunks[i]["doc"] == d), key=lambda c: (c["page"], c["id"]))
              for d in (old, new)}
    unit = {"title": "İki hafta: " + (chain["case"][:60] or "zincir"), "chunks": picked[old] + picked[new],
            "text": "\n\n".join(f"{NAMES[s]} NOTE:\n{_render(picked[d])}" for s, d in zip(SIDES, (old, new))),
            "pages": sorted({c["page"] for cs in picked.values() for c in cs})}
    pid = pair_id(old, new)
    return {"doc": pid, "mid": C.chain_mid(pid, chain["steps"]), "chain": chain["steps"], "material_text": text, "unit": unit}


def quote_docs(q: dict, chunks: list[dict]) -> set[str]:
    """Sorunun kanıt alıntılarının bulunduğu notlar."""
    found = (locate_evidence(x, chunks) for x in {q.get("evidence_quote") or "", *(q.get("evidence_quotes") or [])} if x)
    return {c["doc"] for kind, c in found if kind}


# ---------------------------------------------------------------- 2. öncüllü

def bridges(old: str, new: str, chunks: dict[str, dict], n: int = 10, language: str = "tr",
            role: str = "generate_hard") -> list[dict]:
    """Ancak iki haftanın bilgisi bir araya gelince karar verilen yargılar (§2zf): {statement, false_version, changed,
    quotes: [(alıntı, parça)] (önce eski)}. Alıntılarından biri kendi notunda bulunmayan atılır."""
    from src.generation.generate import LANG_NAMES, _render
    dc = {d: CB._doc_chunks(d, chunks) for d in (old, new)}
    prompt = (load_prompt("2zf").replace("{older}", old).replace("{newer}", new).replace("{n}", str(n))
              .replace("{output_language}", LANG_NAMES.get(language, language))
              .replace("{older_pages}", _render(dc[old])).replace("{newer_pages}", _render(dc[new])))
    path = _path("kopru", old, new)
    out = []
    for x in _ask_json(role, prompt, path, "bridges"):
        quotes = []
        for d, key in ((old, "quote_old"), (new, "quote_new")):
            kind, c = locate_evidence(str(x.get(key) or ""), dc[d])
            if kind:
                quotes.append((str(x[key]), c["id"]))
        st, false = str(x.get("statement") or "").strip(), str(x.get("false_version") or "").strip()
        if len(quotes) == 2 and st and false and norm(st) != norm(false) \
                and CB.plain_false({"statement": st, "false_version": false}):
            out.append({"statement": st, "false_version": false, "changed": str(x.get("changed") or "").strip(),
                        "quotes": quotes, "model": _model_of(path)})
    return out


def open_options(options: list[frozenset], truth: dict[str, bool], known: set[str]) -> int:
    """Yalnızca known'daki öncülleri bilen öğrencide açık kalan şık sayısı."""
    return sum(all((k in o) == truth[k] for k in known) for o in options)


def premise_question(parts: list[dict], rnd: random.Random, chunks: dict[str, dict], model: str,
                     tries: int = 60) -> dict | None:
    """Öncüllü soru. parts: [{side "a" | "b" | "ab", statement, false_version, changed, quotes}]. Yalnızca bir haftanın
    yargılarını bilende (köprü bilinmez) en az iki şık açık kalana kadar şık düzeni yeniden kurulur; olmazsa None."""
    from src.verification.verify import option_set
    n = len(parts)
    for _ in range(tries):
        order = rnd.sample(parts, n)
        k = CB._split(n, rnd)
        truth = [True] * k + [False] * (n - k)
        rnd.shuffle(truth)
        items = [p["statement"] if t else p["false_version"] for p, t in zip(order, truth)]
        wrong = {CB.NUMS[i]: p["changed"] for i, (p, t) in enumerate(zip(order, truth)) if not t}
        it = CB._item("Aşağıdaki yargılardan hangileri doğrudur?", items, truth, [q for p in order for q in p["quotes"]],
                      wrong, "combo_statements", "İki not birlikte: öncüllü", model, chunks, rnd)
        if it is None:
            continue
        sets = [option_set(o) for o in it["q"]["options"]]
        told = dict(zip(CB.NUMS, truth))
        left = {s: open_options(sets, told, {CB.NUMS[i] for i, p in enumerate(order) if p["side"] == s}) for s in SIDES}
        if min(left.values()) >= 2:
            it["open_options"] = left
            it["premise_sides"] = [p["side"] for p in order]
            return it
    return None


def plain_part(f: dict, s: str) -> dict:
    """Tek haftanın hazır yargısı (combo.structure) → öncül."""
    return {"side": s, "statement": f["statement"], "false_version": f["false_version"], "changed": f["changed"],
            "quotes": [(f["quote"], f["chunk"])]}


def near_facts(bridge: dict, facts: list[dict], used: set[str], later: set[str] = frozenset()) -> list[dict]:
    """Köprü yargıya en yakın konudaki yargılar önce (ortak sözcük kökü), kullanılmış ve mutlak sözcükle bozulmuş
    olanlar hariç: öncüller birbirinden kopuk olmasın. later: başka çiftin sorusunda geçmiş alıntılar, en sona (aynı bilgi
    bir sınavda iki kez sorulmaz; ortak yargılı iki soru birbirini dışarıda bırakırdı)."""
    words = CB._stems(bridge["statement"])
    free = [f for f in facts if f["quote"] not in used and CB.plain_false(f)]
    return sorted(free, key=lambda f: (f["quote"] in later, -len(words & CB._stems(f["statement"]))))


def premise_parts(bridge: dict, facts: dict[str, list[dict]], used: set[str], each: int,
                  later: set[str] = frozenset()) -> list[dict] | None:
    """Köprü yargı + her nottan each hazır yargı, köprüye yakın olandan başlayarak; hiçbiri köprüyle ya da seçilmiş bir
    öncülle NEAR_MAX'tan çok ortak kök taşımaz. 2026-12-23 denemesi: köprüye en yakın olan alınınca 5 sorunun ikisi
    bozulmuştu (9: iki öncül aynı bilgi, 5 ortak kök; 14: biri öbürünün cevabını veriyor, 6; sağlam üçünde en çok
    4). Yargı kalmadıysa None."""
    taken, out = [CB._stems(bridge["statement"])], [{**bridge, "side": "ab"}]
    for s in SIDES:
        n = 0
        for f in near_facts(bridge, facts[s], used, later):
            words = CB._stems(f["statement"])
            if n < each and all(len(words & t) <= NEAR_MAX for t in taken):
                taken.append(words)
                out.append(plain_part(f, s))
                n += 1
        if n < each:
            return None
    return out


# ---------------------------------------------------------------- 3. günlük hayat eşleştirmesi

def term_pairs(m: dict) -> list[tuple[dict, dict]]:
    """Malzeme haritasının birbirine karışır diye işaretli kavram çiftleri, her çift bir kez. Adında virgül olan kavram
    ("Z, Zero") girmez: şıkta kavramlar virgülle ayrılıyor."""
    out, seen = [], set()
    for s in m.get("term_sets") or []:
        terms = [t for t in s["terms"] if "," not in t["term"]]
        for t in terms:
            mate = next((u for u in terms if u is not t and t.get("confusable_with")
                         and MT._same(u["term"], t["confusable_with"])), None)
            if mate and (key := frozenset((norm(t["term"]), norm(mate["term"])))) not in seen and len(key) == 2:
                seen.add(key)
                out.append((t, mate))
    return out


def write_everyday(old: str, new: str, mats: dict[str, dict], n: int = 7, language: str = "tr",
                   role: str = "generate_hard") -> list[dict]:
    """Günlük hayat örnekleri (§2zg): model her küme için bir eski, bir yeni çift seçip dördünü aynı sahnede yazar.
    Dönen: [{"terms": [dört kavram], "examples": {norm(terim): örnek}, "why", "scene", "model"}]. Kavramının adını, kökünü
    ya da notun ayırt edici sözcüğünü taşıyan, çok kısa ya da uzun örneği olan küme atılır; bir çift bir kez kullanılır."""
    from src.generation.generate import LANG_NAMES
    pairs, lines = {}, []
    for s, tag, d in (("a", "A", old), ("b", "B", new)):
        for k, pq in enumerate(term_pairs(mats[d]), 1):
            pairs[f"{tag}{k}"] = pq
            lines.append(f"### {tag}{k} ({NAMES[s]})")
            lines += [f"- {t['term']}: {t['definition']} «{t['quote']}» — avoid: "
                      f"{', '.join(MT._own_words(t, list(pq))) or '-'}" for t in pq]
    prompt = (load_prompt("2zg").replace("{n}", str(n)).replace("{pairs}", "\n".join(lines))
              .replace("{output_language}", LANG_NAMES.get(language, language)))
    path = _path("gunluk", old, new)
    out, used = [], set()
    for x in _ask_json(role, prompt, path, "sets"):
        ids = [str(x.get("older") or "").strip(), str(x.get("newer") or "").strip()]
        if not (ids[0].startswith("A") and ids[1].startswith("B") and all(i in pairs for i in ids)) or used & set(ids):
            continue
        terms = [{**t, "confusable_with": u["term"]} for i in ids for t, u in (pairs[i], pairs[i][::-1])]
        got, why = {}, {}
        for e in x.get("examples") or []:
            t = next((t for t in terms if MT._same(t["term"], str(e.get("term") or ""))), None)
            text = str(e.get("example") or "").strip()
            mate = t and next(u for u in terms if u["term"] == t["confusable_with"])
            if t and 10 <= len(text.split()) <= 55 and not any(M._leaks(text, u["term"]) for u in terms) \
                    and not CB._stems(text) & CB._stems(" ".join(MT._own_words(t, [t, mate]))):
                got[norm(t["term"])], why[norm(t["term"])] = text, str(e.get("why_not_mate") or "").strip()
        if len(got) == 4:
            used |= set(ids)
            out.append({"terms": terms, "examples": got, "why": why, "scene": str(x.get("scene") or ""),
                        "model": _model_of(path)})
    return out


def everyday_question(s: dict, chunks: dict[str, dict], seed: str) -> dict | None:
    """Küme → eşleştirme sorusu. Şıklar matching.build'in 2×2 düzeni: bir değişim eski çiftte, öbürü yeni çiftte,
    böylece yalnızca bir haftayı bilende tam iki şık açık kalır."""
    it = MT.build({"topic": "", "terms": s["terms"]}, "cases", chunks, s["model"], seed, n=4, cases=s["examples"])
    if it is None:
        return None
    q = it["q"]
    lines = q["question"].split("\n")
    lines[0] = f"Aşağıda dört kavramın çalışma mantığına karşılık gelen günlük hayat örnekleri verilmiştir ({s['scene']})."
    lines[-1] = "Bu örnekler sırasıyla hangi kavramlara karşılık gelir?"
    q["question"] = "\n".join(lines)
    by = {norm(MT._cap(t["term"])): t for t in s["terms"]}
    q["solution"] = [f"{MT.NUMS[k]}. örnek: {name}. {s['why'].get(norm(by[norm(name)]['term']), '')} "
                     f"(s.{by[norm(name)]['page']})" for k, name in enumerate(q["answer"].split(", ")) if norm(name) in by]
    names = {norm(MT._cap(t["term"])): "a" if i < 2 else "b" for i, t in enumerate(s["terms"])}
    opts, key = [o.split(", ") for o in q["options"]], q["answer"].split(", ")
    it["open_options"] = {h: sum(all(o[k] == key[k] for k in range(len(key)) if names.get(norm(key[k])) == h) for o in opts)
                          for h in SIDES}
    it["unit"] = "İki not birlikte: günlük hayat eşleştirmesi"
    it["id"] = rs.question_id(it)
    return it if min(it["open_options"].values()) >= 2 else None
