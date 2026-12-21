"""Wysyłka po stronie serwera (faza 3): kliknięcia na stronie i API dla agenta na Macu.

Kliknięcia: „próba wypełnienia” (od poziomu 1, nic nie wysyła), „wyślij” i „wyślij z mojej ręki”
(od poziomu 2 albo przy `wysylka.z_panelu`), „cofnij” (zadanie nieprzejęte), „zalicz system”, „poszło”/„nie poszło” przy zadaniu,
przy którym agent milczy. Tryb wybiera serwer: system niezaliczony, LinkedIn (`tryb_wysylki="reczna"`)
i system nieznany dostają tryb ręczny. API (`/<token>/api/...`, nagłówek Bearer z `wysylka.api_token`):
GET wysylki, POST przyjmij, klikam, wynik, potwierdzenie. Baserow zapisuje tylko magazyn tego serwera.
"""

from __future__ import annotations

import datetime
import hmac
import json
from pathlib import Path

from automat import api_poczty
from automat import oferta_brak_linku as obl
from automat import stan as st
from automat import teczka as tk
from automat import weryfikacja_styl as styl
from automat import wysylka_adres as wa, wysylka_obsluga as wo, wysylka_puls as wp
from automat.konfiguracja import system_dla_adresu, wysylka_z_panelu
from automat.magazyn import ZRODLO_STRONA, ZRODLO_WYSYLKA, BladMagazynu, OdmowaZapisu
from automat.stan_wysylki import Konflikt, Wysylki
from automat.wysylka_obsluga import tryb_dla
from automat.zywotnosc_ogloszenia import powod_zdjetego

AKCJE = ("proba", "wyslij", "reczna", "cofnij", "zalicz", "poszlo", "nie_poszlo", wo.AKCJA)
ZRODLA_WYSYLKI = (st.CV_GOTOWE, st.PROBA, st.ZATRZYMANA)
ZRODLO_AUTOMAT = "automat"  # źródło odrzutu „rola wygasła”, jak w potoku (bramka magazynu sprawdza je z `auto_odrzut_powody`)


def system_oferty(kon, s: st.Stan, tab: int, wiersz: int):
    """(System albo None, adres), do którego zgłoszenie naprawdę trafi: kanał albo formularz pracodawcy z dowodów."""
    adres = wa.adres_formularza(s, tab, wiersz, tk.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz))
    return system_dla_adresu(kon.systemy, adres), adres


def sha_teczki(kat: Path | None) -> dict:
    """sha256 plików z do-wysylki.json teczki na serwerze (Mac porównuje ze swoją kopią z Syncthinga)."""
    if kat is None:
        return {}
    try:
        d = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d.get("sha256") or {}


def zapisz_wyslane(kon, magazyn, w: Wysylki, z: dict, dopisek: str) -> str:
    """Status WYSŁANE w Baserow przez bramkę magazynu; błąd nie cofa stanu (zostaje w dzienniku)."""
    a = w.s.aplikacja(z["tab"], z["wiersz"]) or {}
    data = datetime.datetime.now().astimezone().date().isoformat()
    status = f"WYSŁANE {data} ({a.get('firma', '')} / {z.get('system') or 'system?'}, automat, {dopisek})"
    try:
        magazyn.ustaw_status(z["tab"], z["wiersz"], status, ZRODLO_WYSYLKA)
        return "zapisane"
    except (OdmowaZapisu, BladMagazynu, OSError, ValueError) as e:
        w.s.dziennik(
            "baserow_blad", z["tab"], z["wiersz"], powod=str(e)[:200], zrodlo="automat"
        )
        return f"Baserow: {e}"


