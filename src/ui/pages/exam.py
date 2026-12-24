"""Sınav Hazırla — sistemin ana kullanımı (src/request.py).

Kullanıcı hazır listeden SEÇER (belge, konu, zorluk, sayı); serbest metin yok. Soru tipi şimdilik yalnızca çoktan
seçmeli. Sistem seçilen konular için notlarda ilgili sayfaları arar, sınavı önce doğrulanmış hazır sorulardan kurar,
eksikleri isteğe bağlı üretir. Sonra: çöz (puan, zayıf konular, yanlışlarda çözüm ve kaynak, hatalı soru bildirimi)
ya da yazdır / Moodle'a aktar.
"""

import hashlib
import json
from collections import Counter

import streamlit as st

from src import courses as CO
from src import exampaper as X
from src import config, export, resume, today
from src import request as R
from src.ui import components as C
from src.ui import courseview, data, examview, guide, reader, style
from src.ui import quiz as Q

DIFF = {"Karışık": None, "Kolay": "easy", "Orta": "medium", "Zor": "hard"}
# Çoktan seçmeli + hesap soruları (cevabı SymPy ile denetlenen sayısal sorular; kind "computed"). 2026-10-18:
# yalnızca multiple_choice isteniyordu, hesap soruları hiç sınava girmiyordu. Hesap üretimi yalnızca formül içeren
# konularda (request.run, generate.math_units).
KINDS = ["multiple_choice", "computed"]
SIZES = [5, 10, 15, 20]
PAGE_CSS = """<style>
.block-container { max-width: none; width: min(1260px, calc(100vw - 300px)); margin: 0 auto; padding-left: 3rem; padding-right: 3rem; }
@media (max-width: 768px) { .block-container { width: 100%; padding-left: 1rem; padding-right: 1rem; } }
</style>"""


# ---------------------------------------------------------------- 1. seçim

@st.cache_data(ttl=30, show_spinner=False)
def _figs(docs: tuple[str, ...]) -> dict[str, int]:
    """Not → kullanılabilir görselli soru sayısı."""
    return dict(Counter(it["doc"] for it in R.all_items().values() if it["q"].get("figure") and R.usable(it) and it["doc"] in docs))


def _payload(names: list[str]) -> dict:
    """Seçim ekranının verisi: ders grupları (renk, yaklaşan sınav), not başına düzey sayıları ve konular."""
    stats, figs = data.pool_levels(), _figs(tuple(names))
    topics = {d["doc"]: [{"t": t["title"], "lv": t["lv"]} for t in d["topics"] if t["title"] != "Diğer" and t.get("lv")]
              for d in data.mastery()["docs"]}
    boards, of, groups = data.course_boards(), {}, []
    ahead = {e["course"]: e for e in reversed(today.exams(boards))}
    for k, c in enumerate(boards):
        own = [n["doc"] for n in c["notes"] if n["doc"] in names]
        if own:
            of.update(dict.fromkeys(own, c["id"]))
            e = ahead.get(c["id"])
            groups.append({"key": c["id"], "name": c["name"], "c": list(courseview.COVERS[k % len(courseview.COVERS)]),
                           "when": f"{e['name']} {guide.left(e['days'])}" if e else ""})
    if groups and len(of) < len(names):
        groups.append({"key": "diger", "name": "Dersi olmayanlar", "c": ["#6B6455", "#4A4436"], "when": ""})
    lv = lambda d, kind: [stats.get(d, {}).get(kind, {}).get(x, 0) for x in ("easy", "medium", "hard")]
    vals = lambda d: [d.get(x, 0) for x in ("easy", "medium", "hard")]
    return {"off": config.offline(),  # anahtarsız kurulumda "yeni soru yazılabilir" denmez
            "joint": [{"docs": j["docs"], "lv": vals(j["all"]), "un": vals(j["unseen"])} for j in data.joint_levels()
                      if set(j["docs"]) <= set(names)],
            "groups": groups, "sizes": SIZES, "mix": {str(n): list(R.mix_counts(n).values()) for n in SIZES},
            "docs": [{"id": d, "name": data.short(d), "group": of.get(d, "diger"), "lv": lv(d, "all"), "un": lv(d, "unseen"),
                      "figs": figs.get(d, 0), "topics": topics.get(d, [])} for d in names]}


