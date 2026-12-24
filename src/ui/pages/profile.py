"""Profil ve beyin analizi: tek ekran (src/ui/brain.py, CCv2; veri src/mastery.py, LLM yok, yalnızca kişinin kendi kayıtları).

Sayfa veriyi hazırlar ve ekranın eylemlerini yürütür: not ya da konudan sınav (sınav sayfası o not / konular seçili açılır;
düzeyi kişi seçer), notun kartları, bugünün tekrarı, "Profili düzenle" ve "Hesap" pencereleri. "Örnek veriyle gör" uydurma
öğrencinin verisini gösterir (src/demo.py; gerçek kayıtlara dokunmaz, o sırada çalışma başlatılmaz).
"""

import hashlib
import json
import time

import streamlit as st

from src import accounts
from src import cards as K
from src import courses as CO
from src.ui import brain, components, data, docview, guide, style
from src.ui.shelf import palette

STATUS = style.MASTERY  # durum → (renk, simge, açıklama); not penceresinin konu listesiyle ortak
# Kart belleği: tek tonlu lacivert basamaklar (dataviz doğrulayıcısı: açık uç zeminde 2,07:1, adımlar ayrık), yazı rengi
# dolgunun açıklığına göre
MEMORY = [("kısa", "Kısa süreli", "#9FB4D6", "#1E2433"), ("pekişiyor", "Pekişiyor", "#5A79A8", "#FFFFFF"),
          ("uzun", "Uzun süreli", "#1F3A5F", "#FFFFFF")]
LEVELS = [("easy", "Kolay"), ("medium", "Orta"), ("hard", "Zor")]
FOCUS_MAX = 8

_CSS = """<style>
.block-container { max-width: none; width: min(1240px, calc(100vw - 300px)); margin: 0 auto; padding-left: 2.5rem; padding-right: 2.5rem; }
@media (max-width: 768px) { .block-container { width: 100%; padding-left: 1rem; padding-right: 1rem; } }
</style>"""


# ---------------------------------------------------------------- profil

@st.dialog("Profili düzenle", width="medium")
def _edit(p: dict) -> None:
    with st.form("nr_profile", border=False):
        name = st.text_input("Adın", value=p["name"], max_chars=60)
        about = st.text_input("Kısa tanıtım", value=p["about"], max_chars=120,
                              placeholder="ör. Bilgisayar Mühendisliği, 3. sınıf")
        pic = st.file_uploader("Profil resmi", type=["jpg", "jpeg", "png", "webp"],
                               help="Ortadan kare kırpılır ve küçültülür; konum gibi fotoğraf bilgileri saklanmaz.")
        drop = p["has_avatar"] and st.checkbox("Resmi kaldır")
        go = st.form_submit_button("Kaydet", type="primary", width="stretch")
    if go:
        try:
            accounts.update_profile(p["id"], name, about)
            if pic is not None:
                accounts.set_avatar(p["id"], pic.getvalue())
            elif drop:
                accounts.remove_avatar(p["id"])
        except accounts.AccountError as e:
            st.error(str(e), icon=":material/error:")
            return
        st.session_state.user["name"] = " ".join(name.split())
        data.avatar_b64.clear()
        st.rerun()


@st.dialog("Hesap", width="small")
def _account(p: dict) -> None:
    """Parola değiştirme."""
    st.markdown("**Parolanı değiştir**")
    with st.form("nr_pw", border=False, clear_on_submit=True):
        old = st.text_input("Şu anki parola", type="password", autocomplete="current-password")
        new = st.text_input("Yeni parola", type="password", autocomplete="new-password",
                            help=f"En az {accounts.MIN_PASSWORD} karakter.")
        new2 = st.text_input("Yeni parola (tekrar)", type="password", autocomplete="new-password")
        go = st.form_submit_button("Parolayı değiştir", type="primary", width="stretch")
    if go:
        if new != new2:
            st.error("Yeni parolalar aynı değil.", icon=":material/error:")
            return
        try:
            accounts.change_password(p["id"], old, new)
        except accounts.AccountError as e:
            st.error(str(e), icon=":material/error:")
            return
        st.session_state.pop("_token", None)  # bu tarayıcının "beni hatırla" oturumu da kapandı
        st.success("Parola değişti. Diğer cihazlardaki açık oturumlar kapatıldı.", icon=":material/check_circle:")


def _user(p: dict) -> dict:
    months = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    t = time.localtime(p["created"])
    return {"name": p["name"], "about": p["about"], "since": f"{t.tm_mday} {months[t.tm_mon - 1]} {t.tm_year}",
            "avatar": style.avatar(p, data.avatar_b64(p["id"]), 92)}


# ---------------------------------------------------------------- beyin analizi panosu

