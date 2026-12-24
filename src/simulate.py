"""Benzetilmiş öğrenci: sözel soruların zorluğunu ölçmek.

Zayıf/orta modellerden bir "sınıf" (Gemma 4) her soruyu kaynak sayfası önündeyken (açık kitap: ezber değil, sorunun
istediği düşünme ölçülür) ve çalışma yazmadan (thinking_level="minimal") cevaplar → doğru oranı p. Ayrıca bir
"dikkatli öğrenci" (thinking_level="high") soruyu çözerken kaç düşünme token'ı harcadığını söyler → çaba. Literatür:
güçlü modeller zorlanan öğrenciyi taklit edemiyor, zayıf modeller daha iyi (Acquaye ve ark. 2026);
belirsizlik/tutarlılık zorluğun güçlü sinyali (Zotos ve ark. 2025). Etiket: src/difficulty.sim_level — yalnızca
sınıf yanıldığında ya da (yalnızca ÇS'de) çözüm çaba istediğinde alt sınır; ikisi de yoksa bilgi yok. Çaba eşikleri
TurkishMMLU'da gerçek öğrenci verisiyle ayarlandı.

Hesap soruları benzetilmez: Gemma 4 lise matematiğinde ya kafadan aritmetiğe takılıyor ya da (karalama kâğıdıyla)
her şeyi çözüyor → onların zorluğu yapıdan gelir (ayrı kural sayısı, adım). Sözel kısa cevap da benzetilmez:
puanlama metin eşleşmesi, doğru ama farklı sözcüklü cevabı yanlış sayıyor. Kural tek yerde: difficulty.measurable.

Her örneklem şıkları karıştırır ve öğrenci numarası taşır → örneklemler bağımsız, yanıtlar önbellekte (yeniden
çalıştırma kota harcamaz). Sonuç data/review/difficulty.jsonl'e yazılır (soru kimliğine bağlı, yalnızca eklenir).

Cetvel: çoktan seçmeli sorunun NOTSUZ (öğrenci sınavda notu görmez) dikkatli çözümü, models.APPROVED['measure']
(Vertex Gemini 3.5 Flash), PROMPTS §8b'nin dikkatli öğrencisi; düşünme token'ı → kind='effort'. Gemma benzetiminden
önce gelir (difficulty.effective): TurkishMMLU'da gerçek öğrenciyi daha iyi izliyor ve soru başına birkaç saniye.
Hesap sorusu da ölçülür (ayar verisinde matematik var). Vertex kapanınca (tavan / deneme sonu) Gemma benzetimine
dönülür.

Kullanım: python -m src.simulate --ids a1b2c3,d4e5f6   |   python -m src.simulate --doc 7.Hafta --limit 20
          python -m src.simulate --cetvel [--doc …] [--parca k/m]   (havuzun çoktan seçmelilerini cetvelle ölç)
          python -m src.simulate --notlu-eksik [--doc …]   (eski cetvel kayıtlarına notlu çözüm: add_open)
          python -m src.simulate --sik [--doc …]   (kolaydan yukarı ölçülenlerde yalnızca-şıklar testi: run_cue)
"""

from __future__ import annotations

import random
import re
import statistics
import sys
import time

from src import difficulty as D
from src.llm.models import ROLES
from src.llm.router import AllModelsExhausted, call
from src.prompts import load_prompt

# (model, örneklem sayısı) — hızlı cevap; ve çaba ölçümü için dikkatli öğrenci
CLASS = [("gemma-4-26b-a4b-it", 2), ("gemma-4-31b-it", 2)]
CAREFUL = "gemma-4-26b-a4b-it"
LETTERS = "ABCD"
FORMAT = {"multiple_choice": "Reply with only the letter of your choice (A, B, C or D).",
          "true_false": "Reply with only one word: Doğru or Yanlış.",
          "short_answer": "Reply with only your final answer (a number, an expression or a few words)."}


def _role(model: str) -> str:
    """Ölçüm rolü (içerik üretmez, doğrulamaz): model meşgulse (503) örneklem sınıftaki öbür modele geçer."""
    ROLES[f"_sim_{model}"] = [model] + [m for m, _ in CLASS if m != model]
    return f"_sim_{model}"


def simulable(it: dict) -> bool:
    return D.measurable(it["q"])


def _prompt(it: dict, context: str, student: int) -> tuple[str, list[int] | None]:
    q = it["q"]
    perm = None
    options = ""
    if q["type"] == "multiple_choice":
        perm = list(range(len(q["options"])))
        random.Random(f"{it.get('id')}|{student}").shuffle(perm)
        options = "\n".join(f"{LETTERS[i]}) {q['options'][j]}" for i, j in enumerate(perm))
    p = (load_prompt("8").replace("{student}", str(student)).replace("{context}", context)
         .replace("{question}", q["question"]).replace("{options}", options).replace("{answer_format}", FORMAT[q["type"]]))
    return p, perm


