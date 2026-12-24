"""Notlarım: bütün notların deste kartları olarak; not ekleme, dersler ve herkese açık notlar tek sayfada. Bir nota
tıklayınca ayrıntısı sayfanın üstünde açılır (src/ui/docview.py): ad ve görünürlük, konular, sayfalar (tam ekran
okuyucu: src/ui/reader.py), okuma kalitesi. İlk kart "Yeni not ekle" (src/ui/upload.py). Üstte süzgeç (Notlarım /
Herkese açık), arama (not adı ya da konu başlığı), sıralama ve görünüm düğmesi: Sayfalı kartlar kaydırmalıdakiyle
aynı boyda; her sayfa iki satır, kalanlar sağdaki okla (ya da ← →) yana gelir Kaydırmalı bütün notlar alt alta;
satırlar sayfa aşağı kaydıkça birer birer belirir.

Dersler: bir dersin notları diğerleriyle karışmasın diye kişi notlarını derslerde toplar. "Ders oluştur" ayrı
pencere açmaz: sayfa seçim kipine geçer, kartların köşesinde işaret kutusu belirir, üstte dersin adı yazılır; "Dersi
oluştur" ile biter. Ders kartına tıklayınca notları açılır (üstte "← Notlarım", "Haftalar ve sınavlar" =
Derslerim'deki sayfası, "Düzenle" = aynı seçim kipi, sil). Başka dersteki not işaretlenirse oradan buraya taşınır.
Ders kişiye özeldir; silinince notlar silinmez. Dersteki notlar ana görünümde ayrıca görünmez; arama yapılırken
derslerin içi de aranır.

Belge kütüphanesi (src/library.py): yüklenen not yalnızca yükleyene görünür; istenirse herkese açılır (geri
alınamaz). Sistemde zaten olan bir not (aynı dosya ya da aynı içerik, adı farklı olsa da) yeniden işlenmez,
yükleyenin listesine eklenir."""

import streamlit as st

from src import courses, library
from src.ui import courseview, data, docview, guide, style, upload
from src.ui.shelf import folder_card, palette, shelf

FILTERS = ["Notlarım", "Herkese açık"]
SORTS = ["En yeni", "Ada göre", "En çok soru"]
WEEKLY = "Hafta sırası"  # dersin içinde varsayılan sıra
VIEWS = {"Sayfalı": ":material/view_carousel:", "Kaydırmalı": ":material/view_agenda:"}
# Sayfaya özgü: kartlara yer açmak için biraz daha geniş içerik alanı
_CSS = """<style>
.block-container { max-width: none; width: min(1320px, calc(100vw - 300px)); margin: 0 auto; padding-left: 3rem;
  padding-right: 3rem; }
@media (max-width: 768px) { .block-container { width: 100%; padding-left: 1rem; padding-right: 1rem; } }
/* Streamlit'in alt dolgusu 10rem: geniş ekranda iki satır kart ekrana sığmayınca sayfa kayıyor ve sonda 160 px boşluk kalıyordu */
[data-testid="stMainBlockContainer"] { padding-bottom: 1.5rem !important; }
.st-key-docs_bar { margin: .2rem 0 .1rem; }
.st-key-docs_bar [data-testid="stTextInputRootElement"], .st-key-docs_bar [data-testid="stSelectbox"] [role="group"] {
  background: #FFFDF8 !important; border-color: #DCD3C1 !important; }
.nr-crumb { display: flex; align-items: baseline; gap: .6rem; flex-wrap: wrap; }
.nr-crumb .fi { font: 500 .66rem 'JetBrains Mono', monospace; letter-spacing: .14em; text-transform: uppercase; color: #7A6440;
  background: #EADFC6; border-radius: 999px; padding: .2rem .55rem; }
</style>"""


def _match(d: dict, words: list[str]) -> bool:
    """Not adı, PDF'in kendi başlığı ya da konu başlıklarından biri bütün kelimeleri içeriyor mu."""
    topics = [t["title"] for t in data.topics(d["stem"])] if d["chunks"] else []
    hay = library.fold(" ".join([data.short(d["stem"]), d["title"], *topics]))
    return all(w in hay for w in words)


