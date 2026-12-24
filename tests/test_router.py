"""Kota hatası yorumlama, model ailesi ve önbellek anahtarı testleri (internetsiz). Çalıştırma: python -m tests.test_router"""

import os
import tempfile
from pathlib import Path

from src.llm import ledger
from src.llm import router as _router
from src.llm.models import reasoning
from src.llm.router import AllModelsExhausted, _classify, call, parse_wait
from src.verification.verify import family

# Sahte hatalar (503, zaman aşımı) gerçek hata günlüğüne (data/llm_hatalar.log) yazılmasın
_router.ERROR_LOG = Path(tempfile.mkdtemp()) / "llm_hatalar.log"

TPD = ("Error code: 429 - rate_limit_exceeded ... on tokens per day (TPD): Limit 200000, Used 198132, "
       "Requested 3324. Please try again in 10m28.992s.")
GEMINI_DAY = "429 RESOURCE_EXHAUSTED quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier Please retry in 58s"


def test_all() -> None:
    assert abs(parse_wait("Please retry in 57.2s.") - 57.2) < 1e-6
    assert abs(parse_wait("Please try again in 10m28.992s. Need more") - 628.992) < 1e-6
    assert parse_wait("try again in 1h2m3s") == 3723
    assert parse_wait("no wait here") == 0
    # Groq token/gün: kayan pencere → süreli bekleme
    kind, wait = _classify(Exception(TPD))
    assert kind == "daily" and abs(wait - 628.992) < 1e-6
    # Gemini takvim günü kotası → gün boyu kapat (bekleme 0)
    assert _classify(Exception(GEMINI_DAY)) == ("daily", 0)
    assert _classify(Exception("429 rate_limit_exceeded tokens per minute (TPM). Please try again in 3.2s"))[0] == "minute"
    assert _classify(Exception("503 UNAVAILABLE high demand"))[0] == "busy"
    # OpenRouter arkasındaki sağlayıcı kesintisi: istek hatası değil → sıradaki model
    assert _classify(Exception("400 {\"error\":{\"message\":\"Provider returned error\",\"metadata\":{\"raw\":\"DEGRADED function cannot be invoked\"}}}"))[0] == "busy"
    assert _classify(Exception("504 DEADLINE_EXCEEDED. {'error': {'code': 504, 'message': 'Deadline expired before "
                               "operation could complete.', 'status': 'DEADLINE_EXCEEDED'}}"))[0] == "busy"
    # Ağ kesintisi (hotspot): kota sanılmamalı, kısa beklenip tekrar denenmeli
    class ConnectTimeout(Exception):
        pass
    assert _classify(ConnectTimeout("_ssl.c:975: The handshake operation timed out"))[0] == "network"
    assert _classify(Exception("Request timed out."))[0] == "network"
    class RemoteProtocolError(Exception):
        pass
    assert _classify(RemoteProtocolError("Server disconnected without sending a response."))[0] == "network"
    # İnternet kesilince DNS hatası: süreci çökertmemeli, ağ beklemesi sayılmalı
    class ConnectError(Exception):
        pass
    assert _classify(ConnectError("[Errno 11001] getaddrinfo failed"))[0] == "network"
    assert _classify(OSError("[Errno -3] Temporary failure in name resolution"))[0] == "network"
    # Gemini 503 'high demand' kota değil: iş yedeğe geçmeden kısa bekleyip aynı modeli denemeli
    assert AllModelsExhausted("x", ["busy", "busy"]).transient
    assert AllModelsExhausted("x", ["busy", "minute", "network"]).transient
    assert not AllModelsExhausted("x", ["busy", "daily"]).transient
    assert not AllModelsExhausted("x", []).transient  # hiç denenemedi = hepsi kayıtlara göre dolu


def test_family() -> None:
    assert family("openai/gpt-oss-120b") == family("cerebras/gpt-oss-120b") == "gpt-oss"
    assert family("qwen/qwen3.8-27b") == family("openrouter/qwen/qwen3.8-27b:free") == family("cerebras/qwen-3.8-27b")
    assert family("openrouter/nvidia/nemotron-3-ultra-550b-a55b:free") == "nemotron"
    # Gemma Google'ın modeli: Gemini'nin sorusunu doğrulayamaz (ad önekine bakan eski kural 'gemma' diyordu)
    assert family("gemma-4-31b-it") == family("gemini-3.5-flash") == "gemini"
    assert family("mistral-large-3") == family("magistral-medium-1.2") == "mistral"