def correct(it: dict, reply: str, perm: list[int] | None) -> bool:
    """Öğrencinin cevabı doğru mu? Çoktan seçmelide ilk şık harfi; D/Y'de doğru/yanlış; kısa cevapta puanlama kuralı."""
    q, text = it["q"], (reply or "").strip()
    if q["type"] == "multiple_choice":
        m = re.search(r"\b([A-D])\b", text.upper())
        return bool(m and perm and perm[LETTERS.index(m.group(1))] == q["answer_index"])
    if q["type"] == "true_false":
        t = text.replace("İ", "i").lower()
        said = "true" if re.search(r"doğru|dogru|true", t) else ("false" if re.search(r"yanlış|yanlis|false", t) else "")
        return said == q["answer"]
    from src.grading import grade_short
    computed = it.get("check", {}).get("computed", {}).get("value") if q.get("compute") else None
    return grade_short(text, q["answer"], computed)


def context_of(it: dict, chunks: dict[str, dict]) -> str:
    return "\n\n".join(f"[s.{chunks[c]['page']}] {chunks[c]['text']}" for c in it.get("chunk_ids", []) if c in chunks)


def measure(it: dict, chunks: dict[str, dict]) -> dict:
    """Bir sorunun benzetim ölçümü: {id, kind: 'sim', p, k, think, careful_ok, answers, models}."""
    ctx = context_of(it, chunks)
    answers, ok, used, student = [], [], [], 0
    for model, k in CLASS:
        for _ in range(k):
            student += 1
            prompt, perm = _prompt(it, ctx, student)
            r = call(_role(model), prompt, max_tokens=60, temperature=0.8, think="minimal")
            answers.append(r.text[:40])
            used.append(r.model)
            ok.append(correct(it, r.text, perm))
    prompt, perm = _prompt(it, ctx, 0)
    # Önbellek yok: önbellekten gelen yanıt düşünme token'ını taşımaz (çaba ölçülemezdi). Ölçülmüş soru zaten atlanır.
    careful = call(_role(CAREFUL), prompt, max_tokens=6000, temperature=0.0, think="high", use_cache=False)
    entry = {"id": it["id"], "kind": "sim", "p": round(sum(ok) / len(ok), 2), "k": len(ok),
             "think": careful.thoughts or None, "careful_ok": correct(it, careful.text, perm), "answers": answers,
             "models": used, "mode": "open_book_minimal"}
    D.record(entry)
    return entry


def run(items: list[dict], chunks: dict[str, dict], skip_measured: bool = True, log=print,
        waits: int = 3) -> list[dict]:
    """Ölçülmemiş ölçülebilir soruları ölç (hesap ve sözel kısa cevap atlanır: difficulty.measurable).
    Gemma geçici yoğunsa (503) 2 dk bekleyip yeniden dener (en çok `waits` kez; önceki örneklemler önbellekte).
    Kota doluysa ya da yoğunluk sürerse ölçüm durur, sınav beklemez: ölçülemeyen soruda etiket = iddia + yapı tavanı."""
    done = D.measurements() if skip_measured else {}
    todo = [it for it in items if simulable(it) and it["id"] not in done]
    out = []
    for i, it in enumerate(todo, 1):
        for attempt in range(waits + 1):
            try:
                e = measure(it, chunks)
                break
            except AllModelsExhausted as ex:
                if not ex.transient or attempt == waits:
                    log(f"ölçüm durdu, {len(todo) - i + 1} soru ölçülmedi (etiket = iddia + yapı tavanı): {ex}")
                    return out
                log("⏳ benzetim: Gemma şu an yoğun (geçici, kota değil) → 2 dk bekleniyor")
                time.sleep(120)
        out.append(e)
        log(f"ölçüldü {i}/{len(todo)} · {it['id']} · p={e['p']} çaba={e['think']} → {D.sim_level(e['p'], e['think'], it['q'].get('type')) or 'bilgi yok (hepsi doğru, çaba düşük)'}")
    return out


def _careful(prompt: str, q: dict) -> tuple[int | None, bool, str]:
    """Cetvel modelinin dikkatli çözümü → (düşünme token'ı, doğru mu, model). Önbellek yok: önbellekten gelen yanıt
    düşünme token'ını taşımaz."""
    r = call("measure", prompt, max_tokens=12000, temperature=0.0, think="high", use_cache=False)
    m = re.search(r"\b([A-D])\b", (r.text or "").upper())
    return r.thoughts or None, bool(m and LETTERS.index(m.group(1)) == q["answer_index"]), r.model