def _folders() -> list[dict]:
    """Kişinin klasörleri; içlerinde yalnızca hâlâ görebildiği notlar."""
    vis = data.visible()
    return [{**f, "docs": [d for d in f["docs"] if d in vis]} for f in library.folders(data.uid())]


def _folder_items(folders: list[dict], meta: dict) -> list[dict]:
    from src import today
    ready, ahead, out = data.ready(), {}, []
    for e in today.exams(data.course_boards()):
        ahead.setdefault(e["course"], e)  # dersin en yakın sınavı
    for k, f in enumerate(folders):
        f = {**f, "docs": sorted(f["docs"], key=lambda d: library.natural(data.short(d)))}
        n, q, e = len(f["docs"]), sum(ready.get(d, 0) for d in f["docs"]), ahead.get(f["id"])
        info = f"{n} not · " + (f"{e['name']} {guide.left(e['days'])}" if e else f"{q} hazır soru") if n else "Boş ders · notlarını ekle"
        out.append(folder_card(f, [palette(d, meta.get(d, {}).get("order")) for d in f["docs"]], info,
                               [data.short(d) for d in f["docs"]], courseview.COVERS[k % len(courseview.COVERS)]))
    return out


# ---------------------------------------------------------------- not ekleme ve paylaşma

@st.dialog("Yeni not ekle", width="medium")
def _new_note() -> None:
    if upload.uploader("home_up"):
        st.rerun()


@st.dialog("Herkese açık not ekle", width="medium")
def _share_note() -> None:
    """"Herkese açık" süzgecindeki "+": kendi gizli notlarından birini herkese aç ya da yeni bir not yükle."""
    uid, meta, mine = data.uid(), data.doc_meta(), data.mine()
    private = [d["stem"] for d in data.documents() if d["stem"] in mine and not meta.get(d["stem"], {}).get("public")
               and library.has_access(d["stem"], uid)]
    st.markdown("**Notlarından birini paylaş**")
    if private:
        pick = st.selectbox("Not", private, format_func=data.short, key="share_pick", label_visibility="collapsed")
        st.caption("Bütün hesaplar sayfalarını, sistemin çıkardığı metni, sorularını ve kanıt alıntılarını görebilecek; "
                   "bu nottan sınav hazırlayıp kart çalışabilecek.")
        st.warning("Bu işlem geri alınamaz: herkese açılan not yeniden gizlenemez.", icon=":material/warning:")
        if st.button("Herkese aç", type="primary", icon=":material/public:", key="share_go"):
            library.publish(pick, uid)
            st.cache_data.clear()
            st.toast(f"“{data.short(pick)}” artık herkese açık.", icon=":material/public:")
            st.rerun()
    else:
        st.caption("Paylaşılabilecek gizli notun yok.")
    st.divider()
    st.markdown("**Ya da yeni bir not yükle**")
    st.caption("Yüklenen not önce gizli olur; işlenmeye başlayınca buradan herkese açabilirsin.")
    if upload.uploader("share_up"):
        st.rerun()


ADD = {"new": {"id": "new", "kind": "new", "title": "Yeni not ekle", "sub": "PDF yükle; sistem okur, konulara ayırır ve soruları hazırlar."},
       "share": {"id": "share", "kind": "new", "title": "Herkese açık not ekle", "sub": "Notlarından birini paylaş ya da yeni bir PDF yükle."}}