def test_cache_key() -> None:
    """Varsayılan (medium) çağrının önbellek anahtarı eskisiyle aynı kalmalı (yoksa llm.sqlite'taki bütün yanıtlar
    yeniden istenir); farklı akıl yürütme düzeyi ise ayrı anahtar almalı (yoksa deney eski yanıtları okur)."""
    seen: list[dict] = []
    orig = ledger.cache_key, ledger.cache_get
    ledger.cache_key = lambda model, prompt, image, params: seen.append(params) or "k"
    ledger.cache_get = lambda key: "{}"  # önbellek isabeti → ağa çıkılmaz
    try:
        os.environ.pop("REASONING_VERIFY", None)
        assert call("verify", "x").cached
        assert seen[-1] == {"json": False, "max_tokens": 4096, "temperature": 0.0}
        os.environ["REASONING_VERIFY"] = "low"
        call("verify", "x")
        assert seen[-1]["reasoning"] == "low"
        assert reasoning("_verify_not_gemini_cand") == "low" and reasoning("verify_math") == "medium"
    finally:
        ledger.cache_key, ledger.cache_get = orig
        os.environ.pop("REASONING_VERIFY", None)


def test_busy_gemini() -> None:
    """Gemini'de 503 'yoğun' da günlük kotadan düşüyor: deneme sayaca yazılır, aynı model hemen yeniden sorulmaz, artan
    sürelerle kapatılır. Gemma (rpd yok) iki kez dener."""
    from src.llm import router
    from src.llm.models import ROLES
    rec, cool, tried = [], {}, []

    def busy(model, *a, **k):
        tried.append(model)
        raise Exception("503 UNAVAILABLE. This model is currently experiencing high demand.")

    saved = (router._raw, router.has_key, router.time.sleep, ledger.record, ledger.set_cooldown, ledger.available,
             ledger.cache_get, ledger.time_until_available)
    router._raw, router.has_key, router.time.sleep = busy, (lambda m: True), (lambda s: None)
    ledger.record = lambda m, tokens=0, cached=0: rec.append(m)
    ledger.set_cooldown = lambda m, s: cool.__setitem__(m, s)
    ledger.available = lambda m, need_tokens=0: m not in cool
    ledger.cache_get = lambda k: None
    ledger.time_until_available = lambda m, need_tokens=0: cool.get(m, 0.0)
    router._busy_streak.clear()
    ROLES["_t_busy"] = ["gemini-3.8-flash", "gemma-4-26b-a4b-it"]
    try:
        for expect in (900, 1800):  # ikinci yoğunlukta süre iki katı
            tried.clear(), rec.clear(), cool.clear()
            try:
                call("_t_busy", "x")
                raise AssertionError("yoğunlukta hata bekleniyordu")
            except AllModelsExhausted as e:
                assert e.transient  # kota değil: iş bekler, zayıf modele geçmez
            assert tried == ["gemini-3.8-flash", "gemma-4-26b-a4b-it", "gemma-4-26b-a4b-it"]  # Gemini bir, Gemma iki
            assert rec == ["gemini-3.8-flash"] and cool == {"gemini-3.8-flash": expect}
        tried.clear()
        try:  # kapalıyken Gemini hiç sorulmaz
            call("_t_busy", "x")
        except AllModelsExhausted:
            pass
        assert "gemini-3.8-flash" not in tried
    finally:
        (router._raw, router.has_key, router.time.sleep, ledger.record, ledger.set_cooldown, ledger.available,
         ledger.cache_get, ledger.time_until_available) = saved
        ROLES.pop("_t_busy", None)
        router._busy_streak.clear()


def test_shared_busy() -> None:
    """Vertex ortak kapasitesi dolu (429 "Resource exhausted"): sıradaki model açıksa beklemeden ona geçilir, dolu model
    SHARED_BUSY_COOLDOWN boyunca sorulmaz. Sıradaki yoksa eski yol: bekleyip bir kez daha dener."""
    from src.llm import router
    from src.llm.models import ROLES
    cool, tried, slept = {}, [], []

    def raw(model, *a, **k):
        tried.append(model)
        if model == "vertex/gemini-4-argon":
            raise Exception("429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'Resource exhausted. Please try "
                            "again later.'}}")
        return '{"ok": true}'

    saved = (router._raw, router.has_key, router.time.sleep, ledger.record, ledger.set_cooldown, ledger.available,
             ledger.cache_get, ledger.cache_put, ledger.record_spend, ledger.time_until_available)
    router._raw, router.has_key, router.time.sleep = raw, (lambda m: True), slept.append
    ledger.record = lambda m, tokens=0, cached=0: None
    ledger.record_spend = lambda *a, **k: None
    ledger.set_cooldown = lambda m, s: cool.__setitem__(m, s)
    ledger.available = lambda m, need_tokens=0: m not in cool
    ledger.cache_get, ledger.cache_put = (lambda k: None), (lambda *a: None)
    ledger.time_until_available = lambda m, need_tokens=0: cool.get(m, 0.0)
    ROLES["_t_shared"] = ["vertex/gemini-4-argon", "vertex/gemini-3.1-pro-preview"]
    ROLES["_t_shared1"] = ["vertex/gemini-4-argon"]
    try:
        r = call("_t_shared", "x", json_mode=True)
        assert r.model == "vertex/gemini-3.1-pro-preview" and not slept  # beklemeden Pro
        assert tried == ["vertex/gemini-4-argon", "vertex/gemini-3.1-pro-preview"]
        assert cool == {"vertex/gemini-4-argon": router.SHARED_BUSY_COOLDOWN}
        tried.clear()
        call("_t_shared", "y", json_mode=True)
        assert tried == ["vertex/gemini-3.1-pro-preview"]  # bekleme süresince Argon hiç sorulmaz
        cool.clear(), tried.clear()
        try:  # zincirde tek model: eski yol (bekle, bir kez daha dene), kapatma yok
            call("_t_shared1", "z", json_mode=True)
            raise AssertionError("hata bekleniyordu")
        except AllModelsExhausted:
            pass
        assert tried == ["vertex/gemini-4-argon"] * 2 and slept and not cool
    finally:
        (router._raw, router.has_key, router.time.sleep, ledger.record, ledger.set_cooldown, ledger.available,
         ledger.cache_get, ledger.cache_put, ledger.record_spend, ledger.time_until_available) = saved
        ROLES.pop("_t_shared", None), ROLES.pop("_t_shared1", None)