def obsluz_klik(
    kon, magazyn, s: st.Stan, akcja: str, tab: int, wiersz: int, oferta: dict
) -> tuple:
    """Kliknięcie przycisku wysyłki; zwraca (kod HTTP, komunikat) jak `serwer_strony.obsluz_klik`."""
    w = Wysylki(s)
    teraz = s.stan_wiersza(tab, wiersz)
    ostatnie = w.ostatnie(tab, wiersz)
    if akcja in ("proba", "wyslij", "reczna"):
        if akcja != "proba" and not wysylka_z_panelu(kon):
            return 403, "„wyślij” działa od poziomu 2 albo po włączeniu wysylka.z_panelu"
        if teraz not in ZRODLA_WYSYLKI or (teraz == st.ZATRZYMANA and not ostatnie):
            return (
                409,
                f"wysyłka tylko dla teczki gotowej albo po próbie (stan: {teraz})",
            )
        kat = tk.znajdz(Path(kon["sciezki.wyniki"]).expanduser(), tab, wiersz)
        if styl.czeka_na_wyjscie(kat):
            return 409, "Wznów przygotowanie dokumentów po poprawce stylu przed wysyłką."
        if obl.odczytaj(kat, str((s.aplikacja(tab, wiersz) or {}).get("powod") or "")):
            return 409, "Brak linku do wysyłki: podaj link do formularza przed wysyłką."
        system, _ = system_oferty(kon, s, tab, wiersz)
        tryb = tryb_dla(kon, w, system, akcja)
        try:
            w.zlec(
                tab,
                wiersz,
                tryb,
                system.nazwa if system else "",
                ZRODLO_STRONA,
                f"zlecono wysyłkę: tryb {tryb}",
                oferta,
            )
        except (Konflikt, st.PrzejscieZabronione) as e:
            return 409, str(e)
        return 303, "ok"
    if akcja == wo.AKCJA:
        return wo.klik_sam(s, w, tab, wiersz, ZRODLO_STRONA)
    if akcja == "cofnij":
        if teraz != st.DO_WYSYLKI:
            return 409, f"cofnąć można tylko zadanie czekające (stan: {teraz})"
        w.anuluj_niezaczete(tab, wiersz, "cofnięte na stronie")
        s.przejdz(
            tab,
            wiersz,
            st.CV_GOTOWE,
            ZRODLO_STRONA,
            "wysyłka cofnięta przed startem agenta",
        )
        return 303, "ok"
    if akcja == "zalicz":
        if (
            not ostatnie
            or ostatnie["wynik"] != st.WYSLANA
            or ostatnie["tryb"] == "proba"
            or not ostatnie["system"]
        ):
            return 409, "system możesz zaliczyć po udanej wysyłce ręcznej"
        w.zalicz(ostatnie["system"], ZRODLO_STRONA)
        return 303, "ok"
    # poszło / nie poszło: tylko zadanie przejęte, bez wyniku, dłużej niż milczenie_min
    milczace = [
        z
        for z in w.milczace(int(kon["wysylka"]["milczenie_min"]))
        if z["tab"] == tab and z["wiersz"] == wiersz
    ]
    if not milczace:
        return 409, "to zadanie nie milczy: poczekaj na wynik agenta"
    wynik = st.WYSLANA if akcja == "poszlo" else st.ZATRZYMANA
    w.zamknij_recznie(milczace[0]["id"], wynik, ZRODLO_STRONA)
    if wynik == st.WYSLANA:
        zapisz_wyslane(kon, magazyn, w, milczace[0], "decyzja właściciela: agent milczał")
    return 303, "ok"


def wynik_zdjetego(kon, magazyn, w: Wysylki, z: dict, cytat: str, dowod: dict) -> tuple:
    """Ogłoszenie zdjęte (wynik ZATRZYMANA z dowodem „ogloszenie_zdjete”): to samo co potok przy „rola wygasła”.

    Status ODRZUCONE zapisuje wyłącznie serwer przez bramkę magazynu; przy `auto_odrzut_zapis = false` albo
    odmowie zapisu oferta zostaje w ZATRZYMANA. Zwraca (stan, tekst dla pola „baserow”).
    """
    powod = powod_zdjetego(cytat)
    if not z["przyjeto"] or z["zakonczono"]:
        raise Konflikt(f"zadanie {z['id']} nie jest w toku")
    baserow = "zapis wyłączony w ustawieniach"
    if kon["potok"]["auto_odrzut_zapis"]:
        data = datetime.datetime.now().astimezone().date().isoformat()
        status = f"ODRZUCONE {data} (auto: rola wygasła — {' '.join(cytat.split())[:150]})"
        try:
            magazyn.ustaw_status(z["tab"], z["wiersz"], status, ZRODLO_AUTOMAT)
            baserow = "zapisane"
        except (OdmowaZapisu, BladMagazynu, OSError, ValueError) as e:
            baserow = f"Baserow: {e}"
            powod = f"{powod} Zapis odrzutu nieudany ({str(e)[:150]})."
    wynik = w.zakoncz_zdjete(
        z["id"], powod, dowod, f"agent:{z['przyjal'] or 'mac'}", baserow == "zapisane"
    )
    return wynik, baserow


def do_potwierdzenia(s: st.Stan, dni: int = 7) -> list:
    """Wysłane w ostatnich `dni` bez potwierdzenia z poczty (dla bin/sprawdz-potwierdzenia.py)."""
    od = (datetime.datetime.now().astimezone() - datetime.timedelta(days=dni)).isoformat()
    sql = ("SELECT id, tab, wiersz, system, zakonczono, wynik FROM wysylki WHERE wynik IN (?,?) "
           "AND potwierdzenie='' AND zakonczono>=? ORDER BY id")

    def _pobierz(db):
        wynik = []
        for r in db.execute(sql, (st.WYSLANA, st.WYSLANA_NIEPOTW, od)):
            a = s.aplikacja(r["tab"], r["wiersz"]) or {}
            wynik.append({**dict(r), "firma": a.get("firma", ""), "tytul": a.get("tytul", "")})
        return wynik

    return s.w_zamku(_pobierz)