def _grid(stems: list[str], empty: str, view: str, folders: list[dict] = (), live: bool = False,
          select: dict | None = None, add: str | None = None) -> None:
    """Kartlar (önce "ekle" kartı ve dersler). live: işlenen not var, ızgara 5 sn'de bir kendiliğinden yenilenen bir parçanın içinde.
    select: seçim kipi → {"key": bileşen anahtarı, "picked": işaretliler, "where": not → bulunduğu dersin adı}. add: ilk karttaki
    ekleme işi (ADD)."""
    docs = {d["stem"]: d for d in data.documents()}
    meta, jobs, mine = data.doc_meta(), dict(data.jobs()), data.mine()
    prog = {p["doc"]: p for p in data.mastery()["docs"]}
    cards = [] if select else ([ADD[add]] if add else []) + _folder_items(folders, meta)
    for s in stems:
        if s not in docs:
            continue
        c = docview.card(docs[s], meta.get(s, {}), jobs, prog, public_view=s not in mine)
        if select:
            c["selectable"] = True
            if f := select["where"].get(s):  # başka derste: işaretlenirse oradan buraya taşınır
                c.update(badge="Derste", badge_icon="folder", meta=f"{c['meta']} · {f}")
        cards.append(c)
    if select:
        shelf(cards, key=select["key"], layout="pages" if view == "Sayfalı" else "grid", lazy=view != "Sayfalı", empty=empty,
              select=select["picked"])
        return
    if view == "Sayfalı":
        hit = shelf(cards, key="shelf_docs_pages", layout="pages", empty=empty)
    else:
        hit = shelf(cards, key="shelf_docs_rows", lazy=True, empty=empty)
    if hit and hit[0] in ADD:
        (_new_note if hit[0] == "new" else _share_note)()
    elif hit and hit[0].startswith("folder:"):
        st.session_state.docs_folder = hit[0].split(":", 1)[1]
        st.rerun()
    elif hit:
        docview.act(*hit, in_fragment=live)


# ---------------------------------------------------------------- ders: seçim kipi ve silme

def _begin_select(fid: str | None, name: str, pre: list[str]) -> None:
    """Seçim kipine geç (oluşturma ya da düzenleme). n: her girişte yeni bileşen anahtarı → eski işaretler karışmaz."""
    old = st.session_state.get("docs_select") or {}
    st.session_state.docs_select = {"fid": fid, "n": old.get("n", 0) + 1, "picked": list(pre)}
    st.session_state.docs_fname = name


def _end_select() -> None:
    st.session_state.pop("docs_select", None)


def _picked_now(sel: dict, view: str) -> list[str]:
    """İşaretliler: bileşenin durumu (tıklamalar tarayıcıda anında işlenir), bu çalıştırmadan ÖNCE okunur."""
    state = st.session_state.get(_sel_key(sel, view))
    if state and state.get("sel") is not None:
        sel["picked"] = list(state["sel"])
    return sel["picked"]


def _sel_key(sel: dict, view: str) -> str:
    return f"shelf_docs_{'p' if view == 'Sayfalı' else 'r'}_s{sel['n']}"


def _save_select(sel: dict, name: str) -> None:
    uid, picked = data.uid(), sel["picked"]
    try:
        if sel["fid"]:
            cur = next(f for f in library.folders(uid) if f["id"] == sel["fid"])
            library.rename_folder(uid, sel["fid"], name)
            library.move_to_folder(uid, [d for d in cur["docs"] if d not in picked], None)
            library.move_to_folder(uid, picked, sel["fid"])
            fid = sel["fid"]
        else:
            fid = library.create_folder(uid, name, picked)
    except library.LibraryError as e:
        st.session_state.docs_error = str(e)
        return
    st.session_state.docs_folder = fid  # dersin içi açılsın
    st.session_state.docs_toast = f"“{' '.join(name.split())}” dersi kaydedildi."
    _end_select()


@st.dialog("Dersi sil", width="small")
def _delete_folder(fid: str, name: str, n: int) -> None:
    st.markdown(f"**{name}** dersi silinsin mi?")
    st.caption("Haftaları ve sınav tarihleri de silinir." + (f" İçindeki {n} not silinmez." if n else ""))
    c = st.container(horizontal=True, horizontal_alignment="right", gap="small")
    if c.button("Vazgeç", type="tertiary", key="fd_cancel"):
        st.rerun()
    if c.button("Dersi sil", type="primary", icon=":material/delete:", key="fd_ok"):
        library.delete_folder(data.uid(), fid)
        st.session_state.pop("docs_folder", None)
        st.toast(f"“{name}” dersi silindi; notları duruyor.", icon=":material/folder_off:")
        st.rerun()