def test_no_real_call_in_tests() -> None:
    """Testten gerçek ağ çağrısı yok: gerçek httpx.post engellenir, sahtesi geçer."""
    import httpx

    from src.llm import router
    try:
        router._post("https://ornek.test", {}, {}, 1, None)
        raise AssertionError("gerçek httpx.post engellenmeliydi")
    except RuntimeError as e:
        assert "engellendi" in str(e)
    saved = httpx.post
    httpx.post = lambda *a, **k: "sahte"
    try:
        assert router._post("https://ornek.test", {}, {}, 1, None) == ("sahte", False)
    finally:
        httpx.post = saved


def test_hang_breaker() -> None:
    """Yanıtsız model (ReadTimeout) üst üste ikinci kez düşünce 5 dk kapanır, zincir sıradakine geçer; bağlantı hatası
    (internet yok) sayılmaz."""
    import httpx

    from src.llm import router
    from src.llm.models import ROLES
    cool, tried = {}, []

    def raw(model, *a, **k):
        tried.append(model)
        if model == "vertex/openai/gpt-oss-120b-maas":
            raise httpx.ReadTimeout("The read operation timed out")
        return '{"ok": true}'

    saved = (router._raw, router.has_key, router.time.sleep, ledger.record, ledger.set_cooldown, ledger.available,
             ledger.cache_get, ledger.cache_put, ledger.record_spend)
    router._raw, router.has_key, router.time.sleep = raw, (lambda m: True), (lambda s: None)
    ledger.record = lambda m, tokens=0, cached=0: None
    ledger.record_spend = lambda *a, **k: None
    ledger.set_cooldown = lambda m, s: cool.__setitem__(m, s)
    ledger.available = lambda m, need_tokens=0: m not in cool
    ledger.cache_get, ledger.cache_put = (lambda k: None), (lambda *a: None)
    router._hang_streak.clear()
    ROLES["_t_hang"] = ["vertex/openai/gpt-oss-120b-maas", "qwen/qwen3.8-27b"]
    try:
        r = call("_t_hang", "x", json_mode=True)
        assert r.model == "qwen/qwen3.8-27b" and cool == {"vertex/openai/gpt-oss-120b-maas": router.HANG_COOLDOWN}
        assert tried == ["vertex/openai/gpt-oss-120b-maas"] * 2 + ["qwen/qwen3.8-27b"]
        tried.clear()
        call("_t_hang", "y", json_mode=True)
        assert tried == ["qwen/qwen3.8-27b"]  # kapalıyken hiç sorulmaz
        assert not router._hung("m", httpx.ConnectError("getaddrinfo failed"))  # internet yok: sayılmaz
    finally:
        (router._raw, router.has_key, router.time.sleep, ledger.record, ledger.set_cooldown, ledger.available,
         ledger.cache_get, ledger.cache_put, ledger.record_spend) = saved
        ROLES.pop("_t_hang", None)
        router._hang_streak.clear()


