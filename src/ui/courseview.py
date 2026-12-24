"""Derslerim ekranı (Streamlit özel bileşeni, CCv2; sayfa src/ui/pages/courses.py, veri src/courses.py).

Üç görünüm aynı bileşende, geçişler tarayıcıda anında: liste: her ders etiketli bir okul defteri; telin her halkası
  bir hafta (rengi durumu), ayraç sınava kalan gün. ders: dersin kapak renginde "dönem yolu": haftalar halka (dolusu
  başarı), sınavlar bayrak. Haftaya basınca yalnızca o hafta, köşesindeki + / ✓ ile seçime ekle / çıkar, bayrağa
  basınca sınavın haftaları seçilir. Altta iki sekme: Konular (zayıf önce, süzgeçli) ve Gelişim (sınav çizgisi, kart
  çubukları, çalışma günlüğü); ikisi de seçime uyar. düzenle: ders adı, hafta sayısı, sınavlar ve notların haftası;
  solda canlı kapak. Hepsi tarayıcıda taslak: "Kaydet"e kadar hiçbir şey yazılmaz. Kural: yan yana duran iki bölüm
  aynı boyda, kutu yerine boşluk, cümle yerine biçim.

Hazırlık: "Sınav hazırla", "Eksiklerime çalış", "Kart çalış" ya da bir konu sekmelerin yerine seçim ekranını açar;
yol yukarıda kaldığı için haftalar değiştirilebilir. Solda canlı önizleme: sınavda cevap kâğıdı (hangi soru hangi
haftadan), kartta yelpaze.

Tetik (setTriggerValue "act", JSON): {"do": "start", "kind": "exam" | "weak" | "cards", "course", "weeks": [...], "doc", "title",
"level", "n", "spread", "unseen"}, {"do": "demo", "on"}, {"do": "read", "doc", "page"}, {"do": "save", "id", "name", "weeks", "notes", "exams"}, {"do": "delete", "id"},
{"do": "upload"}. Her tetikte "k" (sayaç) var: aynı eylem iki kez üst üste de iletilir.
"""

from __future__ import annotations

from src.ui import kit
from src.ui.shelf import Component

# Haftanın durumu: (renk, ad). Renk hiçbir yerde tek başına değil: yanında yüzde, ad ya da ipucu var.
STATE = {"hazır": ("#2E8B57", "Hazır"), "denenmedi": ("#7591C0", "Sınavla denenmedi"), "iyi": ("#2E8B57", "İyi"), "orta": ("#D99A1E", "Orta"), "zayıf": ("#C4452B", "Zayıf"),
         "az veri": ("#7591C0", "Az veri"), "başlanmadı": ("#CFC7B6", "Başlanmadı"), "soru yok": ("#E3DCCD", "Soru yok"),
         "not yok": ("transparent", "Not yok")}

# Defter kapakları: (açık, koyu). Ders kapağını sırasından alır; ders sayfası aynı kapağın renginde ve deseninde.
COVERS = [("#2A6275", "#173C4B"), ("#B5523A", "#7E2F20"), ("#37704F", "#1D4230"), ("#7A4263", "#4A2340"),
          ("#A87A1C", "#6E4C0C"), ("#3A4C80", "#1F2B52")]

