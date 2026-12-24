"""Kart havuzu: notun temel düzeyde, kısa ve şıksız tam soruları — yalnızca bilgi kartları için (PROMPTS.md §2w).

Neden ayrı: kartlar sınav sorularından kuruluyordu; "…eşleştirmelerinden hangisi doğrudur?" gibi şıksız anlamsız,
öncüllü ve 400-600 harflik sorular karta düşüyordu. Kart kuralı (cards.card_ok) sıkılaşınca bazı notlarda kart
neredeyse kalmadı. "Gerekirse ders notu için benzer temel seviyede sorular ayrı olarak üretilmeli, kart havuzunda
ayrı tutulmalı, sınav sorularına temel sorular karışmamalı."

Akış (not başına): üretim birimleri (generate.build_units) → §2w ile toplu üretim (birden çok birim tek istekte, §2b
gibi; Flash, düşük düşünme) → şema + kod kontrolleri (kanıt alıntısı notta birebir; generate._postprocess) → kart kuralı
(card_ok) → tekrar denetimi (aynı notun mevcut kartlarıyla) → kör doğrulama (§4c: farklı aileden model cevabı görmeden
yazar, aynı mı bakılır) → data/cards/<belge>_<dil>.jsonl (yalnızca ekler; soru kimliği = sha1(model|soru)[:12]).
Bu dosyalar request.all_items'a girmez: sınav, soru bankası, sınav kâğıdı onları görmez; cards.pool okur.

    python -m src.generation.card_gen <belge> … [--butce 0.5]     # belirtilen notlar
    python -m src.generation.card_gen --hepsi [--en-az 25] [--butce 3]   # kartı en-az'dan az olan bütün notlar
    python -m src.generation.card_gen --kuru [<belge> …]           # API yok: not başına birim, istenecek ve var olan kart
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src import config

DIR = config.DATA_DIR / "cards"
QDIR = config.DATA_DIR / "questions"
PARALLEL = 8          # aynı anda doğrulanan kart (pipeline.PARALLEL gibi)
COVERED_MAX = 80      # isteme giden "zaten var olan kart" sayısı (fazlası istemi şişirir)


def path(doc: str, language: str) -> Path:
    return DIR / f"{doc}_{language}.jsonl"


def _read(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def load_all() -> dict[str, dict]:
    """Bütün kart havuzu dosyaları: kimlik → öğe (doc ve card_only alanlarıyla). cards.pool bunları süzer."""
    from src.review_store import question_id
    out: dict[str, dict] = {}
    for p in sorted(DIR.glob("*.jsonl")) if DIR.exists() else []:
        for it in _read(p):
            it["id"] = question_id(it)
            it["doc"] = next(iter(it.get("chunk_ids") or []), "?").split(":")[0]
            it["card_only"] = True
            out.setdefault(it["id"], it)
    return out


def language_of(doc: str) -> str:
    """Notun soru dili: sınav havuzundaki dosyasının eki (data/questions/<belge>_<dil>.jsonl); yoksa Türkçe."""
    for p in sorted(QDIR.glob(f"{doc}_*.jsonl")):
        lang = p.stem.rsplit("_", 1)[-1]
        if lang in ("tr", "en"):
            return lang
    return "tr"


def n_cards(text: str) -> int:
    """Birim başına istenen kart: ~450 harfte bir, 1-5 (sınav üretimi 500 harfte bir, en çok 4)."""
    return max(1, min(5, len(text) // 450))


def existing(doc: str) -> list[dict]:
    """Notun bugünkü kartları (sınav havuzundan karta uygun olanlar + kart havuzu): tekrar denetimi ve istemdeki liste."""
    from src import cards as K
    return K.pool([doc])


def prompt(group: list[dict], language: str, covered: list[str]) -> str:
    from src.generation.generate import LANG_NAMES
    from src.prompts import load_prompt
    blocks = "\n".join(f"### U{k + 1} — pages {u['pages']} — about {n_cards(u['text'])} card(s)\nContext:\n{u['text']}\n"
                       for k, u in enumerate(group))
    listed = "\n".join(f"  - {q}" for q in covered[:COVERED_MAX]) or "  (none)"
    return (load_prompt("2w").replace("{output_language}", LANG_NAMES.get(language, language))
            .replace("{covered}", listed).replace("{units}", blocks))


def generate(doc: str, language: str) -> list[dict]:
    """Notun bütün birimleri için kart adayları (kod kontrolünden ve kart kuralından geçmiş ya da gerekçesiyle
    reddedilmiş). Doğrulama yok (verify)."""
    from src import cards as K
    from src.generation.generate import _split_units, batch_groups, build_units
    from src.llm.router import call
    from src.pipeline import patient
    from src.verification.checks import mark_duplicates

    units = build_units(doc)
    have = existing(doc)
    covered = [it["q"]["question"] for it in have]
    out = []
    for g in batch_groups(units):
        n = sum(n_cards(u["text"]) for u in g)
        r = patient(call, "generate_batch", prompt(g, language, covered), json_mode=True,
                    max_tokens=max(16000, 250 * n + 8000), temperature=0.3, think=config.GEN_THINK_BULK or None,
                    what="kart üretimi")
        out += _split_units(r, g, force={"type": "short_answer", "difficulty": "easy", "bloom_level": "remember"})
    for it in out:
        q, chk = it["q"], it["check"]
        if chk["status"] != "rejected" and not K.card_ok(q):
            chk["status"] = "rejected"
            chk["rejected"].append("not_card")  # §2w'ye uymayan (uzun, şıka bağlı, 3+ adım …): kart kuralı süzer
    mark_duplicates(out, keep=have)
    return out


def verify(items: list[dict]) -> None:
    """Kör doğrulama (§4c, light): reddedilmişe dokunmaz; kota / yoğunlukta bekler (pipeline.patient)."""
    from src.pipeline import patient
    from src.review_store import load_chunks
    from src.verification.verify import verify_new
    chunks, lock, done = load_chunks(), threading.Lock(), [0]

    def one(it: dict) -> None:
        if it["check"]["status"] == "rejected":
            it["verification"] = {"label": "rejected", "why": "kod kontrolü: " + ", ".join(it["check"]["rejected"])}
        else:
            it["verification"] = patient(verify_new, it, chunks, what="kart doğrulama")
        with lock:
            done[0] += 1
            if done[0] % 10 == 0 or done[0] == len(items):
                print(f"   doğrulama {done[0]}/{len(items)}", flush=True)

    with ThreadPoolExecutor(PARALLEL) as pool:
        list(pool.map(one, items))


def run(doc: str, language: str | None = None) -> list[dict]:
    """Bir not: üret → doğrula → kart havuzuna EKLE (dosyadaki kartlara dokunulmaz; aynı kimlik ikinci kez yazılmaz)."""
    from src import jsonl
    from src.review_store import question_id
    language = language or language_of(doc)
    p = path(doc, language)
    known = {question_id(it) for it in _read(p)}
    items = [it for it in generate(doc, language) if question_id(it) not in known]
    ok = [it for it in items if it["check"]["status"] != "rejected"]
    print(f"■ {doc}: {len(items)} aday, kod kontrolü ve kart kuralından {len(ok)} geçti "
          f"({dict(Counter(r for it in items for r in it['check']['rejected']))})", flush=True)
    verify(items)
    DIR.mkdir(parents=True, exist_ok=True)
    jsonl.append(p, items)
    labels = Counter(it["verification"]["label"] for it in items)
    print(f"   {dict(labels)} → {p.name}", flush=True)
    return items


def _docs() -> list[str]:
    from src.generation.generate import _load
    return sorted({s["doc"] for s in _load("sections.jsonl")})


def main(argv: list[str]) -> None:
    from src import cards as K
    from src.generation.generate import build_units
    from src.llm import ledger
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d  # noqa: E731
    if "--butce" in argv:  # deney tavanı: bu süreçten başlayan Vertex harcaması (router.check_budget)
        os.environ["NOTARAG_TAVAN_USD"] = opt("--butce", "")
    names = [a for a in argv if not a.startswith("--") and a not in (opt("--butce", None), opt("--en-az", None))]
    least = int(opt("--en-az", "25"))
    docs = names
    if not names and "--hepsi" in argv:
        docs = [d for d in _docs() if len(K.pool([d])) < least]
    if "--kuru" in argv:
        docs = names or _docs()
        for d in docs:
            units = build_units(d)
            print(f"{len(K.pool([d])):4d} kart · {len(units):3d} birim · istenecek ~{sum(n_cards(u['text']) for u in units):3d}"
                  f"  {d}")
        return
    if not docs:
        print(__doc__)
        return
    spent0 = ledger.spend_usd()
    for d in docs:
        run(d)
    print(f"\nBitti: {len(docs)} not, Vertex harcaması {ledger.spend_usd() - spent0:.3f} $", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
