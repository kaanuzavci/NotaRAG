"""İnceleme (öğretmen / kalite kontrol): soru ile cevabın geçtiği kaynak sayfa yan yana, aynı boyda; altında karar
ve doğrulama ayrıntıları. Kararlar doğrulama katmanının isabetini ölçer; reddedilen ya da öğrencinin hatalı bildirdiği
soru sınavlara konmaz."""

from pathlib import Path

import streamlit as st

from src import review_store as rs
from src.ui import components as C
from src.ui import data, style

SHOW = ["İncelenmemiş", "İncelenmeli", "Bildirilen", "Tümü"]

# İki kart yan yana: bu sayfada içerik genişliği sınırı açılır. Üst boşluk dar: sayfa açılınca soru ve kaynak sayfa
# ekrana sığsın
_WIDE = """<style>
.block-container, [data-testid="stMainBlockContainer"] { max-width: 1640px; padding-left: 3rem; padding-right: 3rem;
  padding-top: .9rem; }
.nr-pager .bar { margin: .3rem auto .2rem; }
/* Karar ve Doğrulama ayrıntıları kutuları aynı boyda (sütunlar zaten eşit; kutuyu saran stLayoutWrapper uzamıyordu) */
[data-testid="stLayoutWrapper"]:has(> .st-key-rv_decide), [data-testid="stLayoutWrapper"]:has(> .st-key-rv_details) {
  flex: 1 1 auto; }
/* Doğrulama ayrıntıları: solda kısa ad, sağda değer; şıklar renkli haplar */
.rv-dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: .6rem 1.1rem; align-items: baseline;
  font-size: .95rem; color: #2A3040; }
.rv-dl .k, .rv-why .k { font: 500 .68rem 'JetBrains Mono', monospace; letter-spacing: .12em; text-transform: uppercase;
  color: #8A7E63; }
.rv-dl small { display: block; color: #7A7468; font-size: .8rem; margin-top: .1rem; }
.rv-o { display: inline-flex; align-items: center; gap: .3rem; margin: 0 .35rem .3rem 0; padding: .14rem .55rem;
  border-radius: 999px; border: 1.5px solid transparent; font: 600 .8rem 'JetBrains Mono', monospace; }
.rv-o.ok { background: #E6F2EB; color: #2F6B4F; }
.rv-o.no { background: #F1ECE2; color: #8A7E63; }
.rv-o.un { background: #FBF3E2; color: #8A5A12; }
.rv-o.key { border-color: #1E2433; }
.rv-why { margin-top: .95rem; padding: .65rem .85rem; background: #F5F0E5; border-radius: .55rem; font-size: .9rem;
  line-height: 1.55; color: #3C4253; }
.rv-why .k { display: block; margin-bottom: .25rem; }
</style>"""
OPT = {"correct": ("ok", "✓", "doğru"), "incorrect": ("no", "✗", "yanlış"), "unknown": ("un", "?", "belirsiz")}


@st.cache_data(max_entries=64)
def _evidence_png(qid: str, key: str) -> tuple:
    item = next(i for s in data.question_sets() if s["key"] == key for i in s["items"] if i["id"] == qid)
    return rs.render_evidence(item, data.chunks())


def _mine(s: dict) -> dict:
    """Setin yalnızca görebildiğin notlara ait soruları (istek setinde birden çok notun sorusu olabilir)."""
    seen = data.visible()
    return {**s, "items": [i for i in s["items"] if i["doc"] in seen]}


def _mc(s: dict) -> dict:
    """Yalnızca çoktan seçmeli sorular."""
    return {**s, "items": [i for i in s["items"] if i["q"].get("type") == "multiple_choice"]}


