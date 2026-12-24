"""Testler API çağırmaz. Güvence: bir akış testi, yeni eklenen zincir adımı sahte not için gerçek model çağırdı (4 Pro
çağrısı, 0,20 $). Bu paket yüklenince NOTARAG_TEST açılır; router._raw gerçek çağrı yerine hata verir. Testlerin
sahte yanıtları (_raw, call, G.call … yerine konan işlevler) bundan etkilenmez."""

import os

os.environ["NOTARAG_TEST"] = "1"
