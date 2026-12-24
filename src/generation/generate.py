"""Soru üretimi: bölüm → bağlam → LLM (PROMPTS.md §2) → şema → kod kontrolleri → şık karıştırma.

Üretim birimi: bir bölüm. Çok kısa bölümler (<MIN_CONTEXT karakter; EN'de tek slaytlık başlıklar) sonraki
bölümlerle birleştirilir; çok uzunlar parçalara bölünür. Görsel okuma bekleyen parçalar kullanılmaz.
"""

from __future__ import annotations

import hashlib
import json
import random
import re

from pydantic import ValidationError

from src import config
from src.generation.schema import Question
from src.llm.router import call, parse_json
from src.prompts import load_prompt
from src.verification.checks import check, mark_duplicates

MIN_CONTEXT = 400
MAX_CONTEXT = 4000
RELATED_CHARS = 600
LANG_NAMES = {"tr": "Turkish", "en": "English"}


def _load(name: str) -> list[dict]:
    path = config.DATA_DIR / "chunks" / name
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _render(chunks: list[dict]) -> str:
    return "\n\n".join(f"[s.{c['page']}] {c['text']}" for c in chunks)


def build_units(doc: str) -> list[dict]:
    """Bir belgenin üretim birimleri: [{title, chunks, text}]"""
    chunks = {c["id"]: c for c in _load("chunks.jsonl")}
    units, cur = [], None
    for sec in (s for s in _load("sections.jsonl") if s["doc"] == doc):
        usable = [chunks[i] for i in sec["chunk_ids"] if not chunks[i]["pending_vision"] and not chunks[i].get("recap")]
        if not usable:
            continue
        if cur and len(_render(cur["chunks"])) < MIN_CONTEXT:
            cur["titles"].append(sec["title"])
            cur["chunks"] += usable
            continue
        cur = {"titles": [sec["title"]], "chunks": usable}
        units.append(cur)
    out = []
    for u in units:  # uzun birimleri parçala
        part: list[dict] = []
        for c in u["chunks"]:
            if part and len(_render(part + [c])) > MAX_CONTEXT:
                out.append({"titles": u["titles"], "chunks": part})
                part = []
            part.append(c)
        if part:
            out.append({"titles": u["titles"], "chunks": part})
    for u in out:
        u["text"] = _render(u["chunks"])
        u["title"] = " / ".join(dict.fromkeys(t for t in u["titles"] if t)) or "(başlıksız)"
        u["pages"] = sorted({c["page"] for c in u["chunks"]})
    return out