_CSS = """
:host { display: block; }
.cv { position: relative; container-type: inline-size; color: #1E2433; font-family: 'Instrument Sans', sans-serif;
  --ink: #1E2433; --sub: #5B6070; --mute: #7D8290; --line: #E7E0D1; --soft: #F1ECE2; --panel: #FFFDF8; --navy: #1F3A5F; }
.panel { background: var(--panel); border-radius: 26px; box-shadow: 0 24px 46px -38px rgba(30, 36, 51, .55); }
.top { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 18px; margin-bottom: 18px; }
.top h1 { font: 600 2.3rem/1.1 'Fraunces', serif; letter-spacing: -.01em; }
.top p { color: var(--sub); font-size: .92rem; margin-top: 5px; }
.seg { display: inline-flex; gap: 3px; padding: 4px; border-radius: 12px; background: #ECE6DA; }
.seg button { white-space: nowrap; height: 30px; padding: 0 13px; border-radius: 9px; font-size: .8rem; font-weight: 600; color: var(--sub); }
.seg button.on { background: #FFFFFF; color: var(--ink); box-shadow: 0 1px 3px rgba(30, 36, 51, .12); }

.dot { width: 9px; height: 9px; border-radius: 50%; background: var(--c); flex: none; }

/* ---- defterler (liste) ---- */
.lt { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin: 4px 0 30px; min-height: 44px; }
.lt h1 { font: 600 2.6rem/1.05 'Fraunces', serif; letter-spacing: -.025em; }
.shelf { display: grid; grid-template-columns: repeat(auto-fill, minmax(232px, 1fr)); gap: 40px 38px; max-width: 1140px; }
.nb { position: relative; display: block; width: 100%; max-width: 262px; aspect-ratio: 25 / 33; margin-left: 9px; perspective: 1100px; }
.nb .pg1, .nb .pg2 { position: absolute; inset: 5px -6px -6px 8px; border-radius: 6px 16px 16px 6px; background: #EFE8D9; box-shadow: 0 1px 0 #DDD3BF, 0 26px 34px -24px rgba(30, 36, 51, .55); }
.nb .pg2 { inset: 3px -3px -3px 6px; background: #FBF7EE; box-shadow: 0 1px 0 #E2D9C7; }
.cover { position: absolute; inset: 0; border-radius: 7px 18px 18px 7px; overflow: hidden; color: #FFFDF8; background: linear-gradient(150deg, var(--a), var(--b));
  transform-origin: 0 50%; transition: transform .5s cubic-bezier(.2, .8, .2, 1), box-shadow .5s; }
.cover::after { content: ""; position: absolute; inset: 0; background: linear-gradient(90deg, rgba(0, 0, 0, .26) 0, rgba(0, 0, 0, .1) 26px, rgba(255, 255, 255, .13) 28px, transparent 34px); pointer-events: none; }
.motif { position: absolute; inset: 0; width: 100%; height: 100%; fill: none; stroke: #FFFFFF; stroke-width: 1.3; opacity: .17; }
button.nb:hover .cover, button.nb:focus-visible .cover { transform: rotateY(-17deg); box-shadow: 22px 14px 30px -18px rgba(30, 36, 51, .5); }
.wire { position: absolute; left: -9px; top: 15px; bottom: 15px; z-index: 3; display: flex; flex-direction: column; justify-content: space-between; }
.wire i { display: flex; align-items: center; justify-content: flex-end; width: 28px; height: 11px; position: relative; }
.wire i::before { content: ""; position: absolute; left: 0; right: 7px; top: 3px; height: 5px; border-radius: 5px; background: linear-gradient(#F7F3EA, #A9A390 60%, #D8D1C0); box-shadow: 0 1px 1px rgba(0, 0, 0, .25); }
.wire i::after { content: ""; position: relative; width: 11px; height: 11px; border-radius: 50%; background: var(--c); box-shadow: 0 0 0 2px #FFFDF8; }
.wire i.no::after { background: rgba(20, 24, 36, .5); box-shadow: 0 0 0 1.5px rgba(255, 255, 255, .35); }
.plate { position: absolute; left: 44px; right: 22px; top: 27%; padding: 17px 14px 15px; text-align: center; background: #FFFDF8; color: var(--ink); border-radius: 4px; box-shadow: 0 6px 14px -8px rgba(0, 0, 0, .55); z-index: 1; }
.plate::before { content: ""; position: absolute; inset: 5px; border: 1px solid var(--a); opacity: .45; border-radius: 2px; }
.plate b { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; font: 600 1.22rem/1.18 'Fraunces', serif; letter-spacing: -.01em; overflow-wrap: anywhere; }
.plate small { display: block; margin-top: 6px; font-size: .78rem; color: var(--sub); }
.tag { position: absolute; right: 22px; top: -7px; z-index: 4; width: 52px; padding: 13px 0 20px; text-align: center; color: #3A2B05; background: #F4C84B; clip-path: polygon(0 0, 100% 0, 100% 100%, 50% 84%, 0 100%); }
.tag b { display: block; font: 650 1.4rem/1 'Fraunces', serif; } .tag small { font-size: .68rem; font-weight: 600; }
.arc { position: absolute; left: 44px; right: 22px; bottom: 20px; z-index: 1; display: flex; align-items: center; justify-content: center; gap: 10px; }
.arc svg { width: 58px; height: 58px; } .arc text { font: 650 13px 'Instrument Sans', sans-serif; fill: #FFFDF8; }
.nb.new .ghost { position: absolute; inset: 0; border-radius: 7px 18px 18px 7px; border: 2px dashed #CDC3AF; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; color: var(--sub); transition: border-color .2s, background .2s; }
.nb.new:hover .ghost { border-color: var(--navy); background: rgba(255, 253, 248, .7); color: var(--ink); }
.nb.new .p { width: 54px; height: 54px; border-radius: 50%; display: grid; place-items: center; background: var(--navy); color: #FFFFFF; transition: transform .3s; } .nb.new:hover .p { transform: rotate(90deg); }
.nb.new .p svg { width: 22px; height: 22px; } .nb.new b { font: 600 1.1rem/1.2 'Fraunces', serif; } .nb.new small { font-size: .8rem; }
.leg { display: flex; flex-wrap: wrap; gap: 6px 18px; margin: 44px 2px 0; font-size: .78rem; color: var(--sub); }
.leg span { display: inline-flex; align-items: center; gap: 7px; } .leg i { width: 9px; height: 9px; border-radius: 50%; background: var(--c); flex: none; display: inline-block; }
.enter .nb { animation: rise .6s cubic-bezier(.2, .8, .2, 1) both; animation-delay: calc(var(--k) * 60ms); }
@keyframes rise { from { opacity: 0; transform: translateY(22px); } }

/* ---- ders: dönem yolu ---- */
.hero { position: relative; border-radius: 30px; color: #FFFDF8; background: linear-gradient(135deg, var(--a), var(--b)); overflow: hidden; }
.hero .motif { opacity: .1; }
.hh { position: relative; z-index: 2; display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; padding: 24px 32px 0; }
.hh h1 { font: 600 2.7rem/1.05 'Fraunces', serif; letter-spacing: -.025em; margin-top: 8px; } .hh .pc { margin-top: 9px; font-size: .98rem; color: rgba(255, 253, 248, .86); }
.hh .back { color: rgba(255, 253, 248, .75); margin: 0; } .hh .back:hover { color: #FFFFFF; }
.hh .r { display: flex; gap: 8px; }
.road { position: relative; height: 270px; z-index: 1; } .hero .scroll { overflow-x: auto; overflow-y: hidden; scrollbar-width: none; }
.road svg.way { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
.nd { position: absolute; width: 52px; height: 52px; margin: -26px 0 0 -26px; }
.nd .c { width: 52px; height: 52px; border-radius: 50%; display: grid; place-items: center; position: relative; background: var(--b); color: #FFFDF8; transition: transform .25s cubic-bezier(.3, 1.5, .5, 1), background .2s; }
.nd .c svg { position: absolute; inset: 0; transform: rotate(-90deg); } .nd .c b { font: 600 1.12rem/1 'Fraunces', serif; position: relative; }
.nd .c:hover { transform: scale(1.1); } .nd.on .c { background: #FFFDF8; color: var(--ink); box-shadow: 0 0 0 5px rgba(255, 253, 248, .2), 0 10px 20px -8px rgba(0, 0, 0, .5); }
.nd .p { position: absolute; left: 50%; top: 59px; transform: translateX(-50%); font-size: .8rem; font-weight: 600; color: rgba(255, 253, 248, .9); white-space: nowrap; }
.nd .ad { position: absolute; right: -7px; top: -7px; width: 23px; height: 23px; border-radius: 50%; display: grid; place-items: center; background: #FFFDF8; color: var(--b); box-shadow: 0 2px 6px rgba(0, 0, 0, .3); opacity: 0; transition: opacity .15s; }
.nd .ad svg { width: 12px; height: 12px; stroke-width: 3; } .nd:hover .ad, .nd .ad:focus-visible, .nd.on .ad { opacity: 1; } .nd.on .ad { background: #F4C84B; color: #3A2B05; }
.nn { position: absolute; width: 12px; height: 12px; margin: -6px 0 0 -6px; border-radius: 50%; background: var(--b); box-shadow: 0 0 0 2px rgba(255, 253, 248, .4); }
.fl { position: absolute; width: 0; } .fl::before { content: ""; position: absolute; left: -1px; top: 0; bottom: 0; width: 2.5px; border-radius: 2px; background: #FFFDF8; }
.fl button { position: absolute; left: 1px; top: 0; padding: 8px 26px 9px 12px; white-space: nowrap; color: #FFFDF8; background: rgba(255, 253, 248, .22); clip-path: polygon(0 0, 100% 0, calc(100% - 13px) 50%, 100% 100%, 0 100%); transition: background .15s; }
.fl.lf button { left: auto; right: 1px; padding: 8px 12px 9px 26px; clip-path: polygon(0 0, 100% 0, 100% 100%, 0 100%, 13px 50%); }
.fl button:hover { background: rgba(255, 253, 248, .36); } .fl.on button { background: #F4C84B; color: #3A2B05; }
.fl b { display: block; font-size: .92rem; font-weight: 650; line-height: 1.2; } .fl small { font-size: .77rem; }
.enter .way .ln { stroke-dasharray: 1; animation: draw 1.1s ease-out both; }
.enter .nd, .enter .fl { animation: pop .45s cubic-bezier(.2, .9, .3, 1.2) both; animation-delay: calc(var(--k) * 45ms); } @keyframes pop { from { opacity: 0; transform: translateY(12px); } }
.dock { position: relative; z-index: 6; display: flex; align-items: center; gap: 8px; width: fit-content; max-width: 100%; margin: -34px auto 0; padding: 9px 9px 9px 26px; border-radius: 999px; background: #FFFDF8; box-shadow: 0 20px 40px -20px rgba(30, 36, 51, .55), 0 2px 6px rgba(30, 36, 51, .08); }
.dock .tx { margin-right: 20px; font-size: .92rem; white-space: nowrap; } .dock .tx b { font-weight: 650; } .dock .tx span { color: var(--sub); }
.dock .btn { height: 46px; border-radius: 999px; padding: 0 20px; border-color: transparent; background: #F1ECE2; } .dock .btn:hover { background: #E7E0D1; }
.dock .btn.pri { background: #F4C84B; color: #3A2B05; } .dock .btn.pri:hover { background: #FFD766; }
.lnote { margin: 18px auto 0; text-align: center; font-size: .86rem; color: var(--sub); } .lnote button { font-weight: 650; color: var(--navy); text-decoration: underline; text-underline-offset: 3px; }

.pop { position: relative; } .pop .m { position: absolute; right: 0; top: 46px; z-index: 8; width: 320px; max-height: 320px; overflow-y: auto; padding: 8px; border-radius: 18px; background: #FFFFFF; box-shadow: 0 24px 50px -20px rgba(30, 36, 51, .5), 0 0 0 1px rgba(30, 36, 51, .06); }
.pop .m button { display: flex; align-items: center; gap: 11px; width: 100%; padding: 10px 12px; border-radius: 12px; font-size: .88rem; } .pop .m button:hover { background: var(--soft); }
.pop .m span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .pop .m small { color: var(--mute); }


/* ---- hazırlık: solda canlı önizleme (cevap kâğıdı / kart yelpazesi), sağda seçimler ---- */
.dock .btn.at { background: #F4C84B; color: #3A2B05; }
.ph2 { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin: 36px 6px 22px; scroll-margin-top: 80px; } .ph2 h2 { font: 600 1.9rem/1.15 'Fraunces', serif; letter-spacing: -.02em; }
.ph2 .x { width: 42px; height: 42px; border-radius: 50%; background: #ECE6DA; color: var(--ink); } .ph2 .x:hover { background: #E1D9C9; color: var(--ink); }
.fanw { display: flex; flex-direction: column; align-items: center; justify-content: space-between; gap: 20px; } .fan { position: relative; flex: 1; width: 100%; min-height: 400px; } .prep.k { min-height: 460px; }
.fan > span { position: absolute; left: 50%; top: 50%; width: 218px; height: 306px; margin: -178px 0 0 -109px; border-radius: 20px; overflow: hidden; background: linear-gradient(150deg, var(--a), var(--b)); box-shadow: 0 0 0 3px #FFFDF8, 0 20px 30px -18px rgba(30, 36, 51, .55); transform-origin: 50% 118%; transform: rotate(var(--r)); }
.enter2 .fan > span { animation: fan .5s cubic-bezier(.2, .9, .3, 1.1) both; } @keyframes fan { from { transform: rotate(0); } }
.fan .f { display: flex; flex-direction: column; align-items: center; justify-content: center; background: #FFFDF8; color: var(--ink); box-shadow: 0 0 0 1px #E7E0D1, 0 24px 34px -18px rgba(30, 36, 51, .6); } .fan .f::before { content: ""; position: absolute; inset: 11px; border: 1.6px solid var(--a); opacity: .4; border-radius: 12px; }
.fan .f b { font: 600 5.4rem/1 'Fraunces', serif; letter-spacing: -.04em; } .fan .f small { font-size: 1rem; color: var(--sub); margin-top: 4px; }
.pil { display: flex; align-items: flex-end; gap: 6px; height: 150px; } .pil div { flex: 1; max-width: 46px; display: flex; flex-direction: column; justify-content: flex-end; height: 100%; gap: 2px; text-align: center; font-size: .8rem; color: var(--sub); outline: none; }
.pil u { background: var(--c); min-height: 3px; } .pil u:first-child { border-radius: 6px 6px 0 0; } .pil small { margin-top: 5px; font-weight: 600; color: var(--ink); font-size: .84rem; }
.sash { position: absolute; z-index: 2; right: -44px; bottom: 24px; width: 160px; padding: 5px 0; text-align: center; transform: rotate(-45deg); background: #F4C84B; color: #3A2B05; font-size: .78rem; font-weight: 650; }
.lt .btn { border-radius: 999px; }

/* ---- düzenle ---- */
.edw { display: grid; grid-template-columns: 232px minmax(0, 1fr); gap: 40px; align-items: start; } .edw > .nb { position: sticky; top: 20px; }
.ed { display: flex; flex-direction: column; gap: 14px; }
.ed .panel { padding: 22px 24px 24px; } .ed .panel > .h { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; min-height: 30px; }
.ed .h h2 { font: 650 1.05rem/1.2 'Fraunces', serif; } .ed .h div { display: flex; gap: 8px; align-items: center; }
input.f, select.f { height: 38px; border-radius: 10px; border: 1px solid #DDD5C5; background: #FFFFFF; padding: 0 11px; font: inherit; font-size: .88rem; color: var(--ink); min-width: 0; width: 100%; }
input.f:focus, select.f:focus { border-color: #7591C0; outline: none; box-shadow: 0 0 0 3px rgba(117, 145, 192, .2); }
label.l { display: block; font-size: .76rem; font-weight: 600; color: var(--sub); margin-bottom: 5px; }
.g1 { display: grid; grid-template-columns: minmax(0, 1fr) 150px; gap: 14px; }
.er { display: grid; grid-template-columns: minmax(0, 1fr) 170px 112px 16px 112px 34px; gap: 9px; align-items: center; padding: 5px 0; }
.er .dash { text-align: center; color: var(--mute); }
.x { width: 34px; height: 34px; border-radius: 9px; display: grid; place-items: center; color: var(--mute); } .x:hover { background: #FBE9E3; color: #A93A23; }
.nr { display: grid; grid-template-columns: 9px minmax(0, 1fr) 74px 136px 126px 34px; gap: 11px; align-items: center; padding: 6px 0; border-top: 1px solid #F0EADD; }
.nr:first-of-type { border-top: 0; } .nr .nm { font-size: .88rem; font-weight: 550; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.nr .pg { font-size: .77rem; color: var(--mute); text-align: right; } .nr select.none { border-color: #D99A1E; background: #FFFAEE; }
.pr { display: grid; grid-template-columns: minmax(0, 1fr) 136px 74px 12px 74px 34px; gap: 9px; align-items: center; padding: 3px 0 5px 20px; }
.pr .lab { text-align: right; font-size: .78rem; color: var(--sub); } .pr input { text-align: center; padding: 0 4px; }
.pick { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; max-height: 260px; overflow-y: auto; margin-top: 10px; scrollbar-width: thin; }
.pk { display: flex; align-items: center; gap: 9px; padding: 9px 11px; border-radius: 10px; background: var(--soft); font-size: .84rem; } .pk:hover { background: #E9E2D4; }
.pk span { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } .pk small { color: var(--mute); }
.err { padding: 11px 15px; border-radius: 12px; background: #FBE9E3; color: #8C2E1A; font-size: .88rem; font-weight: 550; }
.foot { position: sticky; bottom: 14px; z-index: 5; display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 14px; border-radius: 16px;
  background: #FFFFFF; border: 1px solid var(--line); box-shadow: 0 18px 36px -24px rgba(30, 36, 51, .7); } .foot div { display: flex; gap: 8px; align-items: center; }
.foot small { color: var(--mute); font-size: .8rem; margin-right: 6px; }

@container (max-width: 900px) {
  .prep { grid-template-columns: minmax(0, 1fr); gap: 34px; } .lvl .c { width: 60px; height: 60px; padding-bottom: 18px; }
  .dock { flex-wrap: wrap; justify-content: center; border-radius: 26px; padding: 12px; } .dock .tx { width: 100%; text-align: center; margin: 2px 0 4px; }
  .nr { grid-template-columns: 9px minmax(0, 1fr) 126px 34px; } .nr .pg { display: none; } .nr .sp { grid-column: 2 / 4; grid-row: 2; }
  .er { grid-template-columns: minmax(0, 1fr) 150px 34px; } .er .dash { display: none; }
  .pick { grid-template-columns: minmax(0, 1fr); } .edw { grid-template-columns: minmax(0, 1fr); } .edw > .nb { display: none; }
}
@container (max-width: 520px) { .sheet { padding: 20px 14px 18px 34px; } .sheet::before { left: 9px; width: 12px; } .slots { column-gap: 10px; } .sq { grid-template-columns: 40px 15px repeat(4, 17px); gap: 1px; } .sq .wk { font-size: .64rem; } .hh { flex-direction: column; padding: 22px 22px 0; } .hh h1 { font-size: 2.1rem; } .sq i { width: 17px; height: 17px; font-size: .55rem; } .sheet .sh { gap: 10px; } .nums { gap: 24px; } }
"""

