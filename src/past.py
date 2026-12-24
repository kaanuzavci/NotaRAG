"""Geçmiş sınavlar ve yanlış defteri: kişinin kendi cevap kayıtlarından (data/review/attempts.jsonl). LLM yok.

exams  : biten sınavlar, yeniden eskiye; her soru için sonuç ve verilen cevap. Aynı sınavın baştan çözülmesi ve
         "yanlışları tekrar çöz" ayrı satırdır (kayıtlar aynı anda yazıldığı için istek + zaman bir sınavı ayırır).
wrongs : hâlâ düzeltilmemiş sorular. Sonradan sınavda doğru yapılan ya da kartta bilinen soru defterden çıkar.
"""

from __future__ import annotations

from src.mastery import kept_requests, result


def exams(rows: list[dict]) -> list[dict]:
    """[{req, t, retry, marks: [(soru, ok | bad | blank, cevap)], n, ok, bad, blank}], en yeni önce."""
    kept, out = kept_requests(rows), {}
    for r in rows:
        if r.get("request"):
            e = out.setdefault((r["request"], r.get("t") or 0.0), {"req": r["request"], "t": r.get("t") or 0.0,
                                                                  "retry": bool(r.get("retry")), "marks": []})
            e["marks"].append((r["id"], result(r, kept), r.get("answer")))
    for e in out.values():
        res = [m[1] for m in e["marks"]]
        e.update(n=len(res), ok=res.count("ok"), bad=res.count("bad"), blank=res.count("blank"))
    return sorted(out.values(), key=lambda e: -e["t"])


def wrongs(rows: list[dict], states: dict[str, dict]) -> tuple[list[dict], int]:
    """([{id, kind: bad | blank, answer, t}], düzeltilen soru sayısı). states: mastery.question_states (sınav ve kart
    birlikte). Son doğrusundan sonra bir kez bile yanlış cevap verildiyse "bad" ve o cevap; yalnızca boşsa "blank"."""
    kept, open_, missed = kept_requests(rows), {}, set()
    for r in sorted(rows, key=lambda r: r.get("t") or 0.0):
        res, q = result(r, kept), r["id"]
        if res == "ok":
            open_.pop(q, None)
            continue
        if res == "bad":
            missed.add(q)
        if res == "bad" or open_.get(q, {}).get("kind") != "bad":
            open_[q] = {"id": q, "kind": res, "answer": r.get("answer"), "t": r.get("t") or 0.0}
    left = [w for q, w in open_.items() if states.get(q, {}).get("state", "weak") in ("weak", "blank")]
    return sorted(left, key=lambda w: -w["t"]), len(missed - {w["id"] for w in left})


def answers(marks: list[tuple], items: dict[str, dict]) -> dict:
    """Sonuç ekranını yeniden açmak için cevaplar; cevabı saklanmamış eski doğrularda sorunun doğru cevabı konur."""
    out = {}
    for qid, res, ans in marks:
        if ans is None and res == "ok" and qid in items:
            q = items[qid]["q"]
            ans = q["answer_index"] if q["type"] == "multiple_choice" else q["answer"]
        if ans is not None:
            out[qid] = ans
    return out
