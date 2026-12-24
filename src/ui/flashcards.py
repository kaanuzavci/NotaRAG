"""Bilgi kartı oturumu ekranı (Streamlit özel bileşeni, CCv2): src/ui/pages/cards.py'nin oturum ekranı.


Neden özel bileşen? Eskiden her değerlendirmede bütün sayfa Streamlit'te baştan çalışıyor, sahne HTML'i sıfırdan
kuruluyordu (sunucuya gidip gelme + yeniden yerleşim); üstüne sürekli oynayan animasyonlar (alevin drop-shadow süzgeci,
kayan çizgiler, sallanan yüzler) her karede yeniden çizim yaptırıyordu. Şimdi bütün deste bir kez tarayıcıya gönderilir:
çevirme, sonraki karta geçiş, sürükleme, karıştırma tarayıcıda anında olur. Hareketler yalnızca transform ve opacity
(ekran kartında, ekranın yenileme hızında), sürekli dönen animasyon yok. Her değerlendirmeden sonra JS destenin durumunu
(sıra, değerlendirme günlüğü) setStateValue ile verir; Python yalnızca oturum parçasını (st.fragment) yeniden çalıştırıp
yeni satırları cards.jsonl'e yazar. Bileşen aynı oturum belirteci (tok) geldikçe yeniden çizmez.

Ekran: üstte şerit (geri, destenin adı, tek parça ilerleme çubuğu, isabet, seri, süre, Karıştır, Bitir); ortada
deste: kartlar ayraç gibi dik durur, kulağında notun adı ve sayfası yazar (basınca kanıt sayfası okuyucuda açılır).
Önde yalnızca soru, arkada cevap ve çizgili fiş (soru, çözüm, nottaki cümle); tıkla ya da Boşluk. İki yanda iki
küçük çekmece: değerlendirilen kart kendi çekmecesine düşer, eskiler arkaya kayar; etikette sayı ve ne zaman geri
geleceği. Altta Bilemedim / Atla / Bildim ve her birinin sonucu ("bugün yine", "4 gün sonra": FSRS). Kartı sola /
sağa sürüklemek de değerlendirir. Klavye: Boşluk / Enter çevir · ← 1 bilemedim · ↓ 2 atla · → 3 bildim · K karıştır.
Yazarak: üstteki "Yazarak" açıkken sayı ve terim kartlarının ön yüzünde cevap satırı, gerekiyorsa birim tablosu
durur; Enter kontrol eder, kart döner ve damga basılır (Doğru / Neredeyse / Yanlış). Sonucu Python verir
(src/typed.py), kaydı yine öğrencinin düğmesi (Enter damganın önerdiğini seçer; "Neredeyse"de öneri yok, karar
öğrencinin). "Hareketi azalt" tercihinde uçuş ve dönüş yok.
"""

from __future__ import annotations

from src.ui.shelf import Component