def test_vertex() -> None:
    """Vertex (deneme kredisi): harcama sağlayıcının token'larıyla tam fiyattan sayılır; tavanı aşacak çağrı yapılmaz,
    zincir ücretsiz modelle sürer; deneme bitince (tarih ya da 403 faturalandırma) Vertex kapanır. Geçici veritabanıyla."""
    import tempfile
    from pathlib import Path

    from src import config
    from src.llm import router
    from src.llm.models import ROLES

    assert family("vertex/gemini-3.8-flash") == "gemini"  # aile kuralı Vertex kopyasında da geçerli
    # 403 faturalandırma → gün boyu kapat; AI Studio'nun "plan and billing details" diyen 429'u eskisi gibi kalır
    assert _classify(Exception("403 PERMISSION_DENIED. This API method requires billing to be enabled.")) == ("daily", 0)
    assert _classify(Exception("429 RESOURCE_EXHAUSTED. You exceeded your current quota, please check your plan "
                               "and billing details."))[0] == "minute"
    tmp = Path(tempfile.mkdtemp()) / "llm.sqlite"
    calls: list[str] = []

    def fake(model, *a, **k):
        calls.append(model)
        router._last_usage.update(tokens=3000, **{"in": 2000, "out": 1000})
        return '{"ok": 1}'

    saved = (ledger._DB, config.VERTEX_CAP_USD, config.VERTEX_UNTIL, router._raw, router.has_key)
    ledger._DB, router._raw, router.has_key = tmp, fake, (lambda m: True)
    config.VERTEX_CAP_USD, config.VERTEX_UNTIL = 0.02, "2099-01-01"
    ROLES["_t_vx"] = ["vertex/gemini-3.8-flash", "openai/gpt-oss-120b"]
    try:
        # 2000 girdi × 1,50 $ + 1000 çıktı × 7,50 $ (1M token başına) = 0,0105 $
        r = call("_t_vx", "x", use_cache=False, max_tokens=100)
        assert r.model == "vertex/gemini-3.8-flash" and abs(ledger.spend_usd() - 0.0105) < 1e-9
        assert ledger.spend_by_model() == {"vertex/gemini-3.8-flash": (ledger.spend_usd(), 1)}
        assert ledger.record_spend("openai/gpt-oss-120b", 10 ** 6, 10 ** 6) == 0.0  # fiyatsız (ücretsiz) model sayılmaz
        # ikinci çağrı tavanı aşardı (0,0105 + en kötü durum > 0,02) → Vertex atlanır, ücretsiz modele geçilir
        assert not ledger.available("vertex/gemini-3.8-flash", need_tokens=2000)
        assert ledger.time_until_available("vertex/gemini-3.8-flash", 2000) > 86400
        r = call("_t_vx", "y" * 3000, use_cache=False, max_tokens=1000)
        assert r.model == "openai/gpt-oss-120b" and calls == ["vertex/gemini-3.8-flash", "openai/gpt-oss-120b"]
        config.VERTEX_CAP_USD, config.VERTEX_UNTIL = 250.0, "2026-01-01"  # deneme bitti
        assert not ledger.vertex_open() and not ledger.available("vertex/gemini-3.8-flash")
        config.VERTEX_UNTIL = "2099-01-01"
        assert ledger.vertex_open() and ledger.available("vertex/gemini-3.8-flash")
    finally:
        ledger._DB, config.VERTEX_CAP_USD, config.VERTEX_UNTIL, router._raw, router.has_key = saved
        ROLES.pop("_t_vx", None)
    # Vertex'teki açık model (vertex/openai/...): OpenAI uyumlu uca gider, Gemini'ler genai'ye; aile gpt-oss
    assert family("vertex/openai/gpt-oss-120b-maas") == "gpt-oss"
    seen = {}
    saved2 = (router._call_openai_compat, router._call_gemini, router._vertex_openai, router._vertex)
    router._vertex_openai = lambda api: ("https://vertex.test/openapi", api, "tok")
    router._vertex = lambda: "vertex-istemcisi"
    router._call_openai_compat = lambda model, *a, endpoint=None, **k: seen.update(oa=(model, endpoint)) or "{}"
    router._call_gemini = lambda model, *a, **k: seen.update(gm=(model, a[-1] if a else None)) or "{}"
    try:
        router._raw("vertex/openai/gpt-oss-120b-maas", "x", None, True, 100, 0.0)
        router._raw("vertex/gemini-3.8-flash", "x", None, True, 100, 0.0)
        assert seen["oa"] == ("vertex/openai/gpt-oss-120b-maas", ("https://vertex.test/openapi", "openai/gpt-oss-120b-maas", "tok"))
        assert seen["gm"] == ("gemini-3.8-flash", "vertex-istemcisi")
    finally:
        router._call_openai_compat, router._call_gemini, router._vertex_openai, router._vertex = saved2


def test_openai_compat_json() -> None:
    """Zorunlu JSON modu Vertex'teki gpt-oss'a ve Nemotron'a gönderilmez, öbürlerine gider; Vertex zaman aşımı 120 sn;
    modsuz cevabın ```json çerçevesi soyulur. API çağırmaz."""
    import httpx

    from src.llm import router
    sent = []

    class _R:
        status_code = 200

        def __init__(self, text):
            self.text = text

        def json(self):
            return {"choices": [{"message": {"content": self.text}}], "usage": {"total_tokens": 9}}

    reply = {"text": '```json\n{"choice": "A"}\n```'}
    saved = httpx.post
    httpx.post = lambda url, json=None, timeout=None, headers=None: sent.append((json, timeout)) or _R(reply["text"])
    vx = ("https://vertex.test/openapi", "openai/gpt-oss-120b-maas", "tok")
    try:
        assert router._call_openai_compat("vertex/openai/gpt-oss-120b-maas", "x", True, 100, 0.0, endpoint=vx) == '{"choice": "A"}'
        body, timeout = sent[-1]
        assert "response_format" not in body and timeout == 120 and body["max_tokens"] == 2000
        router._call_openai_compat("vertex/openai/gpt-oss-120b-maas", "x", False, 100, 0.0, endpoint=vx)
        assert "response_format" not in sent[-1][0]
        router._call_openai_compat("openrouter/nvidia/nemotron-3-ultra-550b-a55b:free", "x", True, 100, 0.0)
        assert "response_format" not in sent[-1][0] and sent[-1][1] == 180
        # Zorunlu mod açık sağlayıcıda (Cerebras gpt-oss) cevaba dokunulmaz
        reply["text"] = '{"choice": "B"}'
        assert router._call_openai_compat("cerebras/gpt-oss-120b", "x", True, 100, 0.0) == '{"choice": "B"}'
        assert sent[-1][0]["response_format"] == {"type": "json_object"}
        # JSON istenmeyen çağrıda çerçeve yerinde kalır (düz metin cevabı olabilir)
        reply["text"] = "```py\nx = 1\n```"
        assert router._call_openai_compat("vertex/openai/gpt-oss-120b-maas", "x", False, 100, 0.0, endpoint=vx) == reply["text"]
    finally:
        httpx.post = saved


