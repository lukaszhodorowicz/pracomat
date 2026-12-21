"""Jedno wczytanie `bin/dociagnij_opisy.py` (ekstraktory portali i pobranie HTTP przez pośrednika) dla kroku 0 odsiewu.

`odsiew/opisy.py` i `odsiew/oferta_pobranie.py` korzystają z tego samego obiektu modułu, więc podmiana funkcji
w testach (`opisy._d.fetch_json`) działa w obu miejscach.
"""

from __future__ import annotations

import importlib.util

from odsiew import ustawienia as ust

_sp = importlib.util.spec_from_file_location("dociagnij_opisy", str(ust.KORZEN / "bin" / "dociagnij_opisy.py"))
D = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(D)