def _n_questions(text: str) -> int:
    """500 karaktere bir soru; tek sayfalık birimde en çok 4, birleşik birimde sayfa sayısı kadar (en çok 8). 2026-12-23:
    başlığı bütün slaytlarda aynı olan notta (ds_lec09, "Olasılık Dağılımları") 9-10 sayfa tek birim oluyordu ve
    sınır 4'tü: 34 sayfadan 18 soru çıktı, slaytları ayrı başlıklı notlarda sayfa başına bir soru çıkıyor."""
    pages = len(set(re.findall(r"\[s\.(\d+)\]", text)))
    return max(1, min(max(4, min(8, pages)), len(text) // 500))


# Doğru / yanlış çıkarıldı. Kısa cevap bilgi kartlarını besler. D/Y geri gelirse: ["multiple_choice", "true_false",
# "short_answer", "multiple_choice"]
_TYPE_CYCLE = ["multiple_choice", "short_answer", "multiple_choice"]


def _type_plan(n: int, unit_index: int) -> str:
    """Tip dağılımını kod belirler (model 'çeşitlendir' talimatına uymuyordu: EN→TR pilotunda 12/12 ÇS).

    Döngü birim sırasına göre kaydırılır; böylece tek soruluk birimler de belge genelinde farklı tipler alır.
    """
    types = [_TYPE_CYCLE[(unit_index + i) % len(_TYPE_CYCLE)] for i in range(n)]
    return ", ".join(f"{i + 1}) {t}" for i, t in enumerate(types))


# Çözüm / şık notunda şığa harfiyle atıf ('D seçeneği çıkarılamaz', 'A şıkkı', 'A, C ve D seçenekleri'). Sorudaki
# A, B noktaları ya da 'AB' sayısı bu kalıba girmez (harf ya da harf listesinden sonra 'seçenek' / 'şık' gelmeli).
OPTION_REF = re.compile(r"\b([A-D](?:\s*,\s*[A-D])*(?:\s+(?:ve|veya|ile)\s+[A-D])?)(\s+(?:seçene\w*|şık\w*))")
# Yargı sözcüklü atıf: '(D çıkarılamaz)', '(A çıkarılır)', 'A, C ve D doğrudur' — "seçenek / şık" sözcüğü yok,
# harften hemen sonra yargı gelir. "A doğrusu" (geometri) ya da "A ve B sıfır olamaz" girmez (yargı listesi dar).
VERDICT_REF = re.compile(r"(?<![\w'’])([A-D](?:\s*,\s*[A-D])*(?:\s+(?:ve|veya)\s+[A-D])?)"
                         r"(\s+(?:çıkarıl\w*|elenir|elenebilir|doğrudur|yanlıştır|doğru|yanlış)(?!\w))")
# Harften ÖNCE gelen sözcükle atıf: 'seçenek A', 'cevap B', 'yanıt C'dir'. Harften sonra kesme, boşluk, noktalama ya
# da satır sonu gelmeli.
PREFIX_REF = re.compile(r"(?<!\w)(?:[Ss]eçene\w*|[Şş]ık\w*|[Cc]evap\w*|[Yy]anıt\w*)\s+([A-D])(?=['’\s.,;:)]|$)")


# Sırayla atıf: 'ilk seçenek', 'üçüncü şıkka', 'doğru seçenek ilk ifadedir'. 'Üçüncü öncül / yargı' girmez: öncüller
# karıştırılmaz. 'Son seçenek olarak' deyimdir.
_NTH = ("birinci", "ikinci", "üçüncü", "dördüncü")
ORDINAL_REF = re.compile(r"(?<!\w)([Bb]irinci|[İi]lk|[İi]kinci|[Üü]çüncü|[Dd]ördüncü|[Ss]on(?:uncu)?)"
                         r"(?=\s+(?:seçene\w*|şık\w*)\b(?!\s+olarak)|\s+(?:ifade|cevap|yanıt)\w*)")
_ANSWER_WORD = re.compile(r"doğru\s+(?:seçene\w*|şık\w*|cevap\w*|yanıt\w*)\s*:?\s*$", re.I)


def _renumber(text: str, order: list[int]) -> str:
    """Şıkka sırasıyla yapılan atıfı yeni sıraya çevirir ('ilk seçenek' → 'dördüncü seçenek')."""
    def one(m: re.Match) -> str:
        after = text[m.end():].lstrip()
        if not after.startswith(("seçene", "şık")) and not _ANSWER_WORD.search(text[:m.start()]):
            return m.group(0)  # 'üçüncü ifade': şık değil öncül olabilir; yalnızca "doğru seçenek ilk ifadedir"
        w = m.group(0).replace("İ", "i").lower()
        old = 0 if w == "ilk" else 3 if w.startswith("son") else _NTH.index(w)
        new = _NTH[order.index(old)]
        return {"i": "İ", "ü": "Ü"}.get(new[0], new[0].upper()) + new[1:] if m.group(0)[0].isupper() else new
    return ORDINAL_REF.sub(one, text)


def relabel(text: str, order: list[int], patterns: tuple[re.Pattern, ...] = (OPTION_REF, VERDICT_REF, PREFIX_REF)) -> str:
    """Karıştırmadan önceki şık harflerini yeni sıraya çevirir (order[k] = yeni k. şıkkın eski konumu). 2026-10-20'ye kadar
    çevrilmiyordu: Halk Sağlığı sınavında cevap B iken çözüm 'D seçeneği çıkarılamaz' diyordu (11 soru); yargı
    sözcüklü biçim ('(D çıkarılamaz)') aynı gün eklendi (4 soru), harften önce sözcüklü biçim 2026-11-21. Bütün
    kalıpların eşleşmeleri ÖZGÜN metinde bulunur, sonra bir kez çevrilir: bir harf iki kalıba uysa da iki kez
    dönmez. Sırayla yapılan atıflar ('ilk seçenek') ayrıca çevrilir (_renumber)."""
    new = lambda x: "ABCD"[order.index("ABCD".index(x.group(0)))]  # noqa: E731
    spans: list[tuple[int, int]] = []
    for pat in patterns:
        for m in pat.finditer(text):
            s, e = m.span(1)
            if not any(s < e2 and s2 < e for s2, e2 in spans):
                spans.append((s, e))
    for s, e in sorted(spans, reverse=True):
        text = text[:s] + re.sub(r"[A-D]", new, text[s:e]) + text[e:]
    return _renumber(text, order)


def _shuffle(q: dict, seed: str) -> dict:
    """Şıkları deterministik karıştır (aynı soru her çalıştırmada aynı sırada); LLM'in A-şıkkı yanlılığını kaldırır.
    Çözüm adımları ve şık notlarındaki harfli atıflar da yeni sıraya çevrilir (relabel)."""
    if q["type"] != "multiple_choice":
        return q
    rng = random.Random(seed)
    order = list(range(4))
    rng.shuffle(order)
    q = dict(q)
    q["options"] = [q["options"][i] for i in order]
    for k in ("option_values", "option_notes"):  # şık değerleri ve notları şıklarla birlikte taşınır
        if q.get(k):
            q[k] = [q[k][i] for i in order]
    q["answer_index"] = order.index(q["answer_index"])
    if q.get("solution"):
        q["solution"] = [relabel(s, order) if isinstance(s, str) else s for s in q["solution"]]
    if q.get("option_notes"):
        q["option_notes"] = [relabel(s, order) if isinstance(s, str) else s for s in q["option_notes"]]
    return q


BLOOM_TARGET = {
    "remember": "Every question must target the \"remember\" level: recall of a fact, term or definition stated in the Context.",
    "apply": ("Every question must target the \"apply\" level: the student must use a rule, formula or procedure stated "
              "in the Context on a concrete case (e.g. compute a value, trace a step, choose the outcome of an operator). "
              "The case and its answer must follow entirely from the Context; if the Context has no rule that can be "
              "applied, return an empty \"questions\" array."),
}


# Etiket ARTIK ZORLA YAZILMAZ: eskiden kod her soruya istenen düzeyi yazıyordu; TYT "zor" isteğinde Gemini kendi
# ürettiği 17 sorunun 14'üne "orta" demişti. Üretecin etiketi korunur, düzey ölçülür (src/difficulty.py,
# src/simulate.py); istenen düzeyde ölçülmeyen soru sınava girmez, havuza kendi düzeyiyle kalır.
DIFFICULTY_TARGET = {
    "easy": ("Target EASY questions: the answer is stated in one sentence of the Context and the student only "
             "recognises or recalls it, or does one direct step."),
    # 2026-10-19 (v3): gerçek öğrenci verisi ve yeni belge ölçümü. Öğrenciyi en çok zorlayan: birbirine BAĞIMLI 2-4 adım
    # (sözel zincir dersine göre −7,7 puan, 3 adım −5,6), her adımda notun FARKLI bir kuralı ve bir adımda gizli karar
    # (hangi madde biter, cisim yüzer mi); gözlemden nedene GERİ çıkarım (kan grubu, dalga leğeni). Çok ayrı bilgiyi
    # birlikte sormak (genişlik) zorlaştırmıyor (+4,2). Fizik B Konu-3'te v2'nin "zincir"leri aynı formülü iki kez
    # uyguluyordu, çıkarım sınırının cevabı açık varsayımla çelişen saçma bir şıktı ("viskozite azaldı"): 10 sorunun 2'si
    # zorca, 8'i orta. v4 denendi, geri alındı: kalıp sırası ters çıkarım önde, yanılgılı öncül "birim başına en çok
    # bir", ters çıkarımda "anahtar gözlemin her parçasına birlikte uyan tek şık" ("çok koşul" ikincil işlem olarak: ENEM
    # +0,64). Ters çıkarımların 8'inin 6'sı yalnızca şıklarla çözüldü (v3'te 4'te 1: ek cümle anahtarı ele veriyordu);
    # parçalar 2 soruluk olduğundan "birim başına bir" yanılgılı öncülü azaltmadı (v3 10/19, v4 9/18); zincir ve çıkarım
    # sınırı hiç çıkmadı. v5 denendi, geri alındı: v3 + 5. kalıp "çok koşul" (multi_condition: kök 2-3 koşul, şıklar
    # somut durumlar, her çeldirici bir koşulu bozar, şıklar koşul sözcüklerini tekrarlamaz). Kabul kuralı baştan:
    # kavramsal notta zor ≥ %50, formüllü notta ≥ %60. 2026-11-23: yanılgılı öncül kalıbı (I-II-III) çıkarıldı: her öncül
    # tek kuralı uygular, zincir yok; ders_5'in iki zor isteğinde okumada 0/4 zor. Metnin kalanı aynı (eski 3. kalıp için
    # git geçmişi; orta metni MEDIUM_1025 öncüllüyü korur).
    "hard": ("Target HARD questions. Each question follows ONE of these three patterns; for each unit, choose the "
             "patterns its Context supports and, when it allows, use different patterns among the unit's questions. "
             "(1) \"chain\": on a NEW case the student needs at least THREE dependent steps (each step's result is the "
             "input or the condition of the next), the steps use at least two DIFFERENT rules, formulas or facts of the "
             "Context (applying one formula twice is not a chain), and one step is a hidden DECISION that the stem does "
             "not announce (which case applies, which quantity runs out, whether a condition holds, which direction "
             "or sign) and that changes how the next step is done. "
             "(2) \"reverse_inference\": the stem describes an OBSERVED outcome or behaviour in a NEW case and asks for "
             "its cause, hidden state or the conditions that can (\"olabilir\") or must (\"kesinlikle\") hold; the "
             "student reasons backwards through at least two rules of the Context; every distractor is consistent "
             "with part of the observation but violates another part or another rule. "
             "(3) \"inference_limit\": the stem gives a short NEW passage, case or small data set (not copied from the "
             "Context) and asks which statement CANNOT be concluded from it; each of the three other options follows "
             "only by applying a rule of the Context to the given information (not by restating it); the key is "
             "plausible and preferably true in general or for a familiar example, but the given information does not "
             "settle it; the key must never contradict an assumption stated in the stem or the Context (that makes it "
             "obvious). "
             "Rules for every pattern: do not name in the stem the rule, method or formula the student must apply "
             "when the situation can be described instead; the question stays self-contained. Ask exactly ONE thing; "
             "every option is one answer, never several answers joined by \";\" or "
             "\"and\"; no numbered statements (I., II., III.) with combination options. Depth, not breadth: the "
             "difficulty must come from linking rules, not from the number of separate "
             "facts asked; keep the stem as short as the situation allows, keep arithmetic simple, and never ask the "
             "student to recall a number, percentage, date or name stated in the Context. Options have similar length "
             "and form; the key is never the only long, hedged or explanatory option. Each distractor is the result "
             "of one named mistake (stopping one step early, the swapped rule, the missed decision); write it in "
             "option_notes. Add \"pattern\" (chain, reverse_inference or inference_limit), "
             "\"trap\" (one sentence in the output language naming the trap or misconception), and \"solution\": the "
             "ordered reasoning steps a student who studied the Context must take, one short sentence each in the "
             "output language. evidence_quotes are the Context sentences stating every rule or fact used (at least "
             "two). If the Context is descriptive (definitions, history, figures) and supports no question of these "
             "patterns, write fewer questions and label their real difficulty — labels are checked by measurement."),
}
# 2026-10-16'dan: dört kalıplı pilotun üç işe yarayan kalıbı. Önceki kural ("yeni durumda kuralı iki adımda uygulat,
# sayı tercih et") cetveli şişiriyordu: havuzdaki 31 "zor"un 22'si bileşikti (tek kökte birden çok kolay parça), bir
# kısmı nottaki sayıyı hatırlatıyordu. Gerçek zorluk verisinde (TurkishMMLU, MEB 3 Adım) zorluk çok adımlı kural
# uygulamasından, yanılgı tuzağından ve çıkarım sınırından geliyor; uzunluk ve öncül biçimi getirmiyor. "Yöntemi
# söylenmeyen" kalıbı 0/7 → çıkarıldı. 2026-10-16'dan 2026-10-19'a kadarki "zor" metni (üç kalıp: zincir, yanılgı
# öncülleri, çıkarım sınırı). "Orta" bunu kullanmaya devam eder: toplu üretim modeliyle (3.8 Flash) ölçüldü, 18/26
# orta (aşağıdaki not); v3 orta için ölçülmedi.
HARD_1016 = ("Target HARD questions. Each question follows ONE of these three patterns; for each unit, choose the "
             "patterns its Context supports and, when it allows, use different patterns among the unit's questions. "
             "(1) \"chain\": the student applies the Context's rules in at least two DEPENDENT steps (the result of "
             "one step is the input of the next) to reach one final answer, and one step hides a trap (a condition, a "
             "sign, an order, an off-by-one, a boundary). Needs a rule, formula or procedure that can be traced on a "
             "new case. "
             "(2) \"misconception_premises\": the stem presents a NEW case and three numbered statements (I., II., "
             "III.) about it; at least one false statement is a plausible misconception (it sounds right, but the "
             "Context contradicts it) and at least one true statement sounds surprising; the statements are judged "
             "by applying the Context, not by recognising its sentences; the four options are combinations such as "
             "\"Yalnız I\", \"I ve II\", \"II ve III\", \"I, II ve III\". "
             "(3) \"inference_limit\": the stem gives a short NEW passage, case or small data set (not copied from the "
             "Context) and asks which statement CANNOT be concluded from it; three options follow from the given "
             "information (at least one only by a careful inference that uses a rule of the Context) and the key is "
             "plausible, maybe even true in general, but does not follow from the given information. "
             "Rules for every pattern: do not name in the stem the rule, method or formula the student must apply "
             "when the situation can be described instead; the question stays self-contained. Ask exactly ONE thing; "
             "every option is one answer (in pattern 2 one combination), never several answers joined by \";\" or "
             "\"and\". The difficulty must come from the reasoning: keep the stem as short as the situation allows, "
             "keep arithmetic trivial, and never ask the student to recall a number, percentage, date or name stated "
             "in the Context. Each distractor is the result of one named mistake; write it in option_notes. Add "
             "\"pattern\" (chain, misconception_premises or inference_limit), \"trap\" (one sentence in the output "
             "language naming the trap or misconception), and \"solution\": the ordered reasoning steps a student "
             "who studied the Context must take, one short sentence each in the output language. evidence_quotes are "
             "the Context sentences stating every rule or fact used (at least two). If the Context is descriptive "
             "(definitions, history, figures) and supports no question of these patterns, write fewer questions and "
             "label their real difficulty — labels are checked by measurement.")
# Yanlış öncül ve çeldirici içerikten yanlış olmalı. Ölçüm tarafında da yakalanıyor: difficulty.absolute_cue.
PLAIN_FALSE = ("Every false statement and every distractor must be wrong because of its content: a swapped concept, "
               "a reversed relation or direction, a dropped condition, a wrong cause or case. Never make it wrong by "
               "an absolute or exaggerating word the Context does not use (only, always, never, completely, without "
               "exception, by itself; in Turkish yalnızca, sadece, her zaman, asla, tamamen, istisnasız, tıpatıp, tek "
               "başına): a test-wise student who rejects every absolute statement must not find the key. In a "
               "\"which cannot be concluded\" question the key must not contradict the stem, and the other options "
               "must not merely restate the stem.")
# Orta 2026-10-25'ten: HARD_1016'nın yalnızca iki kalıbı, zincir ve yanılgılı öncüller; metnin kalanı aynı. Havuzdan
# seçimde de çıkarım sınırı sona (request.WEAK_LAST).
MEDIUM_1025 = ("Target HARD questions. Each question follows ONE of these two patterns; for each unit, choose the "
               "patterns its Context supports and, when it allows, use both patterns among the unit's questions. "
               "(1) \"chain\": the student applies the Context's rules in at least two DEPENDENT steps (the result of "
               "one step is the input of the next) to reach one final answer, and one step hides a trap (a condition, "
               "a sign, an order, an off-by-one, a boundary). Needs a rule, formula or procedure that can be traced on "
               "a new case. "
               "(2) \"misconception_premises\": the stem presents a NEW case and three numbered statements (I., II., "
               "III.) about it; at least one false statement is a plausible misconception (it sounds right, but the "
               "Context contradicts it) and at least one true statement sounds surprising; the statements are judged "
               "by applying the Context, not by recognising its sentences; the four options are combinations such as "
               "\"Yalnız I\", \"I ve II\", \"II ve III\", \"I, II ve III\". "
               "Rules for every pattern: do not name in the stem the rule, method or formula the student must apply "
               "when the situation can be described instead; the question stays self-contained. Ask exactly ONE "
               "thing; every option is one answer (in pattern 2 one combination), never several answers joined by "
               "\";\" or \"and\". The difficulty must come from the reasoning: keep the stem as short as the situation "
               "allows, keep arithmetic trivial, and never ask the student to recall a number, percentage, date or "
               "name stated in the Context. Each distractor is the result of one named mistake; write it in "
               "option_notes. Add \"pattern\" (chain or misconception_premises), \"trap\" (one sentence in the output "
               "language naming the trap or misconception), and \"solution\": the ordered reasoning steps a student "
               "who studied the Context must take, one short sentence each in the output language. evidence_quotes "
               "are the Context sentences stating every rule or fact used (at least two). If the Context is "
               "descriptive (definitions, history, figures) and supports no question of these patterns, write fewer "
               "questions and label their real difficulty — labels are checked by measurement.")
DIFFICULTY_TARGET["hard"] += " " + PLAIN_FALSE
# Sayı / değer şıklı zor adaylar okumada %55 zor (öbür şık türleri %15-17). v3'e (aşağıda) ve tipli zor istemine
# (generate_typed) eklenir.
HARD_MECHANISMS = (
    "What made questions truly hard for students who had studied the notes (read from our hardest questions): "
    "(a) a hidden condition that changes the result: an edge case or boundary the stem does not flag (a negative lower "
    "bound, an off-by-one, whether a field is counted, which reference value applies); (b) a fact the student must "
    "first infer from the observed situation before any rule applies (an entry that must already be cached, a direction "
    "that swaps in the reply, a protocol implied by a code); (c) two close concepts of the notes that a careless student "
    "equates, one distractor being exactly the result of that confusion; (d) two or more different rules applied one "
    "after the other, each needing the previous result. Build every question on at least TWO of (a)-(d), and name them "
    "in \"trap\". Prefer an answer that is a value, a sequence or a state of this case (a number, a bit string, an "
    "address, which side, which one) over a sentence. The key never repeats a statement or the headline lesson of the "
    "notes (for example \"X does not prove Y\"): a student who memorised that sentence would pick it without reasoning; "
    "such a lesson may only be one step of the reasoning.")
DIFFICULTY_TARGET["hard"] += " " + HARD_MECHANISMS
DIFFICULTY_TARGET["medium"] = MEDIUM_1025 + " " + PLAIN_FALSE
# 4. tur denemesi (§2b şemasına sorudan önce "pattern" + "new_case"): işe yaramadı (3/28 orta), kapalı; eval açar.
MEDIUM_FIELDS = ""
# Zor istemin düz yazısı "pattern", "trap" ve "solution" ister (§2j DEPTH: çözüm en az dört adım), ama §2b'nin JSON
# şablonunda bu alanlar yoktu. Argon düz yazıyı izleyip yazıyordu; Gemini 3.1 Pro yalnızca şablonu izledi, üçünü de
# hiç yazmadı ve soruları sığ kaldı (aynı 16 yuvada okumada %36, Argon %79). Alanlar şablona Argon'un yazdığı
# sırayla, "difficulty"den sonra eklenir. Ek istek ya da ret yok: üretim süresi değişmez.
HARD_FIELDS = (',\n          "pattern": "string",\n          "trap": "string",\n'
               '          "solution": ["step", "step", "step", "step"]')


def _hard_block(block: str) -> str:
    """§2b şablonuna zor alanları (HARD_FIELDS)."""
    key = '"difficulty": "easy | medium | hard"'
    return block.replace(key, key + HARD_FIELDS, 1)
# Hesap problemi (§2c) "zor": yalnızca zincir kalıbı; öncül ve "ulaşılamaz" biçimi SymPy'li hesap şemasına uymaz.
DIFFICULTY_TARGET_WORKED = {
    # v3: gerçek öğrenci verisinde en zor hesaplar 3-4 adımlı ve her adım başka bir kural (mol → oran →
    # hacim → verim; sınırlayıcı madde + sıcaklık → basınç oranı); Fizik B Konu-3'te v2 zincirleri tek formülü iki kez
    # uyguluyordu (F_B, sonra W ile karşılaştırma): orta.
    "hard": ("Target HARD problems: on a NEW case the student needs at least THREE dependent steps (each step's "
             "result is the input or the condition of the next) that use at least two DIFFERENT rules or formulas "
             "of the Context (applying one formula twice is not a chain), and one step is a hidden DECISION the stem "
             "does not announce (which case applies, which quantity runs out or limits, whether a condition holds, "
             "which direction or sign) that changes how the next step is done. Ask exactly ONE final value. Do not "
             "name in the stem the formula to use when the situation can be described instead. Keep each step's "
             "arithmetic simple; the difficulty comes from choosing and chaining the rules. Each distractor's value "
             "is the result of one named mistake (the missed decision, stopping one step early, using a related but "
             "wrong rule)."),
    # Hesap probleminde "orta" eskisi gibi (5. tur yalnızca sözel sorularda denendi; zincir kalıbı orada "zor")
    "medium": ("Target MEDIUM questions: the student must understand an idea in other words, compare or classify, or "
               "carry out two steps; no single sentence of the Context answers it word for word."),
}


def _target_rules(prompt: str, bloom_target: str | None = None, difficulty: str | None = None,
                  worked: bool = False) -> str:
    """worked=True: hesap problemi (§2c); "zor" için zincir kuralı (DIFFICULTY_TARGET_WORKED), öbür düzeyler ortak."""
    targets = {**DIFFICULTY_TARGET, **DIFFICULTY_TARGET_WORKED} if worked else DIFFICULTY_TARGET
    extra = [BLOOM_TARGET[bloom_target]] if bloom_target else []
    extra += [targets[difficulty]] if difficulty in targets else []
    for rule in reversed(extra):
        prompt = prompt.replace("Rules:\n", f"Rules:\n- {rule}\n", 1)
    return prompt


def generate_unit(unit: dict, related: str, language: str, role: str = "generate", unit_index: int = 0,
                  bloom_target: str | None = None, n: int | None = None, types: list[str] | None = None,
                  difficulty: str | None = None) -> list[dict]:
    """bloom_target: None (model seçer) | 'remember' | 'apply' — bilişsel düzey deneyi için. n / types / difficulty: sınav
    isteğinden (verilmezse bölüm uzunluğuna göre sayı ve döngüsel tip planı)."""
    n = n or _n_questions(unit["text"])
    plan = ", ".join(f"{i + 1}) {t}" for i, t in enumerate(types)) if types else _type_plan(n, unit_index)
    prompt = (load_prompt("2").replace("{n_questions}", str(n)).replace("{type_plan}", plan)
              .replace("{context}", unit["text"])
              .replace("{related}", related or "(none)").replace("{output_language}", LANG_NAMES.get(language, language)))
    prompt = _target_rules(prompt, bloom_target, difficulty)
    r = call(role, prompt, json_mode=True, max_tokens=3000, temperature=0.3)
    try:
        raw = parse_json(r.text).get("questions", [])
    except (json.JSONDecodeError, AttributeError):
        return [{"unit": unit["title"], "pages": unit["pages"], "model": r.model, "q": {"raw": r.text[:500]},
                 "check": {"status": "rejected", "rejected": ["invalid_json"], "flags": []}}]
    items = _postprocess(raw, unit, r.model)
    for it in items:  # istenen düzey ayrı saklanır; sorunun etiketi üretecin kendi iddiasıdır (ölçülür)
        if difficulty:
            it["requested_difficulty"] = difficulty
    return items


def _postprocess(raw: list, unit: dict, model: str) -> list[dict]:
    """LLM'in bir birim için döndürdüğü sorular → şema → kod kontrolleri → şık karıştırma."""
    items = []
    for item in raw:
        base = {"unit": unit["title"], "pages": unit["pages"], "model": model,
                "chunk_ids": [c["id"] for c in unit["chunks"]]}  # doğrulayıcı aynı bağlamı görsün
        try:
            q = Question(**item)
        except (ValidationError, TypeError) as e:
            items.append({**base, "q": item, "check": {"status": "rejected", "rejected": ["schema"],
                                                       "flags": [], "detail": str(e)[:200]}})
            continue
        res = check(q, unit["chunks"])
        qd = q.model_dump()
        res["generated_answer_index"] = qd.get("answer_index")  # karıştırmadan önce (konum yanlılığı ölçümü)
        seed = hashlib.sha1(f"{model}|{qd['question']}".encode("utf-8")).hexdigest()
        from src.generation.combo import balance  # öncüllü soruda maddeler şıklara dengeli
        items.append({**base, "q": balance(_shuffle(qd, seed)), "check": res})
    return items


MAX_BATCH_UNITS = 12
MAX_BATCH_CHARS = 40_000


def _batch_prompt(units: list[dict], start_index: int, language: str, bloom_target: str | None = None) -> str:
    """§2'nin kural kısmı (değişmeden) + §2b toplu blok."""
    rules = load_prompt("2")
    rules = rules[:rules.index("Context:\n{context}")]
    if bloom_target:
        rules = rules.replace("Rules:\n", f"Rules:\n- {BLOOM_TARGET[bloom_target]}\n", 1)
    rules = (rules.replace("{n_questions}", "N (the number given for each unit)")
             .replace("{type_plan}", "the type plan given for each unit")
             .replace("{output_language}", LANG_NAMES.get(language, language)))
    blocks = []
    for k, u in enumerate(units):
        n = _n_questions(u["text"])
        blocks.append(f"### U{k + 1} — pages {u['pages']} — at most {n} question(s); "
                      f"types: {_type_plan(n, start_index + k)}\nContext:\n{u['text']}\n")
    return rules + load_prompt("2b").replace("{units}", "\n".join(blocks))


def generate_batched(units: list[dict], language: str, role: str, bloom_target: str | None = None) -> list[dict]:
    """Birden çok birim tek istekte (istek sınırlı sağlayıcılar için, PROMPTS.md §2b). Her birimin soruları
    o birimin kendi parçalarıyla kontrol edilir; tek birimlik üretimle aynı kontrol/doğrulama zincirinden geçer."""
    out, start = [], 0
    for g in batch_groups(units):
        out += generate_group(g, start, language, role, bloom_target)
        start += len(g)
    mark_duplicates(out)
    return out


def batch_groups(units: list[dict]) -> list[list[dict]]:
    """Birimleri tek isteğe sığacak gruplara böler (en çok MAX_BATCH_UNITS birim / MAX_BATCH_CHARS karakter)."""
    groups, cur = [], []
    for u in units:
        if cur and (len(cur) >= MAX_BATCH_UNITS or sum(len(x["text"]) for x in cur) + len(u["text"]) > MAX_BATCH_CHARS):
            groups.append(cur)
            cur = []
        cur.append(u)
    if cur:
        groups.append(cur)
    return groups


def generate_group(g: list[dict], start: int, language: str, role: str, bloom_target: str | None = None) -> list[dict]:
    """Tek grup = tek istek. Gruplar ayrı çağrıldığında biri başarısız olsa da diğerlerinin soruları korunur."""
    n_total = sum(_n_questions(u["text"]) for u in g)
    # Gemini 3.x önce "düşünür" ve düşünme token'ları çıktı sınırından düşer: sınır geniş tutulur
    # (istek sınırlı sağlayıcıda bu kotaya mal olmaz; 8k sınırda JSON 852 karakterde kesilmişti).
    r = call(role, _batch_prompt(g, start, language, bloom_target), json_mode=True, max_tokens=max(32000, 450 * n_total + 8000),
             temperature=0.3, think=_think(role, config.GEN_THINK_BULK))
    return _split_units(r, g)


def _think(role: str, level: str) -> str | None:
    """Toplu üretim zincirinin (generate_batch) düşünme düzeyi; öbür zincirler (zor: Argon, birim birim: qwen) modelin
    varsayılanıyla."""
    return (level or None) if role == "generate_batch" else None


def _split_units(r, g: list[dict], force: dict | None = None) -> list[dict]:
    """Toplu yanıtı ({"units": [{"unit": "U1", "questions": [...]}]}) birimlere dağıtıp her soruyu işler."""
    try:
        by_unit = {str(x.get("unit")): x.get("questions", []) for x in parse_json(r.text).get("units", [])}
    except (json.JSONDecodeError, AttributeError):
        by_unit = None
    out = []
    for k, u in enumerate(g):
        if by_unit is None:
            out.append({"unit": u["title"], "pages": u["pages"], "model": r.model, "q": {"raw": r.text[:300]},
                        "check": {"status": "rejected", "rejected": ["invalid_json"], "flags": []}})
        else:
            qs = by_unit.get(f"U{k + 1}", [])
            if force:
                qs = [{**q, **force} if isinstance(q, dict) else q for q in qs]
            out += _postprocess(qs, u, r.model)
    return out


# ---------------------------------------------------------------- hesap soruları (PROMPTS.md §2c)

_MATH = re.compile(r"[=≤≥⇒⇔√²³^!∑π]|\d\s*[+\-*/·]\s*\d")
_WORKED_CYCLE = ["multiple_choice", "short_answer", "multiple_choice"]


def math_units(units: list[dict]) -> list[dict]:
    """Formül/kural içeren birimler (eşitlik, kök, üs, faktöriyel, işlem): hesap sorusu yalnızca bunlardan istenir."""
    return [u for u in units if len(_MATH.findall(u["text"])) >= 4]


def _worked_prompt(units: list[dict], start_index: int, language: str) -> str:
    blocks = []
    for k, u in enumerate(units):
        n = 1 if len(u["text"]) < 1500 else 2
        types = ", ".join(f"{i + 1}) {_WORKED_CYCLE[(start_index + k + i) % len(_WORKED_CYCLE)]}" for i in range(n))
        blocks.append(f"### U{k + 1} — pages {u['pages']} — at most {n} problem(s); types: {types}\n"
                      f"Context:\n{u['text']}\n")
    return (load_prompt("2c").replace("{output_language}", LANG_NAMES.get(language, language))
            .replace("{units}", "\n".join(blocks)))


def _role(difficulty: str | None, role: str | None) -> str:
    """Zor istenen üretim kendi onaylı zincirinden (models.APPROVED['generate_hard']: önde Argon, yoğunsa beklemeden Pro); öbürleri toplu üretim."""
    return role or ("generate_hard" if difficulty == "hard" else "generate_batch")


def _spec_blocks(spec: list[tuple[dict, int, list[str]]], noun: str, patterns: list[list[str]] | None = None) -> str:
    # "exactly": "at most" denince modeller çoğunlukla birim başına 1 yazıyordu (zor soru pilotu: 3 aday istendi, ~1
    # geldi). Sınav isteği sayıyı zaten konunun eksiğine göre veriyor; tekrarlar kod kontrolünde elenir.
    # patterns: soru başına kalıp (zor istekte request.HARD_PATTERNS'tan), tipin yanına yazılır.
    def plan(k: int, types: list[str]) -> str:
        pats = patterns[k] if patterns else []
        return ", ".join(f"{i + 1}) {t}" + (f" — pattern {pats[i]}" if i < len(pats) else "") for i, t in enumerate(types))

    return "\n".join(f"### U{k + 1} — pages {u['pages']} — exactly {n} {noun}(s); types: {plan(k, types)}\n"
                     f"{focus_lines(u)}Context:\n{u['text']}\n" for k, (u, n, types) in enumerate(spec))


# Odak ve yasak: parçaya notun az sorulmuş, başka parçaya verilmemiş cümleleri ve sınavda zaten geçen bilgiler. Model
# notun en göze çarpan örneğine yığılıyordu (ders_2 orta 10: aynı örnek üç soruda); paralel parçalar birbirini
# görmez.
def focus_lines(u: dict) -> str:
    out = ""
    if u.get("focus"):
        out += ("Focus (not yet asked in our question bank): build each question of this unit around a DIFFERENT one of "
                "these sentences of the Context; other sentences may be linked as further steps:\n"
                + "".join(f"- {s[:220]}\n" for s in u["focus"]))
    if u.get("overused"):
        out += ("Asked many times in our question bank already: do not make any of these the key or the lesson a "
                "question tests (they may only be one step of a longer reasoning):\n"
                + "".join(f"- {s[:220]}\n" for s in u["overused"]))
    if u.get("avoid"):
        out += ("Already in this exam: no question may test these facts again, as its key or as a step that gives "
                "away the answer:\n" + "".join(f"- {s[:160]}\n" for s in u["avoid"]))
    return out


# Kalıp kodla atanınca birim başlığındaki kalıba uyulur; desteklemeyen notta yanılgılı öncüle kaçılmaz (model kalıbı
# kendisi seçince üretilenlerin ~yarısı yanılgılı öncüldü: eval/sonuclar_yeni_belge.md).
PATTERN_NOTE = ("Each question's pattern is named after its type in the unit header; write that pattern. If a unit's "
                "Context cannot support the named pattern, write another pattern of the rules instead, but never "
                "misconception_premises unless it is the named one.\n\n")


def generate_request(spec: list[tuple[dict, int, list[str]]], language: str, difficulty: str | None,
                     role: str | None = None, worked: bool = False, patterns: list[list[str]] | None = None) -> list[dict]:
    """Sınav isteği (src/request.py): her birim = bir konunun ARAMAYLA bulunan parçaları; sayı ve tipler istekten.
    worked=False → §2 kuralları + §2b toplu blok; worked=True → §2c hesap problemleri. Tek istek.
    patterns: birim başına soru kalıpları (yalnızca düz sorularda; verilmezse model kalıbı kendisi seçer)."""
    lang = LANG_NAMES.get(language, language)
    if worked:
        prompt = _target_rules(load_prompt("2c"), difficulty=difficulty, worked=True)
        prompt = prompt.replace("{output_language}", lang).replace("{units}", _spec_blocks(spec, "problem"))
    else:
        rules = load_prompt("2")
        rules = _target_rules(rules[:rules.index("Context:\n{context}")], difficulty=difficulty)
        rules = (rules.replace("{n_questions}", "N (the number given for each unit)")
                 .replace("{type_plan}", "the type plan given for each unit").replace("{output_language}", lang))
        block = load_prompt("2b")
        if difficulty == "medium" and MEDIUM_FIELDS:
            block = block.replace('"question": "string",', MEDIUM_FIELDS + '"question": "string",', 1)
        if difficulty == "hard":
            block = _hard_block(block)
        prompt = rules + block.replace("{units}", (PATTERN_NOTE if patterns else "") +
                                       _spec_blocks(spec, "question", patterns))
    n_total = sum(n for _, n, _ in spec)
    r = call(_role(difficulty, role), prompt, json_mode=True, max_tokens=max(32000, 1400 * n_total + 8000),
             temperature=0.4, think=_think(_role(difficulty, role), config.GEN_THINK_REQUEST))
    items = _split_units(r, [u for u, _, _ in spec], force={"bloom_level": "apply"} if worked else None)
    for it in items:  # istenen düzey ayrı saklanır; etiket zorla yazılmaz (yukarıda DIFFICULTY_TARGET notu)
        if difficulty:
            it["requested_difficulty"] = difficulty
    return items


def evolve_request(pairs: list[tuple[dict, dict]], language: str, target: str, worked: bool = False,
                   role: str | None = None) -> list[dict]:
    """Zorlaştırma (PROMPTS.md §2d, Evol-Instruct + çok adımlı birleştirme): istenen düzeyin altında ölçülen her soru
    (A: kendi parçaları) başka bir konunun parçalarıyla (B) birlikte verilir; yeni soru ikisini birleştirmeli.
    pairs: [(soru, B birimi)]. Çıktı aynı şema, aynı kod kontrolleri; doğrulama ve ölçüm çağıranda (request.run)."""
    from src import review_store as rs
    chunks = rs.load_chunks()
    lang = LANG_NAMES.get(language, language)
    units, blocks = [], []
    for k, (it, part_b) in enumerate(pairs):
        a = [chunks[c] for c in it.get("chunk_ids", []) if c in chunks]
        b = [c for c in part_b["chunks"] if c["id"] not in {x["id"] for x in a}]
        q = it["q"]
        opts = (" | Şıklar: " + " / ".join(q["options"])) if q.get("options") else ""
        answer = q["options"][q["answer_index"]] if q.get("options") else q.get("answer", "")
        blocks.append(f"### U{k + 1} — type: {q['type']}\nOriginal question: {q['question']}{opts} | Answer: {answer}\n"
                      f"Part A:\n{_render(a)}\nPart B:\n{_render(b)}\n")
        units.append({"title": it.get("unit", ""), "chunks": a + b, "pages": sorted({c["page"] for c in a + b})})
    evolve = load_prompt("2d") + "\n\n" + "\n".join(blocks)
    if worked:
        prompt = _target_rules(load_prompt("2c"), difficulty=target, worked=True).replace("{units}", evolve)
    else:
        rules = load_prompt("2")
        rules = _target_rules(rules[:rules.index("Context:\n{context}")], difficulty=target)
        rules = rules.replace("{n_questions}", "1 (per unit)").replace("{type_plan}", "the type given for each unit")
        prompt = rules + load_prompt("2b").replace("{units}", evolve)
    prompt = prompt.replace("{output_language}", lang)
    r = call(_role(target, role), prompt, json_mode=True, max_tokens=max(32000, 1400 * len(pairs) + 8000),
             temperature=0.5, think=_think(_role(target, role), config.GEN_THINK_REQUEST))
    items = _split_units(r, units, force={"bloom_level": "apply"} if worked else None)
    for it in items:
        it["requested_difficulty"] = target
    return items


def repair_request(items: list[dict], language: str, target: str | None, role: str | None = None) -> list[dict]:
    """Onarım (PROMPTS.md §2g): doğrulamadan geçemeyen ama doğrulayıcının karar verdiği (anahtar yanlış, ikinci doğru şık,
    çelişen öncül) çoktan seçmeliler, doğrulayıcının gerekçesi ve şık kararlarıyla üreticiye geri verilir; tek
    istekte, birim başına bir düzeltilmiş soru. Çıktı aynı şema ve kod kontrolleri; doğrulama ve ölçüm çağıranda
    (request.run). Yeni soruda `repaired_from` = asıl sorunun kimliği."""
    from src import review_store as rs
    chunks = rs.load_chunks()
    lang = LANG_NAMES.get(language, language)
    units, blocks = [], []
    for k, it in enumerate(items):
        a = [chunks[c] for c in it.get("chunk_ids", []) if c in chunks]
        q, v = it["q"], it.get("verification") or {}
        opts = " | ".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(q.get("options") or []))
        verdicts = ", ".join(f"{c} {x}" for c, x in (v.get("option_verdicts") or {}).items() if x)
        gap = v.get("missing") and "the key itself is right: state the missing given in the question, with the value the key was computed from, and change nothing else"
        objection = "; ".join(x for x in (v.get("why", ""), gap or v.get("verifier_reason", ""),
                                          f"per-option verdicts: {verdicts}" if verdicts else "") if x)
        blocks.append(f"### U{k + 1} — type: {q['type']}\nQuestion: {q['question']}\nOptions: {opts}\n"
                      f"Key: {'ABCD'[q['answer_index']]}\nFact-checker's objection: {objection}\n"
                      f"Context:\n{_render(a)}\n")
        units.append({"title": it.get("unit", ""), "chunks": a, "pages": sorted({c["page"] for c in a})})
    rules = load_prompt("2")
    rules = _target_rules(rules[:rules.index("Context:\n{context}")], difficulty=target)
    rules = rules.replace("{n_questions}", "1 (per unit)").replace("{type_plan}", "the type given for each unit")
    prompt = (rules + load_prompt("2b").replace("{units}", load_prompt("2g") + "\n\n" + "\n".join(blocks))
              ).replace("{output_language}", lang)
    r = call(_role(target, role), prompt, json_mode=True, max_tokens=max(32000, 1400 * len(items) + 8000),
             temperature=0.2, think=_think(_role(target, role), config.GEN_THINK_REQUEST))
    try:
        by_unit = {str(x.get("unit")): x.get("questions", []) for x in parse_json(r.text).get("units", [])}
    except (json.JSONDecodeError, AttributeError):
        return []
    out = []
    for k, (it, u) in enumerate(zip(items, units)):
        for new in _postprocess(by_unit.get(f"U{k + 1}", [])[:1], u, r.model):
            new["repaired_from"] = rs.question_id(it)
            if target:
                new["requested_difficulty"] = target
            out.append(new)
    return out


# Denemedeki zor çeşitler: yalnızca ölçüm yuvalarında; zor planına (hard_types.ORDER) ölçülüp karar verilince girer.
TRIAL_TYPES = {"error_finding", "missing_info", "state_trace"}


def generate_typed(slots: list[dict], language: str, role: str | None = None, level: str = "hard",
                   think: str | None = None) -> list[dict]:
    """Tipli zor sorular: her yuva = bir çeşit + malzeme haritasından malzeme (notun alıntıları) + o sayfaların bağlamı
    (slot["unit"]); tek istek, yuva başına bir soru. §2'nin kuralları aynen, zorluk kuralının yerinde §2j (+
    PLAIN_FALSE). Her soru yuvasının malzeme kimliğini (it["material"]) ve istenen çeşidini (it["slot_type"]) taşır;
    kalıbı modelin yazdığıdır (çeşit sınırı gerçek kalıba göre işler, request._Flow). level "medium": §2j yerine
    şablonların orta tarifi §2o (yeni durum, ad kökte yok, tek kural); toplu üretim modeliyle (orta düz sorularla
    aynı, _role). "multi_hop" yuvası varsa §2q eklenir; sistemin zor istemi değişmez. think: düşünme düzeyi (D2'de
    Carbon "medium"); verilmezse eskisi gibi (_think)."""
    lang = LANG_NAMES.get(language, language)
    rules = load_prompt("2")
    if level == "medium":
        target = load_prompt("2o")
    else:  # §2n (denemedeki çeşitler) yalnızca o çeşitten yuva varsa: sistemin bugünkü zor istemi değişmesin
        target = load_prompt("2j") + (f" {load_prompt('2n')}" if any(s["type"] in TRIAL_TYPES for s in slots) else "")
        target += f" {load_prompt('2q')}" if any(s["type"] == "multi_hop" for s in slots) else ""
        target += " " + HARD_MECHANISMS  # kart 8
    rules = rules[:rules.index("Context:\n{context}")].replace("Rules:\n", f"Rules:\n- {target} {PLAIN_FALSE}\n", 1)
    rules = (rules.replace("{n_questions}", "1 (per unit)").replace("{type_plan}", "the type given for each unit")
             .replace("{output_language}", lang))
    blocks = [f"### U{k + 1} — pages {s['unit']['pages']} — exactly 1 question(s); types: 1) multiple_choice — "
              f"type {s['type']}\nMaterial:\n{s['material_text']}\n"
              f"{focus_lines({k: s['unit'].get(k) for k in ('overused', 'avoid')})}"
              f"Context:\n{s['unit']['text']}\n"
              for k, s in enumerate(slots)]
    role = _role(level, role)
    block = load_prompt("2b") if level == "medium" else _hard_block(load_prompt("2b"))
    r = call(role, rules + block.replace("{units}", "\n".join(blocks)), json_mode=True,
             max_tokens=max(32000, 1400 * len(slots) + 8000), temperature=0.4,
             think=think or _think(role, config.GEN_THINK_REQUEST))
    try:
        by_unit = {str(x.get("unit")): x.get("questions", []) for x in parse_json(r.text).get("units", [])}
    except (json.JSONDecodeError, AttributeError):
        return []
    out = []
    for k, s in enumerate(slots):
        for it in _postprocess(by_unit.get(f"U{k + 1}", [])[:1], s["unit"], r.model):
            it.update(material=s["mid"], slot_type=s["type"], requested_difficulty=level)
            # 2026-10-25: orta modeli (3.8 Flash) 25 tipli sorunun 20'sinde kalıbı yazmadı (zorda Argon 169/169 yazdı); kalıpsız
            # soru çeşit sınırına ve açıya (templates.angle) "tanıma" diye girerdi → yuvanın çeşidi
            it["q"]["pattern"] = it["q"].get("pattern") or s["type"]
            out.append(it)
    return out


def generate_worked_group(g: list[dict], start: int, language: str, role: str) -> list[dict]:
    """Bir grup birim için hesap soruları (tek istek). Cevaplar kod kontrolünde SymPy ile yeniden hesaplanır."""
    r = call(role, _worked_prompt(g, start, language), json_mode=True, max_tokens=max(32000, 1400 * len(g) + 8000),
             temperature=0.3, think=_think(role, config.GEN_THINK_BULK))
    return _split_units(r, g, force={"bloom_level": "apply"})


def generate_doc(doc: str, role: str = "generate", limit_units: int | None = None,
                 output_language: str | None = None, bloom_target: str | None = None) -> list[dict]:
    """output_language verilmezse belgenin kendi dili kullanılır (ör. İngilizce slayt → 'tr' ile Türkçe soru)."""
    units = build_units(doc)[:limit_units]
    language = output_language or next((c["language"] for c in _load("chunks.jsonl") if c["doc"] == doc), "en")
    out = []
    for i, u in enumerate(units):
        neighbours = [units[j]["text"][:RELATED_CHARS] for j in (i - 1, i + 1) if 0 <= j < len(units)]
        out += generate_unit(u, "\n\n".join(neighbours), language, role, unit_index=i, bloom_target=bloom_target)
    mark_duplicates(out)
    return out