def test_hedge() -> None:
    """Yedekli istek (_post): ilk istek takılırsa ikinci gönderilir, önce dönen başarılı yanıt alınır; iki deneme de
    düşerse hata yükselir; hızlı yanıtta tek istek. Harcama yedekli çağrıda iki kat yazılır. API çağırmaz."""
    import threading
    import time as _t

    import httpx

    from src.llm import router

    class _R:
        def __init__(self, code, text='{"ok": 1}'):
            self.status_code, self.text = code, text

        def json(self):
            return {"choices": [{"message": {"content": self.text}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

    plan, n, lock = [], [0], threading.Lock()

    def fake(url, json=None, timeout=None, headers=None):
        with lock:
            k = n[0]
            n[0] += 1
        delay, result = plan[k]
        _t.sleep(delay)
        if isinstance(result, Exception):
            raise result
        return result

    saved = httpx.post, router.HEDGE_AFTER
    httpx.post, router.HEDGE_AFTER = fake, 0.2
    try:
        plan[:], n[0] = [(2.0, _R(200, "geç")), (0.05, _R(200, "yedek"))], 0
        t = _t.time()
        r, hedged = router._post("u", {}, {}, 5, router.HEDGE_AFTER)
        assert r.text == "yedek" and hedged and _t.time() - t < 1.0 and n[0] == 2
        plan[:], n[0] = [(0.01, _R(200, "hızlı"))], 0
        assert router._post("u", {}, {}, 5, router.HEDGE_AFTER) == (plan[0][1], False) and n[0] == 1
        plan[:], n[0] = [(0.3, httpx.ReadTimeout("timed out")), (0.3, httpx.ReadTimeout("timed out"))], 0
        try:
            router._post("u", {}, {}, 5, router.HEDGE_AFTER)
            raise AssertionError("hata yükselmeliydi")
        except httpx.ReadTimeout:
            pass
        plan[:], n[0] = [(0.3, httpx.ReadTimeout("timed out")), (0.01, _R(503, "UNAVAILABLE"))], 0
        assert router._post("u", {}, {}, 5, router.HEDGE_AFTER)[0].status_code == 503  # yanıt hatası öne
        plan[:], n[0] = [(0.5, _R(200, "tek"))], 0
        assert router._post("u", {}, {}, 5, None) == (plan[0][1], False) and n[0] == 1  # yedeksiz: hep tek istek
    finally:
        httpx.post, router.HEDGE_AFTER = saved
    # Vertex çağrısı yedekli dönerse girdi/çıktı iki kat sayılır
    saved2 = router._post
    router._post = lambda *a: (_R(200), True)
    try:
        router._call_openai_compat("vertex/openai/gpt-oss-120b-maas", "x", True, 100, 0.0,
                                   endpoint=("https://v", "openai/gpt-oss-120b-maas", "t"))
        assert router._last_usage["in"] == 20 and router._last_usage["out"] == 10
        router._post = lambda *a: (_R(200), False)
        router._call_openai_compat("vertex/openai/gpt-oss-120b-maas", "x", True, 100, 0.0,
                                   endpoint=("https://v", "openai/gpt-oss-120b-maas", "t"))
        assert router._last_usage["in"] == 10 and router._last_usage["out"] == 5
    finally:
        router._post = saved2


def test_usage_per_thread() -> None:
    """Son çağrının kullanımı iş parçacığına özel. API çağırmaz."""
    import threading

    from src.llm import router
    seen, barrier = {}, threading.Barrier(2)

    def work(n: int) -> None:
        router._last_usage.update(tokens=n, cached=0, thoughts=0, **{"in": n, "out": n})
        barrier.wait()  # ikisi de yazdıktan sonra okusun
        seen[n] = router._last_usage["tokens"]

    ts = [threading.Thread(target=work, args=(n,)) for n in (11, 22)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert seen == {11: 11, 22: 22}


def test_groq_qwen_json() -> None:
    """qwen JSON modunda: düşünce ayrı (reasoning_format=hidden) ve en az 2000 token. Önbellek anahtarı değişmez (çağrının
    max_tokens'ı anahtarda, iç değer değil). API çağırmaz."""
    from types import SimpleNamespace

    from src.llm import router
    seen = {}

    class Fake:
        def create(self, **kw):
            seen.update(kw)
            msg = SimpleNamespace(content='{"A": "correct"}')
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)],
                                   usage=SimpleNamespace(total_tokens=10, prompt_tokens_details=None))

    orig = router._groq
    router._groq = lambda: SimpleNamespace(chat=SimpleNamespace(completions=Fake()))
    try:
        router._call_groq("qwen/qwen3.8-27b", "p", True, 800, 0.0)
        assert seen["reasoning_format"] == "hidden" and seen["max_tokens"] == 2000
        seen.clear()
        router._call_groq("qwen/qwen3.8-27b", "p", False, 300, 0.0)  # JSON yoksa (görsel okuma, üretim) dokunulmaz
        assert "reasoning_format" not in seen and seen["max_tokens"] == 300
    finally:
        router._groq = orig


def test_empty_verdict() -> None:
    """Boş doğrulayıcı yanıtı karar sayılmaz: aynı zincirde sıradaki model sorulur; zincirde kimse kalmazsa boş karar →
    needs_review."""
    from src.llm.models import ROLES
    from src.llm.router import Result
    from src.verification import verify as V
    seen: list[str] = []

    def fake(role, prompt, **kw):
        chain = ROLES[role]
        seen.append(chain[0])
        if chain[0] == "boş-model":
            return Result("", "boş-model", False)
        return Result('{"A": "correct", "B": "incorrect", "C": "incorrect", "D": "incorrect", "reason": "x"}',
                      chain[0], False)

    q = {"question": "s?", "options": ["a", "b", "c", "d"], "answer_index": 0, "type": "multiple_choice"}
    orig = V.call
    V.call = fake
    ROLES["_t_dog"] = ["boş-model", "iyi-model"]
    ROLES["_t_tek"] = ["boş-model"]
    try:
        res = V.verify_mcq(q, "bağlam", "_t_dog", light=True)
        assert res["label"] == "verified" and res["verifier"] == "iyi-model" and seen == ["boş-model", "iyi-model"]
        res = V.verify_mcq(q, "bağlam", "_t_tek", light=True)
        assert res["label"] == "needs_review" and res["verifier"] == "boş-model"  # başka model yok: eski davranış
    finally:
        V.call = orig
        for k in [k for k in ROLES if k.startswith(("_t_dog", "_t_tek"))]:
            ROLES.pop(k)


def test_second_opinion() -> None:
    """"Hiçbir şık doğru değil" (çekimser) → sıradaki doğrulayıcı bir kez; başka şıkkı doğru bulan (anlaşmazlık) ikinci
    görüşe gitmez (yanlış anahtarlı soruyu kabul riski artmasın). 2026-10-17: anahtara açıkça "incorrect" diyen de
    gitmez (o yolla doğrulanan 5 sorunun 4'ü hatalıydı)."""
    import json

    from src.llm.models import ROLES
    from src.llm.router import Result
    from src.verification import verify as V
    answers = {"çekimser": {"A": "unknown", "B": "incorrect", "C": "incorrect", "D": "incorrect"},
               "reddeden": {"A": "incorrect", "B": "incorrect", "C": "incorrect", "D": "incorrect"},
               "çözen": {"A": "correct", "B": "incorrect", "C": "incorrect", "D": "incorrect"},
               "itirazcı": {"A": "incorrect", "B": "correct", "C": "incorrect", "D": "incorrect"}}
    seen: list[str] = []

    def fake(role, prompt, **kw):
        seen.append(ROLES[role][0])
        return Result(json.dumps({**answers[ROLES[role][0]], "reason": "x"}), ROLES[role][0], False)

    q = {"question": "s?", "options": ["a", "b", "c", "d"], "answer_index": 0, "type": "multiple_choice"}
    orig = V.call
    V.call = fake
    try:
        ROLES["_t_ik"] = ["çekimser", "çözen"]
        res = V.verify_mcq(q, "bağlam", "_t_ik", light=True)
        assert res["label"] == "verified" and res["verifier"] == "çözen" and "ikinci doğrulayıcı" in res["why"]
        seen.clear()
        ROLES["_t_ik"] = ["itirazcı", "çözen"]
        res = V.verify_mcq(q, "bağlam", "_t_ik", light=True)
        assert res["label"] == "needs_review" and seen == ["itirazcı"]  # anlaşmazlık: ikinci görüş yok
        ROLES["_t_ik"] = ["çekimser", "itirazcı"]
        res = V.verify_mcq(q, "bağlam", "_t_ik", light=True)
        assert res["label"] == "needs_review" and "B dedi" in res["why"]  # ikinci de anahtarı doğrulamadı
        seen.clear()
        ROLES["_t_ik"] = ["reddeden", "çözen"]
        res = V.verify_mcq(q, "bağlam", "_t_ik", light=True)
        assert res["label"] == "needs_review" and seen == ["reddeden"]  # anahtar "incorrect": anlaşmazlık, ikinci görüş yok
        # İkinci görüş / boş yanıt yedeği alınamazsa hata yükselmez, ilk karar kalır; yükselseydi bütün doğrulama "modeller
        # kapalı" diye beklemeye düşüyordu
        from src.llm.router import AllModelsExhausted

        def fake2(role, prompt, **kw):
            if ROLES[role][0] == "çekimser":
                return Result(json.dumps({**answers["çekimser"], "reason": "x"}), "çekimser", False)
            raise AllModelsExhausted("json", ["json"])
        V.call = fake2
        ROLES["_t_ik"] = ["çekimser", "bozuk"]
        res = V.verify_mcq(q, "bağlam", "_t_ik", light=True)
        assert res["label"] == "needs_review" and res["verifier"] == "çekimser"
    finally:
        V.call = orig
        for k in [k for k in ROLES if k.startswith("_t_ik")]:
            ROLES.pop(k)


def test_premise_verify() -> None:
    """Öncül sorusu öncül öncül: doğrulayıcı öncülleri yargılar, kombinasyonu kod bulur; yanlışları soran kök, öncüllerden
    önce gelen soru cümlesi, şıklarda olmayan kombinasyon, çekimserde ikinci görüş."""
    import json

    from src.llm.models import ROLES
    from src.llm.router import Result
    from src.verification import verify as V
    stem = ("Bir GA uygulamasında turnuva büyüklüğü artırılıyor.\nI. Zayıfların seçilme şansı azalır.\n"
            "II. Seçilim baskısı değişir.\nIII. Popülasyon büyür.\nifadelerinden hangileri doğrudur?")
    q = {"question": stem, "options": ["Yalnız I", "I ve II", "II ve III", "I, II ve III"], "answer_index": 1,
         "type": "multiple_choice"}
    assert V._premise_parts({**q, "options": ["a", "b", "c", "d"]}) is None  # öncül sorusu değil → §4a
    neg = {**q, "question": stem.replace("doğrudur", "yanlıştır")}
    before = {**q, "question": "Bu değişiklikle ilgili hangileri doğrudur?\nI. Zayıflar azalır.\nII. Baskı değişir.\nIII. Büyür."}
    assert V._premise_parts(q)[2] is True and V._premise_parts(neg)[2] is False and V._premise_parts(before)[2] is True
    replies = {}

    def fake(role, prompt, **kw):
        m = ROLES[role][0]
        assert "I." in prompt and '"III": "..."' in prompt
        return Result(json.dumps({**replies[m], "reason": "x"}), m, False)

    orig, orig_flag = V.call, V.PREMISE_VERIFY
    V.call, V.PREMISE_VERIFY = fake, True
    try:
        ROLES["_t_on"] = ["bir", "iki"]
        replies["bir"] = {"I": "true", "II": "true", "III": "false"}
        res = V.verify_mcq(q, "bağlam", "_t_on", light=True)
        assert res["label"] == "verified" and res["option_verdicts"]["B"] == "correct", res
        replies["bir"] = {"I": "true", "II": "false", "III": "false"}
        res = V.verify_mcq(q, "bağlam", "_t_on", light=True)
        assert res["label"] == "needs_review" and "→ A, anahtar B" in res["why"]
        replies["bir"] = {"I": "false", "II": "false", "III": "true"}
        assert "şıklarda yok" in V.verify_mcq(q, "bağlam", "_t_on", light=True)["why"]
        replies["bir"] = {"I": "true", "II": "false", "III": "false"}  # yanlışlar II ve III → C
        res = V.verify_mcq({**neg, "answer_index": 2}, "bağlam", "_t_on", light=True)
        assert res["label"] == "verified", res
        replies["bir"] = {"I": "true", "II": "unknown", "III": "false"}  # çekimser → ikinci görüş
        replies["iki"] = {"I": "true", "II": "true", "III": "false"}
        res = V.verify_mcq(q, "bağlam", "_t_on", light=True)
        assert res["label"] == "verified" and res["verifier"] == "iki" and "ikinci doğrulayıcı" in res["why"]
    finally:
        V.call, V.PREMISE_VERIFY = orig, orig_flag
        for k in [k for k in ROLES if k.startswith("_t_on")]:
            ROLES.pop(k)


def test_parse_json() -> None:
    r"""LaTeX ters bölüsü kaçışsız gelen JSON onarılır (2026-10-16: Argon'un GA yanıtı bütünüyle reddedilmişti);
    doğru kaçışlar (\\, \", \n, ç) bozulmaz; onarılabilen yanıt önbelleğe de yazılır (_valid_json)."""
    from src.llm.router import _valid_json, parse_json
    raw = '{"q": "$\\pi d^2 h / 4 \\ge 300$ ise", "a": "çift \\\\ge, satır\\n, \\u00e7, tırnak \\""}'
    assert parse_json(raw) == {"q": "$\\pi d^2 h / 4 \\ge 300$ ise", "a": "çift \\ge, satır\n, ç, tırnak \""}
    assert _valid_json(raw) and not _valid_json("{}") and not _valid_json('{"q": "kesik')


def test_final_wrapper() -> None:
    """gpt-oss'un "final" sarmalı açılır; kırık sarmal boş kalır → _judge sıradaki modele sorar."""
    from src.verification.verify import _json
    assert _json('{"final": {"choice": "B"}}') == {"choice": "B"}
    assert _json('{"final": "{\\"choice\\": \\"D\\"}"}') == {"choice": "D"}
    assert "choice" not in _json('{"final{":": "  }') and _json('{"final": null}') == {}
    assert _json('{"choice": "A", "final": 1}') == {"choice": "A", "final": 1}  # başka alan varsa dokunulmaz


def test_budget_cap() -> None:
    """Deney tavanı: NOTARAG_TAVAN_USD verilince taban ilk denetimde konur, harcama tavana ulaşınca yeni çağrı
    BudgetExceeded ile durur (AllModelsExhausted değil: bekleme döngüleri yakalamaz); değişken yoksa denetim yok."""
    import os

    from src.llm import router as RT

    saved_env = {k: os.environ.get(k) for k in ("NOTARAG_TAVAN_USD", "NOTARAG_TAVAN_TABAN")}
    saved_spend, saved_typical = RT.ledger.spend_usd, RT.ledger.typical_usd
    spend = [10.0]
    RT.ledger.spend_usd = lambda model=None: spend[0]
    try:
        os.environ.pop("NOTARAG_TAVAN_TABAN", None)
        os.environ.pop("NOTARAG_TAVAN_USD", None)
        RT.check_budget()  # tavan yok: sessiz
        os.environ["NOTARAG_TAVAN_USD"] = "1.5"
        RT.check_budget()
        assert os.environ["NOTARAG_TAVAN_TABAN"] == "10.0"  # taban ilk denetimde konuldu
        spend[0] = 11.4
        RT.check_budget()  # 1,4 $ < 1,5 $
        spend[0] = 11.5
        try:
            RT.check_budget()
            raise AssertionError("tavan durdurmadı")
        except RT.BudgetExceeded:
            pass
        assert not issubclass(RT.BudgetExceeded, RT.AllModelsExhausted)
        # 2026-12-24: yolda olan çağrılar da sayılır (dört pahalı çağrı yoldayken 1,50 $ tavanı 1,88 $'a çıkmıştı)
        paid = next(m for m, s in RT.MODELS.items() if s.price)
        RT.ledger.typical_usd = lambda model, last=20: 0.2
        spend[0] = 11.0  # 1,0 $ harcandı, tavan 1,5 $ → 0,2 $'lık en çok iki çağrı aynı anda
        shares = [RT.hold_budget(paid), RT.hold_budget(paid)]
        try:
            RT.hold_budget(paid)
            raise AssertionError("yoldaki çağrılar sayılmadı")
        except RT.BudgetExceeded:
            pass
        RT.release_budget(shares.pop())
        assert RT.hold_budget(paid) == 0.2  # biri bitince yer açılır
        RT.release_budget(0.2), RT.release_budget(shares.pop())
        assert RT._held[0] < 1e-9
        os.environ.pop("NOTARAG_TAVAN_USD")
        assert RT.hold_budget(paid) == 0.0 and RT._held[0] < 1e-9  # tavan yoksa pay da yok
    finally:
        RT.ledger.spend_usd, RT.ledger.typical_usd, RT._held[0] = saved_spend, saved_typical, 0.0
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_offline() -> None:
    """Anahtarsız kurulum: offline() True, "eksikleri üret" isteği olduğu gibi bırakır (süreç başlamaz)."""
    from src import config
    from src import request as R

    keys = ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "CEREBRAS_API_KEY", "MISTRAL_API_KEY", "VERTEX_KEY_FILE")
    eski = {k: getattr(config, k) for k in keys}
    try:
        for k in keys[:-1]:
            setattr(config, k, "")
        config.VERTEX_KEY_FILE = Path("yok") / "vertex.json"
        assert config.offline()
        req = {"id": "deneme-anahtarsiz", "status": "partial"}
        R.start(req)
        assert req == {"id": "deneme-anahtarsiz", "status": "partial"} and not (R.REQ_DIR / "deneme-anahtarsiz.json").exists()
        config.GROQ_API_KEY = "x"
        assert not config.offline()
    finally:
        for k, v in eski.items():
            setattr(config, k, v)


if __name__ == "__main__":
    test_offline()
    test_budget_cap()
    test_all()
    test_family()
    test_cache_key()
    test_busy_gemini()
    test_hang_breaker()
    test_shared_busy()
    test_no_real_call_in_tests()
    test_vertex()
    test_openai_compat_json()
    test_hedge()
    test_usage_per_thread()
    test_groq_qwen_json()
    test_empty_verdict()
    test_second_opinion()
    test_premise_verify()
    test_parse_json()
    test_final_wrapper()
    print("router: tüm testler geçti")