def _filters() -> tuple[dict, list[dict]]:
    sets = [s for s in data.question_sets() if s["kind"] == "belge"] or data.question_sets()
    sets = [s for s in (_mc(_mine(s)) for s in sets) if s["items"]]
    if not sets:
        return {}, []
    sets = sorted(sets, key=lambda s: (s["name"].startswith("istek_"), -len(s["items"])))  # en büyük belge seti önce
    labels = {s["key"]: data.set_label(s["name"], s["kind"]) for s in sets}
    # Çerçevesiz, etiketsiz tek satır: sayfa başlığı kalktı, sorular ve kaynak sayfa ekranın üstünde başlasın. "Önce
    # kendin çöz" anahtarı 2026-10-19'da kalktı (kullanıcı); cevap ve kaynak sayfa hep görünür.
    a, b = st.columns([2, 3], gap="medium", vertical_alignment="center")
    key = a.selectbox("Soru seti", list(labels), format_func=labels.get, label_visibility="collapsed")
    show = b.segmented_control("Göster", SHOW, default="İncelenmemiş", label_visibility="collapsed") or "Tümü"
    s = next(x for x in sets if x["key"] == key)
    decs, reps = data.decisions(), data.reports()
    pick = {"İncelenmemiş": lambda i: i["id"] not in decs and i.get("verification", {}).get("label") != "rejected",
            "İncelenmeli": lambda i: i.get("verification", {}).get("label") == "needs_review",
            "Bildirilen": lambda i: i["id"] in reps,
            "Tümü": lambda i: True}[show]
    return s, [i for i in s["items"] if pick(i)]


def _pager(idx: int, n_view: int, done: int, total: int) -> None:
    nav = st.columns([1, 3, 1], vertical_alignment="center")
    if nav[0].button("Önceki", icon=":material/chevron_left:", disabled=idx == 0, width="stretch"):
        st.session_state.idx -= 1
        st.rerun(scope="fragment")
    with nav[1]:
        pct = 100 * done / max(1, total)
        style.html(f'<div class="nr-pager"><div class="c">SORU {idx + 1} / {n_view}</div>'
                   f'<div class="bar"><i style="width:{pct:.1f}%"></i></div>'
                   f'<div class="s">Bu sette incelenen: {done} / {total}</div></div>')
    if nav[2].button("Sonraki", icon=":material/chevron_right:", disabled=idx >= n_view - 1, width="stretch"):
        st.session_state.idx += 1
        st.rerun(scope="fragment")


def _decide(item: dict, source: str, n_view: int) -> None:
    """Karar kutusu. 2026-10-19: serbest not ve "Atla" kalktı (atlamak = Sonraki). 2026-10-20: üstte Onayla / Reddet,
    altında red nedenleri (açılır liste). Neden listesi düğmelerden sonra çizildiği için Reddet onu oturum
    durumundan okur."""
    prev = data.decisions().get(item["id"])
    key = f"r_{item['id']}"
    with st.container(border=True, key="rv_decide"):
        st.markdown("#### Kararın")
        if prev:
            st.caption(("✅ Onaylamıştın" if prev["decision"] == "approve" else "❌ Reddetmiştin")
                       + (f" — {', '.join(prev.get('reasons', []))}" if prev.get("reasons") else "")
                       + (f" — {prev['note']}" if prev.get("note") else ""))
        b1, b2 = st.columns(2)
        if b1.button("Onayla", type="primary", icon=":material/check:", width="stretch"):
            rs.save_decision(item, "approve", "", source, user=data.uid())
            _advance(n_view)
        if b2.button("Reddet", icon=":material/close:", width="stretch"):
            rs.save_decision(item, "reject", "", source, st.session_state.get(key, []), user=data.uid())
            _advance(n_view)
        st.multiselect("Reddediyorsan neden? (isteğe bağlı)", rs.REJECT_REASONS, key=key,
                       placeholder="Seç: yanlış cevap, belirsiz soru…")


def _model(name: str | None) -> str:
    """Okunur model adı: 'vertex/gemini-4-argon' → 'Gemini 4 Argon', 'vertex/openai/gpt-oss-120b-maas' → 'gpt-oss-120b'."""
    if not name:
        return "?"
    s = name.split("/")[-1].removesuffix("-maas")
    return " ".join(w.capitalize() for w in s.split("-")) if s.startswith(("gemini", "gemma")) else s


