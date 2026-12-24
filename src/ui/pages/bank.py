"""Soru Bankası: bütün sorular — süz, göz at, öğrenci başarısını gör, dışa aktar.

Varsayılan olarak kullanılan tipler: çoktan seçmeli (sınav, sınav kâğıdı, kart) ve kısa cevap (yalnızca bilgi
kartları). Doğru / yanlış şimdilik hiçbir yerde kullanılmıyor; "Gelişmiş"ten görülebilir. Basılı sınav kâğıdı Sınav
Kâğıdı sayfasında (PDF); eski HTML kâğıt 2026-10-13'te kaldırıldı."""

import streamlit as st

from src import export
from src.textnorm import pretty_math
from src import request as R
from src.ui import components as C
from src.ui import data, style

HUMAN_TR = {"approve": "Onaylandı", "reject": "Reddedildi"}


WIDTHS = {"Not": 262, "Kolay": 50, "Orta": 48, "Zor": 44, "Sınava girebilen": 108, "…bunların hesap sorusu": 146,
          "Kısa cevap (kartlar)": 128}  # 1280 piksellik pencereye de sığsın; genişte tablo eşit büyür


def _summary(qs: list[dict]) -> None:
    """Not başına soru sayısı: sınava girebilenler (doğrulanmış, engellenmemiş çoktan seçmeli + hesap) düzeye göre; kısa
    cevaplar ayrı (kartlar)."""
    from collections import Counter

    blocked = R.blocked_ids()
    ok = [q for q in qs if q.get("verification", {}).get("label") == "verified" and q["id"] not in blocked]
    exam = Counter({(d, lv): n for d, v in data.pool_levels().items() if d in data.visible() for lv, n in v["all"].items()})
    calc = Counter(q["doc"] for q in ok if q["q"].get("type") == "multiple_choice" and q["q"].get("compute") and not q.get("docs"))
    short = Counter(q["doc"] for q in ok if q["q"].get("type") == "short_answer")
    docs = sorted({d for d, _ in exam} | set(short), key=lambda d: -sum(exam[(d, lv)] for lv in C.DIFF_TR))
    rows = [{"Not": data.short(d), "Kolay": exam[(d, "easy")], "Orta": exam[(d, "medium")], "Zor": exam[(d, "hard")],
             "Sınava girebilen": sum(exam[(d, lv)] for lv in C.DIFF_TR), "…bunların hesap sorusu": calc[d],
             "Kısa cevap (kartlar)": short[d]} for d in docs]
    with st.container(border=True):
        st.markdown(f"**Notlara göre soru sayısı** · sınava girebilen toplam "
                    f"**{sum(r['Sınava girebilen'] for r in rows)}** soru")
        st.dataframe(rows, hide_index=True, width="stretch",
                     column_config={k: st.column_config.Column(width=w) for k, w in WIDTHS.items()})