def effort(it: dict, chunks: dict[str, dict] | None = None) -> dict:
    """Cetvel: notsuz dikkatli çözüm (§8b, özgün şık sırası) → {id, kind: 'effort', think, ok, model}. Notsuz çaba
    zor eşiğini geçerse ve parçalar verildiyse notlu çözüm de (§8; think_open, ok_open): notsuz çaba nottaki bir
    bilgiyi bilmemekten de yükselir (difficulty.cetvel_hard). Eşiğin altında notlu ölçüm kararı değiştirmez: yapılmaz."""
    q = it["q"]
    options = "\n".join(f"{LETTERS[i]}) {o}" for i, o in enumerate(q["options"]))
    closed = (load_prompt("8b").replace("{student}", "0").replace("{question}", q["question"])
              .replace("{options}", options).replace("(A, B, C, D or E)", "(A, B, C or D)"))
    think, ok, model = _careful(closed, q)
    entry = {"id": it["id"], "kind": "effort", "think": think, "ok": ok, "model": model, "mode": "closed"}
    if chunks is not None and (think or 0) >= D.THINK_HARD_CETVEL:
        entry["think_open"], entry["ok_open"], _ = _careful(_open_prompt(it, chunks, options), q)
    D.record(entry)
    return entry


def _open_prompt(it: dict, chunks: dict[str, dict], options: str) -> str:
    return (load_prompt("8").replace("{student}", "0").replace("{context}", context_of(it, chunks))
            .replace("{question}", it["q"]["question"]).replace("{options}", options)
            .replace("{answer_format}", "Reply with only the letter of your choice (A, B, C or D)."))


def add_open(items: list[dict], chunks: dict[str, dict], log=print) -> list[dict]:
    """2026-10-16'dan önceki cetvel kayıtlarına yalnızca notlu çözümü ekler: notsuz eşiği geçmiş, notlu ölçümü olmayan ve
    yapısı "zor"a izin veren (difficulty.cap) çoktan seçmeliler. Soru başına bir çağrı."""
    eff = D.efforts()
    todo = [it for it in items if it["q"].get("type") == "multiple_choice" and it["id"] in eff
            and "think_open" not in eff[it["id"]] and (eff[it["id"]]["think"] or 0) >= D.THINK_HARD_CETVEL
            and D.cap(it["q"], D.features(it["q"], it.get("check")))[0] == "hard"]
    out = []
    for i, it in enumerate(todo, 1):
        e = dict(eff[it["id"]])
        e.pop("t", None)
        options = "\n".join(f"{LETTERS[k]}) {o}" for k, o in enumerate(it["q"]["options"]))
        e["think_open"], e["ok_open"], _ = _careful(_open_prompt(it, chunks, options), it["q"])
        D.record(e)
        out.append(e)
        log(f"notlu {i}/{len(todo)} · {it['id']} · notsuz={e['think']}, notlu={e['think_open']} → "
            f"{'zor' if D.cetvel_hard(e) else 'zor değil'}")
    return out


def cue(it: dict) -> dict:
    """Yalnızca-şıklar testi (PROMPTS §6b; soru gizli): doğru şık yalnızca şıklardan bulunuyorsa çeldiriciler inandırıcı
    değildir → soru bir düzey aşağı (zor → orta, orta → kolay; difficulty.effective). Üreticiden farklı aileden
    onaylı doğrulayıcı zinciri (çağrı başına ~0,0003 $) → {id, kind: 'cue', cue, pick, pick2}. Hiçbir model
    yanıtlamazsa kaydedilmez (sonra yeniden denenir). İkinci bakış: ilk seçim anahtarı tutarsa şıklar TERS sırada
    bir kez daha sorulur; ipucu ancak ikisi de tutarsa. Tek seçim şansla da tutar: yalnızca sayı olan şıklarda (kök
    görülmeden cevap bilinemez) 110 soruda %33 (şans %25) → iyi yazılmış zor soruların ~dörtte biri şansla ortaya
    iniyordu. İkinci bakışa hiçbir model yanıt vermezse ilk bakış geçerli (ipucu kalır): boş yanıt "şıklardan
    bulunmuyor" sayılsaydı soru gevşek yana kayardı."""
    from src.verification.verify import _fill, _judge, verifier_role
    q = it["q"]
    role = verifier_role(it.get("model") or "vertex/gemini-4-argon")

    def ask(options: list[str]) -> tuple[str, str]:
        r, out = _judge(role, _fill("6b", **{f"option_{c.lower()}": o for c, o in zip("ABCD", options)}), 300, ("choice",))
        return str(out.get("choice", "")).strip().upper()[:1], r.model

    pick, model = ask(q["options"])
    entry = {"id": it["id"], "kind": "cue", "cue": pick == LETTERS[q["answer_index"]], "pick": pick, "model": model}
    if entry["cue"]:
        n = len(q["options"])
        pick2, _ = ask(list(reversed(q["options"])))
        entry.update(pick2=pick2, cue=not pick2 or pick2 == LETTERS[n - 1 - q["answer_index"]])
    if pick:
        D.record(entry)
    return entry


