"""Pomocnik agregatorów: zapytanie, które nie przewraca portalu, tylko zapisuje błąd w wyniku (jak `try/catch` w węzłach n8n)."""

from __future__ import annotations

from czujka.http import BladHttp, Blokada, PosrednikNiedostepny


# Odczekania (s) przed ponowieniem zapytania po odmowie 403/429 albo błędzie sieci. Jobicy, EU Remote Jobs i Remote Rocketship
# stoją za Cloudflare, który co jakiś czas odrzuca pojedyncze zapytanie; bez ponowienia jedna odmowa kończyła bieg portalu
# (20-21.11.2026: Jobicy w 15 z 25 cykli), a to samo zapytanie wysłane ponownie przechodziło.
ODCZEKANIA_ODMOWY = (15, 45)


def bezpiecznie(w, funkcja, *args, **kw):
    """Wynik `funkcja` albo None; błąd trafia do `w.bledy`, a blokada albo niedostępny pośrednik oznacza portal jako przerwany
    (kolejne frazy i strony nie idą do martwego pośrednika). Zapytanie po odmowie albo błędzie sieci wraca po
    `ODCZEKANIA_ODMOWY`, chyba że wywołujący podał własne `odczekania`; blokada dopiero po ostatniej próbie."""
    kw.setdefault("odczekania", ODCZEKANIA_ODMOWY)
    try:
        return funkcja(*args, **kw)
    except Blokada as e:
        w.bledy.append(f"blokada: {e}")
        w.przerwany = True
    except PosrednikNiedostepny as e:
        w.bledy.append(f"błąd: {e}")
        w.przerwany = True
    except BladHttp as e:
        w.bledy.append(f"błąd: {e}")
    return None


def dodaj(w, o: dict, widziane: set) -> bool:
    """Dodaje ofertę do wyniku, jeśli jej klucz jeszcze się nie pojawił (pierwsza wygrywa); liczy surowe `pobrane`."""
    k = o["job_id"] or o["url"]
    if not k or k in widziane:
        return False
    widziane.add(k)
    w.oferty.append(o)
    w.pobrane += 1
    return True


def meta(seniority="", employment="", salmin=None, salmax=None, salperiod="", desc="", categories=(), location=""):
    """Dane dla wspólnego filtra agregatorów (poziom, umowa, stawka, opis do sygnałów, kategorie, lokalizacja)."""
    return {
        "seniority": seniority,
        "employment": employment,
        "salmin": salmin,
        "salmax": salmax,
        "salperiod": salperiod,
        "desc": desc,
        "categories": list(categories),
        "location": location,
    }