# ---------------------------------------------------------------- sayfa

def _sorted(shown: list[dict], order: str, meta: dict, course: str = "") -> list[dict]:
    if order == WEEKLY:
        at = {n["doc"]: i for c in courses.all_courses(data.uid()) if c["id"] == course for i, n in enumerate(c["notes"])}
        return sorted(shown, key=lambda d: at.get(d["stem"], len(at)))
    if order == "Ada göre":
        return sorted(shown, key=lambda d: library.natural(data.short(d["stem"])))
    if order == "En çok soru":
        return sorted(shown, key=lambda d: -data.ready().get(d["stem"], 0))
    return sorted(shown, key=lambda d: -(meta.get(d["stem"], {}).get("created") or 0))


def render() -> None:
    if docview.reading():  # tam ekran okuyucu açık: sayfanın kendisi çizilmez
        docview.reader_view()
        return
    st.session_state.setdefault("docs_view", "Sayfalı")
    style.html(_CSS)
    docs, meta, mine = data.my_documents(), data.doc_meta(), data.mine()
    folders = _folders()
    open_f = next((f for f in folders if f["id"] == st.session_state.get("docs_folder")), None)
    if open_f is None:
        st.session_state.pop("docs_folder", None)
    if open_f:
        style.html(f'<div class="nr-head nr-crumb"><h1 class="nr-hello-t">{style.esc(open_f["name"])}</h1>'
                   f'<span class="fi">Ders</span><p>{len(open_f["docs"])} not. Birine tıkla, konuları ve sayfaları açılsın.</p></div>')
    else:
        style.html('<div class="nr-head"><h1 class="nr-hello-t">Notlarım</h1><p>Birine tıkla, konuları ve sayfaları açılsın.</p></div>')
    public = {s for s, m in meta.items() if m.get("public")}
    if st.session_state.setdefault("docs_f", "Notlarım") not in FILTERS:
        st.session_state.docs_f = "Notlarım"
    if msg := st.session_state.pop("docs_toast", None):
        st.toast(msg, icon=":material/folder:")
    sel = st.session_state.get("docs_select")
    bar = st.container(key="docs_bar", horizontal=True, vertical_alignment="center", gap="small")
    if sel:  # ---- seçim kipi: kartları işaretle, adı yaz, oluştur (ayrı pencere yok)
        picked = _picked_now(sel, st.session_state.docs_view)
        bar.button("Vazgeç", icon=":material/close:", key="docs_selx", on_click=_end_select)
        name = bar.text_input("Dersin adı", key="docs_fname", max_chars=60, label_visibility="collapsed",
                              placeholder="Dersin adı (ör. Bilgisayar Mimarisi)")
        q = bar.text_input("Ara", placeholder="Not ara", key="docs_q", icon=":material/search:", label_visibility="collapsed")
        bar.segmented_control("Görünüm", list(VIEWS), required=True, key="docs_view", label_visibility="collapsed",
                              format_func=lambda v: f"{VIEWS[v]} {v}")
        label = "Kaydet" if sel["fid"] else "Dersi oluştur"
        if bar.button(f"{label} · {len(picked)} not", icon=":material/check:", type="primary", key="docs_selok",
                      disabled=not name.strip() or not picked,
                      help="Önce derse bir ad yaz ve en az bir not işaretle"):
            _save_select(sel, name)
            st.rerun()
        if err := st.session_state.pop("docs_error", None):
            st.error(err, icon=":material/error:")
        st.caption("Bu dersin notlarını işaretle, adını yazıp kaydet. Başka bir dersteki not işaretlenirse buraya taşınır.")
        words = library.fold(q or "").split()
        shown = [d for d in docs if not words or _match(d, words)]
        shown = _sorted(shown, st.session_state.get("docs_sort", "En yeni"), meta)
        where = {d: f["name"] for f in folders if f["id"] != sel["fid"] for d in f["docs"]}
        _grid([d["stem"] for d in shown], f"“{q}” aramasına uyan not yok." if words else "Not yok.",
              st.session_state.docs_view, select={"key": _sel_key(sel, st.session_state.docs_view),
                                                  "picked": picked, "where": where})
        return
    if open_f:
        if bar.button("Notlarım", icon=":material/arrow_back:", key="docs_back", help="Bütün notlara dön"):
            st.session_state.pop("docs_folder", None)
            st.rerun()
        pick = "Notlarım"
    else:
        counts = {"Notlarım": sum(d["stem"] in mine for d in docs),
                  "Herkese açık": sum(d["stem"] in public for d in docs)}
        pick = bar.segmented_control("Süzgeç", FILTERS, required=True, key="docs_f", label_visibility="collapsed",
                                     format_func=lambda x: f"{x} · {counts[x]}")
    q = bar.text_input("Ara", placeholder="Not ya da konu ara", key="docs_q", icon=":material/search:",
                       label_visibility="collapsed")
    order = bar.selectbox("Sırala", [WEEKLY, *SORTS] if open_f else SORTS, key="docs_sort_in" if open_f else "docs_sort", label_visibility="collapsed", width=160)
    view = bar.segmented_control("Görünüm", list(VIEWS), required=True, key="docs_view", label_visibility="collapsed",
                                 format_func=lambda v: f"{VIEWS[v]} {v}",
                                 help="Sayfalı: her sayfada iki satır kart, kalanlar yana kayar. Kaydırmalı: hepsi alt alta.")
    if open_f:
        if bar.button("Haftalar ve sınavlar", icon=":material/event:", key="docs_fcourse", help="Dersin sayfasını aç"):
            guide.open_course(open_f["id"])
        bar.button("Düzenle", icon=":material/edit:", key="docs_fedit", help="Dersin adı ve içindeki notlar",
                   on_click=_begin_select, args=(open_f["id"], open_f["name"], open_f["docs"]))
        if bar.button("", icon=":material/delete:", key="docs_fdel", help="Dersi sil (notlar silinmez)"):
            _delete_folder(open_f["id"], open_f["name"], len(open_f["docs"]))
    elif docs and pick == "Notlarım":
        bar.button("Ders oluştur", icon=":material/create_new_folder:", key="docs_fnew",
                   help="Notlarını işaretleyip bir derste topla", on_click=_begin_select, args=(None, "", []))

    words = library.fold(q or "").split()
    in_folder = {d for f in folders for d in f["docs"]}
    if open_f:
        shown, shown_folders = [d for d in docs if d["stem"] in open_f["docs"]], []
    else:
        shown = [d for d in docs if d["stem"] in (mine if pick == "Notlarım" else public)]
        # dersteki notlar ana görünümde ayrıca görünmez; arama yapılırken derslerin içi de aranır
        shown_folders = [] if pick == "Herkese açık" else folders
        if not words and pick == "Notlarım":
            shown = [d for d in shown if d["stem"] not in in_folder]
        else:
            shown_folders = [f for f in shown_folders if all(w in library.fold(f["name"]) for w in words)]
    if words:
        shown = [d for d in shown if _match(d, words)]
    shown = _sorted(shown, order, meta, open_f["id"] if open_f else "")
    empty = (f"“{q}” aramasına uyan not yok." if words else
             "Bu ders boş. “Düzenle” ile notlarını ekle." if open_f else
             "Henüz herkese açık not yok." if pick == "Herkese açık" else "Bu süzgece uyan not yok.")

    stems, jobs = [d["stem"] for d in shown], dict(data.jobs())
    add = None if open_f or words else "new" if pick == "Notlarım" else "share"
    if any(docview.running(s, jobs) for s in stems):
        st.fragment(run_every=5)(_grid)(stems, empty, view, shown_folders, True, add=add)  # işlenen notun ilerlemesi güncellensin
    else:
        _grid(stems, empty, view, shown_folders, add=add)
    docview.show()


render()