def _focus(docs: list[dict]) -> list[dict]:
    """Odaklanman gerekenler: zayıf konular (en düşük doğru payı önce), yer kalırsa çalışılıyor olup yarıdan azını
    bildiğin konular."""
    rows = [{"doc": d["doc"], "name": data.short(d["doc"]), **t} for d in docs for t in d["topics"]
            if t["title"] != "Diğer" and t["seen"]]
    share = lambda r: (r["known"] / r["seen"], -r["seen"])  # noqa: E731
    weak = sorted((r for r in rows if r["status"] == "zayıf"), key=share)
    rest = sorted((r for r in rows if r["status"] == "çalışılıyor" and r["known"] / r["seen"] < .5), key=share)
    return [{k: r[k] for k in ("doc", "name", "title", "seen", "known", "status")} for r in (weak + rest)[:FOCUS_MAX]]


def _progress(docs: list[dict], attempts: list[dict], card_rows: list[dict], places: dict[str, dict]) -> dict:
    """Bütün notların gelişimi: ders sayfasıyla aynı hesap (courses.progress), burada her not bir "hafta" yerinde."""
    maps = {d["doc"]: data.topics(d["doc"]) for d in docs}
    course = {"weeks": len(docs), "notes": [{"doc": d["doc"], "parts": [{"week": k, "from": None, "to": None}]}
                                            for k, d in enumerate(docs, 1)]}
    board = CO.board(course, docs, maps)
    return {**CO.progress(course, board["weeks"], attempts, card_rows, places, maps), "docs": [data.short(d["doc"]) for d in docs]}


def _payload(p: dict, m: dict, due: int, study: tuple, sample: bool) -> dict:
    mine, meta = data.mine(), data.doc_meta()
    docs = [d for d in m["docs"] if d["seen"] or (d["doc"] in mine and not sample)]
    act = m.get("doc_activity", {})
    cal = m.get("calendar", [])
    lv = m.get("levels", {})
    kpi = {"acc": round(100 * m["correct"] / m["answered"]) if m.get("answered") else None,
           "answered": m.get("answered", 0), "blank": m.get("blank", 0),
           "known": sum(d["known"] for d in docs), "seen": sum(d["seen"] for d in docs),
           "streak": m.get("streak", (0, 0))[0], "best": m.get("streak", (0, 0))[1],
           "last14": [d["exam"] + d["cards"] for d in cal[-14:]], "due": due}
    out = {
        "user": _user(p), "kpi": kpi, "sample": sample, "demo": data.demo_ready(),
        "progress": _progress(docs, *study),
        "days": [[d["t"], d["exam"], d["cards"]] for d in cal],
        "levels": [[name, components.LEVEL_COLORS[k], lv.get(k, {}).get("n", 0), lv.get(k, {}).get("ok", 0)]
                   for k, name in LEVELS],
        "memory": [[name, color, ink, m.get("memory", {}).get(k, 0)] for k, name, color, ink in MEMORY],
        "focus": _focus(docs),
        "docs": [{"doc": d["doc"], "name": data.short(d["doc"]),
                  "color": palette(d["doc"], meta.get(d["doc"], {}).get("order"))[3],
                  "n": d["n"], "seen": d["seen"], "known": d["known"], "blank": d.get("blank", 0), "st": dict(d["status"]),
                  "last": act.get(d["doc"], {}).get("last", 0), "answered": act.get(d["doc"], {}).get("n", 0),
                  "ok": act.get(d["doc"], {}).get("ok", 0),
                  "topics": [[t["title"], t["n"], t["seen"], t["known"], t["status"], t.get("blank", 0)] for t in d["topics"]]}
                 for d in docs],
        "status": {k: list(v) for k, v in STATUS.items()},
    }
    out["tok"] = hashlib.sha1(json.dumps(out, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    return out


def _act(act: str, p: dict, due: list[str]) -> None:
    kind, _, arg = act.partition("|")
    if kind == "edit":
        return _edit(p)
    if kind == "account":
        return _account(p)
    if kind == "demo":
        st.session_state.prof_sample = arg == "1"
        st.rerun()
    if st.session_state.get("prof_sample"):
        st.toast("Örnek veriye bakıyorsun; çalışmak için kendi verine dön.", icon=":material/info:")
    elif kind in ("exam", "cards"):
        docview._study(kind, arg)  # Notlarım'daki not destesiyle aynı: sayfa o not seçili açılır
    elif kind == "topics":
        docview.topics_exam(json.loads(arg))
    elif kind == "due" and due:
        docview.review_due(due)


def render() -> None:
    style.html(_CSS)
    p, due = accounts.profile(data.uid()), guide.daily()
    sample = data.demo_data(always=True) if st.session_state.get("prof_sample") else None
    if sample:
        now = time.time()
        waiting = sum(K.is_due(h, now) for h in sample["history"].values())
        out = _payload(p, sample["mastery"], waiting, (sample["attempts"], sample["cards"], sample["places"]), True)
    else:
        out = _payload(p, data.mastery(), len(due), data.study(), False)
    if act := brain.board(key="brain", data=out):
        _act(act, p, due)


render()
