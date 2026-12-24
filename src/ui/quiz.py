"""Sınav çözme deneyimi: başlangıç ekranı → odak modu (tek soru, büyük şık kartları, kademeli ipucu, klavye,
süre, geçiş animasyonu) → sonuç ekranı (ortak özet kartı: başarı, durum kutucukları, zorluğa / soru tipine / konulara
göre isabet; gözden geçirme).

Grafik ilkeleri (dataviz yönergesi): durum renkleri (doğru #3B8D66, yanlış #C6503A) her zaman etiketle birlikte;
boş için nötr ton; tek eksen; sayılar mürekkep renginde, rengi taşıyan işaret yanında.
"""

from __future__ import annotations

import time
from collections import Counter

import streamlit as st

from src import config
from src import request as R
from src.textnorm import pretty_math
from src.ui import data, guide, helpme, reader, style
from src.ui import components as C

# Şık harflerinin rozet rengi (Streamlit etiket Markdown'ı). Yeşil/kırmızı yok: sınavda doğru/yanlış ipucu sanılmasın
LETTER_COLORS = ("blue", "orange", "violet", "gray")
TRANSPARENCY = ("Sorular yapay zekâ ile üretildi; her biri kaynağındaki cümleye bağlandı ve farklı bir model tarafından "
                "cevap anahtarı görülmeden çözülerek doğrulandı. Kısa cevaplar otomatik karşılaştırılır; yanlış "
                "değerlendirildiğini düşünürsen sonuçta itiraz edebilirsin.")


# ---------------------------------------------------------------- ortak

def grade(it: dict, ans) -> bool:
    q = it["q"]
    if ans is None or ans == "":
        return False
    if q["type"] == "multiple_choice":
        return ans == q["answer_index"]
    if q["type"] == "true_false":
        return ans == q["answer"]
    # Kısa cevap: matematiksel ise değer karşılaştırması (30240 = 9!/(3!·2!)), değilse sıkı metin eşleşmesi
    from src import typed
    from src.grading import grade_short
    computed = it["check"].get("computed", {}).get("value") if q.get("compute") else None
    return grade_short(str(ans), q["answer"], computed, q["question"], typed.vocab(it.get("doc", "")))


def topic_of(req: dict, it: dict) -> str:
    """Sorunun konusu: kanıt sayfası, isteğin aramada bulduğu hangi konunun sayfalarındaysa o konu."""
    where = it.get("places") or [(it.get("doc"), it.get("check", {}).get("evidence_page"))]
    for t, srcs in req["sources"].items():
        if any((s["doc"], s["page"]) in where for s in srcs):
            return t
    if it.get("docs"):  # iki notu birlikte isteyen soru: aramada çıkmadıysa ilk kanıtının konusu
        from src.mastery import topic_of as mapped
        return mapped(where[0][1], data.topics(where[0][0]))
    return it.get("unit", "") or "Genel"


def view(items: list[dict]) -> list[dict]:
    """İkinci denemede yalnızca yanlış yapılan sorular."""
    retry = st.session_state.exam.get("retry")
    return [it for it in items if not retry or it["id"] in retry]


def hints(req: dict, it: dict) -> list[tuple[str, str]]:
    """Kademeli ipuçları (Sokratik), HTML: önce nereye bakacağı, sonra kural / kaynak cümle, hesapta ilk adım."""
    q, srcs, where = it["q"], data.sources(it), []
    for doc, own in data.by_note(it):
        pages = sorted({p for _, p in own if p})
        at = (f", {pages[0]}. sayfa" if len(pages) == 1 else
              f", {', '.join(map(str, pages[:-1]))} ve {pages[-1]}. sayfalar" if pages else "")
        where.append(f"<b>{style.esc(f'{data.short(doc)}{at}')}</b>")
    out = [("Nereye bakmalı?", f"Bu soru <b>{style.esc(topic_of(req, it))}</b> konusundan. Notunda {' ile '.join(where)} "
                               f"kısmına bak." + (" İki notu birlikte kullanman gerekiyor." if it.get("docs") else ""))]
    if q.get("figure"):  # kaynak bir cümle değil şekil: ikinci ipucu çözümün ilk adımı
        return out + ([("Şekilde neye bakmalı?", C.t(q["solution"][0]))] if q.get("solution") else [])
    quote = "<br>".join(f"“{C.t(x)}”" for x, _ in srcs)  # birden çok bilgi gerekiyorsa hepsi
    if q.get("compute"):
        out.append(("Hangi kural?", f"Uygulanacak kural: {quote}"))
        if q.get("solution"):
            out.append(("İlk adım", C.t(q["solution"][0])))
    else:
        out.append(("Kaynaktaki cümle" + ("ler" if len(srcs) > 1 else ""),
                    f"{quote}<br><i style='color:#8A7E63'>Bu ipucu cevabı büyük ölçüde verir.</i>"))
    return out