def run_cue(items: list[dict], log=print) -> list[dict]:
    """Şık testi cetvelle ölçülmüş, henüz test edilmemiş ve etkin düzeyi (cetvel + iddia + yapı) kolaydan yukarı olan
    çoktan seçmelilerde: karar yalnızca orada değişir. Zincir kapalıysa AllModelsExhausted çağırana gider."""
    eff, done = D.efforts(), D.cues()
    todo = [it for it in items if it["q"].get("type") == "multiple_choice" and it.get("id") in eff
            and it["id"] not in done and D.effective(it, effort=eff[it["id"]])["level"] != "easy"]
    out = []
    for i, it in enumerate(todo, 1):
        e = cue(it)
        out.append(e)
        log(f"şık testi {i}/{len(todo)} · {it['id']} → {'şıklardan bulunuyor: bir düzey aşağı' if e['cue'] else 'bulunmuyor'}")
    return out


def run_effort(items: list[dict], skip_measured: bool = True, log=print,
               chunks: dict[str, dict] | None = None) -> list[dict]:
    """Cetvelle ölçülmemiş çoktan seçmelileri ölç (chunks verilirse eşiği geçenlerde notlu çözüm de: effort).
    Vertex kapalıysa (tavan, deneme sonu, anahtar yok) AllModelsExhausted hemen yükselir: çağıran Gemma benzetimine
    (run) döner. Yalnızca geçici yoğunlukta 1 dk bekleyip yeniden dener (pipeline.patient kullanılmaz: kota kapanınca
    saatlerce beklerdi)."""
    done = D.efforts() if skip_measured else {}
    todo = [it for it in items if it["q"].get("type") == "multiple_choice" and it["id"] not in done]
    out = []
    for i, it in enumerate(todo, 1):
        for attempt in range(6):
            try:
                e = effort(it, chunks)
                break
            except AllModelsExhausted as ex:
                if not ex.transient or attempt == 5:
                    raise
                log("⏳ cetvel: Vertex şu an yoğun (geçici) → 1 dk bekleniyor")
                time.sleep(60)
        out.append(e)
        notlu = f", notlu={e['think_open']}" if "think_open" in e else ""
        log(f"ölçüldü {i}/{len(todo)} · {it['id']} · çaba={e['think']}{notlu} → "
            f"{'zor' if D.cetvel_hard(e) else 'zor değil'}")
    return out


def main() -> None:
    from src import request as R
    from src import review_store as rs
    args = sys.argv[1:]
    items = [it for it in R.all_items().values() if R.usable(it)]
    if "--ids" in args:
        want = set(args[args.index("--ids") + 1].split(","))
        items = [it for it in items if it["id"] in want]
    if "--doc" in args:
        items = [it for it in items if it["doc"] == args[args.index("--doc") + 1]]
    if "--limit" in args:
        items = items[: int(args[args.index("--limit") + 1])]
    if "--sik" in args:
        res = run_cue(items)
        print(f"{len(res)} soruda şık testi; şıklardan bulunan (bir düzey aşağı): {sum(bool(e['cue']) for e in res)}")
        return
    if "--notlu-eksik" in args:
        res = add_open(items, rs.load_chunks())
        print(f"{len(res)} eski kayda notlu ölçüm eklendi; zor kalan: {sum(D.cetvel_hard(e) for e in res)}")
        return
    if "--cetvel" in args:
        k, m = map(int, args[args.index("--parca") + 1].split("/")) if "--parca" in args else (0, 1)
        items = [it for n, it in enumerate(sorted(items, key=lambda x: x["id"])) if n % m == k]
        res = run_effort(items, chunks=rs.load_chunks())
        print(f"{len(res)} soru cetvelle ölçüldü; zor: {sum(D.cetvel_hard(e) for e in res)}")
        return
    res = run(items, rs.load_chunks())
    if res:
        print(f"{len(res)} soru ölçüldü; ortalama p={statistics.mean(e['p'] for e in res):.2f}")


if __name__ == "__main__":
    main()