def _autoryzacja(kon, naglowki) -> bool:
    token = str(kon["wysylka"]["api_token"])
    podany = str(naglowki.get("Authorization") or "")
    return bool(token) and hmac.compare_digest(
        podany.encode(), f"Bearer {token}".encode()
    )


def obsluz_api(
    kon, magazyn, s: st.Stan, metoda: str, sciezka: str, naglowki, cialo: bytes
) -> tuple:
    """(kod HTTP, słownik JSON) dla `/<token>/api/<sciezka>`."""
    if not str(kon["wysylka"]["api_token"]):
        return 404, {"blad": "API wysyłki wyłączone"}
    if not _autoryzacja(kon, naglowki):
        return 403, {"blad": "zły token API"}
    w = Wysylki(s)
    if metoda == "GET" and sciezka == "wysylki":
        wp.zapisz_puls(s)
        zadania = []
        do_przejecia = w.do_przejecia()
        teczki = tk.indeks(Path(kon["sciezki.wyniki"]).expanduser()) if do_przejecia else {}
        for z in do_przejecia:
            a = s.aplikacja(z["tab"], z["wiersz"]) or {}
            zadania.append(
                {
                    **{k: z[k] for k in ("id", "tab", "wiersz", "tryb", "system")},
                    "firma": a.get("firma", ""),
                    "tytul": a.get("tytul", ""),
                    "sha256": sha_teczki(teczki.get((z["tab"], z["wiersz"]))),
                }
            )
        return 200, {"zadania": zadania}
    if metoda == "GET" and sciezka == "do-potwierdzenia":
        return 200, {"wysylki": do_potwierdzenia(s)}
    if metoda == "GET" and (odp := api_poczty.obsluz_get(s, sciezka, do_potwierdzenia)):
        return odp
    if metoda != "POST":
        return 405, {"blad": "tylko GET wysylki i POST"}
    try:
        d = json.loads(cialo.decode("utf-8") or "{}")
    except ValueError:
        return 400, {"blad": "zły JSON"}
    try:
        return _post(kon, magazyn, w, sciezka, d)
    except Konflikt as e:
        return 409, {"blad": str(e)}
    except (KeyError, ValueError, TypeError, st.PrzejscieZabronione) as e:
        return 400, {"blad": f"złe dane: {e}"}


def _post(kon, magazyn, w: Wysylki, sciezka: str, d: dict) -> tuple:
    if sciezka == "przyjmij":
        z = w.przyjmij(int(d["id"]), str(d.get("kto") or "mac")[:40])
        # po przejściu do formularza pracodawcy program sprawdza zaliczenie tamtego systemu (`wo.tryb_po_przejsciu`)
        return 200, {"zadanie": {**z, "zaliczone_systemy": w.zaliczone(kon.systemy)}}
    if sciezka == "klikam":
        w.klikam(int(d["id"]))
        return 200, {"ok": True}
    if sciezka == "wynik":
        z = w.zadanie(int(d["id"]))
        dowod = d.get("dowod") if isinstance(d.get("dowod"), dict) else {}
        zdjete = dowod.get("ogloszenie_zdjete")
        cytat = str(zdjete.get("cytat") or "").strip() if isinstance(zdjete, dict) else ""
        if cytat and str(d["stan"]) == st.ZATRZYMANA and not z["kliknieto"]:
            wynik, baserow = wynik_zdjetego(kon, magazyn, w, z, cytat, dowod)
            return 200, {"stan": wynik, "baserow": baserow}
        system = str(dowod.get("system") or "")
        if dowod.get(wa.POLE) and system in kon.systemy and system != z["system"]:
            tryb = dowod.get("tryb")
            w.zmien_system(z["id"], system, tryb if tryb in ("reczna", "wyslij") and z["tryb"] != "proba" else z["tryb"])
            z = w.zadanie(z["id"])
        wynik = w.zakoncz(
            int(d["id"]),
            str(d["stan"]),
            str(d.get("powod", "")),
            dowod,
            f"agent:{z['przyjal'] or 'mac'}",
        )
        baserow = ""
        if wynik == st.WYSLANA:
            baserow = zapisz_wyslane(kon, magazyn, w, z, f"zadanie {z['id']}")
        return 200, {"stan": wynik, "baserow": baserow}
    if sciezka == "potwierdzenie":
        z = w.potwierdz(int(d["tab"]), int(d["wiersz"]), str(d.get("cytat", "")))
        baserow = ""
        if z["wynik"] == st.WYSLANA_NIEPOTW:
            baserow = zapisz_wyslane(
                kon, magazyn, w, z, f"zadanie {z['id']}, potwierdzone mailem"
            )
        return 200, {"ok": True, "baserow": baserow}
    if odp := api_poczty.obsluz_post(w.s, sciezka, d):
        return odp
    return 404, {"blad": "nieznana ścieżka API"}
