"""Çok adımlı zor soru: notun malzeme haritasındaki (§2h) kural / zincir adımı / ayrımlardan, birinin SONUCU öbürünün
GİRDİSİ olan 2-3 adımlı zincirler bir kez çıkarılır; zor yuva bu zincirin bütün adımlarını kullanan tek bir somut
durum olur, her çeldirici bir adımdaki hata.

Neden: §2j "en az iki bilgiyi bağla" diyor ama bağlanacak bilgiler sözcük benzerliğiyle geliyor (hard_types._links)
ve model "cevap ona bağlı değilse kullanma" iznini kullanıp çoğunlukla tek kurala dönüyor; son değerlendirmede
okumada zor çıkanlar iki kuralı bayraksız bir sınırla birleştirenlerdi. KNIGHT (arXiv 2602.20135) zorluğu bağlı
bilgi yolunun uzunluğuyla ayarlıyor."""

from __future__ import annotations

import json
from pathlib import Path

from src import config
from src.llm.router import call, parse_json
from src.prompts import load_prompt

DIR = config.DATA_DIR / "cok_adim"


def statements(m: dict) -> dict[str, dict]:
    """Kimlik → bilgi. Kural "r3", zincir adımı "<zincir kimliği>.<sıra>" ("c1.2"), ayrım "x<kimlik>" ("xc1"):
    malzeme haritasında zincirler ve ayrımlar aynı kimlik biçimini kullanıyor (c1)."""
    out = {}
    for r in m.get("rules") or []:
        out[r["id"]] = {**r, "kind_tr": "rule", "text": f"{r['rule']}" + (f" | trap: {r['trap']}" if r.get("trap") else "")}
    for c in m.get("chains") or []:
        for j, s in enumerate(c["steps"], 1):
            out[f"{c['id']}.{j}"] = {**s, "topic": c["topic"], "kind_tr": "procedure step", "text": s["claim"]}
    for x in m.get("contrasts") or []:
        out[f"x{x['id']}"] = {**x, "kind_tr": "distinction",
                              "text": f"{' / '.join(x['concepts'])}: {x['difference']}"}
    return out


def _listing(st: dict[str, dict]) -> str:
    return "\n".join(f"- {k} ({v['kind_tr']}{', ' + v['kind'] if v['kind_tr'] == 'rule' else ''}, p.{v['page']}): "
                     f"{v['text']}" for k, v in st.items())


def extract_chains(doc: str, m: dict, role: str, n: int = 12, language: str = "tr", tag: str = "") -> list[dict]:
    """Notun bağımlı zincirleri (§2r); data/cok_adim/zincirler_<belge><tag>_<dil>.json'da saklanır (bir kez). Yanıttaki
    bilinmeyen kimlik, tekrar eden adım ya da 2-3 dışı uzunluk elenir. tag: başka bir bilgi listesinden zincirler
    (ör. "_kurallar": chain_model.extract_rules'un hesaplanabilir kuralları)."""
    path = DIR / f"zincirler_{doc}{tag}_{language}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    st = statements(m)
    prompt = load_prompt("2r").replace("{n}", str(n)).replace("{statements}", _listing(st))
    data = None
    for _ in range(2):  # boş / bozuk yanıtta bir kez daha
        r = call(role, prompt, json_mode=True, max_tokens=16000, temperature=0.2)
        try:
            data = parse_json(r.text) or {}
            break
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    if data is None:
        return []  # dosya yazılmaz: sonraki istek yeniden dener
    out = []
    for c in data.get("chains") or []:
        steps = [str(s) for s in c.get("steps") or []]
        if 2 <= len(steps) <= 3 and len(set(steps)) == len(steps) and all(s in st for s in steps):
            carries = [str(x) for x in (c.get("carries") or [])][: len(steps) - 1]
            out.append({"steps": steps, "carries": carries + [""] * (len(steps) - 1 - len(carries)),
                        "case": str(c.get("case") or ""), "final": str(c.get("final") or ""), "model": r.model})
    DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def material_text(chain: dict, m: dict, n_steps: int | None = None) -> tuple[str, list[dict]]:
    """Yuvanın §2j "Material" bloğu (çok adımlı) ve dayandığı alıntılar. n_steps: zincirin ilk n adımı (kol B: 2)."""
    st = statements(m)
    steps = chain["steps"][: n_steps or len(chain["steps"])]
    lines = ["Chain of statements (work the case through EVERY step, in this order):"]
    anchors = []
    for i, sid in enumerate(steps):
        s = st[sid]
        head = (f"{i + 1}. Rule ({s['kind']}): {s['rule']}" if s["kind_tr"] == "rule" else
                f"{i + 1}. {s['kind_tr'].capitalize()}: {s['text']}")
        lines.append(f"{head} [s.{s['page']}] «{s['quote']}»")
        if s.get("trap"):
            lines.append(f"   Typical wrong application (the trap): {s['trap']}")
        if i < len(steps) - 1 and chain["carries"][i]:
            lines.append(f"   Hands on to step {i + 2}: {chain['carries'][i]}")
        anchors.append(s)
    if chain.get("case"):
        lines.append(f"Kind of case: {chain['case']}")
    lines.append(f"Ask for: {chain['final'] or 'the final value or state'}")
    return "\n".join(lines), anchors


def load_chains(doc: str, language: str = "tr", tag: str = "") -> list[dict] | None:
    path = DIR / f"zincirler_{doc}{tag}_{language}.json"
    return json.loads(path.read_text(encoding="utf-8")) if Path(path).exists() else None
