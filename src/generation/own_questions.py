"""Notun kendi soruları: ders notunun içinde hazır duran çoktan seçmeli sorular havuza.

  1. Kod soru sayfalarını bulur: en az üç satırı "A)" … "E)" ile başlayan sayfa (question_pages). Yoksa istek yok.
  2. Model soruları BİREBİR çıkarır (§2i): soru, şıklar, notun yazdığı cevap (ya da açıklamanın gösterdiği), cevap
     sayfası, açıklama, ders sayfasından bir destek alıntısı, en zayıf çeldirici.
  3. Kod denetler: soru ve her şık sayfanın metninde (uydurma / düzeltme yok); yazılı cevap cevap sayfasında geçiyor;
     beş şık dörde iner (en zayıf çeldirici çıkar; bütün sistem dört şıkla çalışıyor, asıl beş şık kayıtta kalır);
     kanıt ders sayfasından (cetvelin notlu çözümü cevap sayfasını değil dersi okusun).
  4. Doğrulayıcıya gitmez: cevap notta yazılıysa hocanın anahtarı, değilse hocanın açıklamasının gösterdiği şık.
     Denetim yalnızca metnin PDF'te birebir geçmesi (çıkarımı yapan model uydurmasın).
  5. Düzey en çok orta: kolay / orta ayrımı yüklemedeki cetvel ve şık testinden. Kimlik: model "belge"
     (sha1("belge|soru")); kalıp "own_question". Ham çıkarım önbelleği data/own_questions/<belge>_<dil>.json.
     Kullanım: python -m src.generation.own_questions <belge> [--dil tr] [--yeniden] (eski not: havuza ekler,
     doğrular, ölçer)
"""

from __future__ import annotations

import json
import re
import sys

from pydantic import ValidationError
from rapidfuzz import fuzz

from src import config
from src import review_store as rs
from src.generation.combo import _doc_chunks
from src.generation.generate import _render
from src.generation.schema import Question
from src.llm.router import call, parse_json
from src.prompts import load_prompt
from src.textnorm import normalize_for_match as norm
from src.verification.checks import check, locate_evidence

DIR = config.DATA_DIR / "own_questions"
OPTION_LINE = re.compile(r"(?m)^\s*[A-E][).]\s+\S")
LETTERS = "ABCDE"
MODEL = "belge"
# Hocanın sorusunda kodun biçim sezgileri (hepsi / hiçbiri şıkkı, iç içe şık, "bu …" kökü) yanlış alarm olabilir:
# yalnızca bunlar varsa soru reddedilmez, uyarı olarak kalır.
SOFT = {"all_none_option", "near_duplicate_options", "context_reference", "answer_option_mismatch"}


def question_pages(doc: str, chunks: dict[str, dict]) -> list[int]:
    """Soru sayfası gibi görünen sayfalar: en az üç satırı "A)" … "E)" ile başlıyor."""
    pages: dict[int, list[str]] = {}
    for c in _doc_chunks(doc, chunks):
        pages.setdefault(c["page"], []).append(c["text"])
    return sorted(p for p, texts in pages.items() if len(OPTION_LINE.findall("\n".join(texts))) >= 3)


def _found(text: str, where: str, at_least: int = 90) -> bool:
    t = norm(text)
    return len(t) >= 2 and fuzz.partial_ratio(t, norm(where)) >= at_least


def _drop(options: list[str], key: int, hint) -> int:
    """Beş şıktan çıkacak çeldirici: modelin "en zayıf" dediği (anahtar değilse), yoksa anahtara en az benzeyen."""
    if isinstance(hint, str) and hint.strip().upper()[:1] in LETTERS[:len(options)]:
        d = LETTERS.index(hint.strip().upper()[:1])
        if d != key:
            return d
    return min((i for i in range(len(options)) if i != key),
               key=lambda i: fuzz.token_set_ratio(norm(options[i]), norm(options[key])))