def _details(item: dict) -> None:
    """Doğrulama ayrıntıları. 2026-10-20: satır satır kısa ad + değer; model adları okunur; şıklar renkli haplar (✓ doğru,
    ✗ yanlış, ? belirsiz; çerçeveli = cevap anahtarı); doğrulayıcının gerekçesi ayrı kutuda (modelin kendi yazdığı,
    çoğu zaman İngilizce); uyarılar en altta."""
    ver, chk, q = item.get("verification", {}), item.get("check", {}), item["q"]
    esc = style.esc
    rows = []
    if ver.get("verifier"):
        rows.append(("Üreten", esc(_model(item.get("model")))))
        rows.append(("Doğrulayan", f"{esc(_model(ver['verifier']))}<small>farklı model ailesi · cevap anahtarını "
                                   "görmeden çözdü</small>"))
    ans = q.get("answer_index")
    key = C.LETTERS[ans] if isinstance(ans, int) and 0 <= ans < len(C.LETTERS) else None
    if ver.get("option_verdicts"):
        pills = "".join(
            f'<span class="rv-o {OPT.get(v, OPT["unknown"])[0]}{" key" if k == key else ""}" '
            f'title="{k}: {OPT.get(v, OPT["unknown"])[2]}{" · cevap anahtarı" if k == key else ""}">'
            f'{k} {OPT.get(v, OPT["unknown"])[1]}</span>' for k, v in ver["option_verdicts"].items())
        rows.append(("Şıklar", f"{pills}<small>✓ doğru · ✗ yanlış · ? belirsiz · çerçeveli: cevap anahtarı</small>"))
    if chk.get("computed", {}).get("ok"):
        rows.append(("Kodla hesap", f"{esc(chk['computed'].get('value'))}<small>SymPy ile yeniden hesaplandı</small>"))
    if ver.get("blind_answer"):
        rows.append(("Doğrulayıcı buldu", esc(ver["blind_answer"])))
    out = "".join(f'<span class="k">{k}</span><span class="v">{v}</span>' for k, v in rows)
    html = f'<div class="rv-dl">{out}</div>' if rows else '<div class="rv-dl"><span class="v">Doğrulayıcı kaydı yok.</span></div>'
    if ver.get("verifier_reason"):
        html += (f'<div class="rv-why"><span class="k">Doğrulayıcının gerekçesi</span>'
                 f'{esc(ver["verifier_reason"])}</div>')
    warns = [rs.FLAG_TR.get(f, f) for f in chk.get("flags", [])]
    if ver.get("choices_cue"):
        warns.append("Doğru şık, soru gösterilmeden yalnızca şıklardan bulundu")
    if warns:
        html += '<ul class="nr-flags">' + "".join(f"<li>⚑ {esc(w)}</li>" for w in warns) + "</ul>"
    with st.container(border=True, key="rv_details"):
        st.markdown("#### Doğrulama ayrıntıları")
        style.html(html)


def _advance(n_view: int) -> None:
    st.session_state.idx = min(st.session_state.idx + 1, n_view - 1)
    st.rerun(scope="fragment")


def render() -> None:
    style.html(_WIDE)
    _body()
    C.page_zoom()  # kaynak sayfada tekerlekle yakınlaştırma (parçanın dışında: soru değişince yeniden kurulmaz)


@st.fragment
def _body() -> None:
    """Soru değişince yalnızca bu parça yeniden çalışır (kenar çubuğu, menü ve sayfa CSS'i baştan kurulmaz)."""
    s, view = _filters()
    if not s:
        st.info("Görebildiğin notlarda henüz soru yok. **Notlarım** sayfasından bir not ekle.",
                icon=":material/upload_file:")
        return
    decs = data.decisions()
    done = sum(i["id"] in decs for i in s["items"])
    if not view:
        st.success("Bu görünümde incelenecek soru kalmadı.", icon=":material/task_alt:")
        return
    if st.session_state.get("set_key") != s["key"]:
        st.session_state.idx, st.session_state.set_key = 0, s["key"]
    st.session_state.idx = min(st.session_state.get("idx", 0), len(view) - 1)
    idx = st.session_state.idx
    item = view[idx]

    _pager(idx, len(view), done, len(s["items"]))
    for r in data.reports().get(item["id"], []):
        st.warning(f"Öğrenci bu soruyu hatalı bildirdi ({r['time'][:16]}): {r['note'] or 'açıklama yok'}",
                   icon=":material/flag:")
    png, note, fit = _evidence_png(item["id"], s["key"])
    # Kanıt alıntısı kartta yazılmaz: kaynak sayfa yanda, kanıt sarıyla işaretli. İşaretlenemeyen sayfada (görselden
    # okunan slayt) sayfa notu bunu söyler.
    card = C.question_card(item, idx + 1, type_chip=False, source=False, split=True)
    style.html(f'<div class="nr-pair">{card}{C.page_card(item, png, note, split=True, view=fit)}</div>')

    left, right = st.columns(2, gap="medium")
    with left:
        _decide(item, Path(s["key"]).stem, len(view))
    with right:
        _details(item)
    if idx + 1 < len(view):  # sıradaki sorunun sayfası önden çizilir (ekran gönderildikten sonra)
        _evidence_png(view[idx + 1]["id"], s["key"])


render()