def _answered(ans) -> bool:
    return ans is not None and str(ans).strip() != ""


def _fmt_time(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


# ---------------------------------------------------------------- 1. başlangıç ekranı

def start_screen(req: dict, items: list[dict]) -> None:
    ex = st.session_state.exam
    v = view(items)
    topics = list(dict.fromkeys(topic_of(req, it) for it in v))
    kinds = list(dict.fromkeys(C.type_label(it["q"]) for it in v))
    title = "İkinci deneme: yanlışların" if ex.get("retry") else f"{len(v)} soruluk deneme sınavı"
    mins = max(1, round(len(v) * 1.2))
    # Düzey karışımı: istenen düzey eksik kalınca sınav komşu düzeyle tamamlanıyor (request.FILL_FROM); öğrenci "zor"
    # sınavın kaçının gerçekten zor ölçüldüğünü bilsin (Halk Sağlığı: 1 zor + 9 orta)
    count = {k: sum(it["q"].get("difficulty") == k for it in v) for k in ("hard", "medium", "easy")}
    levels = " · ".join(f"{n} {C.DIFF_TR[k].lower()}" for k, n in count.items() if n)
    style.html(
        f'<div class="nr-start"><div class="k">Sınav hazır</div><h2>{style.esc(title)}</h2>'
        f'<div style="color:#D7DEE8">{style.esc(" · ".join(topics[:4]))}{" …" if len(topics) > 4 else ""}</div>'
        + (f'<div style="color:#D7DEE8;margin-top:.2rem">Düzey: {style.esc(levels)}</div>' if levels else "") +
        f'<div class="facts"><div><b>{len(v)}</b>soru</div><div><b>~{mins} dk</b>tahmini süre</div>'
        f'<div><b>{len(topics)}</b>konu</div><div><b>{len(kinds)}</b>soru tipi</div></div></div>')
    want = req["params"].get("difficulty")
    goal = R.mix_counts(len(v)) if req["params"].get("mixed") else {}
    if req.get("before_fill") and not ex.get("retry"):  # hazır soru yetmedi, sınav havuzdan tamamlandı (request.fill_mixed)
        short = {lv: sum(m.values()) for lv, m in req["before_fill"]["level_missing"].items() if m}
        want_n, put = sum(short.values()), Counter(R.all_items()[i]["q"]["difficulty"] for i in req["pool_fill"])
        lost = " ve ".join(f"{k} {C.DIFF_TR[lv].lower()}" for lv, k in short.items())
        style.html(f'<div class="nr-mixnote">Bu notların hazır sorularında {lost} soru eksikti; yerlerine '
                   + " ve ".join(f"{k} {C.DIFF_TR[lv].lower()}" for lv, k in put.items()) + " soru kondu."
                   + ("" if config.offline() else " İstersen eksik olanlar notlarından yeni yazılır (yaklaşık "
                      f"{max(2, round((60 + 35 * want_n) / 60))} dakika).") + "</div>")
        if not config.offline() and st.button(f"Eksik {lost} soruyu yaz", icon=":material/auto_awesome:", key="nr_write", type="tertiary"):
            R.unfill(req)
            R.start(req)
            st.rerun()
    elif goal and not ex.get("retry") and any(count[k] < goal[k] for k in goal):  # karışık dengeyi tutturamadıysa
        style.html('<div class="nr-mixnote">Dengeli karışık hedefi '
                   + " · ".join(f"{goal[k]} {C.DIFF_TR[k].lower()}" for k in goal if goal[k])
                   + f" idi; bu sınavda {style.esc(levels)}. Eksik düzey için havuzda soru yoktu ya da üretilen "
                     "tutmadı.</div>")
    if want and not ex.get("retry") and count.get(want, 0) < len(v):
        rest = ", ".join(f"{n} soru {C.DIFF_TR[k].lower()}" for k, n in count.items() if n and k != want)
        st.space("small")
        st.caption(f"{C.DIFF_TR[want]} istedin: {count[want]} soru {C.DIFF_TR[want].lower()} ölçüldü, {rest}. Notta "
                   "bu düzeyde yeterince soru çıkmayınca sınav en yakın düzeyle tamamlanır; düzeyi soruyu yazan model "
                   "değil, ölçüm belirler.")
    st.space("small")
    c = st.columns([1.4, 3], vertical_alignment="center")
    if c[0].button("Sınava başla", type="primary", icon=":material/play_arrow:", width="stretch", key="nr_start"):
        ex.update({"phase": "solve", "cur": 0, "started": time.time(), "hints": {}})
        st.rerun()
    c[1].markdown('<div class="nr-keys" style="text-align:left">Klavye: '
                  '<span class="nr-kbd">A</span>–<span class="nr-kbd">D</span> şık · <span class="nr-kbd">←</span> '
                  '<span class="nr-kbd">→</span> soru · <span class="nr-kbd">H</span> ipucu</div>', unsafe_allow_html=True)
    st.caption(TRANSPARENCY)


# ---------------------------------------------------------------- 2. odak modu

# Odak modu tek ekran. Sayfa pencere boyunda bir sütun: üst şerit, soru haritası, soru kartı sabit; cevap alanı
# kalanı doldurur (ipuçları açılınca yalnızca o kayar), gezinme en altta. Soru kartı ve şıkların yüksekliği pencere
# yüksekliğine göre küçülür.
_FOCUS_CSS = style.focus_css("1120px", "1.4rem", extra="""
/* clip: kod da kaydıramasın (hidden iken Streamlit / scrollIntoView ana kabı 6 px kaydırıyordu) */
[data-testid="stMain"] { overflow: clip !important; }
[data-testid="stMainBlockContainer"] { height: 100vh; height: 100dvh; box-sizing: border-box; padding-bottom: 1rem !important;
  display: flex; flex-direction: column; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { flex: 1 1 auto; min-height: 0; }
[data-testid="stLayoutWrapper"]:has(> .st-key-nr_answer) { flex: 1 1 auto; min-height: 0; }
.st-key-nr_answer { min-height: 0 !important; height: 100%; overflow-y: auto; overflow-x: hidden; margin-top: 0 !important;
  padding: 4px 3px 2px; flex-wrap: nowrap; overscroll-behavior: contain; }
.st-key-nr_opts { min-height: 0 !important; flex: none; }
.st-key-nr_opts button { min-height: clamp(2.6rem, 5.5vh, 3.3rem) !important; padding-top: .45rem !important; padding-bottom: .45rem !important; }
.st-key-nr_nav { position: static !important; padding: .2rem 0 0 !important; background: none !important; }
.nr-focus { min-height: clamp(6rem, 15vh, 10rem) !important; padding: clamp(.9rem, 2.2vh, 1.4rem) 1.9rem !important; }
.nr-focus .nr-q { font-size: clamp(1rem, min(1.25vw, 2.4vh), 1.15rem) !important; }
/* Uzun soru: kart en çok ekranın ~%40, soru içinde kayar; şıklar hep görünür */
.nr-focus { max-height: max(11rem, 40vh); max-height: max(11rem, 40dvh); }
@media (max-height: 820px) { .nr-focus { max-height: max(10rem, 33vh); max-height: max(10rem, 33dvh); } }
.nr-qbody { flex: 0 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding-right: .5rem; }
.nr-qmore, .nr-qclose { display: none; }
.nr-focus.nr-long .nr-qmore { display: inline-flex; align-self: flex-end; align-items: center; gap: .35rem; margin-top: .45rem;
  padding: .3rem .8rem; border: 1px solid #D9D0BC; border-radius: 99px; background: #FFFFFF; color: #1F3A5F;
  font-family: inherit; font-weight: 600; font-size: .82rem; line-height: 1.2; cursor: pointer; flex: none; }
.nr-focus.nr-long .nr-qmore:hover { border-color: #1F3A5F; background: #F3F6FA; }
.nr-focus.nr-long .nr-qbody { box-shadow: inset 0 -14px 12px -12px rgba(30,36,51,.18); }
/* Açık: soru ekranın ortasında büyük; arkası karartılır, herhangi bir yere tıklayınca kapanır */
.nr-focus.nr-open { position: fixed; z-index: 999990; top: 4vh; left: 0; right: 0; margin: 0 auto; width: min(1040px, 92vw);
  max-height: 92vh; box-shadow: 0 0 0 100vmax rgba(20,26,40,.5), 0 24px 60px rgba(0,0,0,.35); }
.nr-focus.nr-open .nr-q { font-size: clamp(1.08rem, 1.4vw, 1.25rem) !important; }
.nr-focus.nr-open .nr-qbody { box-shadow: none; }
.nr-focus.nr-open .nr-fig img { max-height: 46vh; }
.nr-focus.nr-open .nr-qmore { display: none; }
.nr-focus.nr-open .nr-qclose { display: block; flex: none; margin-top: .6rem; text-align: center; font-size: .8rem; color: #8A7E63; }
.nr-keys { margin-top: .2rem !important; }
@media (min-height: 761px) { .st-key-nr_answer { padding-top: 14px; } }  /* soru kartı ile A şıkkı arası, şıkların arası kadar */
@media (max-height: 760px) { .nr-keys { display: none; } }""")


def _pick(qid: str, value) -> None:
    st.session_state.exam["answers"][qid] = value
    st.session_state.exam.pop("hint_flash", None)


def _sync_text(qid: str) -> None:
    key = f"sa_{qid}"
    if key in st.session_state:
        st.session_state.exam["answers"][qid] = st.session_state[key]


def _go(target: int, qid: str) -> None:
    _sync_text(qid)
    ex = st.session_state.exam
    ex["cur"] = target
    ex.pop("hint_flash", None)


def _hint(qid: str) -> None:
    ex = st.session_state.exam
    ex["hints"][qid] = ex["hints"].get(qid, 0) + 1
    ex["hint_flash"] = qid


def _jump(key: str, qid: str) -> None:
    if st.session_state.get(key) is not None:
        _go(int(st.session_state[key]), qid)


def _finish() -> None:
    ex = st.session_state.exam
    ex.update({"phase": "results", "submitted": True, "finished": time.time()})


@st.dialog("Sınavı bitir")
def _confirm_finish(empty: int, qid: str) -> None:
    _sync_text(qid)
    st.markdown(f"**{empty} soru boş.** Boş sorular yanlış sayılır. Yine de bitirmek istiyor musun?")
    c = st.columns(2)
    if c[0].button("Geri dön", width="stretch"):
        st.rerun()
    if c[1].button("Bitir", type="primary", width="stretch"):
        _finish()
        st.rerun()


def _keys_and_scroll(started: float, flash: str = "") -> None:
    """Süre sayacı + klavye kısayolları + yeni ipucuna yumuşak kaydırma (cevap alanının içinde) (tarayıcıda; sunucuya istek yok).
    İçerik yalnızca yeni ipucu açıldığında değişir (flash); aksi halde Streamlit çerçeveyi yeniden yüklemez ve
    sayaç her tıklamada titremez. Zemin sayfayla aynı, ilk değer sunucuda hesaplanır (yüklenirken '00:00' görünmez)."""
    elapsed = _fmt_time(time.time() - started)
    st.iframe(f"""<body style="margin:0;background:transparent"><!-- {flash} -->
<div id="t" style="font:600 15px ui-monospace,Consolas,monospace;color:#1E2433;text-align:right;padding-top:9px">⏱ {elapsed}</div>
<script>
const s = {int(started * 1000)}, el = document.getElementById('t');
function f() {{ const d = Math.max(0, Math.floor((Date.now() - s) / 1000));
  el.textContent = '⏱ ' + String(Math.floor(d / 60)).padStart(2, '0') + ':' + String(d % 60).padStart(2, '0'); }}
f(); setInterval(f, 1000);
const P = window.parent, D = P.document;
{{
  if (P.__nrKeyFn) D.removeEventListener('keydown', P.__nrKeyFn);  // çerçeve yenilenince eski dinleyici kalmasın
  P.__nrKeyFn = (e) => {{
    const open = D.querySelector('.nr-focus.nr-open');  // soru büyük açıkken kısayollar şık seçmesin; Esc kapatır
    if (open) {{ if (e.key === 'Escape') open.classList.remove('nr-open'); e.preventDefault(); return; }}
    const tag = (e.target.tagName || '').toUpperCase();
    if (tag === 'INPUT' || tag === 'TEXTAREA' || e.ctrlKey || e.metaKey || e.altKey) return;
    const click = (sel) => {{ const b = D.querySelector(sel); if (b && !b.disabled) {{ b.click(); e.preventDefault(); }} }};
    const k = e.key.toLowerCase(), bs = D.querySelectorAll('.st-key-nr_opts button');
    const map = bs.length === 2 ? {{d: 0, y: 1, '1': 0, '2': 1}} : {{a: 0, b: 1, c: 2, d: 3, '1': 0, '2': 1, '3': 2, '4': 3}};
    if (k in map && bs[map[k]]) {{ bs[map[k]].click(); e.preventDefault(); }}
    else if (e.key === 'ArrowRight') click('.st-key-nav_next button');
    else if (e.key === 'ArrowLeft') click('.st-key-nav_prev button');
    else if (k === 'h') click('[class*="st-key-hint_"] button');
  }};
  D.addEventListener('keydown', P.__nrKeyFn);
  // Uzun soru: kartın gövdesi sığmıyorsa "Sorunun tamamını gör" görünür (.nr-long; soru değişince kart yeniden
  // çizildiği için sürekli bakılır). Açıkken her tıklama yalnızca kapatır (yakalama evresinde durdurulur: alttaki şık
  // ya da düğme seçilmez).
  const longCheck = () => {{ const c = D.querySelector('.nr-focus'), b = c && c.querySelector('.nr-qbody');
    if (c && b && !c.classList.contains('nr-open')) c.classList.toggle('nr-long', b.scrollHeight > b.clientHeight + 2); }};
  longCheck(); setInterval(longCheck, 300);
  if (P.__nrQFn) D.removeEventListener('click', P.__nrQFn, true);
  P.__nrQFn = (e) => {{
    const open = D.querySelector('.nr-focus.nr-open');
    if (open) {{ open.classList.remove('nr-open'); e.preventDefault(); e.stopPropagation(); return; }}
    const more = e.target.closest && e.target.closest('.nr-qmore');
    if (more) {{ more.closest('.nr-focus').classList.add('nr-open'); e.preventDefault(); e.stopPropagation(); }}
  }};
  D.addEventListener('click', P.__nrQFn, true);
}}
setTimeout(() => {{ const h = D.querySelector('.nr-hint.new'), box = D.querySelector('.st-key-nr_answer');
  // yalnızca cevap alanı kayar (sayfa tek ekran; scrollIntoView ana kabı da kaydırıyordu)
  if (h && box) box.scrollTo({{top: h.offsetTop - box.offsetTop - 12, behavior: 'smooth'}}); }}, 150);
</script></body>""", height=36)


def solve(req: dict, items: list[dict]) -> None:
    style.html(_FOCUS_CSS)
    ex = st.session_state.exam
    v = view(items)
    n = len(v)
    ex.setdefault("hints", {})
    ex.setdefault("started", time.time())
    cur = min(ex.get("cur", 0), n - 1)
    it, q = v[cur], v[cur]["q"]
    qid, answers = it["id"], ex["answers"]
    done = sum(_answered(answers.get(x["id"])) for x in v)
    # İlerleme çubuğu geçilen sorularla dolar: en ileri gidilen soru, geri dönünce çubuk küçülmez
    ex["far"] = far = max(ex.get("far", 0), cur)

    # Üst şerit: ilerleme, süre, çıkış
    top = st.columns([5, 1.2, 1.1], vertical_alignment="center")
    with top[0]:
        style.html(f'<div class="nr-qprog"><div class="lbl"><span><b>Soru {cur + 1}</b> / {n}</span>'
                   f'<span>{done} cevaplandı</span></div><div class="bar"><i style="width:{100 * far / n:.1f}%"></i>'
                   f'</div></div>')
    hs, level = hints(req, it), ex["hints"].get(qid, 0)
    with top[1]:
        _keys_and_scroll(ex["started"], f"{qid}:{level}" if ex.get("hint_flash") == qid else "")
    if top[2].button("Çık", icon=":material/close:", width="stretch", help="Cevapların saklanır; sonra kaldığın yerden devam edersin."):
        _sync_text(qid)
        ex["phase"] = "start"
        st.rerun()

    # Soru haritası en üstte (yeri hiç değişmez): numaraya tıklayıp atla (✓ = cevaplandı)
    key = f"nr_map_{cur}"
    st.pills("Sorular", list(range(n)), default=cur, key=key, label_visibility="collapsed", on_change=_jump,
             args=(key, qid), format_func=lambda i: f"{i + 1}{' ✓' if _answered(answers.get(v[i]['id'])) else ''}")

    # Soru kartı: sabit asgari yükseklik (kısa / uzun soruda düzen oynamaz); yeni soru ortadan büyüyerek gelir. Etiket
    # soruya göre değişir (div/section): tarayıcı kartı sıfırdan çizer, giriş animasyonu her soruda oynar. Üstte yalnızca
    # soru numarası: tip, zorluk ve konu sınav sırasında gösterilmez, sonuç ekranının analizinde ve gözden geçirme
    # kartlarında görünür Uzun soru: kartın boyu sınırlı, soru kartın içinde kayar (.nr-qbody); sığmıyorsa "Sorunun
    # tamamını gör" düğmesi çıkar, soru ekranın ortasında büyük açılır, herhangi bir yere tıklayınca ya da Esc'le kapanır
    # (tarayıcıda: _keys_and_scroll'daki betik; sunucuya istek yok)
    tag = "section" if cur % 2 else "div"
    style.html(f'<{tag} class="nr-focus" style="--c:{style.color(cur)[3]}"><div class="nr-qhead">'
               f'<span class="nr-qnum">SORU {cur + 1}</span></div><div class="nr-qbody"><div class="nr-q">'
               f'{C.q_html(q["question"])}</div>{C.figure_html(it)}</div>'
               f'<button type="button" class="nr-qmore">⤢ Sorunun tamamını gör</button>'
               f'<div class="nr-qclose">Kapatmak için herhangi bir yere tıkla ya da Esc</div></{tag}>')

    # Cevap alanı: soru tipi ne olursa olsun aynı yükseklik → gezinme düğmeleri yerinde kalır
    with st.container(key="nr_answer"):
        with st.container(key="nr_opts"):
            if q["type"] == "multiple_choice":
                for j, o in enumerate(q["options"]):
                    st.button(f":{LETTER_COLORS[j]}-background[**{C.LETTERS[j]}**]  {C.opt_md(o)}",
                              key=f"opt_{qid}_{j}", width="stretch",
                              type="primary" if answers.get(qid) == j else "secondary", on_click=_pick, args=(qid, j))
            elif q["type"] == "true_false":
                cc = st.columns(2)
                for col, (val, label) in zip(cc, (("true", "Doğru"), ("false", "Yanlış"))):
                    col.button(label, key=f"opt_{qid}_{val}", width="stretch", on_click=_pick, args=(qid, val),
                               type="primary" if answers.get(qid) == val else "secondary",
                               icon=":material/check:" if val == "true" else ":material/close:")
            else:
                st.text_input("Cevabın", key=f"sa_{qid}", value=answers.get(qid) or "", label_visibility="collapsed",
                              placeholder="Sonucu yaz ve Enter'a bas" if q.get("compute") else "Kısa cevabını yaz ve Enter'a bas",
                              on_change=_sync_text, args=(qid,))
                style.html('<div class="nr-sa-help">' + (
                    "Sayı ya da ifade yazabilirsin: <b>30240</b> ile <b>9!/(3!·2!)</b> aynı sayılır; <b>2^n</b>, "
                    "<b>C(n,2)</b>, <b>n(n-1)</b> gibi yazımlar da tanınır." if q.get("compute") or any(
                        ch.isdigit() for ch in str(q.get("answer", ""))) else
                    "Bir kelime ya da kısa bir ifade yeterli. Küçük yazım hataları ve ekler (ör. -dır) sorun değil.")
                    + "</div>")
        # Kademeli ipucu: yeni açılan parlayarak gelir ve ekran ona kayar
        for k in range(min(level, len(hs))):
            new = " new" if (k == level - 1 and ex.get("hint_flash") == qid) else ""
            style.html(f'<div class="nr-hint{new}"><div class="h">💡 {k + 1}. ipucu · {style.esc(hs[k][0])}</div>'
                       f'<div class="b">{hs[k][1]}</div></div>')

    # Gezinme: ekranın altına yapışık
    nav_box = st.container(key="nr_nav")
    nav = nav_box.columns([1.2, 1.3, 1.5], vertical_alignment="center")
    nav[0].button("Önceki", key="nav_prev", icon=":material/arrow_back:", width="stretch", disabled=cur == 0,
                  on_click=_go, args=(cur - 1, qid))
    if level < len(hs):
        nav[1].button(f"İpucu al ({level + 1}/{len(hs)})", key=f"hint_{qid}", icon=":material/lightbulb:",
                      width="stretch", on_click=_hint, args=(qid,))
    else:
        nav[1].button("İpuçları bitti", key=f"hint_{qid}", icon=":material/lightbulb:", width="stretch", disabled=True)
    if cur < n - 1:
        nav[2].button("Sonraki", key="nav_next", icon=":material/arrow_forward:", type="primary", width="stretch",
                      on_click=_go, args=(cur + 1, qid))
    # Ayrı anahtar: "Sonraki" ile aynı anahtardayken (nav_next) sondan bir önceki soruda Sonraki'ye basınca, son soruya
    # geçilen yeniden çizimde düğme hâlâ "basılmış" okunuyor ve sınav bitirilmeye çalışılıyordu
    elif nav[2].button("Sınavı bitir", key="nav_finish", icon=":material/flag:", type="primary", width="stretch"):
        _sync_text(qid)
        empty = sum(not _answered(answers.get(x["id"])) for x in v)
        if empty:
            _confirm_finish(empty, qid)
        else:
            _finish()
            st.rerun()

    with nav_box:
        style.html('<div class="nr-keys">Klavye: <span class="nr-kbd">A</span>–<span class="nr-kbd">D</span> şık · '
                   '<span class="nr-kbd">←</span> <span class="nr-kbd">→</span> soru · <span class="nr-kbd">H</span> ipucu</div>')


# ---------------------------------------------------------------- 3. sonuç

def _message(pct: int) -> tuple[str, str]:
    if pct >= 90:
        return "Harika bir sonuç!", "Konulara hâkimsin. Bir sonraki sınavda zorluğu artırmayı dene."
    if pct >= 70:
        return "İyi gidiyorsun.", "Birkaç noktayı tekrar edersen tam puana çok yakınsın."
    if pct >= 40:
        return "Temel oturuyor.", "Aşağıdaki konulara notlarından bir kez daha göz atıp yanlışlarını tekrar çöz."
    return "Tekrar zamanı.", "Konuları notlarından yeniden çalış; ipuçlarını kullanarak yanlışlarını tekrar çöz."


def restart(req: dict, items: list[dict], retry: list[str] | None) -> None:
    """Sınavı baştan (retry=None) ya da yalnızca verilen sorularla ikinci deneme olarak yeniden aç."""
    ex = st.session_state.exam
    for it in items:
        if retry is None or it["id"] in retry:
            st.session_state.pop(f"sa_{it['id']}", None)
    keep = {k: v for k, v in ex.get("answers", {}).items() if retry is not None and k not in retry}
    st.session_state.exam = {"id": ex["id"], "answers": keep, "submitted": False, "recorded": False, "retry": retry,
                             "overrides": [] if retry is None else ex.get("overrides", []), "phase": "start"}
    st.rerun()


def _paper_downloads(req: dict, items: list[dict]) -> None:
    """Beğenilen sınavı sınav kâğıdı ve cevap anahtarı olarak indir. Sınav Kâğıdı sayfasıyla aynı üretici (exampaper, A4
    iki sütun), aynı sorular aynı sırayla (ikinci denemede de bütün sınav). PDF tıklanınca üretilir
    (download_button'a fonksiyon verilir, ayrı iş parçacığında çalışır; on_click="ignore": sayfa yeniden çizilmez);
    her sonuç ekranında boşuna kâğıt dizilmez."""
    import datetime
    import io

    from src import exampaper as X
    docs = list(dict.fromkeys(data.short(it["doc"]) for it in items))
    meta = X.Meta(title=f"{len(items)} Soruluk Deneme Sınavı", course=" · ".join(docs[:3]),
                  date=datetime.date.today().strftime("%d.%m.%Y"), minutes=max(1, round(len(items) * 1.2)))
    exam = X.prepare(list(items), meta)
    slug = time.strftime("sinav_%Y%m%d_%H%M")
    row = st.columns([1.9, 1.9, 2.2], vertical_alignment="center")
    row[0].download_button("Sınav kâğıdı (PDF)", lambda: io.BytesIO(X.build_exam(exam, "a4_2", meta)[0]),
                           file_name=f"{slug}.pdf", mime="application/pdf", icon=":material/description:",
                           width="stretch", on_click="ignore", key="res_paper",
                           help="Bu sınavın soruları basılı sınav kâğıdı düzeninde (A4, iki sütun)")
    row[1].download_button("Cevap anahtarı (PDF)", lambda: io.BytesIO(X.build_key(exam, meta)),
                           file_name=f"{slug}_cevap_anahtari.pdf", mime="application/pdf", icon=":material/key:",
                           width="stretch", on_click="ignore", key="res_key",
                           help="Her sorunun cevabı, çözümü ve notundaki kaynak cümlesi")
    row[2].caption("Sınavı beğendiysen kâğıt olarak indir. Başlık ve düzen seçenekleri için Sınav Kâğıdı sayfası.")


def results(req: dict, items: list[dict]) -> None:
    ex = st.session_state.exam
    v = view(items)
    overrides = set(ex.get("overrides", []))
    graded = {it["id"]: grade(it, ex["answers"].get(it["id"])) for it in v}
    if not ex["recorded"]:  # madde analizi (ilk deneme; itirazlar ve ikinci denemeler istatistiği değiştirmez)
        R.record_attempt(req["id"], graded, retry=bool(ex.get("retry")),
                         answers={k: ex["answers"].get(k) for k in graded}, hints=ex.get("hints", {}), user=data.uid())
        ex["recorded"] = True
        data.item_stats.clear()
        guide.fresh()
        st.rerun()  # kenar çubuğundaki hatırlatma sayfadan önce çizildi: yeni kayıtla ("1 / 3 hazır") yeniden çizilsin
    ok = {k: g or k in overrides for k, g in graded.items()}
    empty = {it["id"] for it in v if not _answered(ex["answers"].get(it["id"]))}
    c = sum(ok.values())
    w = sum(1 for k, g in ok.items() if not g and k not in empty)
    e = len(empty - {k for k, g in ok.items() if g})
    head, sub = _message(round(100 * c / max(1, len(v))))
    used = sum(ex.get("hints", {}).get(it["id"], 0) for it in v)
    dur = (ex.get("finished") or time.time()) - (ex.get("started") or time.time())
    extra = " · ikinci deneme" if ex.get("retry") else ""
    extra += " · itirazla" if overrides & set(ok) else ""
    wrong = [k for k, g in ok.items() if not g]
    records = [{"status": "Doğru" if ok[it["id"]] else ("Boş" if it["id"] in empty else "Yanlış"),
                "diff": C.DIFF_TR.get(it["q"].get("difficulty")), "type": C.type_label(it["q"]),
                "topic": topic_of(req, it)} for it in v]
    style.html(C.summary_html(
        records, ("Doğru", "Yanlış", "Boş"), title=head, note=f"{sub}{extra}", hero_label="Başarı",
        hero_sub=f"{len(v)} sorunun {c} tanesi doğru" + (f" · {used} ipucu" if used else ""),
        extra_tile=("Süre", _fmt_time(dur)) if ex.get("started") else None))  # geçmiş sınavda süre saklı değil
    st.space("small")
    b = st.columns([1.9, 1.4, 1.2, 1.2], vertical_alignment="center")
    # Anahtarlar şart: üstteki özette de "Yeni sınav" var (aynı etiketli iki düğme Streamlit'te çakışıyordu)
    if wrong and b[0].button(f"Yanlışları tekrar çöz ({len(wrong)})", icon=":material/refresh:", type="primary",
                             width="stretch", key="res_retry"):
        restart(req, items, wrong)
    if wrong and b[1].button("Kartla çalış", icon=":material/style:", width="stretch", key="res_cards",
                             help="Yanlış ve boş soruların bilgi kartı olur (şıksız anlaşılanlar)"):
        st.session_state.cards_preset = wrong
        st.session_state.pop("cards", None)
        st.switch_page("ui/pages/cards.py")
    if b[2].button("Baştan çöz", icon=":material/replay:", width="stretch", key="res_restart"):
        restart(req, items, None)
    if b[3].button("Yeni sınav", icon=":material/add:", width="stretch", key="new_exam_bottom"):
        st.session_state.pop("exam", None)
        st.query_params.clear()
        st.rerun()
    _paper_downloads(req, items)
    st.space("small")
    if not ex.get("past"):  # biten sınavdan sonra planın sıradaki işi; geçmişe bakarken gösterilmez
        guide.strip("exam_next")
        st.space("small")

    # Gözden geçirme
    st.markdown("#### Soruları gözden geçir")
    show = st.segmented_control("Göster", ["Yanlış ve boşlar", "Tümü", "Doğrular"],
                                default="Yanlış ve boşlar" if wrong else "Tümü", label_visibility="collapsed")
    st.space("small")
    for i, it in enumerate(v, 1):
        good = ok[it["id"]]
        if (show == "Yanlış ve boşlar" and good) or (show == "Doğrular" and not good):
            continue
        ans = ex["answers"].get(it["id"])
        style.html(C.question_card(it, i, reveal=True, chosen=ans, verdict=False, topic=topic_of(req, it)))
        row = st.columns([1.2, 1.5, 1.3, 1.7, 2], vertical_alignment="center")
        label = ("İtirazla doğru" if it["id"] in overrides and not graded[it["id"]] else "Doğru") if good else \
            ("Boş" if it["id"] in empty else "Yanlış")
        row[0].badge(label, icon=":material/check:" if good else ":material/close:",
                     color="green" if good else ("gray" if it["id"] in empty else "red"))
        for k, (doc, srcs) in enumerate(data.by_note(it)):  # iki notu birlikte isteyen soruda her not için bir düğme
            pages = reader.pages_label([p for _, p in srcs if p])
            name = f"{k + 1}. notu aç" if it.get("docs") else "Kaynağı aç"
            if row[1].button(f"{name}{f' · {pages}' if pages else ''}", icon=":material/menu_book:",
                             key=f"src_{it['id']}" + (f"_{k}" if k else ""), type="tertiary",
                             help="Notundaki kanıt sayfaları tam ekranda, kanıt cümleleri sarıyla işaretli"):
                reader.open_source(it, "exam", doc)
                st.rerun()
        with row[2].popover("Hatalı bildir", icon=":material/flag:"):
            note = st.text_input("Ne yanlış?", key=f"rep_{it['id']}", placeholder="ör. iki şık da doğru")
            if st.button("Gönder", key=f"repb_{it['id']}", type="primary"):
                R.report(it["id"], note, req["id"], user=data.uid())
                data.reports.clear()
                st.toast("Bildirildi. Soru incelenene kadar sınavlara konmayacak.", icon=":material/flag:")
        if not good and helpme.can(it) and row[3].button("Bunu anlamadım", icon=":material/lightbulb:", key=f"xp_{it['id']}", type="tertiary",
                                                         help="Notundaki sayfaya dayanan kısa anlatım ve benzer bir soru"):
            helpme.show(it, ans, {x["id"] for x in v})
        # Kısa cevap otomatik karşılaştırılır ve yanılabilir: öğrenci itiraz eder, soru öğretmen incelemesine düşer
        if it["q"]["type"] == "short_answer" and not graded[it["id"]] and it["id"] not in overrides and _answered(ans):
            with row[3].popover("Cevabım doğruydu", icon=":material/gavel:"):
                st.caption(f"Senin cevabın: “{ans}” · Beklenen: “{pretty_math(it['q']['answer'])}”. İtirazın puanına "
                           "yansır ve soru öğretmen incelemesine gönderilir.")
                why = st.text_input("Neden doğru? (isteğe bağlı)", key=f"obj_{it['id']}")
                if st.button("İtiraz et", key=f"objb_{it['id']}", type="primary"):
                    R.report(it["id"], f"Kısa cevap itirazı: öğrenci '{ans}' yazdı, beklenen "
                                       f"'{it['q']['answer']}'. {why}".strip(), req["id"], user=data.uid())
                    ex["overrides"] = sorted(overrides | {it["id"]})
                    data.reports.clear()
                    st.rerun()
        hn = ex.get("hints", {}).get(it["id"], 0)
        if hn:
            row[4].caption(f"💡 {hn} ipucu")
        st.space("small")