def item_of(x: dict, dc: list[dict], qa_pages: set[int]) -> dict | None:
    """Modelin çıkardığı bir soru → havuz öğesi (denetimden geçemezse None)."""
    try:
        page = int(x.get("page"))
    except (TypeError, ValueError):
        return None
    text = "\n".join(c["text"] for c in dc if c["page"] == page)
    question = str(x.get("question") or "").strip()
    options = [str(o).strip() for o in x.get("options") or [] if str(o).strip()]
    if not text or not question or not 4 <= len(options) <= 5:
        return None
    if not _found(question, text) or not all(_found(o, text, 85) for o in options):
        return None  # metinde yok: model uydurmuş ya da düzeltmiş
    letter = str(x.get("answer_letter") or "").strip().upper()[:1]
    if letter not in LETTERS[:len(options)]:
        return None
    key = LETTERS.index(letter)
    answer_page = x.get("answer_page") if isinstance(x.get("answer_page"), int) else None
    stated = bool(x.get("answer_stated"))
    if stated:  # yazılı cevap: cevap sayfasında "B) <anahtar şık>" satırı ya da sorunun sayfasında "Cevap: B"
        other = "\n".join(c["text"] for c in dc if c["page"] == answer_page) if answer_page not in (None, page) else ""
        lines = re.finditer(rf"(?m)^\s*{letter}[).]\s*(.+)$", other)
        stated = (any(fuzz.ratio(norm(m.group(1)), norm(options[key])) >= 85 for m in lines)
                  or bool(re.search(rf"(cevap|yanıt|doğru\s+cevap)\s*[:\-–]?\s*\(?{letter}\b", text, re.I)))
    original = list(options)
    if len(options) == 5:
        d = _drop(options, key, x.get("least_plausible"))
        options = [o for i, o in enumerate(options) if i != d]
        key -= d < key
    lesson = [c for c in dc if c["page"] not in qa_pages]
    explanation = str(x.get("explanation") or "").strip()
    kind, c = locate_evidence(str(x.get("support_quote") or ""), lesson)
    if kind:  # kanıt ders sayfasından; bağlam o sayfa ve komşu ders sayfaları
        evidence = str(x["support_quote"])
        ctx = [k for k in lesson if abs(k["page"] - c["page"]) <= 1]
    else:  # ders sayfasında destek yok: açıklama (cevap sayfası), o da yoksa sorunun kendisi
        answer_chunks = [k for k in dc if k["page"] == answer_page]
        first = re.split(r"(?<=[.!?])\s+", explanation)[0] if explanation else ""
        if first and locate_evidence(first, answer_chunks)[0]:
            evidence, ctx = first, answer_chunks
        else:
            evidence, ctx = question, [k for k in dc if k["page"] == page]
    try:
        q = Question(question=question, type="multiple_choice", options=options, answer_index=key,
                     answer=options[key], evidence_quote=evidence, evidence_quotes=[evidence], bloom_level="understand",
                     difficulty="medium", pattern="own_question", solution=[explanation] if explanation else None)
    except (ValidationError, TypeError):
        return None
    res = check(q, ctx)
    if res["status"] == "rejected" and set(res["rejected"]) <= SOFT:
        res.update(status="passed_checks", flags=res["flags"] + res["rejected"], rejected=[])
    it = {"unit": "Notun soruları", "pages": sorted({k["page"] for k in ctx}), "model": MODEL,
          "chunk_ids": [k["id"] for k in ctx], "q": q.model_dump(), "check": res,
          "own": {"page": page, "number": x.get("number"), "answer_page": answer_page, "answer_stated": stated,
                  "original_options": original, "dropped": original[d] if len(original) == 5 else None}}
    if res["status"] == "rejected":
        it["verification"] = {"label": "rejected", "why": "kod kontrolü: " + ", ".join(res["rejected"])}
    else:  # doğrulayıcıya gitmez: hocanın anahtarı ya da hocanın açıklamasının gösterdiği şık
        where = f"s.{answer_page}" if answer_page else f"s.{page}"
        it["verification"] = {"label": "verified", "source": "not",
                              "why": (f"cevap notun kendi cevap sayfasında ({where})" if stated
                                      else f"notun kendi sorusu; cevap hocanın açıklamasından ({where})")}
    return it


def extract(doc: str, language: str = "tr", chunks: dict | None = None, role: str = "generate_batch",
            refresh: bool = False) -> list[dict]:
    """Notun kendi soruları → havuz öğeleri (soru sayfası yoksa istek yok, boş liste)."""
    chunks = chunks or rs.load_chunks()
    pages = question_pages(doc, chunks)
    if not pages:
        return []
    dc = _doc_chunks(doc, chunks)
    path = DIR / f"{doc}_{language}.json"
    if path.exists() and not refresh:
        raw = json.loads(path.read_text(encoding="utf-8"))
    else:
        r = call(role, load_prompt("2i").replace("{context}", _render(dc)), json_mode=True, max_tokens=32000,
                 temperature=0.0, think=(config.GEN_THINK_BULK or None) if role == "generate_batch" else None)
        got = parse_json(r.text)
        # model bazen {"questions": [...]} yerine doğrudan liste döndürüyor
        qs_raw = got if isinstance(got, list) else (got.get("questions") if isinstance(got, dict) else None)
        raw = {"doc": doc, "model": r.model, "pages": pages, "questions": qs_raw or []}
        DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    qs = [x for x in raw["questions"] if isinstance(x, dict)]
    # soru ve cevap sayfaları ders sayfası sayılmaz (kanıt ve bağlam dersten gelsin)
    qa = set(pages) | {p + 1 for p in pages} | {x["answer_page"] for x in qs if isinstance(x.get("answer_page"), int)}
    return [it for it in (item_of(x, dc, qa) for x in qs) if it]


def backfill(doc: str, language: str = "tr", refresh: bool = False) -> list[dict]:
    """Eski bir not için: çıkar → havuz dosyasına EKLE (pipeline.merge_existing; üzerine yazmaz) → cetvelle ölç (kolay /
    orta ayrımı). Doğrulayıcı yok."""
    from src.pipeline import OUT, _measure, merge_existing

    chunks = rs.load_chunks()
    items = extract(doc, language, chunks, refresh=refresh)
    out = OUT / f"{doc}_{language}.jsonl"
    old = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines() if x.strip()] if out.exists() else []
    kept, stale, new = merge_existing(old, items, chunks)
    with out.open("a", encoding="utf-8") as f:  # yalnızca ekle
        for it in new:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    _measure([i for i in new if i["verification"]["label"] == "verified"])
    return new


if __name__ == "__main__":
    args = sys.argv[1:]
    lang = args[args.index("--dil") + 1] if "--dil" in args else "tr"
    new = backfill(args[0], lang, refresh="--yeniden" in args)
    from collections import Counter
    print(f"{len(new)} yeni soru:", dict(Counter(i["verification"]["label"] for i in new)),
          "· yazılı cevaplı:", sum(bool(i["own"]["answer_stated"]) for i in new))
