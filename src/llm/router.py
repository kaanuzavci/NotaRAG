"""Tüm LLM çağrılarının geçtiği tek kapı: rol → model zinciri, kota, önbellek, hız ayarı.

    from src.llm.router import call
    r = call("vision", prompt, image=jpeg_bytes)          # r.text, r.model, r.cached
    r = call("generate", prompt, json_mode=True)

Hata politikası (internet ve kota israfını önlemek için):
  günlük kota (429 'PerDay' / 'per day')  → model bugün için "dolu" işaretlenir, sıradakine geçilir
  dakikalık sınır (429 'PerMinute' / TPM) → önerilen süre beklenip aynı model 1 kez daha denenir
  sunucu yoğun / iç hata (500, 502-504)   → aynı modeli zorlamadan sıradakine geçilir
  model yok (404)                         → bugün için kullanılamaz işaretlenir
  faturalandırma kapalı (403, Vertex)     → bugün için kullanılamaz (deneme bitti / kredi tükendi)
Vertex (ücretli, deneme kredisi): her başarılı çağrının harcaması ledger.spend'e yazılır; tavanı aşacak ya da
bitiş gününden sonraki çağrı hiç yapılmaz (ledger.vertex_open) → zincir ücretsiz modellerle sürer.
Görüntülü çağrıda o gün hiç kullanılmamış modele önce küçük bir metin yoklaması yapılır; böylece
kotası dolu bir modele görüntü (~150 KB) boşuna yüklenmez.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass

from src import config
from src.llm import ledger
from src.llm.models import MODELS, ROLES, reasoning


class AllModelsExhausted(RuntimeError):
    """Roldeki tüm modellerin günlük kotası dolu ya da hepsi geçici olarak kullanılamıyor.

    transient=True: hiçbir model kota yüzünden değil, geçici sebeple (sağlayıcı yoğun 503, dakikalık sınır,
    ağ) cevap vermedi → kısa bekleyip AYNI modelle tekrar denemek doğru; kota doldu sanılıp yedeğe geçilmez.
    """

    def __init__(self, msg: str, kinds: list[str] | None = None, retry_in: float = 0.0):
        super().__init__(msg)
        self.kinds = kinds or []
        self.transient = bool(self.kinds) and all(k in ("busy", "minute", "network") for k in self.kinds)
        self.retry_in = retry_in  # zincirdeki ilk modelin yeniden kullanılabileceği süre (sn); bilinmiyorsa 0


class BudgetExceeded(RuntimeError):
    """Deneyin sert harcama tavanı doldu (NOTARAG_TAVAN_USD). AllModelsExhausted değildir: hiçbir bekleme ya da yedek
    yolu onu yakalamaz, betik durur."""


_held = [0.0]  # yolda olan ücretli çağrılara ayrılan pay (USD); yalnızca sert tavan verilmişken
_held_lock = threading.Lock()


def check_budget() -> None:
    """Deney tavanı. NOTARAG_TAVAN_USD verilmişse, tavanın başladığı andaki toplam harcamadan (NOTARAG_TAVAN_TABAN; yoksa
    bu süreçteki ilk denetimde konur ve sonra başlatılan alt süreçlere geçer) bu yana harcanan tavanı aştıysa yeni
    çağrı yapılmaz. Harcama defteri ortak olduğu için alt süreçler (sınav istekleri) birlikte sayılır. Yolda olan
    çağrılar: hold_budget."""
    hold_budget(None)


def hold_budget(model: str | None) -> float:
    """check_budget + yolda olan çağrıların payı. Ücretli modelin çağrısından önce en pahalı tutarı (ledger.typical_usd)
    ayrılır; harcanan + ayrılan + bu çağrı tavanı aşacaksa çağrı yapılmaz. Dönen pay, çağrı bitince release_budget
    ile geri verilir. Pay süreç içidir: aynı anda çalışan başka sürecin yoldaki çağrıları görülmez, tek çağrı da
    olağandan pahalı çıkabilir; o kadar aşabilir."""
    cap = os.environ.get("NOTARAG_TAVAN_USD")
    if not cap:
        return 0.0
    share = ledger.typical_usd(model) if model and MODELS[model].price else 0.0
    with _held_lock:
        base = float(os.environ.setdefault("NOTARAG_TAVAN_TABAN", str(ledger.spend_usd())))
        spent = ledger.spend_usd() - base
        if spent >= float(cap) or (share and spent + _held[0] + share > float(cap)):
            raise BudgetExceeded(f"deney tavanı doldu: {spent:.3f} $ harcandı, {_held[0]:.3f} $ yolda, "
                                 f"bu çağrı ~{share:.3f} $ / tavan {float(cap):.2f} $")
        _held[0] += share
    return share


def release_budget(share: float) -> None:
    if share:
        with _held_lock:
            _held[0] = max(0.0, _held[0] - share)


@dataclass
class Result:
    text: str
    model: str
    cached: bool
    thoughts: int = 0  # modelin gizli düşünme token'ları (Gemini/Gemma bildiriyorsa; önbellekten gelen yanıtta 0)


_throttle = ledger.Throttle()
_clients: dict[str, object] = {}
# Son çağrının sağlayıcının bildirdiği gerçek token kullanımı (gpt-oss'un gizli akıl yürütme token'ları dahil).
# Tahmin (karakter/3) bunları saymıyordu; kota hesabı artık gerçek değerle yapılır. cached: sağlayıcının istem
# önbelleğinden okuduğu giriş token'ları (tokens'ın içinde; ledger.prompt_cache). thoughts: düşünme token'ları
# (zorluk ölçümünde "gereken çaba" sinyali, src/simulate.py) in / out: girdi ve çıktı (düşünme dahil) token'ları
# ayrı: Vertex'te fiyatları farklı (ledger.record_spend) İş parçacığına özel: sınav isteği soruları paralel doğrular
# (request._Flow.settle); ortak bir sözlükte paralel çağrılar birbirinin token ve harcama kaydını ezerdi.


class _PerThread:
    """Sözlük gibi kullanılır; her iş parçacığının kendi kopyası vardır."""

    def __init__(self) -> None:
        self._local = threading.local()

    def _d(self) -> dict[str, int]:
        if not hasattr(self._local, "d"):
            self._local.d = {"tokens": 0, "cached": 0, "thoughts": 0, "in": 0, "out": 0}
        return self._local.d

    def __getitem__(self, k: str) -> int:
        return self._d()[k]

    def __setitem__(self, k: str, v: int) -> None:
        self._d()[k] = v

    def update(self, *a, **kw) -> None:
        self._d().update(*a, **kw)

    def get(self, k: str, default=None):
        return self._d().get(k, default)


_last_usage = _PerThread()
GEMINI_TIMEOUT_MS = 600_000


def _gemini():
    if "gemini" not in _clients:
        from google import genai
        # Zaman aşımı şart: yoksa kopan bağlantıda çağrı sonsuza dek asılı kalıyor. 10 dk: düşünmeli uzun üretim çağrısına
        # yeter. Aşılınca httpx ReadTimeout → 'network' → kısa bekleme, bir kez daha, sonra sıradaki model.
        from google.genai import types
        _clients["gemini"] = genai.Client(api_key=config.GEMINI_API_KEY,
                                          http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS))
    return _clients["gemini"]


def _vertex():
    """Vertex AI istemcisi: aynı google-genai kütüphanesi, kimlik servis hesabı dosyasından (secrets/vertex.json)."""
    if "vertex" not in _clients:
        from google import genai
        from google.genai import types
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_file(
            config.VERTEX_KEY_FILE, scopes=["https://www.googleapis.com/auth/cloud-platform"])
        _clients["vertex"] = genai.Client(vertexai=True, project=creds.project_id, location=config.VERTEX_LOCATION,
                                          credentials=creds, http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS))
    return _clients["vertex"]


def _groq():
    if "groq" not in _clients:
        from groq import Groq
        _clients["groq"] = Groq(api_key=config.GROQ_API_KEY, max_retries=0)
    return _clients["groq"]


# OpenAI uyumlu sağlayıcılar: model adı "<sağlayıcı>/<sağlayıcının model kimliği>" (ör. "openrouter/qwen/qwen3.8-27b:free")
_OPENAI_COMPAT = {
    "openrouter": ("https://openrouter.ai/api/v1", lambda: config.OPENROUTER_API_KEY),
    "cerebras": ("https://api.cerebras.ai/v1", lambda: config.CEREBRAS_API_KEY),
    "mistral": ("https://api.mistral.ai/v1", lambda: config.MISTRAL_API_KEY),
    "groqcompat": ("https://api.groq.com/openai/v1", lambda: config.GROQ_API_KEY),  # yalnızca bağlantı testi
}


def has_key(model: str) -> bool:
    """Modelin sağlayıcı anahtarı tanımlı mı? (Anahtarı olmayan sağlayıcının modeli zincirde atlanır.)"""
    spec = MODELS.get(model)
    if spec is None:
        return False
    if spec.provider in _OPENAI_COMPAT:
        return bool(_OPENAI_COMPAT[spec.provider][1]())
    if spec.provider == "vertex":
        return config.VERTEX_KEY_FILE.exists()
    return bool(config.GEMINI_API_KEY if spec.provider == "gemini" else config.GROQ_API_KEY)


def _vertex_openai(api_model: str) -> tuple[str, str, str]:
    """Vertex'teki açık modeller (Model Garden MaaS, ör. openai/gpt-oss-120b-maas): OpenAI uyumlu uç nokta, kimlik
    aynı servis hesabından (OAuth token; süresi dolunca yenilenir) → (adres, model, token)."""
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    creds = _clients.get("vertex_creds")
    if creds is None:
        creds = service_account.Credentials.from_service_account_file(
            config.VERTEX_KEY_FILE, scopes=["https://www.googleapis.com/auth/cloud-platform"])
        _clients["vertex_creds"] = creds
    if not creds.valid:
        creds.refresh(Request())
    base = (f"https://aiplatform.googleapis.com/v1/projects/{creds.project_id}/locations/{config.VERTEX_LOCATION}"
            "/endpoints/openapi")
    return base, api_model, creds.token


def _no_test(what: str, transport) -> None:
    """Testten gerçek ağ çağrısı yok. Ağa çıkan son noktada (httpx.post, Gemini / Groq istemcisi) bakılır: gerçek
    kütüphaneyse engellenir; testin sahtesi (kendi modülünde tanımlı) geçer."""
    mod = getattr(transport, "__module__", "") or ""
    mod = mod if callable(transport) and not hasattr(transport, "models") and not hasattr(transport, "chat") \
        else type(transport).__module__
    if os.environ.get("NOTARAG_TEST") and mod.split(".")[0] in ("httpx", "google", "groq", "openai"):
        raise RuntimeError(f"test sırasında gerçek model çağrısı engellendi: {what}")


def _call_openai_compat(model: str, prompt: str, json_mode: bool, max_tokens: int, temperature: float,
                        image: bytes | None = None, effort: str = "medium",
                        endpoint: tuple[str, str, str] | None = None) -> str:
    """OpenRouter / Cerebras / Mistral: OpenAI uyumlu /chat/completions (ek kütüphane yok; httpx zaten kurulu).
    endpoint: (adres, model, token) — Vertex'teki açık modeller için (_vertex_openai)."""
    if endpoint:
        base, api_model, token = endpoint
    else:
        provider, api_model = model.split("/", 1)
        base, key = _OPENAI_COMPAT[provider]
        token = key()
    content: str | list = prompt
    if image is not None:
        import base64
        content = [{"type": "text", "text": prompt},
                   {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image).decode()}}]
    body: dict = {"model": api_model, "messages": [{"role": "user", "content": content}],
                  "max_tokens": max_tokens, "temperature": temperature}
    # Zorunlu JSON modu (response_format) iki modelde cevabı bozuyor; istemler zaten 'yalnızca JSON' istiyor:
    # - Nemotron (OpenRouter) cevap yazamadan sınıra dayanıyordu (finish=length, içerik '{}'); modsuz aynı istem 288
    #   token'da doğru JSON verdi.
    # - Vertex'teki gpt-oss '{"final{"' yazıp yüzlerce boş satırla 2000 token'lık sınırı dolduruyordu; modsuz aynı istem
    #   doğru cevap verdi.
    forced = json_mode and "nemotron" not in api_model and not (endpoint and "gpt-oss" in api_model)
    if forced:
        body["response_format"] = {"type": "json_object"}
    if "gpt-oss" in api_model:
        body["reasoning_effort"] = effort
        body["max_tokens"] = max(max_tokens, 2000)
    # Vertex'teki açık modeller arada bir isteği yanıtsız bekletiyor: zaman aşımı → ağ hatası sayılır, bir kez yeniden
    # denenir, sonra zincirde sıradakine geçilir. 45 sn yavaş anlarda doğru cevabı da kesiyordu → 120 sn. Takılan istek
    # yedekli istekle kısalır (_post, HEDGE_AFTER).
    headers = {"Authorization": f"Bearer {token}", "X-Title": "NotaRAG"}
    r, hedged = _post(f"{base}/chat/completions", body, headers, 120 if endpoint else 180,
                      HEDGE_AFTER if endpoint else None)
    if r.status_code >= 400:
        raise RuntimeError(f"{r.status_code} {r.text[:600]}")
    data = r.json()
    if data.get("error"):  # OpenRouter bazı hataları 200 ile döndürür
        raise RuntimeError(f"{data['error'].get('code', '')} {json.dumps(data['error'], ensure_ascii=False)[:600]}")
    usage = data.get("usage") or {}
    _last_usage["tokens"] = int(usage.get("total_tokens", 0) or 0)
    _last_usage["cached"] = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0)
    _last_usage["in"] = int(usage.get("prompt_tokens", 0) or 0)  # ücretli sağlayıcıda harcama (Vertex açık modeller)
    _last_usage["out"] = int(usage.get("completion_tokens", 0) or 0)
    if hedged:  # yarıda bırakılan istek de ücretleniyor: harcamaya aynı tutar eklenir (tavan temkinli tarafta kalsın)
        _last_usage["in"], _last_usage["out"] = 2 * _last_usage["in"], 2 * _last_usage["out"]
    text = (data["choices"][0]["message"].get("content") or "")
    if isinstance(text, list):  # Mistral'ın akıl yürütmeli modelleri: [{"type": "thinking", …}, {"type": "text", "text": …}]
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict) and p.get("type") == "text")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if json_mode and not forced:  # modsuz cevap JSON'u ```json … ``` içine koyabiliyor; çerçeveliyken önbelleğe yazılmazdı
        text = _FENCE.sub(r"\1", text).strip()
    return text