def render() -> None:
    style.header("İçerik", "Soru Bankası", "Üretilen bütün sorular. Süz, göz at ve Moodle'a, sınav kâğıdına ya da "
                 "tabloya aktar.")
    with st.expander("Gelişmiş", icon=":material/tune:"):
        include_pilot = st.toggle("Pilot ve deney setlerini de göster", value=False,
                                  help="Geliştirme sırasındaki model karşılaştırmalarının soruları (farklı istem/modeller).")
        show_all = st.toggle("Doğrulanamayan soruları da göster", value=False)
        unused = st.toggle("Kullanılmayan tipleri de göster (doğru / yanlış)", value=False,
                           help="Şimdilik sınavda yalnızca çoktan seçmeli, kartlarda çoktan seçmeli ve kısa cevap kullanılıyor.")
    mine = data.visible()  # yalnızca görebildiğin notların soruları
    types = set(C.TYPE_TR) if unused else {"multiple_choice", "short_answer"}
    courses = R.course_sets(data.uid())  # iki notu birlikte isteyen soru: notların hepsi aynı dersinde olmalı
    qs = [q for q in data.all_questions(include_pilot=include_pilot) if q["q"].get("type") in types and q["doc"] in mine
          and R.joint_ok(q, mine, courses)]
    if not qs:
        st.info("Henüz soru yok. **Notlarım** sayfasından bir not ekle ya da **Sınav Hazırla** ile soru iste.")
        return
    decs, stats, reps = data.decisions(), data.item_stats(), data.reports()
    _summary(qs)

    with st.container(border=True):
        a, b, c, e = st.columns([2, 2, 2, 3], gap="medium")
        docs = sorted({d for q in qs for d in R.notes_of(q)})
        f_doc = a.multiselect("Belge", docs, placeholder="Hepsi", format_func=data.short)
        f_kind = b.multiselect("Tip", [k for k in R.KINDS if k == "computed" or k in types], placeholder="Hepsi",
                               format_func=R.KINDS.get)
        f_diff = c.multiselect("Zorluk", list(C.DIFF_TR), placeholder="Hepsi", format_func=C.DIFF_TR.get)
        search = e.text_input("Ara", placeholder="soru metninde ara…")

    def keep(q: dict) -> bool:
        return ((show_all or q.get("verification", {}).get("label") == "verified")
                and (not f_doc or set(R.notes_of(q)) & set(f_doc)) and (not f_kind or R.kind(q["q"]) in f_kind)
                and (not f_diff or q["q"].get("difficulty") in f_diff)
                and (not search or search.lower() in q["q"].get("question", "").lower()))

    sel = [q for q in qs if keep(q)]
    st.caption(f"**{len(sel)}** soru" + ("" if show_all else " (yalnızca doğrulanmış)") +
               f" · {sum(q['id'] in stats for q in sel)} tanesi öğrenciler tarafından çözüldü · kısa cevaplı sorular "
               "yalnızca bilgi kartlarında kullanılır")

    def human(q: dict) -> str:
        if q["id"] in reps and q["id"] not in decs:
            return "Bildirildi"
        return HUMAN_TR.get(decs.get(q["id"], {}).get("decision"), "—")

    st.dataframe(
        [{"Soru": pretty_math(q["q"]["question"]), "Belge": " + ".join(map(data.short, R.notes_of(q))), "Tip": C.type_label(q["q"]),
          "Zorluk": C.DIFF_TR.get(q["q"].get("difficulty"), "—"), "Sayfa": q.get("check", {}).get("evidence_page"),
          "Öğrenci başarısı": stats.get(q["id"], {}).get("rate"),
          "Çözen kişi": stats.get(q["id"], {}).get("n", 0), "İnceleme": human(q)} for q in sel],
        hide_index=True, width="stretch", height=460,
        column_config={"Soru": st.column_config.TextColumn(width=215), "Belge": st.column_config.TextColumn(width=120),
                       "Tip": st.column_config.TextColumn(width=108), "Zorluk": st.column_config.TextColumn(width=62),
                       "Sayfa": st.column_config.NumberColumn(format="s.%d", width=55),
                       "Öğrenci başarısı": st.column_config.ProgressColumn(
                           width=105, format="percent", min_value=0, max_value=1,
                           help="Sınavlarda bu soruyu doğru cevaplayanların oranı (madde güçlüğü; her kişinin "
                                "yalnızca ilk çözümü). Herkesin yanlış yaptığı bir soru, hatalı cevap anahtarının "
                                "işareti olabilir."),
                       "Çözen kişi": st.column_config.NumberColumn(width=80), "İnceleme": st.column_config.TextColumn(width=72)})

    st.space("small")
    st.markdown("##### Dışa aktar")
    st.page_link("ui/pages/paper.py", label="Basılı sınav kâğıdı hazırla (A4 / A3, iki ya da üç sütun, PDF + cevap anahtarı)",
                 icon=":material/print:")
    # Dosya düğmeye basılınca hazırlanır (fonksiyon verilir): dördü her açılışta ve süzgeçte 3,4 sn, 25 MB tutuyordu
    x = st.columns(4, gap="small")
    x[0].download_button("Moodle XML", lambda: export.to_moodle_xml(sel), file_name="notarag_sorular.moodle.xml",
                         mime="application/xml", icon=":material/school:", width="stretch", disabled=not sel,
                         help="Moodle → Soru bankası → İçe aktar → Moodle XML. Konu kategorileri, zorluk etiketleri, şık "
                              "geri bildirimleri ve çözüm de aktarılır; hesap soruları sayısal soru olarak gelir.")
    x[1].download_button("Moodle (GIFT)", lambda: export.to_gift(sel), file_name="notarag_sorular.gift.txt",
                         mime="text/plain", icon=":material/description:", width="stretch", disabled=not sel,
                         help="Moodle → Soru bankası → İçe aktar → GIFT. Kategoriler ve geri bildirimler var; etiketler yok.")
    x[2].download_button("Tablo (CSV)", lambda: export.to_csv(sel), file_name="notarag_sorular.csv", mime="text/csv",
                         icon=":material/table:", width="stretch", disabled=not sel)
    x[3].download_button("JSON", lambda: export.to_json(sel), file_name="notarag_sorular.json", mime="application/json",
                         icon=":material/data_object:", width="stretch", disabled=not sel)


render()
