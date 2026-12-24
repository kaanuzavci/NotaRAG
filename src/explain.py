"""Bunu anlamadım: yanlış ya da boş bırakılan sorunun, notun kendi sayfasına dayanan kısa anlatımı ve havuzdan bir benzeri.

Sohbet değildir: öğrenci soru yazmaz, düğmeye basar. Anlatım bir kez yazılır ve saklanır (LOG); aynı soruda aynı şıkkı
seçen herkes aynı anlatımı anında görür. Öğrenciye gösterilmeden önce iki denetim (ikisi de kodla):
  1. Modele doğru cevap SÖYLENMEZ; soruyu nottan kendisi çözer. Bulduğu şık anahtarla aynı değilse anlatım gösterilmez.
  2. Alıntıladığı cümle notta aranır; bulunmazsa sorunun kendi kaynak cümlesi gösterilir (modelin cümlesi kaynak sayılmaz).
Model kapalıysa (kota, kredi) ekran sorunun hazır bilgileriyle açılır: şık notu, çözüm adımları, kaynak cümle.
"""

from __future__ import annotations

import time

from src import config, jsonl
from src import request as R
from src.topics import topic_map
from src.verification.checks import locate_evidence

LOG = config.DATA_DIR / "review" / "anlatimlar.jsonl"  # {id, picked, ok, idea, steps, why_not, quote, page, remember, model, t}
LETTERS = "ABCDE"
MAX_NOTE = 6000  # nota ayrılan karakter


def can(it: dict) -> bool:
    """Çoktan seçmeli ve şekilsiz sorular: model şekli görmüyor."""
    q = it["q"]
    return bool(q.get("type") == "multiple_choice" and q.get("options") and not q.get("figure"))


def saved() -> dict[tuple, dict]:
    return {(r["id"], r.get("picked")): r for r in jsonl.read(LOG)} if LOG.exists() else {}


def passage(it: dict, chunks: dict[str, dict]) -> list[dict]:
    """Sorunun dayandığı parçalar, sonra aynı sayfaların öbür parçaları (MAX_NOTE karakter); sayfa sırasıyla."""
    ids = [c for c in it.get("chunk_ids") or [] if c in chunks]
    pages = {(chunks[c]["doc"], chunks[c]["page"]) for c in ids}
    pages |= {(it.get("doc"), it.get("check", {}).get("evidence_page"))}
    ids += [c for c, x in chunks.items() if (x["doc"], x["page"]) in pages and c not in ids and not x.get("pending_vision")]
    out, size = [], 0
    for c in ids:
        if out and size + len(chunks[c]["text"]) > MAX_NOTE:
            break
        out.append(chunks[c])
        size += len(chunks[c]["text"])
    return sorted(out, key=lambda c: (c["doc"], c["page"]))


def build_prompt(it: dict, picked: int | None, part: list[dict]) -> str:
    from src.verification.verify import _fill
    q = it["q"]
    return _fill("9", note="\n\n".join(f"[page {c['page']}]\n{c['text']}" for c in part), question=q["question"],
                 options="\n".join(f"{LETTERS[i]}) {o}" for i, o in enumerate(q["options"])),
                 picked=f"{LETTERS[picked]}) {q['options'][picked]}" if picked is not None else "(left blank)")


def check(it: dict, picked: int | None, out: dict, part: list[dict]) -> dict:
    """Modelin yanıtı → saklanacak kayıt. ok: bulduğu şık anahtarla aynı ve anlatım dolu."""
    say = lambda k: str(out.get(k) or "").strip()
    steps = [str(s).strip() for s in out.get("steps") or [] if str(s).strip()][:4]
    found, src = locate_evidence(say("quote"), part) if len(say("quote")) >= 12 else (None, None)
    return {"id": it["id"], "picked": picked, "ok": say("answer")[:1].upper() == LETTERS[it["q"]["answer_index"]] and bool(say("idea")),
            "answer": say("answer")[:1].upper(), "idea": say("idea"), "steps": steps, "why_not": say("why_not") if picked is not None else "",
            "quote": say("quote").lstrip("•·-* ") if found else "", "page": src["page"] if found else None, "remember": say("remember")}


def make(it: dict, picked: int | None) -> dict | None:
    """Saklı anlatım ya da yenisi; model kapalıysa None (saklanmaz, sonra yeniden denenir)."""
    from src.llm.router import AllModelsExhausted, BudgetExceeded, call
    from src.review_store import load_chunks
    from src.verification.verify import _json
    if picked == it["q"]["answer_index"]:
        picked = None
    if rec := saved().get((it["id"], picked)):
        return rec
    part = passage(it, load_chunks())
    if not part:
        return None
    try:
        r = call("explain", build_prompt(it, picked, part), json_mode=True, max_tokens=6000)
    except (AllModelsExhausted, BudgetExceeded):
        return None
    out = _json(r.text)
    if not out:
        return None
    rec = {**check(it, picked, out, part), "model": r.model, "t": round(time.time())}
    jsonl.append(LOG, [rec])
    return rec


def close(it: dict, o: dict) -> bool:
    """Aynı bilgi ya da aynı sayfa: "benzeri" denebilir; yalnızca konusu aynıysa denmez."""
    page = it.get("check", {}).get("evidence_page")
    return (page is not None and o.get("check", {}).get("evidence_page") == page) or R.same_fact(R.facts(it), R.facts(o))


def similar(it: dict, skip: set[str], seen: set[str]) -> dict | None:
    """Havuzdan aynı bilgiyi soran, yoksa aynı sayfadan, o da yoksa aynı konudan bir soru. skip: açık sınavdaki sorular; seen: kişinin
    daha önce çözdükleri (sona kalır). Aynı yakınlıkta önce görülmemiş, sonra daha kolay ya da aynı düzey."""
    rank, blocked = {"easy": 0, "medium": 1, "hard": 2}, R.blocked_ids()
    mine, page = R.facts(it), it.get("check", {}).get("evidence_page")
    level = rank.get(it["q"].get("difficulty"), 1)
    topic = next((set(t["pages"]) for t in topic_map(it.get("doc", "")) if page in t["pages"]), set())
    best = None
    for o in R.all_items().values():
        if (o["id"] == it["id"] or o["id"] in skip or o["id"] in blocked or o.get("docs") or o.get("doc") != it.get("doc")
                or not can(o) or not R.usable(o)):
            continue
        near = 0 if R.same_fact(mine, R.facts(o)) else 1 if close(it, o) else 2 if o.get("check", {}).get("evidence_page") in topic else 3
        if near == 3:
            continue
        key = (near, o["id"] in seen, max(0, rank.get(o["q"].get("difficulty"), 1) - level), o["id"])
        if best is None or key < best[0]:
            best = (key, o)
    return best[1] if best else None