def _builder() -> None:
    """Seçim ekranı (src/ui/examview.py); buraya yalnızca "Sınavı hazırla" gelir. 2026-12-23'e kadar üç başlıklı bir form
    ve altında ayrı bir soru havuzu kutusuydu."""
    style.html(PAGE_CSS)
    want = st.session_state.pop("exam_doc", None)
    names = [d["stem"] for d in data.my_documents(True, want) if d["chunks"]]
    pick = st.session_state.get("exam_pick") or {"grp": next((e["course"] for e in today.exams(data.course_boards())), "")}  # sınavı yakın ders
    if want in names:  # Notlarım'da destedeki "Sınav" düğmesi
        pick = {**pick, "grp": "", "sel": [want], "topics": []}
    # Profildeki beyin analizi: konudan sınav ([(belge, konu), …]); notlar ve konular seçili gelir, düzeyi kişi seçer
    if preset := st.session_state.pop("exam_topic_preset", None):
        topics = [[d, t] for d, t in preset if d in names]
        pick = {**pick, "grp": "", "sel": list(dict.fromkeys(d for d, _ in topics)), "topics": topics}
    st.session_state.exam_pick = pick
    out = {**_payload(names), "pick": pick}
    out["tok"] = hashlib.sha1(json.dumps(out, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    if not (raw := examview.view("exam_set", out)):
        return
    a = json.loads(raw)
    if a["do"] == "notes":
        st.switch_page("ui/pages/documents.py")
    docs = [d for d in a["docs"] if d in names]
    if not docs:
        return
    st.session_state.exam_pick = {k: a[k] for k in ("grp", "sel", "topics", "level", "n", "unseen", "figs")}
    topics = [t for d, t in a["topics"] if d in docs]
    course = next((c for c in data.course_boards() if c["id"] == a["grp"]), None) if not a["sel"] and not topics else None
    weeks = [w for w in course["weeks"] if w["notes"]] if course else []
    groups = CO.topic_groups(weeks) if weeks and not course["loose"] else []  # dersin tamamı: haftalara eşit
    req = R.prepare(docs, list(dict.fromkeys(topics)), a["level"] or None, KINDS, a["n"] if a["n"] in SIZES else 10,
                    user=data.uid(), unseen_only=bool(a["unseen"]), figures=bool(a["figs"]),
                    **({"groups": [[t for _, t in g] for g in groups],
                        "course": {"id": course["id"], "name": course["name"], "weeks": [w["week"] for w in weeks]}} if groups else {}))
    R.fill_mixed(req)  # karışıkta hazır soru yetmezse beklemeden en yakın düzeyle tamamlanır
    _open(req["id"])
    st.rerun()


def _open(req_id: str) -> None:
    st.session_state.exam = {"id": req_id, "answers": {}, "submitted": False, "recorded": False, "phase": "start"}
    st.query_params["sinav"] = req_id  # bağlantı paylaşılabilir / sayfa yenilenince sınav kaybolmaz


# ---------------------------------------------------------------- 2. özet ve durum

def _summary(req: dict) -> None:
    p = req["params"]
    diff = next(k for k, v in DIFF.items() if v == p["difficulty"])
    head = st.columns([5, 1.3], vertical_alignment="center")
    notes = ", ".join(data.short(d) for d in p["docs"]) if len(p["docs"]) <= 3 else f"{len(p['docs'])} not"
    head[0].markdown(f"**{p['n']} soruluk sınav** · {notes} · {diff} · " + ", ".join(R.KINDS[k] for k in p["kinds"]))
    if (st.session_state.exam or {}).get("past"):  # Sınavlarım'dan açılan geçmiş sınav: oraya dönülür
        if head[1].button("Sınavlarım", icon=":material/arrow_back:", width="stretch", key="past_back"):
            st.session_state.pop("exam", None)
            st.switch_page("ui/pages/history.py")
    elif head[1].button("Yeni sınav", icon=":material/add:", width="stretch", key="new_exam_top"):
        st.session_state.pop("exam", None)
        st.query_params.clear()
        st.rerun()
    mix = req.get("mix") or {}
    old = R.reused(req)  # yeni üretim yetişmeyince boşluğu dolduran, daha önce çözülmüş sorular
    if mix.get("tekrar") or mix.get("gorulmus") or old:  # kişiye göre seçim (request.personal_order): ne geldiği söylensin
        parts = [f"{mix['yeni']} görmediğin soru"] if mix.get("yeni") else []
        if req.get("new_ids"):
            parts.append(f"{len(req['new_ids'])} yeni üretilen soru")
        if mix.get("tekrar"):
            parts.append(f"{mix['tekrar']} tekrar (daha önce yanlış yaptığın, zamanı geldi)")
        if mix.get("gorulmus") or old:  # geçmiş kapalıyken (USE_HISTORY) yedekler havuzun öbür sorularıdır
            parts.append(f"{mix.get('gorulmus', 0) + old} " + ("daha önce çözdüğün" if R.USE_HISTORY
                                                               else "havuzdan tamamlanan (başka düzeyden)"))
        st.caption("Senin için seçildi: " + ", ".join(parts) + ".")


def _sources(req: dict) -> None:
    with st.expander(f"Notlarında bulunan kaynak sayfalar · {len(req['sources'])} konu"):
        lines = []
        for t, srcs in req["sources"].items():
            pages = list(dict.fromkeys(f"{data.short(s['doc'])} s.{s['page']}" for s in srcs))
            lines.append(f"<b>{style.esc(t)}</b> → {style.esc(', '.join(pages))}")
        style.html('<div class="nr-src">' + "<br>".join(lines) + "</div>")
        st.caption("Her konunun adı, notların içinde arama sorgusu olarak kullanıldı (anlamsal arama). Sorular "
                   "yalnızca bulunan bu sayfalardan seçildi ya da üretildi.")


@st.fragment(run_every=3)
def _live(req_id: str) -> None:
    req = R.load(req_id)
    if req["status"] != "generating":
        st.rerun(scope="app")
    with st.container(border=True):
        st.markdown("**Eksik sorular hazırlanıyor**")
        st.progress(_progress_value(req["progress"]), text=req["progress"] or "Başlıyor")
        st.caption("Yeni sorular üretiliyor, kodla kontrol ediliyor ve farklı bir modele cevabı görmeden çözdürülüyor. "
                   "Sayfadan ayrılabilirsin; sınav burada seni bekler. Hazırlanan sorular havuza eklenir; "
                   "aynı konu bir dahaki sefere anında gelir.")


def _progress_value(text: str) -> float:
    import re
    m = re.search(r"(\d+)/(\d+)", text or "")
    return 0.15 + 0.85 * int(m.group(1)) / int(m.group(2)) if m else 0.08


def _partial(req: dict, items: list[dict]) -> None:
    """Havuz yetmedi: hazır sorular ve seçenekler sınav kartının içinde. Eksik düzey düzey söylenir (karışıkta hangi düzey
    eksik)."""
    n, have = req["params"]["n"], len(items)
    missing = n - have
    mins = max(1, round((60 + 25 * missing * 1.4) / 60))
    spare = len(req.get("backup_ids") or [])
    by_level = {lv: sum(m.values()) for lv, m in (req.get("level_missing") or {}).items()}
    if not by_level and req["params"]["difficulty"]:
        by_level = {req["params"]["difficulty"]: missing}
    what = ", ".join(f"{k} {C.DIFF_TR[lv].lower()}" for lv, k in by_level.items() if k) or str(missing)
    count = {lv: sum(it["q"].get("difficulty") == lv for it in items) for lv in C.LEVEL_COLORS}
    levels = " · ".join(f"{k} {C.DIFF_TR[lv].lower()}" for lv, k in count.items() if k)
    topics = list(dict.fromkeys(Q.topic_of(req, it) for it in items))
    # Havuzdaki komşu düzeyden doldurma: üretim yok, anında (request.pool_fill; zor sınav → orta)
    fill = R.pool_fill(req)
    near = {R.FILL_FROM[lv] for lv, k in by_level.items() if k}
    word = C.DIFF_TR[next(iter(near))].lower() + " " if len(near) == 1 else ""
    off = config.offline()  # anahtarsız kurulum: üretim düğmesi yok, yalnızca hazır sorular
    ways = [f"eksikleri şimdi üretebilirsin (yaklaşık {mins} dk)", f"havuzdaki {word}sorularla doldurabilirsin" if fill else "",
            "hazır olanlarla başlayabilirsin" if have else ""]  # hiç hazır soru yokken "hazır olanlarla" denmez
    ways = [w for w in ways if w]
    choices = ", ".join(ways[:-1]) + (" ya da " if len(ways) > 1 else "") + ways[-1]
    if off:
        ways = [w for w in (f"havuzdaki {word}sorularla doldurabilirsin" if fill else
                            "havuzdaki başka düzeyden sorularla tamamlayabilirsin" if spare else "",
                            "hazır olanlarla başlayabilirsin" if have else "") if w]
        choices = ("bu kurulumda yapay zekâ anahtarı olmadığı için yeni soru yazılmaz; "
                   + (" ya da ".join(ways) or "başka bir düzey ya da not seçebilirsin"))
    style.html(
        f'<div class="nr-start"><div class="k">Sınav hazırlanıyor</div><h2>{have} / {n} soru hazır</h2>'
        f'<div style="color:#D7DEE8">{style.esc(" · ".join(topics[:4]))}{" …" if len(topics) > 4 else ""}</div>'
        + (f'<div style="color:#D7DEE8;margin-top:.2rem">Hazır olanlar: {style.esc(levels)}</div>' if levels else "") +
        f'<div class="miss"><b>{missing} soru eksik</b> ({style.esc(what)}). Havuzda bu düzeyde soru kalmadı: '
        f'{choices}.</div></div>')
    st.space("small")
    c = [None, *st.columns([1, 1.4, 2.3], gap="small")] if off else st.columns([1.2, 1, 1.4, 1.1], gap="small")
    if not off and c[0].button(f"Eksik {missing} soruyu üret", type="primary", icon=":material/auto_awesome:", width="stretch"):
        R.start(req)
        st.rerun()
    # "N soruyla başla" yalnızca o N soru
    if have and c[1].button(f"{have} soruyla başla", icon=":material/play_arrow:", width="stretch"):
        req["status"], req["backup_ids"] = "done", []
        R.save(req)
        st.rerun()
    if fill:
        rest = f" Kalan {missing - fill} soru eksik kalır{'' if off else '; onları sonra üretebilirsin'}." if fill < missing else ""
        if c[2].button(f"Havuzdan {fill} {word}soruyla doldur", icon=":material/playlist_add:", width="stretch",
                       help=f"Eksik yerine havuzdaki doğrulanmış {word}sorular girer; yeni soru üretilmez, sınav "
                            f"hemen hazır olur.{rest} Düzey karışımı başlangıç ekranında görünür."):
            R.pool_fill(req, apply=True)
            st.rerun()
    # Yedekler: geçmiş açıkken (USE_HISTORY) daha önce çözülenler; kapalıyken havuzun istenen düzeyde olmayan öbür
    # soruları (karışıkta zor yerine kolay / orta). Etiket buna göre. Komşu düzeyden doldurma varken gösterilmez (iki
    # "Havuzdan" düğmesi karışır).
    label = "Çözdüklerimle" if R.USE_HISTORY else "Havuzdan"
    if spare and not fill and c[2].button(f"{label} tamamla", icon=":material/history:", width="stretch",
                                          help=f"Eksik yerine havuzdaki başka düzeyden sorular girer "
                                               f"({min(n, have + spare)} soru); düzey karışımı başlangıç ekranında "
                                               "görünür."):
        req["status"] = "done"  # items_of boşluğu yedeklerle doldurur
        R.save(req)
        st.rerun()


def _status(req: dict, items: list[dict]) -> bool:
    """Sınava geçilebilir mi? Değilse durumu gösterir."""
    n, have = req["params"]["n"], len(items)
    if req["status"] == "generating":
        _live(req["id"])
        return False
    if req["status"] == "partial":
        _partial(req, items)
        return False
    if not items:
        st.warning("Bu seçimle sınav hazırlanamadı: uygun soru bulunamadı ya da üretilen sorular doğrulamadan "
                   "geçemedi. Zorluğu ya da soru tiplerini değiştirip yeniden dene.", icon=":material/search_off:")
        return False
    if have < n:
        st.caption(f"İstenen {n} sorudan {have} tanesi hazırlanabildi. {req.get('progress', '')}")
    return True


# ---------------------------------------------------------------- 3. dışa aktar

@st.cache_data(ttl=300, show_spinner="Sınav kâğıdı hazırlanıyor…")
def _paper(req_id: str, title: str) -> tuple[bytes, bytes]:
    """Bu sınavın basılı kâğıdı ve ayrı cevap anahtarı (src/exampaper.py, A4 iki sütun). Daha çok seçenek (A3, A / B
    kitapçığı, optik form) Sınav Kâğıdı sayfasında. Eskiden burada tarayıcıda yazdırılan HTML kâğıt vardı."""
    m = X.Meta(title=title.strip() or "Deneme Sınavı")
    a = X.prepare(R.items_of(R.load(req_id)), m)
    return X.build_exam(a, "a4_2", m)[0], X.build_key(a, m)


def _export(req: dict, items: list[dict]) -> None:
    st.caption("Basılı kâğıt A4 iki sütundur; cevap anahtarı (çözümler ve kaynak cümleler) ayrı dosyadır. A3, A / B "
               "kitapçığı ve optik form için **Sınav Kâğıdı** sayfası. Moodle'a aktarırken (Soru bankası → İçe aktar) "
               "**Moodle XML** önerilir: konu kategorileri, zorluk etiketleri, şık geri bildirimleri ve çözüm de aktarılır.")
    title = st.text_input("Sınav başlığı", value="Deneme Sınavı")
    pdf, key = _paper(req["id"], title)
    x = st.columns(5, gap="small")
    x[0].download_button("Sınav kâğıdı (PDF)", pdf, file_name="sinav.pdf", mime="application/pdf",
                         icon=":material/print:", width="stretch", type="primary")
    x[1].download_button("Cevap anahtarı (PDF)", key, file_name="sinav_cevap_anahtari.pdf", mime="application/pdf",
                         icon=":material/key:", width="stretch")
    x[2].download_button("Moodle XML", export.to_moodle_xml(items), file_name="sinav.moodle.xml", mime="application/xml",
                         icon=":material/school:", width="stretch")
    x[3].download_button("Moodle (GIFT)", export.to_gift(items), file_name="sinav.gift.txt", mime="text/plain",
                         icon=":material/description:", width="stretch")
    x[4].download_button("Tablo (CSV)", export.to_csv(items), file_name="sinav.csv", mime="text/csv",
                         icon=":material/table:", width="stretch")


# ---------------------------------------------------------------- sayfa

def _remember(ex: dict | None) -> None:
    """Kaldığın yerden devam et (src/resume.py): başlamış ama bitmemiş sınav kişiye kaydedilir (her tıklamada;
    geri çağırmalar betikten önce çalıştığı için burada en son hâli var), bitince silinir."""
    if not ex or ex.get("past"):  # geçmiş sınava bakmak, yarım kalan sınavın kaydına dokunmaz
        return
    if ex.get("submitted"):
        resume.clear(data.uid(), "exam")
    elif ex.get("started"):
        resume.save(data.uid(), "exam", ex)


def render() -> None:
    if reader.active():  # sonuçtaki "Kaynağı aç": okuyucu kapanınca sonuç ekranı aynı yerde geri gelir
        reader.show(on_close=lambda r, page: None)
        return
    link = st.query_params.get("sinav")
    if "exam" not in st.session_state and link and (shared := R.load(link)):
        # Sınav bağlantısı: açan kişi kendi hesabıyla çözer; ancak sınavın belgelerini görebiliyorsa
        if set(shared["params"]["docs"]) <= data.visible():
            _open(link)
        else:
            st.query_params.clear()
            st.warning("Bu sınav senin göremediğin bir nottan hazırlanmış. Not herkese açılırsa bağlantı çalışır.",
                       icon=":material/lock:")
    ex = st.session_state.get("exam")
    _remember(ex)
    req = R.load(ex["id"]) if ex else None
    items = R.items_of(req) if req else []
    phase = (ex or {}).get("phase") or ("results" if (ex or {}).get("submitted") else "start")
    if req and phase == "solve" and items and req["status"] in ("ready", "done"):
        Q.solve(req, items)  # odak modu: başlık, özet ve kenar çubuğu yok; yalnızca soru
        return
    # Başlık bloğu yok
    if not req:
        _builder()
        return
    _summary(req)
    if phase == "results":
        if _status(req, items):
            Q.results(req, items)
        return
    ok = _status(req, items)
    if ok:
        Q.start_screen(req, items)
    st.space("small")
    if not req.get("fixed"):  # sabit sınavda (yanlış defteri, sınıf denemesi) soru seçimi ve konu araması yok
        _sources(req)
    if ok:
        with st.expander("Yazdır ya da Moodle'a aktar", icon=":material/print:"):
            _export(req, items)


render()