_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S)

# Yedekli istek (Vertex açık modeller): ilk istek HEDGE_AFTER sn içinde dönmezse aynısı bir kez daha gönderilir, önce
# başarıyla dönen kullanılır. 2026-10-17 ölçümü: JSON ayarı kapatıldıktan sonra bozuk cevap kalmadı ama yedeksiz
# çağrıların ~%20'si 120 sn'de yanıtsız kesildi; aynı istem hemen yeniden gönderilince 3-10 sn'de döndü (sunucu
# tarafında takılan istek). Yedekli 20 soruda (60 çağrı): yedek 23 kez gitti, 14'ünde önce o döndü; başarılı
# denemelerin medyanı 29 sn, %90'ı ≤ 62 sn; soru başına ~131 sn → ~96 sn. Ek maliyet yedek başına ~0,0005 $.
HEDGE_AFTER = 40
hedge_stats = {"sent": 0, "won": 0}  # yedek istek kaç kez gönderildi / kaçında önce o döndü (teşhis için)


def _post(url: str, body: dict, headers: dict, timeout: float, hedge: float | None):
    """→ (yanıt, yedekli mi). hedge=None: tek istek (eski davranış). İki istek de başarısızsa ilk hata/yanıt döner."""
    import httpx

    _no_test(url, httpx.post)
    if not hedge:
        return httpx.post(url, json=body, timeout=timeout, headers=headers), False
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

    pool = ThreadPoolExecutor(2)
    send = lambda: httpx.post(url, json=body, timeout=timeout, headers=headers)  # noqa: E731
    try:
        futs = [pool.submit(send)]
        if not wait(futs, timeout=hedge)[0]:
            futs.append(pool.submit(send))
            hedge_stats["sent"] += 1
        pending, failed = set(futs), []
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for f in sorted(done, key=futs.index):
                try:
                    r = f.result()
                except Exception as e:  # zaman aşımı ya da bağlantı: öbür istek hâlâ dönebilir
                    failed.append(e)
                    continue
                if r.status_code < 400:
                    hedge_stats["won"] += futs.index(f) == 1
                    return r, len(futs) > 1
                failed.append(r)
        first = failed[0]
        if isinstance(first, Exception):
            resp = next((x for x in failed if not isinstance(x, Exception)), None)
            if resp is None:
                raise first
            first = resp
        return first, len(futs) > 1
    finally:
        pool.shutdown(wait=False, cancel_futures=True)  # geride kalan istek kendi zaman aşımında kapanır