_CSS = """
:host { display: block; }
/* Açık ve ferah sahne. Uygulamanın kâğıt rengine yakın sıcak açık gri, beyaz paneller, lacivert vurgu. contain: strict → içerideki yerleşim ve boyama değişiklikleri alttaki Streamlit sayfasına yayılmaz. Zemin tek katmanda ve sabit */
.fx { position: fixed; inset: 0; z-index: 1000100; display: grid; grid-template-rows: auto minmax(0, 1fr); contain: strict;
  padding-bottom: 22px; box-sizing: border-box;
  color: #1E2433; font-family: 'Instrument Sans', sans-serif; overflow: hidden; user-select: none;
  --ink: #1E2433; --sub: #5B6070; --mute: #6E7280; --line: #E6E1D6; --panel: #FFFFFF; --navy: #1F3A5F;
  --good: #4CA57E; --good-t: #2B7A57; --good-s: #E8F3EC; --bad: #D8735D; --bad-t: #B4462F; --bad-s: #FBEDE9;
  --ease: cubic-bezier(.22, 1, .36, 1);
  background: radial-gradient(1100px 620px at 50% -12%, #FFFFFF 0%, rgba(255, 255, 255, 0) 70%),
    linear-gradient(180deg, #F6F4F0 0%, #EEEBE4 100%); }
button { font: inherit; color: inherit; cursor: pointer; border: 0; background: none; -webkit-tap-highlight-color: transparent; }
button:focus-visible { outline: 2px solid var(--navy); outline-offset: 3px; }
svg { width: 18px; height: 18px; flex: none; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
kbd { font: 500 .7rem/1 'JetBrains Mono', monospace; padding: 3px 6px; border-radius: 6px; color: #6B6F7B;
  border: 1px solid #DDD7CA; border-bottom-width: 2px; background: #FFFFFF; }

/* ---- üst şerit: kutucuk yok, yazı ve hap düğmeler ---- */
/* Geniş ekranda (ya da tarayıcı uzaklaştırılmışken) şerit ve sahne en çok 1560 px, ortada: çekmeceler kenarlara kaçıp kartla aralarında büyük boşluk kalmasın */
.top, .main { justify-self: center; width: min(100%, 1560px); box-sizing: border-box; }
.top { position: relative; z-index: 3; display: grid; grid-template-columns: minmax(0, 1fr) minmax(200px, 1.25fr) auto; align-items: center;
  gap: 34px; padding: 18px 34px 12px; }
.who { display: flex; align-items: center; gap: 14px; min-width: 0; }
.leave { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 50%; background: #E9E3D7; transition: background .15s; }
.leave:hover { background: #DED6C6; }
.who .t { font: 600 1.12rem/1.3 'Fraunces', serif; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
/* İlerleme: tek parça ince çubuk. Dolu kısım bildim / bilemedim / atladım paylarıyla, değerlendirme sırasından bağımsız; genişlik yumuşak kayar */
.prog { min-width: 0; display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: 18px; }
.prog .row { white-space: nowrap; color: var(--mute); font-size: .9rem; font-variant-numeric: tabular-nums; } .prog .row b { font: 600 1.7rem/1 'Fraunces', serif; color: var(--ink); letter-spacing: -.02em; }
.bar { display: flex; height: 8px; border-radius: 999px; background: #DFD8CA; overflow: hidden; }
.bar span { width: 0; height: 100%; transition: width .45s var(--ease); }
.bar .good { background: var(--good); } .bar .bad { background: var(--bad); } .bar .skip { background: #B9B09D; }
.bar span + span { box-shadow: inset 1.5px 0 0 rgba(255, 255, 255, .85); }
.tools { display: flex; align-items: center; gap: 10px; }
.stat { display: flex; align-items: center; gap: 8px; margin-right: 12px; font-size: .84rem; color: var(--sub); white-space: nowrap; }
.stat b { font-size: 1.05rem; font-weight: 650; color: var(--ink); font-variant-numeric: tabular-nums; }
.stat > div { display: flex; align-items: baseline; gap: 5px; }
.ring { width: 26px; height: 26px; transform: rotate(-90deg); stroke-width: 5; }
.ring .tr { stroke: #DFD8CA; } .ring .fg { stroke: var(--good); transition: stroke-dashoffset .5s var(--ease), stroke .3s; }
.flame { width: 23px; height: 23px; color: #A9A191; stroke-width: 1.8; transition: color .3s; }
.flame path { fill: currentColor; fill-opacity: .15; }
.stat.warm .flame { color: #E08A3C; } .stat.hot .flame { color: #D2602A; } .stat.hot .flame path { fill-opacity: .35; }
.tbtn { display: inline-flex; align-items: center; gap: 9px; height: 44px; padding: 0 18px 0 15px; border-radius: 999px; font-weight: 600; font-size: .9rem;
  background: #E9E3D7; transition: background .15s; }
.tbtn:hover { background: #DED6C6; }
.tbtn.end { background: var(--navy); color: #FFFFFF; } .tbtn.end:hover { background: #18304F; }

/* ---- orta: iki çekmece + deste. Çekmecelerin üstü ve altı kartın yüzüyle aynı hizada (--up: kulaklar ve arkadaki
   kartlar için kartın üstünde kalan yer) ---- */
.main { --up: 74px; position: relative; z-index: 1; display: grid; grid-template-columns: minmax(200px, 268px) minmax(0, 1fr) minmax(200px, 268px);
  grid-template-rows: minmax(0, 700px) auto; align-content: center; gap: 0 34px; padding: 0 34px; min-height: 0; }
/* İki cep: değerlendirilen kart içine girer, yığın kart geldikçe yükselir; boşken yalnızca cep durur. Renkler alttaki Bilemedim / Bildim düğmeleriyle aynı. Katman sırası: cebin arkası < içindeki kartlar < uçan / sürüklenen kart (.deck) < cebin ön yüzü: kart gerçekten içine düşer. O yüzden.side kendi katmanını açmaz (z-index, transform, filter yok) */
.side { grid-row: 1; position: relative; margin-top: var(--up); min-height: 0; } .pile, .fr, .side::before { transition: translate .2s var(--ease); }
.side.bad { grid-column: 1; --f0: #DDB0A3; --f1: #FBE4DD; --f2: #F4D2C7; --ft: #9C3B27; }
.side.good { grid-column: 3; --f0: #A6CBB5; --f1: #DFF0E5; --f2: #C8E2D2; --ft: #226449; }
.side::before { content: ""; position: absolute; z-index: 0; left: 0; right: 0; bottom: 0; height: 142px; border-radius: 22px 22px 24px 24px; background: linear-gradient(var(--f0), var(--f2) 60%); box-shadow: 0 22px 28px -22px rgba(30, 36, 51, .45); }
.pile { contain: strict; position: absolute; z-index: 1; inset: 0 0 90px; overflow: hidden; }
.pc { position: absolute; left: 14px; right: 14px; bottom: -70px; height: 138px; padding: 12px 15px 0; border-radius: 12px 12px 0 0; z-index: calc(60 - var(--d)); box-sizing: border-box;
  background: linear-gradient(var(--c2), var(--c1) 60%); color: var(--cink); box-shadow: 0 -2px 7px -3px rgba(30, 36, 51, .26), inset 0 1px 0 rgba(255, 255, 255, .75);
  transform-origin: 50% 0; transform: translate3d(0, calc(var(--d) * -40px), 0) scale(calc(1 - var(--d) * .022)); transition: transform .42s var(--ease), opacity .3s; }
.pc span { display: block; font-size: .8rem; font-weight: 600; line-height: 1.35; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pc.out { opacity: 0; } .pc.in { animation: drop .3s var(--ease) both; }
@keyframes drop { from { opacity: 0; } }
.fr { position: absolute; z-index: 3; left: 0; right: 0; bottom: 0; height: 120px; box-sizing: border-box; padding: 22px 18px 0; display: flex; align-items: center; justify-content: center; gap: 14px; border-radius: 16px 16px 24px 24px;
  background: linear-gradient(var(--f1), var(--f2)); -webkit-mask: radial-gradient(circle 25px at 50% -4px, transparent 97%, #000); mask: radial-gradient(circle 25px at 50% -4px, transparent 97%, #000); }
.fr b { font: 600 3rem/1 'Fraunces', serif; letter-spacing: -.04em; font-variant-numeric: tabular-nums; color: var(--ft); } .fr div { font-size: .84rem; line-height: 1.4; color: var(--sub); white-space: nowrap; } .fr strong { display: block; font-size: 1rem; font-weight: 650; color: var(--ink); }
/* kart sürüklenirken o yöndeki çekmece karşılar */
.fx.tobad .side.bad > *, .fx.togood .side.good > *, .fx.tobad .side.bad::before, .fx.togood .side.good::before { translate: 0 -8px; }

/* deste çekmecelerin üstünde (perspective ayrı katman açar) */
.deck { grid-row: 1; grid-column: 2; position: relative; z-index: 2; min-width: 0; min-height: 260px; perspective: 2200px; touch-action: none; }
.card { position: absolute; left: 50%; top: var(--up); bottom: 0; width: min(100%, 900px); translate: -50% 0;
  container-type: size; transform-origin: 50% 0; will-change: transform; transition: transform .46s var(--ease), opacity .32s ease; }
/* arkadaki kartlar dik durur, kulakları öndekinin üstünden görünür (kart kutusundaki ayraçlar gibi) */
.card.s0 { transform: none; }
.card.s1 { transform: translate3d(0, -16px, 0) scale(.972); }
.card.s2 { transform: translate3d(0, -30px, 0) scale(.945); }
.card.s3 { transform: translate3d(0, -42px, 0) scale(.92); }
/* yeni kart görünmez, arkadan yükselir: @starting-style ilk çizimin başlangıcı (eskiden zorunlu yeniden yerleşimle).
   Özgüllük yuva kurallarıyla aynı olmalı (yalnızca .card yazılırsa .card.s3 onu ezer) */
@starting-style { .card.s0, .card.s1, .card.s2, .card.s3 { transform: translate3d(0, -20px, 0) scale(.9); opacity: 0; } }
/* s4: sıradakinin sıradakisi, boşta önceden eklenir (görünmez): geçiş anında yalnızca sınıfı değişir, yerleşim işi olmaz */
.card.s4 { transform: translate3d(0, -20px, 0) scale(.9); opacity: 0; pointer-events: none; }
.card.s1, .card.s2, .card.s3 { pointer-events: none; }
.card.drag, .card.fly { transition: none; }
.card.shuffle { animation: riffle .5s var(--ease); }
@keyframes riffle { 30% { transform: translate3d(var(--sx), -26px, 0) rotate(var(--sr)); } }
.flip { position: absolute; inset: 0; transform-style: preserve-3d; transition: transform .6s cubic-bezier(.3, .75, .25, 1); }
.card.flipped .flip { transform: rotateY(180deg); }
/* yüzde overflow: hidden yok (kulak dışarı taşar; dönen katmanda yuvarlak köşe maskesi de pahalı) */
.face { position: absolute; inset: 0; border-radius: 20px; backface-visibility: hidden; -webkit-backface-visibility: hidden; display: flex; flex-direction: column;
  box-shadow: 0 0 0 1px rgba(30, 36, 51, .07), 0 22px 34px -22px rgba(30, 36, 51, .5), 0 -4px 9px -6px rgba(30, 36, 51, .22); }
.front { color: var(--cink); padding: 30px 44px 26px; cursor: grab; background: linear-gradient(178deg, var(--c2) 0%, var(--c1) 46%, var(--c1) 100%); }
.card.drag .front { cursor: grabbing; }
.wv { position: absolute; left: 0; bottom: 0; width: 100%; height: 34%; border-radius: 0 0 20px 20px; overflow: hidden; stroke: var(--a); stroke-width: 1.3; opacity: .16; pointer-events: none; } .wrt .wv { display: none; }
.front::after { content: ""; position: absolute; inset: 13px; border-radius: 11px; border: 1.4px solid var(--a); opacity: .2; pointer-events: none; }
/* kulak: kartın geldiği not ve sayfa; basınca notta açılır. Yeri karttan karta değişir (--tx); arka yüzde de aynı yanda (arkadaki kartın kulağıyla çakışmasın) */
.tab { isolation: isolate; position: absolute; bottom: calc(100% - 1px); left: var(--tx); width: 27%; height: 37px; padding: 3px 14px 0; box-sizing: border-box; display: flex; align-items: center; justify-content: center; gap: 8px; color: var(--cink); font-size: .84rem; font-weight: 600; }
.tab::before { content: ""; position: absolute; z-index: -1; inset: 0; border-radius: 11px 11px 0 0; background: var(--c2); transform: perspective(60px) rotateX(9deg); transform-origin: 50% 100%; box-shadow: 0 -3px 7px -4px rgba(30, 36, 51, .4), inset 0 1px 0 rgba(255, 255, 255, .7); }
.tab b { flex: none; font-weight: 600; opacity: .72; } .tab span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .tab svg { width: 16px; height: 16px; } button.tab:hover span { text-decoration: underline; text-underline-offset: 4px; }
.new { position: absolute; left: 36px; top: 32px; padding: 1px 9px 2px 8px; font-size: .84rem; font-weight: 650; background: linear-gradient(transparent 12%, rgba(244, 200, 75, .75) 12% 90%, transparent 90%); border-radius: 3px 8px 4px 7px; transform: rotate(-2deg); }
.fq { position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; padding: 14px 4cqi 8px;
  font: 600 clamp(1.35rem, 4.3cqi, 2.6rem)/1.32 'Fraunces', serif; letter-spacing: -.008em; text-wrap: balance; }
.long .fq { font-size: clamp(1.2rem, 3.3cqi, 2.05rem); } .xlong .fq { font-size: clamp(1.05rem, 2.6cqi, 1.6rem); line-height: 1.38; }
/* Soru metni paragraflar + öncül satırları olarak gelir (components.q_html): alt alta, öncüller sola hizalı */
.fq p { margin: .15em 0; } .q2 p { margin: 0; } .fq .nr-ask { font-weight: 700; }
.nr-stmts { display: grid; gap: .2em; margin: .3em auto .45em; text-align: left; font-size: .86em; font-weight: 500; }
.nr-stmts > div { display: grid; grid-template-columns: 2.1em 1fr; } .nr-stmts b { font-weight: 700; }
/* Notun kendi sorusunun şekli (components.figure_html): ön yüzde sığsın, arka yüzde biraz daha büyük */
.nr-fig { margin: .4em 0 .2em; } .nr-fig img { max-width: 100%; max-height: 170px; border-radius: 8px; background: #FFFFFF; }
.q2 .nr-fig img { max-height: 200px; }
.nr-frac { display: inline-flex; flex-direction: column; vertical-align: middle; text-align: center; font-size: .82em;
  line-height: 1.08; margin: 0 .14em; } .nr-frac > span:first-child { border-bottom: 1px solid currentColor; padding: 0 .15em; }
sub { font-size: .72em; line-height: 0; vertical-align: -.25em; } .nr-frac sub { font-size: .8em; }  /* indis: components._fmt */
.hint { position: relative; display: flex; align-items: center; justify-content: center; gap: 9px; font-size: .86rem; color: var(--cink); opacity: .75; }
.hint kbd { color: var(--cink); border-color: rgba(30, 36, 51, .16); background: rgba(255, 255, 255, .6); }

/* ---- arka yüz: üstü kartın renginde cevap, altı çizgili fiş (oturum sonundaki fişle aynı: cardsview .fis) ---- */
.back { transform: rotateY(180deg); background: #FFFEFA; color: #1E2433; cursor: pointer; }
.bs { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; user-select: text; display: flex; flex-direction: column; border-radius: 20px; scrollbar-width: thin; scrollbar-color: #D8CDB8 transparent; }
.bhead { position: relative; flex: none; padding: 34px 44px 26px; color: var(--cink); background: linear-gradient(178deg, var(--c2), var(--c1)); border-bottom: 2px solid #D98673; }
.ans { font: 600 clamp(1.5rem, 4.2cqi, 2.5rem)/1.3 'Fraunces', serif; letter-spacing: -.01em; text-wrap: balance; }
.ans mark { color: inherit; background: linear-gradient(transparent 16%, rgba(244, 200, 75, .7) 16% 88%, transparent 88%); padding: 0 6px; margin-left: -6px; border-radius: 4px 9px 5px 8px; -webkit-box-decoration-break: clone; box-decoration-break: clone; }
.rows { flex: 1 0 auto; padding: 8px 44px 26px; background: repeating-linear-gradient(transparent 0 33px, #E3EAF2 33px 34px) 0 7px; }
.rows > section { display: grid; grid-template-columns: 92px minmax(0, 1fr); font-size: 1rem; line-height: 34px; } .rows > section + section { margin-top: 34px; }
.rows small { font-size: .86rem; color: var(--sub); } .steps { list-style: none; margin: 0; padding: 0; counter-reset: st; }
.steps li { counter-increment: st; position: relative; padding-left: 28px; } .steps li::before { content: counter(st); position: absolute; left: 0; font: 600 1.05rem/34px 'Fraunces', serif; color: #C0513B; }
.steps li:only-child { padding-left: 0; } .steps li:only-child::before { content: none; }
.stamp { position: absolute; top: 44px; z-index: 4; padding: 9px 20px; border-radius: 12px; font: 700 1.3rem/1 'Instrument Sans', sans-serif;
  letter-spacing: .06em; text-transform: uppercase; border: 3px solid currentColor; background: rgba(255, 255, 255, .92); opacity: 0; pointer-events: none; }
.stamp.good { left: 44px; color: var(--good-t); transform: rotate(-8deg); opacity: var(--g, 0); }
.stamp.bad { right: 44px; color: var(--bad-t); transform: rotate(8deg); opacity: var(--b, 0); }
.done { position: absolute; inset: var(--up) 0 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px;
  font: 600 1.6rem/1.2 'Fraunces', serif; color: var(--ink); opacity: 0; pointer-events: none; transition: opacity .3s .25s; }
.done small { font: 500 .9rem 'Instrument Sans', sans-serif; color: var(--sub); }
.fx.over .done { opacity: 1; }

/* ---- düğmeler: iki uçta simgesi dolu, geniş haplar; ortada dar "Atla" ---- */
.acts { grid-row: 2; grid-column: 2; display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); gap: 14px; width: min(100%, 900px); margin: 26px auto 0; }
.act { position: relative; display: flex; align-items: center; gap: 14px; height: 68px; padding: 0 24px 0 10px; border-radius: 999px; text-align: left; transition: transform .16s var(--ease), background .16s; }
.act .ic { flex: none; display: grid; place-items: center; width: 48px; height: 48px; border-radius: 50%; color: #FFFFFF; background: var(--c); } .act .ic svg { width: 22px; height: 22px; stroke-width: 2.8; }
.act .tx { flex: 1; min-width: 0; } .act .l { display: block; white-space: nowrap; font-size: 1.08rem; font-weight: 650; line-height: 1.25; } .act .w { display: block; font-size: .82rem; opacity: .85; white-space: nowrap; } .act .w:empty { display: none; }
.act .cnt { display: none; font: 600 1.4rem/1 'Fraunces', serif; }
.act:hover { transform: translateY(-2px); } .act:active { transform: translateY(1px) scale(.99); }
.act.bad { --c: #C9614A; color: #8E3422; background: #F6DDD5; } .act.bad:hover { background: #F2D0C5; }
.act.good { --c: #3D8A66; color: #1F5F43; background: #D8EADF; flex-direction: row-reverse; padding: 0 10px 0 24px; text-align: right; } .act.good:hover { background: #C8E1D2; }
.act.skip { color: #4A4F5E; background: #E9E3D7; padding: 0 26px; text-align: center; gap: 12px; } .act.skip:hover { background: #DED6C6; } .act.skip > svg { width: 20px; height: 20px; }

/* ---- yazarak cevap: ön yüzde satır + birim tablosu, arka yüzde yazılanla karşılaştırma ---- */
.act[data-do] { display: none; } .acts.w1 [data-do] { display: flex; } .acts.w1 .act.bad[data-grade], .acts.w1 .act.good[data-grade], .acts.w2 .act.skip { display: none; }
.acts.w2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.act.go { --c: rgba(255, 255, 255, .5); color: #3A2B05; background: #F4C84B; flex-direction: row-reverse; padding: 0 10px 0 24px; text-align: right; } .act.go .ic { color: inherit; } .act.go:hover { background: #EDBD36; }
/* damganın önerdiği düğme dolu renkte, öbürü sönük; "neredeyse"de ikisi eşit */
.acts.sgood .act.good, .acts.sbad .act.bad { color: #FFFFFF; background: var(--c); } .acts.sgood .act.good .ic, .acts.sbad .act.bad .ic { background: rgba(255, 255, 255, .24); }
.acts.sgood .act.bad, .acts.sbad .act.good { background: #E9E3D7; color: #4A4F5E; } .acts.sgood .act.bad .ic, .acts.sbad .act.good .ic { background: #A9A191; }
.tbtn.wr[aria-pressed="true"] { background: #F4C84B; color: #3A2B05; }
.wrt .front { cursor: default; padding-bottom: 34px; } .wrt .fq { font-size: clamp(1.15rem, 3.3cqi, 2.05rem); padding-bottom: 14px; }
.wrt.long .fq { font-size: clamp(1.05rem, 2.8cqi, 1.6rem); }
.wz { position: relative; flex: none; display: flex; flex-direction: column; align-items: center; gap: 20px; }
/* Cevap satırı: defter çizgisi üstünde el boyu yazı; seçilen birim sayının yanına, aynı satıra oturur */
.wl { display: flex; align-items: baseline; justify-content: center; gap: 12px; width: min(100%, 520px); padding: 0 8px 7px; box-sizing: border-box;
  border-bottom: 2.5px solid var(--cink); font: 600 clamp(1.4rem, 3.6cqi, 2.1rem)/1.25 'Fraunces', serif; color: var(--cink); }
.wl.n { width: min(100%, 360px); }
.wi { flex: 1; min-width: 0; width: 100%; border: 0; outline: 0; background: none; padding: 0; font: inherit; color: inherit; text-align: center; caret-color: var(--a);
  user-select: text; -webkit-user-select: text; }
.wl.u .wi { text-align: right; } .wl.u .wu { flex: 1; text-align: left; white-space: nowrap; }
.wz.s { gap: 9px; margin-bottom: 9cqh; } .wh { min-height: 1.2em; font-size: .86rem; color: var(--cink); opacity: .7; }
.wu.no { font: 500 1rem/1 'Instrument Sans', sans-serif; opacity: .55; }
.wl.miss { animation: miss .34s; } @keyframes miss { 25% { transform: translateX(-7px); } 75% { transform: translateX(7px); } }
/* Birim tablosu: sütun = büyüklük. Bütün birimler hep aynı yerde durur, doğru birim kendini belli etmez */
.ut { display: grid; grid-auto-flow: column; grid-auto-columns: auto; align-items: start; width: 100%; gap: 0 2px; }
.ut div { display: flex; flex-direction: column; align-items: stretch; min-width: 0; }
.ut small { height: 27px; display: flex; align-items: flex-end; justify-content: center; text-align: center; font-size: .66rem; font-weight: 600; line-height: 1.12; color: var(--cink); opacity: .72;
  padding-bottom: 5px; margin-bottom: 4px; border-bottom: 1px solid color-mix(in srgb, var(--cink) 28%, transparent); }
.ut button { height: clamp(18px, 4.2cqh, 25px); padding: 0; border-radius: 7px; font: 550 .82rem/1 'Instrument Sans', sans-serif; color: var(--cink); white-space: nowrap; }
.ut button:hover { background: rgba(255, 255, 255, .75); } .ut button.on { background: var(--cink); color: #FFFFFF; } .ut button:focus-visible { outline-offset: -1px; }
.vd { display: none; } .typed .vd { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 12px; margin-top: 12px; padding-top: 12px; border-top: 1px dashed color-mix(in srgb, var(--cink) 34%, transparent);
  font-size: .9rem; } .vd small { font-size: .84rem; opacity: .8; } .vd q { quotes: none; font: 600 1.16rem/1.3 'Fraunces', serif; } .vd q u { text-decoration: underline wavy var(--bad); text-decoration-thickness: 1.5px; text-underline-offset: 4px; }
.typed .ans { padding-right: 190px; }
.seal { position: absolute; right: 44px; top: 36px; padding: 8px 15px; border: 3px solid currentColor; border-radius: 11px; font: 700 1.08rem/1 'Instrument Sans', sans-serif; letter-spacing: .07em;
  text-transform: uppercase; background: rgba(255, 255, 255, .88); transform: rotate(-6deg); animation: seal .3s .22s cubic-bezier(.2, .9, .3, 1.2) both; }
.seal.good { color: var(--good-t); } .seal.bad { color: var(--bad-t); } .seal.near { color: #86600A; }
@keyframes seal { from { opacity: 0; transform: rotate(-6deg) scale(1.7); } }

.toast { position: absolute; left: 50%; top: 84px; z-index: 6; transform: translate(-50%, -10px); padding: 10px 16px; border-radius: 12px;
  background: var(--navy); color: #FFFFFF; font-size: .88rem; font-weight: 600; opacity: 0; pointer-events: none;
  transition: opacity .2s, transform .25s var(--ease); box-shadow: 0 14px 30px -16px rgba(30, 36, 51, .55); }
.toast.on { opacity: 1; transform: translate(-50%, 0); }

/* ---- dar ekran: çekmeceler yerine düğmelerde sayı ---- */
@media (max-width: 1400px) {
  .stat.time, .act kbd { display: none; } .top { gap: 24px; padding: 14px 26px 8px; } .main { grid-template-columns: 216px minmax(0, 1fr) 216px; gap: 0 26px; padding: 0 26px; }
  .fr { padding: 20px 10px 0; gap: 11px; } .fr b { font-size: 2.4rem; } .fr div { font-size: .78rem; } .pc { left: 11px; right: 11px; padding-left: 11px; padding-right: 11px; }
}
@media (max-width: 1180px) {
  .main { grid-template-columns: minmax(0, 1fr); padding: 0 24px; }
  .deck, .acts { grid-column: 1; } .side { display: none; } .act .cnt { display: block; }
  .tbtn:not(.end) span { display: none; } .tbtn:not(.end) { padding: 0; width: 44px; justify-content: center; }
}
@media (max-width: 860px) {
  .top { grid-template-columns: auto minmax(0, 1fr) auto; gap: 12px; padding: 12px 14px 6px; } .who .t, .stat { display: none; } .prog { gap: 12px; } .tools { gap: 6px; }
  .main { --up: 74px; padding: 0 12px 10px; } .tab { width: 42%; left: calc(var(--tx) * .78); padding: 3px 9px 0; font-size: .78rem; gap: 6px; } .tab svg { display: none; } .acts { gap: 8px; margin-top: 16px; }
  .act { height: 60px; padding: 0 14px 0 7px; gap: 9px; } .act.good, .act.go { padding: 0 7px 0 14px; } .act .ic { width: 44px; height: 44px; } .act.skip { padding: 0 16px; }
  .wrt .front { overflow-y: auto; } .ut { overflow-x: auto; grid-auto-columns: 74px; padding-bottom: 6px; }
  .typed .ans { padding-right: 0; } .seal { position: static; display: inline-block; margin-top: 12px; font-size: .92rem; }
  .front { padding: 26px 24px 22px; } .bhead { padding: 24px 24px 18px; } .rows { padding-left: 24px; padding-right: 24px; } .rows > section { grid-template-columns: minmax(0, 1fr); } .new { left: 24px; top: 24px; }
}
@media (max-width: 520px) { .tbtn.end { padding: 0; width: 44px; justify-content: center; } .tbtn.end span, .act.skip .tx, .act .w { display: none; } .act .l { font-size: .92rem; } .act .ic { width: 40px; height: 40px; } .act .cnt { font-size: 1.15rem; } }
@media (max-height: 760px) {
  .top { padding-top: 10px; padding-bottom: 4px; } .main { --up: 66px; } .acts { margin-top: 18px; } .act { height: 58px; } .act .ic { width: 42px; height: 42px; } .act.good, .act.go { padding-right: 8px; } .act.bad { padding-left: 8px; }
}
@media (prefers-reduced-motion: reduce) {
  .card, .flip, .pc, .side > *, .side::before, .bar span, .ring .fg { transition: none !important; }
  .pc.in, .card.shuffle, .seal, .wl.miss { animation: none !important; }
  @starting-style { .card.s0, .card.s1, .card.s2, .card.s3 { opacity: 1; } }
}
"""