_HTML = '<div class="cv" role="region" aria-label="Derslerim"></div>'

_JS = r"""
const dayText = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${d} ${MON[m - 1]}` + (y !== new Date().getFullYear() && Math.abs(leftDays(iso)) > 200 ? ` ${y}` : "") }
const leftDays = (iso) => { const [y, m, d] = iso.split("-").map(Number), t = new Date(); return Math.round((new Date(y, m - 1, d) - new Date(t.getFullYear(), t.getMonth(), t.getDate())) / 864e5) }
const leftText = (n) => n === 0 ? "bugün" : n === 1 ? "yarın" : n < 0 ? "geçti" : `${n} gün kaldı`
const nextExam = (c) => c.exams.filter((e) => e.date && leftDays(e.date) >= 0).sort((a, b) => leftDays(a.date) - leftDays(b.date))[0]
const sum = (ws) => ws.reduce((a, w) => ({ n: a.n + w.n, seen: a.seen + w.seen, known: a.known + w.known }), { n: 0, seen: 0, known: 0 })
const pct = (S, a) => a.seen >= S.min_seen ? Math.round(100 * a.known / a.seen) : null
const color = (S, st) => S.state[st][0]
const inExam = (c, e) => c.weeks.filter((w) => w.week >= e.from && w.week <= e.to && w.notes.length).map((w) => w.week)
const ranked = (c) => c.weeks.filter((w) => w.pct != null).sort((a, b) => a.pct - b.pct)
const course = (S) => S.courses.find((c) => c.id === S.open)

// ---------------------------------------------------------------- ortak
const cov = (S, c) => { const [a, b] = S.covers[c.cover]; return `--a:${a};--b:${b}` }
function weekText(S, c) {
  if (!S.picked.length) return "Hafta seç"
  if (S.picked.length > 1 && same(noted(c), S.picked)) return "Bütün haftalar"
  const has = noted(c), out = []
  let run = []
  has.forEach((w) => { if (S.picked.includes(w)) run.push(w); else { if (run.length) out.push(run); run = [] } })
  if (run.length) out.push(run)
  return out.map((r) => r.length > 2 ? `${r[0]}-${r[r.length - 1]}` : r.join(", ")).join(", ") + ". hafta"
}

// ---------------------------------------------------------------- liste: defterler
function notebook(S, c, k) {
  const e = nextExam(c), left = e ? leftDays(e.date) : null, p = c.way ? `${c.ready[0]} / ${c.ready[1]}` : null
  const wire = c.weeks.map((w) => `<i class="${w.notes.length ? "" : "no"}" style="--c:${color(S, w.show)}" title="${w.week}. hafta: ${esc(S.state[w.show][1])}${w.pct == null ? "" : `, %${w.pct}`}"></i>`).join("")
  return `<button class="nb" data-open="${esc(c.id)}" style="${cov(S, c)};--k:${k}" aria-label="${esc(c.name)}${p == null ? "" : `, ${p} hafta hazır`}${e ? `, ${esc(e.name)} ${leftText(left)}` : ""}">
    <span class="pg1"></span><span class="pg2"></span><span class="cover">${motif(c)}${c.demo ? '<span class="sash">örnek</span>' : ""}
      <span class="plate"><b>${esc(c.name)}</b><small>${c.notes.length ? `${c.notes.length} not` : "not eklenmemiş"}</small></span>
      ${p == null ? "" : `<span class="arc" title="${p} hafta hazır"><svg viewBox="0 0 58 58" fill="none"><circle cx="29" cy="29" r="25" stroke="rgba(255,253,248,.25)" stroke-width="5"/><circle cx="29" cy="29" r="25" stroke="#FFFDF8" stroke-width="5" stroke-linecap="round" stroke-dasharray="${rnd(157 * c.way / 100)} 157" transform="rotate(-90 29 29)"/><text x="29" y="34" text-anchor="middle">${p}</text></svg></span>`}
    </span><span class="wire">${wire}</span>${e ? `<span class="tag"><b class="num">${left === 0 ? "!" : left}</b><small>${left === 0 ? "bugün" : "gün"}</small></span>` : ""}</button>`
}
function listView(S) {
  const score = (c) => { const p = pct(S, sum(c.weeks)); return p == null ? 101 : p }
  const due = (c) => { const e = nextExam(c); return e ? leftDays(e.date) : 1e6 }
  const cs = [...S.courses].sort(S.sort === "weak" ? (a, b) => score(a) - score(b) : S.sort === "az" ? (a, b) => a.name.localeCompare(b.name, "tr") : (a, b) => due(a) - due(b) || a.name.localeCompare(b.name, "tr"))
  const sorts = cs.length > 3 ? `<div class="seg" role="group" aria-label="Sıralama">${[["due", "Sınavı yakın"], ["weak", "Zayıf"], ["az", "A-Z"]].map(([k, l]) => `<button class="${S.sort === k ? "on" : ""}" data-sort="${k}">${l}</button>`).join("")}</div>` : ""
  const sub = !cs.length ? "Notlarını haftalara yerleştir,<br>sınav tarihini yaz" : S.free.length ? `${S.free.length} notun derssiz` : ""
  const seen = ["hazır", "orta", "zayıf", "denenmedi", "başlanmadı"].filter((k) => cs.some((c) => c.weeks.some((w) => w.show === k)))
  return `<div class="lt"><h1>Derslerim</h1><span style="display:flex;gap:12px;align-items:center">${S.demo_off ? '<button class="btn" data-demo="1">Örnek dersi göster</button>' : ""}${sorts}</span></div><div class="shelf">${cs.map((c, k) => notebook(S, c, k)).join("")}
    <button class="nb new" data-new style="--k:${cs.length}"><span class="ghost"><span class="p">${I.plus}</span><b>Yeni ders</b>${sub ? `<small style="text-align:center">${sub}</small>` : ""}</span></button></div>
    ${seen.length ? `<div class="leg">${seen.map((k) => `<span><i style="--c:${color(S, k)}"></i>${S.state[k][1]}</span>`).join("")}</div>` : ""}`
}

// ---------------------------------------------------------------- ders: dönem yolu
function road(S, c) {
  const slots = c.weeks.map((w) => ({ w, at: w.week }))
  c.exams.forEach((e, k) => slots.push({ e, k, at: e.to + .5 + k / 100 }))
  slots.sort((a, b) => a.at - b.at)
  const n = slots.length, X = (i) => 26 + (i + .5) / n * 948, Y = (i) => 148 + 30 * Math.sin(i * 1.05 + .4)
  const pts = [[-20, Y(-1)], ...slots.map((_, i) => [X(i), Y(i)]), [1020, Y(n)]]
  const d = pts.map(([x, y], i) => { if (!i) return `M${x} ${rnd(y)}`; const [px, py] = pts[i - 1], m = rnd((px + x) / 2); return `C${m} ${rnd(py)} ${m} ${rnd(y)} ${rnd(x)} ${rnd(y)}` }).join("")
  const svg = `<svg class="way" viewBox="0 0 1000 270" preserveAspectRatio="none" aria-hidden="true"><path d="${d}L1020 274L-20 274Z" fill="#FFFFFF" opacity=".07"/><path d="M-20 214C160 150 300 236 480 196S800 160 1020 208L1020 274L-20 274Z" fill="#FFFFFF" opacity=".06"/>
    <path class="ln" d="${d}" pathLength="1" fill="none" stroke="#FFFDF8" stroke-opacity=".5" stroke-width="3" vector-effect="non-scaling-stroke"/></svg>`
  const els = slots.map((s, i) => {
    const pos = `left:${rnd(X(i) / 10)}%;top:${rnd(Y(i))}px;--k:${i}`
    if (s.e) { const e = s.e, l = e.date ? leftDays(e.date) : null, on = same(inExam(c, e), S.picked)
      return `<div class="fl${on ? " on" : ""}${i > n - 3 ? " lf" : ""}" style="left:${rnd(X(i) / 10)}%;top:14px;height:${rnd(Y(i) - 14)}px;--k:${i}"><button data-exam="${s.k}" aria-pressed="${on}" title="${e.from}-${e.to}. haftaları seç"><b>${esc(e.name)}</b><small>${l == null ? "tarih yok" : l < 0 ? `${dayText(e.date)} ✓` : l < 2 ? leftText(l) : `${l} gün`}</small></button></div>` }
    const w = s.w
    if (!w.notes.length) return `<i class="nn" style="${pos}" title="${w.week}. haftaya not eklenmemiş"></i>`
    const on = S.picked.includes(w.week), lab = `${w.week}. hafta, ${S.state[w.show][1]}${w.pct == null ? "" : `, %${w.pct}`}${w.blank ? `, ${w.blank} boş` : ""}`
    return `<div class="nd${on ? " on" : ""}" style="${pos}"><button class="c" data-week="${w.week}" aria-label="${lab}" title="${lab}">${ring(52, 5, (w.pct || 0) / 100, on ? "#E9E2D3" : "rgba(255,253,248,.28)", on ? color(S, w.show) : "#FFFDF8")}<b>${w.week}</b></button>
      <button class="ad" data-pick="${w.week}" aria-label="${on ? "Seçimden çıkar" : "Seçime ekle"}" title="${on ? "Seçimden çıkar" : "Seçime ekle"}">${on ? I.tick : I.plus}</button>${w.pct == null ? "" : `<span class="p num">%${w.pct}</span>`}</div>`
  }).join("")
  return `<div class="scroll"><div class="road" style="min-width:${n * 62}px">${svg}${els}</div></div>`
}
function topicsView(S, c) {
  const rank = { "zayıf": 0, "çalışılıyor": 1, "başlanmadı": 2, "öğrenildi": 3 }, name = { "zayıf": "Zayıf", "çalışılıyor": "Çalışılıyor", "başlanmadı": "Yeni", "öğrenildi": "Öğrenildi" }
  const all = c.weeks.filter((w) => S.picked.includes(w.week)).flatMap((w) => w.topics.filter((t) => t.title !== "Diğer").map((t) => ({ ...t, week: w.week })))
    .sort((a, b) => rank[a.status] - rank[b.status] || a.known / (a.seen || 1) - b.known / (b.seen || 1) || a.week - b.week)
  if (!all.length) return `<div class="none">${S.picked.length ? "Bu haftaların notunda henüz hazır soru yok." : "Yukarıdaki yoldan bir hafta ya da sınav seç."}</div>`
  const count = (k) => all.filter((t) => t.status === k).length, keys = Object.keys(rank).filter(count)
  const f = keys.includes(S.filter) ? S.filter : "", rows = f ? all.filter((t) => t.status === f) : all, cut = S.more ? rows : rows.slice(0, 12)
  return `<div class="chips" role="group" aria-label="Konuları süz"><button class="${f ? "" : "on"}" data-filter="">Hepsi <span class="num">${all.length}</span></button>${keys.map((k) => `<button class="${f === k ? "on" : ""}" data-filter="${k}"><i class="dt" style="--c:${S.status[k][0]}"></i>${name[k]} <span class="num">${count(k)}</span></button>`).join("")}</div>
    <div class="topics">${cut.map((t) => `<button class="tpc" data-topic="${esc(t.title)}" data-doc="${esc(t.doc)}" title="${t.seen ? `Gördüğün ${t.seen} sorudan ${t.known} doğru. ` : ""}Bu konudan sınav hazırla"><span class="o">${ring(48, 4.5, t.seen ? t.known / t.seen : 0, "#E6DECE", S.status[t.status][0])}${t.seen ? `<b class="num">${t.known}/${t.seen}</b>` : `<span style="color:#A49E8F;display:grid">${I.plus}</span>`}</span>
      <span style="min-width:0"><span class="n">${esc(t.title)}</span><small>${name[t.status]} · ${S.picked.length > 1 ? `${t.week}. hafta · ` : ""}${fmt(t.n)} soru${t.blank ? ` · ${t.blank} boş` : ""}</small></span><span class="go">${I.open}</span></button>`).join("")}</div>
    ${rows.length > cut.length ? `<div class="more"><button class="gb" style="background:#ECE6DA;color:var(--ink)" data-more>${rows.length - cut.length} konu daha</button></div>` : ""}`
}

// ---------------------------------------------------------------- ders: hazırlık (sınav ya da kart)
const LVI = { easy: 0, medium: 1, hard: 2 }
// Seçilen haftaların sınava girecek konuları; request.prepare'e giden küme ile aynı kural (courses.topic_groups)
function scope(S, c) {
  const P = S.prep, ws = c.weeks.filter((w) => P.title ? w.topics.some((t) => t.doc === P.doc && t.title === P.title) : S.picked.includes(w.week) && w.notes.length)
  return ws.map((w) => { let ts = w.topics.filter((t) => t.title !== "Diğer" && t.n && (!P.title || (t.doc === P.doc && t.title === P.title)))
    if (P.kind === "weak") { const bad = ts.filter((t) => t.status === "zayıf"); ts = bad.length ? bad : ts.filter((t) => t.status !== "öğrenildi") }
    return { w, ts, heavy: ["zayıf", "başlanmadı", "az veri"].includes(w.state) } }).filter((g) => g.ts.length)
}
// n soruyu haftalara sırayla dağıtır; ağırlıkta zayıf haftanın iki sırası var. room: haftanın verebileceği en çok sayı
function deal(gs, n, spread, room) {
  const turn = gs.flatMap((g, i) => spread && g.heavy ? [i, i] : [i]), out = gs.map(() => 0), cap = gs.map((g) => room ? room(g) : 1e9)
  for (let left = n, moved = true; left && moved;) { moved = false; for (const i of turn) if (left && out[i] < cap[i]) { out[i]++; left--; moved = true } }
  return out
}
function startButton(S, c, label, icon, off) {
  return `<button class="go1" data-start ${off || c.demo || S.busy ? "disabled" : ""}>${S.busy ? '<span class="busy"></span>Hazırlanıyor…' : c.demo ? "Örnek derste çalışma başlatılamaz" : `${icon}${label}`}</button>`
}
function examPrep(S, c) {
  const P = S.prep, gs = scope(S, c), share = deal(gs, P.n, P.spread && gs.length > 1), who = gs.flatMap((g, i) => Array(share[i]).fill(g.w.week))
  const ready = [0, 1, 2].map((i) => gs.reduce((a, g) => a + g.ts.reduce((b, t) => b + ((t.lv || [])[i] || 0), 0), 0)), all = ready[0] + ready[1] + ready[2]
  const need = P.level ? [0, 1, 2].map((i) => i === LVI[P.level] ? P.n : 0) : S.mix[P.n], lack = need.reduce((a, x, i) => a + Math.max(0, x - ready[i]), 0)
  const slots = Array.from({ length: 20 }, (_, i) => `<div class="sq${i < P.n && who.length ? i >= (S.drawn || 0) ? " nw" : "" : " off"}" style="--k:${i - (S.drawn || 0)}"><span class="wk">${who[i] && who[i] !== who[i - 1] ? `${who[i]}. hafta` : who[i] && i === 10 ? `${who[i]}. hafta` : ""}</span><span class="no num">${i + 1}</span><i>A</i><i>B</i><i>C</i><i>D</i></div>`).join("")
  S.drawn = who.length ? P.n : 0
  const lv = [["", "Karışık", all, [9, 15, 21], 3], ["easy", "Kolay", ready[0], [9, 15, 21], 1], ["medium", "Orta", ready[1], [9, 15, 21], 2], ["hard", "Zor", ready[2], [9, 15, 21], 3]]
  const what = P.title ? P.title : P.kind === "weak" ? `${gs.reduce((a, g) => a + g.ts.length, 0)} eksik konu` : weekText(S, c)
  const short = gs.length > P.n ? `${gs.length} hafta seçili; ${P.n} soru hepsine yetmez.` : ""
  const hint = !gs.length ? "Bu seçimde hazır konu yok. Yukarıdaki yoldan hafta ekle." : lack ? `${lack === P.n ? "Bu düzeyde hazır soru yok" : `${lack} hazır soru eksik`}. ${P.level ? (S.off ? lack === P.n ? "Başka bir düzey ya da hafta seç." : "Sınavı açınca hazır olanlarla başlayabilirsin." : "Sınavı açınca yeni soru yazılabilir; birkaç dakika sürer.") : "Yerlerine en yakın düzeyden soru konur" + (S.off ? "." : "; o da yetmezse yeni soru yazılabilir.")}` : short
  return `<div class="prep"><div class="sheet" role="img" aria-label="Önizleme: ${P.n} soru${gs.map((g, i) => share[i] ? `, ${g.w.week}. haftadan ${share[i]}` : "").join("")}"><div class="sh"${P.title ? ' style="grid-template-columns:minmax(0,.62fr) minmax(0,1.6fr) auto"' : ""}><div><small>Ders</small><b>${esc(c.name)}</b></div><div><small>${P.title ? "Konu" : "Kapsam"}</small><b title="${esc(what)}">${esc(what)}</b></div><div><small>Soru</small><b class="num">${P.n}</b></div></div><div class="slots">${slots}</div></div>
    <div class="opts"><div><h3>Zorluk</h3><div class="lvl" role="group">${lv.map(([v, l, k, hs, on], i) => `<button class="${P.level === v ? "on" : ""}" data-set="level" data-v="${v}" aria-pressed="${P.level === v}"><span class="c">${i ? bars(hs, on) : bars([13, 21, 9])}</span>${l}<small class="num">${fmt(k)} hazır</small></button>`).join("")}</div></div>
      ${numbers(P, S.sizes)}
      ${gs.some((g) => g.heavy) && gs.some((g) => !g.heavy) ? `<div><h3>Dağılım</h3><div class="spr" role="group">${[["", "Haftalara eşit", [13, 13, 13, 13]], ["1", "Zayıf haftalara ağırlık", [8, 17, 8, 17]]].map(([v, l, hs]) => `<button class="${!!P.spread === !!v ? "on" : ""}" data-set="spread" data-v="${v}" aria-pressed="${!!P.spread === !!v}"><span>${bars(hs)}</span>${l}</button>`).join("")}</div></div>` : ""}
      <button class="sw" role="switch" aria-checked="${!!P.unseen}" data-set="unseen" data-v="${P.unseen ? "" : "1"}"><i></i>Yalnızca görmediğim sorular</button>
      <div>${hint ? `<p class="hint" style="margin-bottom:14px">${hint}</p>` : ""}${startButton(S, c, "Sınavı hazırla", I.quiz, !gs.length)}</div></div></div>`
}
const PILE = [["due", "#D99A1E", "tekrar zamanı"], ["new", "#1F3A5F", "yeni"], ["later", "#CFC7B6", "sırası gelmedi"]]
function cardPrep(S, c) {
  const P = S.prep, ws = c.weeks.filter((w) => S.picked.includes(w.week) && w.notes.length), cnt = (w) => (P.write ? w.typed : w.cards) || [0, 0, 0]
  const tot = [0, 1, 2].map((i) => ws.reduce((a, w) => a + cnt(w)[i], 0)), max = Math.max(1, ...ws.map((w) => cnt(w)[0] + cnt(w)[1] + cnt(w)[2]))
  const got = deal(ws.map((w) => ({ w })), P.n, false, (g) => { const [a, b, l] = cnt(g.w); return a + b || l }).reduce((a, x) => a + x, 0), side = P.n / 10 + 1
  const fan = Array.from({ length: 2 * side }, (_, i) => `<span style="--r:${rnd((i < side ? -1 : 1) * (side - (i < side ? i : i - side)) * 8.5)}deg;z-index:${i < side ? i : i - side}">${motif(c)}</span>`).join("")
  return `<div class="prep k"><div class="fanw${S.fan === P.n ? "" : " enter2"}"><div class="fan" role="img" aria-label="${got} kart">${fan}<span class="f" style="--r:0deg;z-index:9"><b class="num">${got}</b><small>kart</small></span></div></div>
    <div class="opts">${numbers(P, S.decks)}
      <div><h3>Nasıl cevaplayacaksın?</h3><div class="spr" role="group">${[["", "Kartı çevir", I.cards], ["1", "Yazarak", I.edit]].map(([v, l, ic]) => `<button class="${!!P.write === !!v ? "on" : ""}" data-set="write" data-v="${v}" aria-pressed="${!!P.write === !!v}">${ic}${l}</button>`).join("")}</div>${P.write ? '<p class="hint" style="margin-top:10px">Cevabı sayı ya da terim olan kartlar gelir.</p>' : ""}</div>
      <div><h3>Haftalarında bekleyen kartlar</h3><div class="pil">${ws.map((w) => `<div tabindex="0" data-small data-tip="${S.tips.push(`<b>${w.week}. hafta</b><br>${PILE.map(([, , l], i) => cnt(w)[i] ? `${cnt(w)[i]} ${l}` : "").filter(Boolean).join("<br>") || (P.write ? "yazılabilen kart yok" : "karta uygun soru yok")}`) - 1}">${PILE.map(([, col], i) => cnt(w)[i] ? `<u style="--c:${col};height:${rnd(118 * cnt(w)[i] / max)}px"></u>` : "").join("")}<small class="num">${w.week}</small></div>`).join("")}</div>
        <div class="sl" style="margin-bottom:0">${PILE.map(([, col, l], i) => `<span><i class="dt" style="--c:${col}"></i><b class="num">${fmt(tot[i])}</b> ${l}</span>`).join("")}</div></div>
      <div>${got && got < P.n ? `<p class="hint" style="margin-bottom:14px">Bu haftalarda ${got} kart var.</p>` : ""}${startButton(S, c, "Kartlara başla", I.cards, !got)}</div></div></div>`
}
function prepView(S, c) {
  const P = S.prep, title = P.kind === "cards" ? "Kart çalış" : P.kind === "weak" ? "Eksiklerine çalış" : P.title ? "Konudan sınav" : "Sınav hazırla"
  const html = `<div class="ph2"><h2>${title}</h2><button class="x" data-close aria-label="Kapat" title="Kapat">${I.x}</button></div>${P.kind === "cards" ? cardPrep(S, c) : examPrep(S, c)}`
  S.fan = P.kind === "cards" ? P.n : 0
  return html
}
function openPrep(S, kind, topic) {
  S.prep = { level: "", spread: false, unseen: false, write: false, ...(S.prep || {}), kind, doc: null, title: null, ...(topic || {}), n: kind === "cards" ? 20 : 10 }
  S.drawn = S.fan = 0; S.busy = false
}

function courseView(S, width) {
  const c = course(S), ws = c.weeks.filter((w) => S.picked.includes(w.week)), a = sum(ws), off = ws.length ? "" : "disabled", all = noted(c)
  S.tips = []
  const at = (k) => S.prep && S.prep.kind === k ? " at" : ""
  const notes = ws.flatMap((w) => w.notes.map((n) => ({ ...n, week: w.week })))
  const menu = notes.length === 1 ? `<button class="btn" style="border-radius:999px" data-read="${esc(notes[0].doc)}" data-page="${notes[0].from || 1}">${I.doc}Notu aç</button>` : notes.length ? `<div class="pop"><button class="btn" style="border-radius:999px" data-notes aria-expanded="${!!S.notesOpen}">${I.doc}Notlar (${notes.length})</button>${S.notesOpen ? `<div class="m">${notes.map((n) => `<button data-read="${esc(n.doc)}" data-page="${n.from || 1}"><i class="dt" style="--c:${S.notes[n.doc].color}"></i><span>${esc(S.notes[n.doc].name)}</span><small>${n.from ? `s. ${n.from}-${n.to}` : `${n.week}. hafta`}</small></button>`).join("")}</div>` : ""}</div>` : ""
  return `<div style="${cov(S, c)}"><div class="hero">${motif(c)}<div class="hh"><div><button class="back" data-home>${I.back}Derslerim</button><h1>${esc(c.name)}</h1>${c.line ? `<p class="pc">${esc(c.line)}</p>` : ""}</div>
      <div class="r">${all.length > 1 && !same(all, S.picked) ? '<button class="gb" data-exam="all">Bütün haftalar</button>' : ""}${c.demo ? `<button class="gb" data-demo="0">${I.x}Örneği kaldır</button>` : `<button class="gb" data-edit>${I.edit}Düzenle</button>`}</div></div>${road(S, c)}</div>
    <div class="dock"><span class="tx"><b>${weekText(S, c)}</b>${ws.length ? ` <span class="num">${fmt(a.n)} soru</span>` : ""}</span><button class="btn${at("weak")}" data-go="weak" ${off}>${I.target}Eksiklerime çalış</button><button class="btn${at("cards")}" data-go="cards" ${off}>${I.cards}Kart çalış</button><button class="btn${S.prep ? at("exam") : " pri"}" data-go="exam" ${off}>${I.quiz}Sınav hazırla</button></div>
    ${c.loose.length ? `<p class="lnote">${c.loose.length} notun haftası belli değil. <button data-edit>Yerleştir</button></p>` : ""}
    ${S.prep ? prepView(S, c) : `<div class="tabs"><div class="t" role="tablist">${[["topics", "Konular"], ["growth", "Gelişim"]].map(([k, l]) => `<button role="tab" aria-selected="${S.tab === k}" class="${S.tab === k ? "on" : ""}" data-tab="${k}">${l}</button>`).join("")}</div>${menu}</div>
    ${S.tab === "growth" ? growthView(S, c, width) : topicsView(S, c)}`}<div class="tip" role="status"></div></div>`
}

// ---------------------------------------------------------------- düzenle
function draftOf(S, c) {
  if (c) return { id: c.id, name: c.name, weeks: c.weeks.length, notes: c.notes.map((n) => ({ doc: n.doc, parts: n.parts.map((p) => ({ ...p })) })), exams: c.exams.map(({ name, date, from, to }) => ({ name, date: date || "", from, to })), adding: false, q: "" }
  return { id: null, name: "", weeks: 14, notes: [], exams: [{ name: "Vize", date: "", from: 1, to: 7 }, { name: "Final", date: "", from: 8, to: 14 }], adding: true, q: "" }
}
const weekOpts = (n, v, none) => (none ? `<option value=""${v ? "" : " selected"}>Hafta seç</option>` : "") + Array.from({ length: n }, (_, i) => `<option value="${i + 1}"${v === i + 1 ? " selected" : ""}>${i + 1}. hafta</option>`).join("")
function noteRow(S, D, n) {
  const m = S.notes[n.doc], k = esc(n.doc), many = n.parts.length > 1 || (n.parts[0] && n.parts[0].from != null)
  const parts = many ? n.parts.map((p, i) => `<div class="pr"><span class="lab">${i ? "" : "Hangi sayfalar hangi haftada?"}</span><select class="f" data-n="${k}" data-i="${i}" data-k="week" aria-label="Hafta">${weekOpts(D.weeks, p.week)}</select>
      <input class="f num" inputmode="numeric" data-n="${k}" data-i="${i}" data-k="from" value="${p.from ?? ""}" placeholder="ilk s." aria-label="İlk sayfa"><span class="dash">–</span><input class="f num" inputmode="numeric" data-n="${k}" data-i="${i}" data-k="to" value="${p.to ?? ""}" placeholder="son s." aria-label="Son sayfa">
      <button class="x" data-unpart="${k}" data-i="${i}" aria-label="Bu bölümü kaldır">${I.x}</button></div>`).join("") + `<div class="pr"><span></span><button class="btn sm ghost" data-part="${k}">${I.plus}Hafta ekle</button></div>` : ""
  return `<div class="nr"><span class="dot" style="--c:${m.color}"></span><span class="nm" title="${esc(m.name)}">${esc(m.name)}</span><span class="pg num">${m.pages ? `${m.pages} sayfa` : ""}</span>
    <button class="btn sm ghost sp" data-split="${k}">${I.split}${many ? "Tek hafta yap" : "Haftalara böl"}</button>
    ${many ? `<span style="font-size:.78rem;color:var(--sub);text-align:center">${n.parts.length} hafta</span>` : `<select class="f${n.parts.length ? "" : " none"}" data-n="${k}" data-i="0" data-k="week" aria-label="${esc(m.name)} haftası">${weekOpts(D.weeks, (n.parts[0] || {}).week, true)}</select>`}
    <button class="x" data-drop="${k}" title="Dersten çıkar (not silinmez)" aria-label="Dersten çıkar">${I.x}</button></div>${parts}`
}
function editView(S) {
  const D = S.draft, first = (n) => n.parts.length ? Math.min(...n.parts.map((p) => p.week)) : 0
  if (!S.keepOrder) D.notes.sort((a, b) => first(a) - first(b) || S.notes[a.doc].name.localeCompare(S.notes[b.doc].name, "tr", { numeric: true }))
  const inD = new Set(D.notes.map((n) => n.doc)), other = new Map(S.courses.filter((c) => c.id !== D.id).flatMap((c) => c.notes.map((n) => [n.doc, c.name])))
  const q = D.q.toLocaleLowerCase("tr"), free = Object.keys(S.notes).filter((d) => !inD.has(d) && S.notes[d].mine && S.notes[d].name.toLocaleLowerCase("tr").includes(q)).sort((a, b) => other.has(a) - other.has(b) || S.notes[a].name.localeCompare(S.notes[b].name, "tr", { numeric: true }))
  const none = D.notes.filter((n) => !n.parts.length).length
  const exams = D.exams.map((e, i) => `<div class="er"><input class="f" data-e="${i}" data-k="name" value="${esc(e.name)}" placeholder="Sınavın adı" aria-label="Sınavın adı" maxlength="40"><input class="f" type="date" data-e="${i}" data-k="date" value="${esc(e.date)}" aria-label="Tarih">
    <select class="f" data-e="${i}" data-k="from" aria-label="İlk hafta">${weekOpts(D.weeks, e.from)}</select><span class="dash">–</span><select class="f" data-e="${i}" data-k="to" aria-label="Son hafta">${weekOpts(D.weeks, e.to)}</select><button class="x" data-unexam="${i}" aria-label="Sınavı kaldır">${I.x}</button></div>`).join("")
  const picker = D.adding ? `<div style="margin-top:14px;padding-top:14px;border-top:1px solid #F0EADD"><input class="f" type="search" data-q placeholder="Notlarında ara" value="${esc(D.q)}" aria-label="Notlarında ara"><div class="pick">${free.map((d) => `<button class="pk" data-add="${esc(d)}" title="${esc(S.notes[d].name)}"><span>${esc(S.notes[d].name)}</span><small>${other.has(d) ? esc(other.get(d)).slice(0, 18) : S.notes[d].guess ? `${S.notes[d].guess}. hafta?` : ""}</small>${I.plus}</button>`).join("") || '<div class="empty" style="grid-column:1/-1;padding:14px">Eklenecek not kalmadı.</div>'}</div></div>` : ""
  const old = course(S), look = { ...(D.id && old ? old : { cover: S.courses.length % S.covers.length, weeks: Array.from({ length: D.weeks }, (_, i) => ({ week: i + 1, notes: [], state: "not yok", show: "not yok", pct: null, n: 0, seen: 0, known: 0 })) }), id: "", name: D.name || "Dersin adı", notes: D.notes, exams: D.exams }
  return `<button class="back" data-cancel>${I.back}${D.id ? esc(course(S)?.name || "Ders") : "Derslerim"}</button><div class="top"><div><h1>${D.id ? "Dersi düzenle" : "Yeni ders"}</h1></div></div>
    <div class="edw">${notebook(S, look, 0).replace("<button", "<div").replace(/<\/button>$/, "</div>").replace("data-open", "data-look")}<div class="ed">${S.err ? `<div class="err" role="alert">${esc(S.err)}</div>` : ""}
    <div class="panel g1"><div><label class="l" for="cv-name">Dersin adı</label><input id="cv-name" class="f" data-d="name" value="${esc(D.name)}" placeholder="ör. Bilgisayar Ağları" maxlength="60"></div><div><label class="l" for="cv-weeks">Dönem kaç hafta?</label><select id="cv-weeks" class="f" data-d="weeks">${Array.from({ length: S.weeks_max }, (_, i) => `<option${D.weeks === i + 1 ? " selected" : ""}>${i + 1}</option>`).join("")}</select></div></div>
    <div class="panel"><div class="h"><h2>Sınavlar</h2><button class="btn sm" data-addexam>${I.plus}Sınav ekle</button></div>${exams || '<p style="color:var(--mute);font-size:.86rem">Sınav eklemezsen ders yine çalışır; yalnızca geri sayım olmaz.</p>'}</div>
    <div class="panel"><div class="h"><h2>Notlar ve haftaları</h2><div>${none ? `<button class="btn sm" data-guess>${I.wand}Adlardan yerleştir</button>` : ""}<button class="btn sm" data-toggleadd>${D.adding ? "Listeyi kapat" : `${I.plus}Not ekle`}</button></div></div>
      ${D.notes.map((n) => noteRow(S, D, n)).join("") || '<p style="color:var(--mute);font-size:.86rem">Aşağıdaki listeden bu dersin notlarını ekle. Haftası dosya adından tahmin edilir.</p>'}${picker}</div>
    <div class="foot"><div>${D.id ? `<button class="btn ghost red" data-delete>${I.trash}${S.sure ? "Emin misin? Dersi sil" : "Dersi sil"}</button>` : ""}</div><div><small>${none ? `${none} notun haftası seçilmedi` : ""}</small><button class="btn" data-cancel>Vazgeç</button><button class="btn pri" data-save ${D.name.trim() ? "" : "disabled"}>Kaydet</button></div></div></div></div>`
}

// ---------------------------------------------------------------- bileşen
function render(root) {
  const S = root._s
  if (S.view === "course" && !course(S)) S.view = "list"
  const at = `${S.view}/${S.open}/${S.view === "course" ? S.tab : ""}`, road = root.querySelector(".scroll")?.scrollLeft
  root.classList.toggle("enter", root._at !== at)  // açılış hareketi yalnızca görünüm değişince
  const width = root._w = root.clientWidth || 1100
  root.innerHTML = S.view === "edit" ? editView(S) : S.view === "course" ? courseView(S, width) : listView(S)
  if (root._at === at && road) root.querySelector(".scroll").scrollLeft = road
  root._at = at
}
function openCourse(S, id) {
  S.open = id; S.view = "course"
  const c = course(S), e = nextExam(c), all = c.weeks.filter((w) => w.notes.length)
  S.picked = e ? inExam(c, e) : all.map((w) => w.week)
  if (!S.picked.length) S.picked = all.map((w) => w.week)
  S.filter = ""; S.prep = null; S.more = S.log = S.notesOpen = S.busy = false
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const root = parentElement.querySelector(".cv")
  if (!root || !data) return
  const old = root._s
  if (old && root._tok === data.tok) { old.fire = setTriggerValue; return }
  const S = root._s = { view: "list", sort: "due", tab: "topics", filter: "", picked: [], tips: [], draft: null, k: 0, ...(old || {}), ...data, open: old ? old.open : data.open, busy: false, fire: setTriggerValue }
  root._tok = data.tok
  if (!old && data.open && course(S)) openCourse(S, data.open)
  if (!old && data.start) {  // Bugün sayfasından gelindi: yeni ders ya da bir haftanın hazırlık ekranı
    const P = data.start.prep
    if (data.start.new) { S.view = "edit"; S.err = ""; S.draft = draftOf(S, null) }
    else if (data.start.edit && course(S)) { S.view = "edit"; S.err = ""; S.draft = draftOf(S, course(S)) }
    else if (P && course(S)) { S.picked = P.weeks; openPrep(S, P.kind) }
  }
  if (data.saved && (!old || old.saved !== data.saved)) { S.draft = null; if (data.saved_id) openCourse(S, data.saved_id); else S.view = "list" }
  render(root)
  if (!old && data.start?.prep && S.prep) setTimeout(() => root.querySelector(".ph2")?.scrollIntoView({ block: "start", behavior: "smooth" }), 350)  // "başla" ekranın altında kalmasın

  const send = (o) => S.fire("act", JSON.stringify({ ...o, k: `${Date.now()}-${++S.k}` }))
  const cur = () => root._s
  root.onclick = (ev) => {
    const S = cur(), D = S.draft
    const t = ev.target.closest("[data-set],[data-close],[data-start],[data-demo],[data-pick],[data-open],[data-new],[data-sort],[data-home],[data-edit],[data-exam],[data-read],[data-topic],[data-go],[data-week],[data-tab],[data-filter],[data-more],[data-log],[data-notes],[data-cancel],[data-save],[data-delete],[data-addexam],[data-unexam],[data-guess],[data-toggleadd],[data-add],[data-drop],[data-split],[data-part],[data-unpart]")
    if (S.notesOpen && !(t && ("notes" in t.dataset || "read" in t.dataset))) { S.notesOpen = false; if (!t) return render(root) }
    if (!t) return
    const d = t.dataset, c = course(S), note = (doc) => D.notes.find((n) => n.doc === doc)
    const has = (k) => k in d
    if (!has("delete")) S.sure = false
    if (has("pick")) { const w = +d.pick; S.picked = S.picked.includes(w) ? S.picked.filter((x) => x !== w) : [...S.picked, w].sort((a, b) => a - b); S.more = S.log = false }
    else if (has("open")) { openCourse(S, d.open); parentElement.getRootNode().host?.scrollIntoView?.({ block: "start" }) }
    else if (has("new")) { S.view = "edit"; S.err = ""; S.draft = draftOf(S, null) }
    else if (has("sort")) S.sort = d.sort
    else if (has("home")) S.view = "list"
    else if (has("edit")) { S.view = "edit"; S.err = ""; S.draft = draftOf(S, c) }
    else if (has("exam")) { S.picked = d.exam === "all" ? noted(c) : inExam(c, c.exams[+d.exam]); S.more = S.log = false }
    else if (has("read")) return send({ do: "read", doc: d.read, page: +d.page, course: S.open })
    else if (has("topic")) openPrep(S, "exam", { doc: d.doc, title: d.topic })
    else if (has("go")) { if (S.prep && S.prep.kind === d.go && !S.prep.title) S.prep = null; else openPrep(S, d.go) }
    else if (has("set")) S.prep[d.set] = d.set === "n" ? +d.v : d.set === "level" ? d.v : !!d.v
    else if (has("close")) S.prep = null
    else if (has("start")) { S.busy = true; render(root); return send({ do: "start", course: S.open, weeks: S.picked, ...S.prep }) }
    else if (has("demo")) { if (d.demo === "0") S.view = "list"; return send({ do: "demo", on: d.demo === "1" }) }
    else if (has("week")) { S.picked = [+d.week]; S.more = S.log = false }
    else if (has("tab")) S.tab = d.tab
    else if (has("filter")) { S.filter = d.filter; S.more = false }
    else if (has("more")) S.more = true
    else if (has("log")) S.log = true
    else if (has("notes")) S.notesOpen = !S.notesOpen
    else if (has("cancel")) { S.view = D.id ? "course" : "list"; S.draft = null; S.err = "" }
    else if (has("save")) return send({ do: "save", id: D.id, name: D.name, weeks: D.weeks, notes: D.notes, exams: D.exams })
    else if (has("delete")) { if (S.sure) return send({ do: "delete", id: D.id }); S.sure = true }
    else if (has("addexam")) D.exams.push({ name: "", date: "", from: 1, to: D.weeks })
    else if (has("unexam")) D.exams.splice(+d.unexam, 1)
    else if (has("guess")) D.notes.forEach((n) => { const g = S.notes[n.doc].guess; if (!n.parts.length && g && g <= D.weeks) n.parts = [{ week: g, from: null, to: null }] })
    else if (has("toggleadd")) D.adding = !D.adding
    else if (has("add")) { const g = S.notes[d.add].guess; D.notes.push({ doc: d.add, parts: g && g <= D.weeks ? [{ week: g, from: null, to: null }] : [] }) }
    else if (has("drop")) D.notes = D.notes.filter((n) => n.doc !== d.drop)
    else if (has("split")) { const n = note(d.split), p = S.notes[n.doc].pages || 2, w = (n.parts[0] || {}).week || 1
      n.parts = n.parts.length > 1 || (n.parts[0] && n.parts[0].from != null) ? [{ week: w, from: null, to: null }]
        : [{ week: w, from: 1, to: Math.ceil(p / 2) }, { week: Math.min(D.weeks, w + 1), from: Math.ceil(p / 2) + 1, to: p }] }
    else if (has("part")) { const n = note(d.part), l = n.parts[n.parts.length - 1]; n.parts.push({ week: Math.min(D.weeks, l.week + 1), from: null, to: S.notes[n.doc].pages || null }) }
    else if (has("unpart")) { const n = note(d.unpart); n.parts.splice(+d.i, 1); if (n.parts.length === 1) n.parts[0] = { week: n.parts[0].week, from: null, to: null } }
    const y = [...root.querySelectorAll(".pick")].map((x) => x.scrollTop)
    S.keepOrder = has("split") || has("part") || has("unpart")
    render(root)
    if (has("go") || has("topic")) root.querySelector(".ph2")?.scrollIntoView({ block: has("topic") ? "start" : "nearest", behavior: "smooth" })
    root.querySelectorAll(".pick").forEach((x, i) => { x.scrollTop = y[i] || 0 })
    if (has("addexam")) root.querySelector(`[data-e="${D.exams.length - 1}"]`)?.focus()
    if (has("new")) root.querySelector("#cv-name")?.focus()
  }
  tipper(root, (k) => cur().tips[k])
  if (!root._ro) (root._ro = new ResizeObserver(() => { if (Math.abs(root.clientWidth - (root._w || 0)) > 8 && root._s.view === "course") render(root) })).observe(root)
  // yazarken yeniden çizilmez (imleç kaybolmasın); yalnızca Kaydet düğmesi ve arama listesi güncellenir
  root.oninput = (ev) => {
    const S = cur(), D = S.draft, t = ev.target, d = t.dataset
    if (!D) return
    if ("q" in d) { D.q = t.value; const at = t.selectionStart; render(root); const q = root.querySelector("[data-q]"); q.focus(); q.setSelectionRange(at, at) }
    else if (d.d === "name") { D.name = t.value; root.querySelector(".plate b").textContent = D.name || "Dersin adı"; root.querySelector("[data-save]").disabled = !D.name.trim() }
    else if ("e" in d && (d.k === "name" || d.k === "date")) D.exams[+d.e][d.k] = t.value
    else if ("n" in d && d.k !== "week") D.notes.find((n) => n.doc === d.n).parts[+d.i][d.k] = parseInt(t.value) || null
  }
  root.onchange = (ev) => {
    const S = cur(), D = S.draft, t = ev.target, d = t.dataset
    if (!D) return
    if (d.d === "weeks") { const old = D.weeks; D.weeks = +t.value
      D.exams.forEach((e) => { if (e.to === old || e.to > D.weeks) e.to = D.weeks; e.from = Math.min(e.from, D.weeks) })
      D.notes.forEach((n) => { n.parts = n.parts.filter((p) => p.week <= D.weeks) }); render(root) }
    else if ("e" in d && (d.k === "from" || d.k === "to")) { const e = D.exams[+d.e]; e[d.k] = +t.value; if (e.from > e.to) { e[d.k === "from" ? "to" : "from"] = +t.value; render(root) } }
    else if ("n" in d && d.k === "week") { const n = D.notes.find((x) => x.doc === d.n), v = +t.value
      if (!v) n.parts = []; else if (n.parts[+d.i]) n.parts[+d.i].week = v; else n.parts = [{ week: v, from: null, to: null }]
      S.keepOrder = true; const y = root.querySelector(".pick")?.scrollTop; render(root); if (y) root.querySelector(".pick").scrollTop = y }
  }
}
"""

_VIEW = Component("nr_courses", html=_HTML, css=kit.CSS + _CSS, js=kit.JS + _JS)


def view(key: str, data: dict) -> str | None:
    """Ekranı çizer; tıklanan eylemin JSON'u ya da None. data: tok (veri değişince yeni), courses, notes, free, status
    (style.MASTERY), state (STATE), min_seen, weeks_max, open (ilk açılacak ders), start ({new, prep}: Bugün sayfasından), saved / saved_id / err (son kaydın sonucu).
    Biçim: pages/courses.py _payload."""
    res = _VIEW(key=key, data=data, on_act_change=lambda: None)
    return getattr(res, "act", None) or None