def _call_gemini(model: str, prompt: str, image: bytes | None, json_mode: bool, max_tokens: int,
                 temperature: float, think: str | None = None, client=None) -> str:
    """AI Studio (varsayılan istemci) ya da Vertex (client=_vertex(), model sağlayıcı öneki olmadan)."""
    from google.genai import types

    cfg = {"temperature": temperature, "max_output_tokens": max_tokens,
           "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True)}
    if json_mode:
        cfg["response_mime_type"] = "application/json"
    if think:  # Gemma 4: 'minimal' (düşünmeden cevap) ya da 'high'; düşünme bütçesi (thinking_budget) desteklenmiyor
        cfg["thinking_config"] = types.ThinkingConfig(thinking_level=think)
    elif model.startswith("gemini-2.5"):
        cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
    contents = [types.Part.from_bytes(data=image, mime_type="image/jpeg"), prompt] if image else prompt
    cl = client or _gemini()
    _no_test(model, cl)
    r = cl.models.generate_content(model=model, contents=contents, config=types.GenerateContentConfig(**cfg))
    u = r.usage_metadata
    _last_usage["tokens"] = int(getattr(u, "total_token_count", 0) or 0)
    _last_usage["thoughts"] = int(getattr(u, "thoughts_token_count", 0) or 0)
    _last_usage["in"] = int(getattr(u, "prompt_token_count", 0) or 0)
    _last_usage["out"] = int(getattr(u, "candidates_token_count", 0) or 0) + _last_usage["thoughts"]
    return (r.text or "").strip()


def _call_groq(model: str, prompt: str, json_mode: bool, max_tokens: int, temperature: float,
               image: bytes | None = None, effort: str = "medium") -> str:
    kw = {"response_format": {"type": "json_object"}} if json_mode else {}
    content: str | list = prompt
    if image is not None:  # OpenAI uyumlu çok parçalı mesaj (yalnızca vision=True modeller)
        import base64
        content = [{"type": "text", "text": prompt},
                   {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image).decode()}}]
    if "gpt-oss" in model:
        # Gizli akıl yürütme token'ları max_tokens'tan düşer; düşük sınırda cevaba yer kalmayabiliyor
        # (pilotta 300 token'lık bağlamsız testte boş JSON → 400 json_validate_failed).
        kw["reasoning_effort"] = effort
        max_tokens = max(max_tokens, 2000)
    if "qwen" in model and json_mode:
        # qwen düşünen model: düşüncesi varsayılan olarak cevabın içinde (<think>…) ve token sınırından düşüyor. JSON modunda
        # Groq çıktıyı denetlediği için doğrulama iki kez json_validate_failed verip zinciri düşürüyordu. Düşünce ayrı
        # tutulur (hidden) ve ona yer bırakılır (gpt-oss gibi en az 2000).
        kw["reasoning_format"] = "hidden"
        max_tokens = max(max_tokens, 2000)
    cl = _groq()
    _no_test(model, cl)
    r = cl.chat.completions.create(
        model=model, messages=[{"role": "user", "content": content}],
        max_tokens=max_tokens, temperature=temperature, **kw)
    _last_usage["tokens"] = int(getattr(r.usage, "total_tokens", 0) or 0)
    # Groq istem önbelleği (yalnızca gpt-oss): birebir aynı önek (talimat + Context) art arda gelirse okunur
    _last_usage["cached"] = int(getattr(getattr(r.usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0)
    text = r.choices[0].message.content or ""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


_ESCAPE = re.compile(r'\\(["\\/bfnrtu]?)')


def parse_json(text: str):
    r"""json.loads; LaTeX ters bölüsü kaçışsız gelmişse ("$\\pi$" yerine "$\pi$") geçersiz kaçışlar onarılıp yeniden
    denenir. 2026-10-16: Argon'un GA notu için yazdığı 3 zor soru bütünüyle "invalid_json" diye reddedildi."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(_ESCAPE.sub(lambda m: m.group(0) if m.group(1) else "\\\\", text))


def _valid_json(text: str) -> bool:
    """Önbelleğe alınacak JSON: ayrıştırılabilir (parse_json'un onarımıyla) VE boş değil ('{}' sınıra dayanmış
    cevaptır; Nemotron JSON modunda böyle dönüyordu ve önbellekten her seferinde aynı boş cevap okunuyordu)."""
    try:
        return bool(parse_json(text))
    except (json.JSONDecodeError, TypeError):
        return False


def parse_wait(s: str) -> float:
    """'retry in 57.2s', 'try again in 10m28.992s', 'try again in 1h2m3s' → saniye (yoksa 0)."""
    m = re.search(r"(?:retry|try again) in ((?:\d+h)?(?:\d+m)?(?:[\d.]+s)?)", s)
    if not m or not m.group(1):
        return 0.0
    parts = {unit: value for value, unit in re.findall(r"([\d.]+)([hms])", m.group(1))}
    return float(parts.get("h", 0)) * 3600 + float(parts.get("m", 0)) * 60 + float(parts.get("s", 0))


def _classify(err: Exception) -> tuple[str, float]:
    """('daily' | 'minute' | 'busy' | 'missing' | 'json' | 'other', bekleme_sn)

    'daily' + bekleme > 0: Groq'un kayan token/gün penceresi ("try again in 10m28s") → model yalnızca o süre
    bekletilir. 'daily' + 0: Gemini'nin takvim günü kotası → model o gün için kapatılır.
    """
    s = str(err)
    wait = parse_wait(s)
    # Ağ kesintisi (telefon hotspot'unda sık): kota değil → kısa bekleyip aynı modeli tekrar dene. "Server disconnected
    # without sending a response" (httpx RemoteProtocolError) de böyle İnternet tamamen gidince httpx 'ConnectError:
    # [Errno 11001] getaddrinfo failed' (DNS) veriyor; 'Connection' aranınca yakalanmıyor, 'other' sayılıp süreci
    # çökertiyordu
    if (any(x in type(err).__name__ for x in ("Timeout", "Connect", "RemoteProtocol"))
            or any(x in s.lower() for x in ("timed out", "disconnected", "getaddrinfo", "name or service not known",
                                            "temporary failure in name resolution"))):
        return "network", 15
    if "429" in s or "RESOURCE_EXHAUSTED" in s or "rate_limit" in s.lower():
        if "PerDay" in s or "per day" in s.lower() or "per-day" in s.lower() or "(RPD)" in s or "(TPD)" in s:
            return "daily", (wait if "(TPD)" in s or "(RPD)" in s else 0)
        return "minute", wait or 30
    # 504 DEADLINE_EXCEEDED: Gemini yükteyken uzun üretim sunucu tarafında zaman aşımına düşüyor → yoğunluk; 'other'
    # sayılınca yükseltilip zorluk pilotunu çökertti
    if any(x in s for x in ("503", "UNAVAILABLE", "500", "INTERNAL", "502", "504", "DEADLINE_EXCEEDED", "overloaded")):
        return "busy", 0
    # OpenRouter'ın arkasındaki sağlayıcı kapalı: 400 "Provider returned error … DEGRADED function cannot be invoked".
    # İstek hatası değil, kesinti → sıradaki model; 'other' sayılınca ölçüm süreci çöküyordu
    if "DEGRADED" in s or "Provider returned error" in s:
        return "busy", 0
    # Vertex: deneme bitti ya da kredi tükendi → faturalandırma kapalı; bugün için kapat (kota hatası gibi)
    if ("403" in s or "PERMISSION_DENIED" in s) and "billing" in s.lower():
        return "daily", 0
    if "404" in s or "NOT_FOUND" in s or "model_not_found" in s:
        return "missing", 0
    if "json_validate_failed" in s:
        return "json", 0
    return "other", 0


def _sync_used(model: str, err: Exception) -> None:
    """Groq'un TPD hatası gerçek kullanımı söyler ('Limit 200000, Used 198765'): kendi kaydımız eksikse
    (ör. kayıt tutulmaya başlamadan önceki çağrılar) farkı ekleyerek kota tahminini gerçeğe eşitle."""
    m = re.search(r"Used (\d+)", str(err))
    if m:
        ledger.record_sync(model, int(m.group(1)))  # istem önbelleği ölçümü: python -m src.llm.capacity gösterir
        gap = int(m.group(1)) - ledger.tokens_24h(model)
        if gap > 0:
            ledger.record_correction(model, gap)


# Gemini'de başarısız (503 "yoğun") istek de günlük istek kotasından düşüyor: 2026-10-06'da 0 başarılı istek ve ~20
# '503' denemesinden sonra Google iki modeli de "günlük kota doldu" diye kapattı. Gemini'nin günlük istek sınırlı
# modellerinde (rpd) yoğunluk: deneme sayaca yazılır, aynı model hemen yeniden sorulmaz, artan sürelerle kapatılır
# (15 → 30 → 60 → 120 dk). Öbürleri (Groq, Gemma) eskisi gibi kısa bekleyip dener.
BUSY_COOLDOWN = 900
_busy_streak: dict[str, int] = {}


def _busy_rpd(model: str) -> bool:
    """Gemini'nin günlük istek sınırlı modelinde yoğunluk → sayaca yaz + kapat (True). Öbürlerinde False (kısa bekle)."""
    spec = MODELS[model]
    if spec.provider != "gemini" or spec.rpd is None:
        return False
    n = _busy_streak.get(model, 0)
    _busy_streak[model] = n + 1
    ledger.record(model, 0)
    ledger.set_cooldown(model, BUSY_COOLDOWN * 2 ** min(n, 3))
    return True


# Yanıtsız kalan model (bağlantı açılıyor, yanıt gelmiyor: ReadTimeout). 2026-10-17 03:00'te Vertex gpt-oss her
# çağrıda 45 sn bekletip düştü; her doğrulama çağrısı iki denemede ~105 sn kaybedip sonra yedeğe gidiyordu, gece
# işleri saatte birkaç soruya indi. Üst üste iki ReadTimeout → model HANG_COOLDOWN boyunca kapalı (paylaşılan bekleme
# tablosu: bütün süreçler için), zincir sıradakine geçer. Bağlantı kurulamaması (internet yok) bu sayaca girmez.
HANG_COOLDOWN = 300
_hang_streak: dict[str, int] = {}


def _hung(model: str, err: Exception) -> bool:
    if "ReadTimeout" not in type(err).__name__ and "read operation timed out" not in str(err).lower():
        return False
    n = _hang_streak.get(model, 0) + 1
    _hang_streak[model] = n
    if n < 2:
        return False
    _hang_streak[model] = 0
    ledger.set_cooldown(model, HANG_COOLDOWN)
    return True


# Vertex'in ortak kapasitesi dolu. Eski yol 31 sn bekleyip aynı modeli bir kez daha deniyordu: her zor çağrı en az 31
# sn kaybediyordu. Zincirde açık başka model varsa hemen ona geçilir, bu model SHARED_BUSY_COOLDOWN boyunca hiç
# sorulmaz (paylaşılan bekleme tablosu), sonra yeniden denenir. Sıradaki yoksa eski yol (bekle, bir kez daha dene).
SHARED_BUSY_COOLDOWN = 120


def _shared_busy(model: str, err: Exception, rest: list[str], est: int) -> bool:
    if MODELS[model].provider != "vertex" or "resource exhausted" not in str(err).lower():
        return False
    if not any(m in MODELS and has_key(m) and ledger.available(m, need_tokens=est) for m in rest):
        return False
    ledger.set_cooldown(model, SHARED_BUSY_COOLDOWN)
    return True


def _block(model: str, kind: str, wait: float) -> None:
    """Kota hatası sonrası modeli kapat: süreli bekleme (Groq TPD) ya da günün geri kalanı (Gemini, yok model)."""
    if kind == "daily" and wait > 0:
        ledger.set_cooldown(model, wait + 5)
    elif kind in ("daily", "missing"):
        ledger.mark_exhausted(model)


def _raw(model: str, prompt: str, image: bytes | None, json_mode: bool, max_tokens: int, temperature: float,
         effort: str = "medium", think: str | None = None) -> str:
    spec = MODELS[model]
    # Görüntü ~2000 giriş token'ı tutuyor (EN s53, 150 dpi: 2410 token, metin istemi dahil)
    _throttle.wait(model, len(prompt) // 3 + max_tokens + (2000 if image is not None else 0))
    if image is not None and not spec.vision:
        raise ValueError(f"{model} görüntü desteklemiyor")
    _last_usage.update(tokens=0, cached=0, thoughts=0, **{"in": 0, "out": 0})  # başarısız çağrıdan eski değer kalmasın
    if spec.provider == "gemini":
        return _call_gemini(model, prompt, image, json_mode, max_tokens, temperature, think)
    if spec.provider == "vertex":
        api = model.split("/", 1)[1]
        if "/" in api:  # açık model (vertex/openai/gpt-oss-120b-maas): OpenAI uyumlu uç nokta, aynı kredi ve tavan
            return _call_openai_compat(model, prompt, json_mode, max_tokens, temperature, image, effort,
                                       endpoint=_vertex_openai(api))
        return _call_gemini(api, prompt, image, json_mode, max_tokens, temperature, think, _vertex())
    if spec.provider in _OPENAI_COMPAT:
        return _call_openai_compat(model, prompt, json_mode, max_tokens, temperature, image, effort)
    return _call_groq(model, prompt, json_mode, max_tokens, temperature, image, effort)


ERROR_LOG = config.DATA_DIR / "llm_hatalar.log"


def _log_error(model: str, kind: str, wait: float, err: Exception) -> None:
    """Başarısız her deneme bir satır: yeni belge ölçümünde Vertex çağrıları 2 dk hiç dönmedi, Gemma sürerken; hata türleri
    hiçbir yere yazılmadığı için dakikalık sınır mı, takılma mı ayırt edilemedi."""
    try:
        with ERROR_LOG.open("a", encoding="utf-8") as f:
            f.write("\t".join([time.strftime("%Y-%m-%d %H:%M:%S"), model, kind, f"{wait:.0f}",
                               f"{type(err).__name__}: {str(err)[:200].replace(chr(10), ' ')}"]) + "\n")
    except OSError:
        pass


def call(role: str, prompt: str, image: bytes | None = None, json_mode: bool = False,
         max_tokens: int = 4096, temperature: float = 0.0, use_cache: bool = True, think: str | None = None) -> Result:
    """think: Gemini/Gemma düşünme düzeyi ('minimal' | 'high'); verilmezse modelin varsayılanı."""
    chain = ROLES[role]
    params = {"json": json_mode, "max_tokens": max_tokens, "temperature": temperature}
    effort = reasoning(role)
    # Akıl yürütme düzeyi önbellek anahtarına girer, yoksa 'low' denemesi eski 'medium' yanıtlarını okuyup sahte
    # sonuç verirdi. Yalnızca varsayılandan farklıysa eklenir: llm.sqlite'taki eski yanıtların anahtarı değişmez.
    if effort != "medium":
        params["reasoning"] = effort
    if think:
        params["think"] = think

    # NOTARAG_ONBELLEKSIZ=1: önbellekten okunmaz (yazılır). Ölçümlerde süre ve maliyet gerçeği göstersin: önbellekli
    # tekrar ucuz ve hızlı görünür. Alt süreçler (sınav istekleri) devralır.
    if use_cache and not os.environ.get("NOTARAG_ONBELLEKSIZ"):  # zincirdeki herhangi bir modelden önceki yanıt
        for model in chain:
            hit = ledger.cache_get(ledger.cache_key(model, prompt, image, params))
            if hit is not None:
                return Result(hit, model, True)
    check_budget()  # önbellekten gelen yanıt ücretsiz: tavan yalnızca yeni çağrıyı durdurur

    # Taşma: dakikalık sınırı o an dolu olan modeli beklemek yerine, zincirde boşta olan modeli öne al
    # (sıra korunur; hepsi doluysa ilk model beklenir).
    est = len(prompt) // 3 + max_tokens + (2000 if image is not None else 0)
    chain = [m for m in chain if _throttle.can(m, est)] + [m for m in chain if not _throttle.can(m, est)]

    errors, kinds = [], []
    for model in chain:
        if model not in MODELS or not has_key(model) or not ledger.available(model, need_tokens=est):
            continue
        # yoklama: bugün hiç kullanılmadıysa (Vertex'te günlük kota yok, gereksiz)
        if image is not None and ledger.usage(model)[0] == 0 and MODELS[model].provider != "vertex":
            try:
                _raw(model, "OK", None, False, 5, 0.0)
                ledger.record(model, 5)
            except Exception as e:
                kind, wait = _classify(e)
                _block(model, kind, wait)
                if kind == "busy":
                    _busy_rpd(model)
                errors.append(f"{model}: {kind}")
                kinds.append(kind)
                continue
        budget = max_tokens
        for attempt in range(2):
            share = hold_budget(model)  # try dışında: BudgetExceeded sağlayıcı hatası gibi yutulmasın
            try:
                text = _raw(model, prompt, image, json_mode, budget, temperature, effort, think)
                used = _last_usage["tokens"] or (len(prompt) // 3 + len(text) // 3 + (2000 if image is not None else 0))
                ledger.record(model, used, cached=_last_usage["cached"])
                if MODELS[model].price:  # sağlayıcı kullanım bildirmediyse kaba tahmin (sayaç eksik kalmasın)
                    ledger.record_spend(model, _last_usage["in"] or len(prompt) // 3 + (2000 if image else 0),
                                        _last_usage["out"] or len(text) // 3)
                _throttle.settle(model, used)
                _busy_streak.pop(model, None)
                _hang_streak.pop(model, None)
                if use_cache and (not json_mode or _valid_json(text)):
                    # Yarıda kesilmiş JSON önbelleğe alınmaz; yoksa bozuk cevap her seferinde geri gelirdi
                    # (Gemini 3.5 toplu üretimde düşünme token'ları çıktı sınırını doldurup JSON'u kesmişti).
                    ledger.cache_put(ledger.cache_key(model, prompt, image, params), model, text)
                return Result(text, model, False, _last_usage["thoughts"])
            except Exception as e:
                kind, wait = _classify(e)
                errors.append(f"{model}: {kind}")
                kinds.append(kind)
                _log_error(model, kind, wait, e)
                if kind in ("daily", "missing"):
                    if kind == "daily":
                        _sync_used(model, e)
                    _block(model, kind, wait)
                    break
                if kind == "network" and _hung(model, e):
                    break  # yanıtsız model kapatıldı → sıradaki model
                if kind == "minute" and _shared_busy(model, e, chain[chain.index(model) + 1:], est):
                    break  # Vertex ortak kapasitesi dolu → beklemeden sıradaki model
                if kind in ("minute", "network") and attempt == 0:
                    time.sleep(min(wait + 1, 90))
                    continue
                if kind == "busy" and _busy_rpd(model):  # Gemini: her deneme bir istek yakar → sıradaki model
                    break
                if kind == "busy" and attempt == 0:  # sağlayıcı yoğun (503): çoğu zaman saniyeler içinde geçer
                    time.sleep(20)
                    continue
                if kind == "json" and attempt == 0:  # cevap sığmadı: daha geniş token sınırıyla bir kez daha
                    budget = budget * 3
                    continue
                if kind == "json":
                    break
                if kind == "other":
                    raise
                break  # busy ya da ikinci dakikalık sınır → sıradaki model
            finally:
                release_budget(share)  # başarılıysa harcama deftere yazıldı
    retry = min((ledger.time_until_available(m, est) for m in chain if m in MODELS), default=0.0)
    raise AllModelsExhausted(f"'{role}' rolündeki modeller kullanılamıyor: {'; '.join(errors) or 'hepsi şu an kapalı (günlük kota ya da yoğunluk beklemesi)'}",
                             kinds, retry)