_HTML = '<div class="fx" lang="tr" role="application" aria-label="Bilgi kartı oturumu"></div>'

_JS = r"""
const ICON = {
  back: '<svg viewBox="0 0 24 24"><path d="M15 18l-6-6 6-6"/></svg>',
  shuffle: '<svg viewBox="0 0 24 24"><path d="M16 3h5v5"/><path d="M4 20L21 3"/><path d="M21 16v5h-5"/><path d="M15 15l6 6"/><path d="M4 4l5 5"/></svg>',
  flag: '<svg viewBox="0 0 24 24"><path d="M4 22V4"/><path d="M4 4h12l-2 4 2 4H4"/></svg>',
  x: '<svg viewBox="0 0 24 24"><path d="M18 6L6 18M6 6l12 12"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="M20 6L9 17l-5-5"/></svg>',
  skip: '<svg viewBox="0 0 24 24"><path d="M3 12a9 9 0 0 1 15.5-6.2L21 8"/><path d="M21 3v5h-5"/></svg>',
  book: '<svg viewBox="0 0 24 24"><path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/><path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/></svg>',
  pen: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13 7l4 4"/></svg>',
  ask: '<svg viewBox="0 0 24 24"><path d="M7 8a5 5 0 1 1 7.6 4.3C13 13.300 12 14.200 12 16"/><path d="M12 20.500h.01"/></svg>',
  flame: '<svg class="flame" viewBox="0 0 24 24"><path d="M12 22c4.2 0 7-2.8 7-6.6 0-3.9-2.6-6.2-4.1-9.4-.4 2-1.4 3.4-2.9 4.2C12.3 6.6 10.6 3.9 8 2c.3 3.6-3 6.2-3 11.3C5 18.9 7.9 22 12 22z"/></svg>',
}
const KBD = (k) => `<kbd>${k}</kbd>`
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]))
const gap = (d) => d == null ? "" : d <= 0 ? "bugün yine" : d === 1 ? "yarın" : d < 30 ? `${d} gün sonra` : d < 365 ? `~${Math.round(d / 30)} ay sonra` : "1 yıl sonra"
const mmss = (s) => { s = Math.max(0, Math.floor(s)); const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)} sa ${m % 60} dk` : `${m}:${String(s % 60).padStart(2, "0")}` }
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches

const tray = (kind, label) => `<aside class="side ${kind}"><div class="pile" data-pile="${kind}"></div>
      <div class="fr"><b data-n="${kind}">0</b><div><strong>${label}</strong><span data-note="${kind}"></span></div></div></aside>`
const WAVES = `<svg class="wv" viewBox="0 0 640 170" preserveAspectRatio="xMidYMax slice" aria-hidden="true">${Array.from({ length: 7 }, (_, i) => `<path stroke-opacity="${(i + 1) / 7}" d="M-20 ${i * 27 + 8} q 43 -24 86 0 t 86 0 t 86 0 t 86 0 t 86 0 t 86 0 t 86 0 t 86 0"/>`).join("")}</svg>`

function frame(S) {
  return `
  <header class="top">
    <div class="who"><button class="leave" data-do="leave" title="Ara ver: desten kaydedilir, kaldığın yerden devam edersin" aria-label="Ara ver">${ICON.back}</button><div class="t">${esc(S.title)}</div></div>
    <div class="prog"><div class="row"><b class="pos"></b> <span class="of"></span></div><div class="bar"></div></div>
    <div class="tools">
      <div class="stat acc" title="Değerlendirdiğin kartlardan bildiklerinin oranı (atlananlar sayılmaz)">
        <svg class="ring" viewBox="0 0 36 36"><circle class="tr" cx="18" cy="18" r="15" fill="none"/><circle class="fg" cx="18" cy="18" r="15" fill="none" stroke-dasharray="94.25" stroke-dashoffset="94.25"/></svg>
        <div><b class="accv">–</b></div></div>
      <div class="stat fire" title="Üst üste bildiğin kartlar">${ICON.flame}<div><b class="strk">0</b><small class="bestv">seri</small></div></div>
      <div class="stat time" title="Oturum süresi"><div><b class="clock">0:00</b></div></div>
      ${Object.values(S.cards).some((c) => c.w) ? `<button class="tbtn wr" data-do="write" aria-pressed="${S.write}" title="Sayı ve terim kartlarında cevabı yaz">${ICON.pen}<span>Yazarak</span></button>` : ""}
      <button class="tbtn" data-do="shuffle" title="Kalan kartların sırasını karıştır (K)">${ICON.shuffle}<span>Karıştır</span></button>
      <button class="tbtn end" data-do="end" title="Oturumu bitir ve sonucu gör">${ICON.flag}<span>Bitir</span></button>
    </div>
  </header>
  <main class="main">
    ${tray("bad", "bilemediğin")}
      <div class="deck"><div class="done">Deste bitti<small>Kartların masaya seriliyor…</small></div></div>
      <div class="acts">
        <button class="act bad" data-grade="bad" title="Sol ok"><span class="ic">${ICON.x}</span><span class="tx"><span class="l">Bilemedim</span><span class="w" data-w="bad"></span></span><span class="cnt" data-c="bad">0</span>${KBD("←")}</button>
        <button class="act bad" data-do="dunno"><span class="ic">${ICON.ask}</span><span class="tx"><span class="l">Bilmiyorum</span><span class="w">cevabı göster</span></span></button>
        <button class="act skip" data-grade="skip" title="Aşağı ok">${ICON.skip}<span class="tx"><span class="l">Atla</span><span class="w" data-w="skip"></span></span></button>
        <button class="act go" data-do="check"><span class="ic">${ICON.check}</span><span class="tx"><span class="l">Kontrol et</span></span>${KBD("Enter")}</button>
        <button class="act good" data-grade="good" title="Sağ ok"><span class="ic">${ICON.check}</span><span class="tx"><span class="l">Bildim</span><span class="w" data-w="good"></span></span><span class="cnt" data-c="good">0</span>${KBD("→")}</button>
      </div>
    ${tray("good", "bildiğin")}
  </main>
  <div class="toast"></div>`
}

// ---- yazarak cevap: S.typed[kimlik] = { a: yazılan, u: birim, v: "good" | "near" | "bad" | "" (sonuç bekleniyor), n: not }.
// Sonucu Python verir (src/typed.py): kart hemen döner, damga birkaç yüz milisaniye sonra, dönüş bitmeden basılır
const now = (S) => S.over ? null : S.queue[S.pos]
const answered = (S) => S.typed[now(S)]
const writing = (S) => S.write && !!(S.cards[now(S)] || {}).w && !answered(S)
const WORDS = ["", "tek kelime", "iki kelime", "üç kelime"], SEAL = { good: "Doğru", near: "Neredeyse", bad: "Yanlış" }
function zone(S, w) {
  const n = w.k !== "term", tip = w.k === "bits" ? "0 ve 1'lerle" : n ? "" : WORDS[w.words]
  return `<div class="wz${w.unit === "ask" ? "" : " s"}"><div class="wl${n ? " n" : ""}${w.unit ? " u" : ""}"><input class="wi" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="60" aria-label="Cevabın${tip ? `, ${tip}` : ""}">${w.unit ? `<span class="wu${w.unit === "ask" ? " no" : ""}">${w.unit === "ask" ? "birim" : esc(w.unit)}</span>` : ""}</div>
    ${w.unit === "ask" ? "" : `<small class="wh">${tip}</small>`}${w.unit === "ask" ? `<div class="ut" role="group" aria-label="Birimler">${S.units.map(([t, us]) => `<div><small>${esc(t)}</small>${us.map((u) => `<button type="button" tabindex="-1" data-unit="${esc(u)}">${esc(u)}</button>`).join("")}</div>`).join("")}</div>` : ""}</div>`
}
function focusIn(S) {
  if (!writing(S) || matchMedia("(pointer: coarse)").matches) return
  S.els.get(S.pos)?.querySelector(".wi")?.focus({ preventScroll: true })
}
function check(root, S) {
  if (!writing(S)) return
  const el = S.els.get(S.pos), i = el.querySelector(".wi"), w = S.cards[now(S)].w, a = i.value.trim(), u = el.dataset.unit || ""
  const miss = !a ? "Önce cevabını yaz." : w.unit === "ask" && !u && !/[a-zçğıöşüμΩ%°]/i.test(a) ? "Birimi de seç." : ""
  if (miss) { const l = el.querySelector(".wl"); l.classList.remove("miss"); void l.offsetWidth; l.classList.add("miss"); toast(root, S, miss); return i.focus() }
  reveal(root, S, { a, u, v: "", n: "" })
}
function reveal(root, S, t) {
  S.typed[now(S)] = t
  S.els.get(S.pos).querySelector(".wi").blur()
  S.flipped = true
  layout(root, S)
  if (t.a) sync(S, false)
}
// yazılanda beklenende olmayan harfler (en uzun ortak dizi dışında kalanlar)
function marked(a, b) {
  const lo = (x) => x.toLocaleLowerCase("tr"), A = [...a], B = [...b].map(lo), D = Array.from({ length: A.length + 1 }, () => Array(B.length + 1).fill(0))
  for (let i = A.length - 1; i >= 0; i--) for (let j = B.length - 1; j >= 0; j--) D[i][j] = lo(A[i]) === B[j] ? D[i + 1][j + 1] + 1 : Math.max(D[i + 1][j], D[i][j + 1])
  let out = "", j = 0
  for (let i = 0; i < A.length; i++) { const hit = j < B.length && D[i][j] > D[i + 1][j]
    if (hit) { while (lo(A[i]) !== B[j]) j++; j++; out += esc(A[i]) } else out += `<u>${esc(A[i])}</u>` }
  return out
}
function verdict(S) {
  const id = now(S), t = S.typed[id], el = S.els.get(S.pos)
  if (!t || !el || el.dataset.v === t.v + "|" + t.a) return
  el.dataset.v = t.v + "|" + t.a
  el.classList.toggle("typed", !!t.a)
  if (!t.a) return
  const w = S.cards[id].w || {}, tmp = document.createElement("div"); tmp.innerHTML = S.cards[id].ans
  const unit = t.u || (w.unit !== "ask" && !/[a-z%°]/i.test(t.a) ? w.unit : "")
  el.querySelector(".vd").innerHTML = `<small>Senin yazdığın</small><q>${t.v === "near" && w.k === "term" ? marked(t.a, tmp.textContent) : esc(t.a)}${unit ? ` ${esc(unit)}` : ""}</q>${t.n ? `<small>${esc(t.n)}${t.v === "near" ? " Karar senin." : ""}</small>` : ""}`
  el.querySelector(".seal")?.remove()
  if (t.v) el.querySelector(".ans").insertAdjacentHTML("afterend", `<div class="seal ${t.v}">${SEAL[t.v]}</div>`)
}
const advice = (S) => { const t = answered(S); return !t ? "" : !t.a || t.v === "bad" ? "bad" : t.v === "good" ? "good" : "" }

// ---- kart öğesi: sıradaki k. kart (aynı soru atlanınca sırada iki kez bulunabilir → anahtar sıra numarası)
function cardEl(S, k) {
  const id = S.queue[k], c = S.cards[id] || { q: "(Bu soru havuzdan çıkarıldı.)", ans: "", ev: "" }
  const [c1, c2, ink, a] = S.pal[k % S.pal.length]
  const el = document.createElement("div")
  el.style.cssText = `--c1:${c1};--c2:${c2};--cink:${ink};--a:${a};--tx:${[5, 36.5, 68][k % 3]}%`
  // ön yüzde düzey ve konu çipi yok: yalnızca hiç görülmemiş kartın işareti; kulakta not ve sayfa
  const w = S.write || S.typed[id] ? c.w : null
  const hasEv = c.ev && c.ev.length  // kaynak cümleleri: birden çok bilgiye dayanan kartta hepsi
  const name = (c.where || "").endsWith(` · ${c.pl}`) ? c.where.slice(0, -c.pl.length - 3) : c.where  // ad kısalır, sayfa hep görünür
  const tab = c.pl || hasEv ? `<button class="tab" data-do="src" title="Notunda aç (kanıt cümleleri işaretli)">${ICON.book}<span>${name || "Notta aç"}</span>${c.pl ? `<b>${c.pl}</b>` : ""}</button>` : `<div class="tab"><span>${c.where || ""}</span></div>`
  const row = (label, body) => `<section><small>${label}</small>${body}</section>`
  const sol = c.sol && c.sol.length ? row("Çözüm", `<ol class="steps">${c.sol.map(s => `<li>${s}</li>`).join("")}</ol>`) : ""
  const ev = hasEv ? row("Notunda", `<div>${c.ev.map(x => `<div>${x}</div>`).join("")}</div>`) : ""
  el.innerHTML = `<div class="flip">
    <div class="face front ${c.len || ""}">${tab}${WAVES}${c.seen ? "" : '<span class="new">yeni</span>'}<div class="fq">${c.q}</div>
      ${w ? zone(S, w) : `<div class="hint">${matchMedia("(pointer: coarse)").matches ? "Dokun, kart dönsün" : `${KBD("Boşluk")} ya da tıkla, kart dönsün`}</div>`}</div>
    <div class="face back">${tab}<div class="bs"><div class="bhead"><div class="ans"><mark>${c.ans}</mark></div><div class="vd"></div></div>
      <div class="rows">${row("Soru", `<div class="q2">${c.q}</div>`)}${sol}${ev}</div></div></div>
  </div><div class="stamp good">Bildim</div><div class="stamp bad">Bilemedim</div>`
  el._w = w ? ` wrt ${c.len || ""}` : ""
  return el
}

// ---- sahne: açık kart ve arkasındaki üç kart (s0-s3) + görünmez s4. Geçişte kartlar yalnızca sınıf değiştirir; eksik kart
// (açılışta, karıştırınca) eklenir ve girişini @starting-style oynatır. s4 hareket bitince eklenir (settle)
function layout(root, S) {
  const deck = root.querySelector(".deck")
  const end = Math.min(S.queue.length, S.pos + 5)
  for (const [k, el] of S.els) if (k < S.pos || k >= end) { el.remove(); S.els.delete(k) }
  for (let k = S.pos; k < end; k++) {
    const slot = k - S.pos
    let el = S.els.get(k)
    if (!el) { if (slot === 4) continue; el = cardEl(S, k); S.els.set(k, el) }
    el.className = "card s" + slot + el._w + (slot === 0 && S.flipped ? " flipped" : "") + (S.typed[S.queue[k]]?.a && slot === 0 ? " typed" : "")
    el.style.zIndex = 20 - slot
    el.setAttribute("aria-hidden", slot ? "true" : "false")
    el.inert = slot > 0
    if (!el.isConnected) deck.appendChild(el)
  }
  verdict(S)
  hints(root, S)
  settle(root, S)
}

// Hareket bitince (boşta): s4'ü ekle ve uçuş için konumları ölç. Tuşa basıldığı karede ne yeni kartın yerleşimi ne
// de konum ölçümü (zorunlu yeniden yerleşim) yapılsın: ikisi o karede 3-10 ms tutuyordu
function settle(root, S) {
  clearTimeout(S.idleT)
  S.idleT = setTimeout(() => {
    const k = S.pos + 4
    if (k < S.queue.length && !S.els.has(k)) {
      const el = cardEl(S, k)
      el.className = "card s4" + el._w; el.inert = true; el.style.zIndex = 16; el.setAttribute("aria-hidden", "true")
      S.els.set(k, el); root.querySelector(".deck").appendChild(el)
    }
    if (!S.rects) measure(root, S)
    plain(S.cards[S.queue[S.pos]])
    panels(root, S)
  }, 650)
}

// Açık kartın yeri ve iki çekmecede yeni kartın duracağı yer (üst kenarları eşleşir). Pencere boyu değişince silinir
function measure(root, S) {
  const box = (sel) => { const b = root.querySelector(sel).getBoundingClientRect(); return b.width ? b : null }
  const d = box(".deck"), bad = box('[data-pile="bad"]'), good = box('[data-pile="good"]')
  if (!d) return S.rects = null
  const up = parseFloat(getComputedStyle(root.querySelector(".deck .done")).top) || 0
  const slot = (b) => b && { x: b.left + b.width / 2, y: b.bottom - 68, w: b.width - (innerWidth > 1400 ? 30 : 22) }
  S.rects = { card: { x: d.left + d.width / 2, y: d.top + up, w: Math.min(d.width, 900) }, bad: slot(bad), good: slot(good) }
  S.room = bad ? Math.max(3, Math.floor((bad.height - 24) / 40)) : 9
}

function hints(root, S) {
  root.querySelector(".acts").className = "acts" + (writing(S) ? " w1" : answered(S) ? ` w2 s${advice(S)}` : "")
  const c = S.cards[S.queue[S.pos]] || {}
  root.querySelector('[data-w="bad"]').textContent = S.pos < S.queue.length ? gap(c.gb ?? 0) : ""
  root.querySelector('[data-w="good"]').textContent = S.pos < S.queue.length ? gap(c.gg) : ""
  root.querySelector('[data-w="skip"]').textContent = S.pos < S.queue.length ? (S.skipped.has(S.queue[S.pos]) ? "sonraki oturuma" : "destenin sonuna") : ""
}

// ---- göstergeler: ilerleme, isabet, seri, yığın sayıları
function stats(S) {
  let good = 0, bad = 0, skip = 0, run = 0, best = 0
  for (const [, r] of S.log) {
    if (r === "good") { good++; run++; best = Math.max(best, run) } else if (r === "bad") { bad++; run = 0 } else skip++
  }
  return { good, bad, skip, streak: run, best }
}

function paint(root, S, bumped) {
  const T = stats(S), total = S.queue.length
  root.querySelector(".pos").textContent = `${Math.min(S.pos + 1, total)}`
  root.querySelector(".of").textContent = `/ ${total}`
  const bar = root.querySelector(".bar")
  if (!bar.children.length) bar.innerHTML = '<span class="good"></span><span class="bad"></span><span class="skip"></span>'
  for (const kind of ["good", "bad", "skip"]) bar.querySelector("." + kind).style.width = `${total ? 100 * T[kind] / total : 0}%`
  bar.title = `${T.good} bildim · ${T.bad} bilemedim · ${T.skip} atlandı · ${Math.max(0, total - S.pos)} kaldı`
  const acc = T.good + T.bad ? Math.round(100 * T.good / (T.good + T.bad)) : null
  root.querySelector(".accv").textContent = acc == null ? "–" : `%${acc}`
  const fg = root.querySelector(".ring .fg")
  fg.style.strokeDashoffset = 94.25 * (1 - (acc || 0) / 100)
  fg.style.stroke = acc == null ? "transparent" : acc >= 70 ? "#4CA57E" : acc >= 40 ? "#D9A23A" : "#D8735D"
  const fire = root.querySelector(".stat.fire")
  fire.classList.toggle("warm", T.streak >= 1 && T.streak < 5); fire.classList.toggle("hot", T.streak >= 5)
  if (bumped === "good" && T.streak > 0 && !reduced())
    fire.querySelector("b").animate([{ transform: "scale(1)" }, { transform: "scale(1.35)", offset: .4 }, { transform: "scale(1)" }], 450)
  root.querySelector(".strk").textContent = T.streak
  root.querySelector(".bestv").textContent = "seri"
  for (const kind of ["bad", "good"]) {
    root.querySelector(`[data-n="${kind}"]`).textContent = T[kind]
    root.querySelector(`[data-c="${kind}"]`).textContent = T[kind]
  }
  if (!bumped) panels(root, S)  // değerlendirmede: paneller hareket bitince (settle), ilk kare hafif kalsın
}

// çekmecenin etiketi: kartlar ne zaman geri gelecek
function panels(root, S) {
  for (const kind of ["bad", "good"]) {
    const gs = S.log.filter(([, r]) => r === kind).map(([id]) => (S.cards[id] || {}).gg).filter((x) => x != null)
    root.querySelector(`[data-note="${kind}"]`).textContent = !gs.length ? "" : kind === "bad" ? "bugün yine gelir" : `en erken ${gap(Math.min(...gs))}`
  }
}

const plain = (c) => { if (!c) return ""; if (c.txt == null) { const t = document.createElement("div"); t.innerHTML = c.q || ""; c.txt = t.textContent.trim().replace(/\s+/g, " ") } return c.txt }
// Kart çekmeceye: en yenisi önde (--d: 0), eskiler bir sıra arkaya kayar; sığmayanlar görünmez
function pileCard(root, S, kind, k, animate) {
  const pile = root.querySelector(`[data-pile="${kind}"]`), [c1, c2, ink] = S.pal[k % S.pal.length]
  const el = document.createElement("div"), all = [...pile.querySelectorAll(".pc")]
  el.className = "pc" + (animate ? " in" : "")
  el.style.cssText = `--c1:${c1};--c2:${c2};--cink:${ink};--d:0`
  el.innerHTML = `<span>${esc(plain(S.cards[S.queue[k]]))}</span>`
  pile.appendChild(el)
  all.forEach((x, i) => { const d = all.length - i; if (d > (S.room || 9)) return x.remove(); x.style.setProperty("--d", d); x.classList.toggle("out", d >= (S.room || 9)) })
}

// ---- değerlendirme: kart kendi yığınına uçar, arkadaki kart öne kayar (ikisi de transform: kasmaz)
function grade(root, S, result) {
  if (S.over || S.pos >= S.queue.length || result === "skip" && answered(S)) return
  if (writing(S) && result !== "skip") return result === "bad" ? reveal(root, S, { a: "", u: "", v: "bad", n: "" }) : focusIn(S)
  const k = S.pos, id = S.queue[k], el = S.els.get(k)
  S.els.delete(k)
  S.log.push([id, result])
  if (result === "skip" && !S.skipped.has(id)) { S.skipped.add(id); S.queue.push(id) }
  S.pos++
  S.flipped = false
  if (el) fly(root, S, el, result, k)  // önce ölçer (yerleşim temizken), sonra yazar
  if (!reduced()) root.querySelector(`[data-grade="${result}"]`).animate([{ transform: "scale(1)" }, { transform: "scale(.97)", offset: .4 }, { transform: "scale(1)" }], 300)
  layout(root, S)
  paint(root, S, result)
  focusIn(S)
  if (S.pos >= S.queue.length) {
    S.over = true
    root.classList.add("over")
    setTimeout(() => sync(S, true), reduced() ? 0 : 650)  // son kart yığına varsın, sonra özet
  } else sync(S, false, 700)
}

function fly(root, S, el, result, k) {
  if (reduced()) { el.remove(); if (result !== "skip") pileCard(root, S, result, k, false); return }
  if (!S.rects) measure(root, S)  // normalde boşta ölçülmüş olur
  const from = getComputedStyle(el).transform  // yalnızca stil (yerleşim değil): sürüklenmiş ya da hâlâ öne kayan kart
  el.classList.add("fly"); el.classList.remove("drag")
  const c = S.rects && S.rects.card, pr = S.rects && S.rects[result], start = from === "none" ? "translate3d(0,0,0)" : from
  let to, mid
  if (result === "skip") { to = "translate3d(0, -46px, 0) scale(.9)"; el.style.zIndex = 15 }  // destenin arkasına
  else if (c && pr) {  // önce çekmecenin üstüne, sonra içine: ön yüz kartın üstünde kaldığı için kart gerçekten içine düşer
    const s = pr.w / c.w, dx = pr.x - c.x
    el.style.zIndex = 40
    mid = `translate3d(${dx * .8}px, ${pr.y - c.y - 150}px, 0) rotate(${result === "good" ? 5 : -5}deg) scale(${s * 1.12})`
    to = `translate3d(${dx}px, ${pr.y - c.y}px, 0) rotate(0deg) scale(${s})`
  } else to = `translate3d(${result === "good" ? 120 : -120}%, 10%, 0) rotate(${result === "good" ? 18 : -18}deg)`  // dar ekran: kenardan çıkar
  const ms = result === "skip" ? 380 : 620
  const a = el.animate(mid ? [{ transform: start, opacity: 1, easing: "cubic-bezier(.45, 0, .4, 1)" }, { transform: mid, opacity: 1, offset: .56, easing: "cubic-bezier(.4, 0, .5, 1)" }, { transform: to, opacity: 1, offset: .88 }, { transform: to, opacity: 0 }]
    : [{ transform: start, opacity: 1 }, { transform: to, opacity: 0 }], { duration: ms, easing: mid ? "linear" : "cubic-bezier(.5, 0, .3, 1)", fill: "forwards" })
  if (result !== "skip") setTimeout(() => { if (root._s === S) pileCard(root, S, result, k, true) }, mid ? ms * .8 : 0)
  a.onfinish = () => el.remove()
}

function flip(root, S) {
  if (S.over) return
  if (writing(S)) return focusIn(S)  // yazmadan cevap görünmez ("Bilmiyorum" gösterir)
  S.flipped = !S.flipped
  const el = S.els.get(S.pos)
  if (el) el.classList.toggle("flipped", S.flipped)
}

function shuffle(root, S) {
  const from = S.pos + (answered(S) ? 1 : 0), rest = S.queue.slice(from)  // cevabı görülmüş kart yerinde kalır
  if (rest.length < 2) return toast(root, S, "Karıştırılacak başka kart kalmadı.")
  const first = rest[0]
  for (let t = 0; t < 6; t++) {  // ekrandaki kart değişsin (küçük destede rastlantıyla aynı kalabilir)
    for (let i = rest.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [rest[i], rest[j]] = [rest[j], rest[i]] }
    if (rest[0] !== first) break
  }
  S.queue.splice(from, rest.length, ...rest)
  if (from === S.pos) S.flipped = false
  for (const el of S.els.values()) {  // kartlar bir an yana savrulur, sonra yeni sırayla dağıtılır
    el.style.setProperty("--sx", `${(Math.random() * 2 - 1) * 70}px`); el.style.setProperty("--sr", `${(Math.random() * 2 - 1) * 9}deg`)
    el.classList.add("shuffle")
  }
  setTimeout(() => {
    for (const el of S.els.values()) el.remove()
    S.els.clear()
    layout(root, S); paint(root, S); focusIn(S)
  }, reduced() ? 0 : 260)
  toast(root, S, `Kalan ${rest.length} kart karıştırıldı.`)
  sync(S, false, 600)
}

function toast(root, S, text) {
  const t = root.querySelector(".toast")
  t.textContent = text; t.classList.add("on")
  clearTimeout(S.toastT); S.toastT = setTimeout(() => t.classList.remove("on"), 2200)
}

// Python'a destenin durumu: sıra ve değerlendirme günlüğü (birikimli; Python yalnızca yeni satırları yazar)
// later (ms): değerlendirmeden sonra haber kart uçarken değil, hareket bitince gider (Streamlit'in yeniden çalışması ve
// verinin işlenmesi animasyonun ortasında ana iş parçacığını meşgul etmesin); art arda değerlendirmeler tek haberde birleşir
function sync(S, ended, later) {
  clearTimeout(S.syncT); S.syncT = 0
  const send = () => { S.syncT = 0; S.send("sync", { tok: S.tok, queue: S.queue, log: S.log, ended: !!ended, write: S.write,
    typed: Object.fromEntries(Object.entries(S.typed).filter(([, t]) => t.a).map(([id, t]) => [id, [t.a, t.u]])) }) }
  if (later) S.syncT = setTimeout(send, later); else send()
}

function flush(S) { if (S.syncT) sync(S) }  // bekleyen haber hemen (sayfadan ayrılmadan önce)

// ---- sürükleme: sola bilemedim, sağa bildim; az sürüklenip bırakılırsa yerine döner; hiç sürüklenmezse çevirir
function drag(root, S) {
  const deck = root.querySelector(".deck")
  deck.onpointerdown = (e) => {
    if (e.button !== 0 || S.over || e.target.closest("button")) return
    if (writing(S)) { if (!e.target.closest(".wi")) { e.preventDefault(); focusIn(S) } return }  // yazarken sürükleme ve çevirme yok
    const bs = e.target.closest(".bs")  // arka yüzün kaydırma çubuğu sürüklenmesin
    if (bs && e.offsetX > bs.clientWidth) return
    const el = S.els.get(S.pos)
    if (!el || !el.contains(e.target)) return
    S.dr = { x: e.clientX, y: e.clientY, el, moved: false, id: e.pointerId }
  }
  deck.onpointermove = (e) => {
    const d = S.dr
    if (!d || e.pointerId !== d.id) return
    const dx = e.clientX - d.x, dy = e.clientY - d.y
    if (!d.moved) {
      if (Math.hypot(dx, dy) < 8) return
      d.moved = true
      d.el.classList.add("drag")
      try { deck.setPointerCapture(e.pointerId) } catch (_) {}
    }
    d.dx = dx
    if (!d.raf) d.raf = requestAnimationFrame(() => {
      d.raf = 0
      d.el.style.transform = `translate3d(${d.dx}px, ${dy * .2}px, 0) rotate(${d.dx * .035}deg)`
      root.classList.toggle("togood", d.dx > 60); root.classList.toggle("tobad", d.dx < -60)
      d.el.style.setProperty("--g", Math.max(0, Math.min(1, d.dx / 130)).toFixed(2))
      d.el.style.setProperty("--b", Math.max(0, Math.min(1, -d.dx / 130)).toFixed(2))
    })
  }
  const up = (e) => {
    const d = S.dr
    if (!d || e.pointerId !== d.id) return
    S.dr = null
    if (d.raf) cancelAnimationFrame(d.raf)
    root.classList.remove("togood", "tobad")
    if (!d.moved) { if (e.type === "pointerup") flip(root, S); return }
    const dx = e.clientX - d.x
    if (Math.abs(dx) > 120 && e.type === "pointerup") return grade(root, S, dx > 0 ? "good" : "bad")
    d.el.classList.remove("drag")  // yerine yaylanarak döner (s0 geçişi)
    d.el.style.transform = ""; d.el.style.removeProperty("--g"); d.el.style.removeProperty("--b")
  }
  deck.onpointerup = up
  deck.onpointercancel = up
}

function init(root, data) {
  const S = root._s = {
    tok: data.tok, title: data.title, cards: data.cards, pal: data.pal, queue: [...data.queue], log: data.log.map(x => [...x]),
    skipped: new Set(data.skipped || []), started: data.started, els: new Map(), flipped: !!data.flip, over: false,
    write: !!data.write, units: data.units || [], typed: { ...(data.typed || {}) },
  }
  S.pos = Math.min(S.log.length, S.queue.length)
  if (answered(S)) S.flipped = true
  root.dataset.tok = data.tok
  if (root._ro) root._ro.disconnect()
  root._ro = new ResizeObserver(() => { S.rects = null; settle(root, S) })  // pencere boyu değişti: konumları yeniden ölç
  root._ro.observe(root)
  root.classList.remove("over")
  root.innerHTML = frame(S)
  measure(root, S)
  S.log.forEach(([, r], k) => { if (r !== "skip") pileCard(root, S, r, k, false) })
  layout(root, S)
  paint(root, S)
  drag(root, S)
  requestAnimationFrame(() => focusIn(S))
  root.onclick = (e) => {
    const g = e.target.closest("[data-grade]"), b = e.target.closest("[data-do]"), u = e.target.closest("[data-unit]")
    if (u) {
      const el = S.els.get(S.pos), t = el.querySelector(".wu")
      el.dataset.unit = u.dataset.unit; t.textContent = u.dataset.unit; t.classList.remove("no")
      for (const x of el.querySelectorAll("[data-unit]")) if (x !== el) x.classList.toggle("on", x === u)
      return focusIn(S)
    }
    if (g) { g.blur(); return grade(root, S, g.dataset.grade) }
    if (!b) return
    b.blur()
    const act = b.dataset.do
    if (act === "check") check(root, S)
    else if (act === "dunno") grade(root, S, "bad")
    else if (act === "write") {
      S.write = !S.write
      b.setAttribute("aria-pressed", S.write)
      for (const [k, el] of S.els) if (!S.typed[S.queue[k]]) { el.remove(); S.els.delete(k) }
      layout(root, S); focusIn(S); sync(S, false, 300)
    }
    else if (act === "shuffle") shuffle(root, S)
    else if (act === "end") { S.over = true; sync(S, true) }
    else if (act === "leave") { flush(S); S.fire("act", "leave") }
    else if (act === "src") { flush(S); S.fire("act", "src|" + S.queue[S.pos]) }
  }
}

export default function (component) {
  const { data, parentElement, setStateValue, setTriggerValue } = component
  const root = parentElement.querySelector(".fx")
  if (!root || !data || !data.tok) return
  if (root.dataset.tok !== data.tok) init(root, data)  // aynı oturum: yeniden çizme (kartlar, animasyonlar yerinde kalsın)
  const S = root._s
  S.send = setStateValue
  S.fire = setTriggerValue
  for (const [id, t] of Object.entries(data.typed || {})) if (!S.typed[id]?.v) S.typed[id] = t  // sonuçlar geldi
  if (S.els.size && answered(S)) { verdict(S); hints(root, S) }
  const tick = () => { const c = root.querySelector(".clock"); if (c) c.textContent = mmss(Date.now() / 1000 - S.started) }
  clearInterval(S.tick); tick(); S.tick = setInterval(tick, 1000)
  if (root._onkey) window.removeEventListener("keydown", root._onkey, true)
  root._onkey = (e) => {
    if (!root.isConnected) return
    const t = e.composedPath()[0]
    if (t && t.classList?.contains("wi") && e.key === "Enter" && !e.repeat) { e.preventDefault(); e.stopPropagation(); return check(root, S) }
    if (t && t.classList?.contains("wi") && e.key === "ArrowDown") { e.preventDefault(); e.stopPropagation(); return grade(root, S, "skip") }
    if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || e.ctrlKey || e.metaKey || e.altKey || e.repeat && (e.key === " " || e.key === "Enter")) return
    if (document.querySelector('[data-testid="stDialog"]')) return
    const k = e.key
    if (t && t.tagName === "BUTTON" && (k === " " || k === "Enter")) return  // Tab ile seçilmiş düğme kendi işini yapsın
    if (k === "Enter" && advice(S)) grade(root, S, advice(S))  // damganın önerdiği sonuç; "neredeyse"de öğrenci seçer
    else if (k === " " || k === "Enter" && !answered(S) || k === "ArrowUp") flip(root, S)
    else if (k === "ArrowLeft" || k === "1") grade(root, S, "bad")
    else if (k === "ArrowDown" || k === "2") grade(root, S, "skip")
    else if (k === "ArrowRight" || k === "3") grade(root, S, "good")
    else if (k === "k" || k === "K") shuffle(root, S)
    else return
    e.preventDefault(); e.stopPropagation()
  }
  window.addEventListener("keydown", root._onkey, true)
  return () => { window.removeEventListener("keydown", root._onkey, true); clearInterval(S.tick) }
}
"""

_DECK = Component("nr_flashcards", html=_HTML, css=_CSS, js=_JS)


def deck(key: str, data: dict):
    """Oturum ekranını çizer. data: tok (oturum belirteci), title, cards {kimlik: görünüm}, queue, log [[kimlik, sonuç]],
    skipped, started, pal (kart renkleri), write (yazarak), units (birim tablosu), typed {kimlik: {a, u, v, n}},
    flip (önizleme: ilk kart çevrili). Kartın "w" alanı (typed.spec) varsa cevabı yazılabilir. Dönen değerde .act: "leave" | "src|kimlik"
    (tetik, bir çalıştırmalık); destenin durumu st.session_state[key]['sync']'te (bileşeni çağırmadan önce okunur)."""
    return _DECK(key=key, data=data, default={"sync": None}, on_sync_change=lambda: None, on_act_change=lambda: None)
