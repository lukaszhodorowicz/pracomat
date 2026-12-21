"""Jedna kolejność wyboru adresu wysyłki: wybór właściciela, formularz, zapisany adres, strona pracodawcy, pytanie."""

from __future__ import annotations

import re
from urllib.parse import urldefrag

from automat import linki_kanalu, polityka_kanalu, slad, zwiad_api
from automat.dopasowanie_kanalu import host, ta_sama_firma, tytul_pasuje, w_domenie
from automat.rozstrzygniecia_kanal import (
    jest_formularzem, nazwa_dla_czlowieka, opis_kandydata, opis_zmiany_adresu,
    portal_dla_adresu, powod_braku_dopasowania, powod_wybranego_adresu,
)

MAKS_KANDYDATOW = 3

_UUID_RX = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_POWODY_ODRZUTU = (
    "lista ofert bez potwierdzonego", "lista kandydatów została ucięta",
    "brak formularza aplikacji na stronie", "strona ogłoszenia niedostępna",
    "brak tytułu pojedynczego", "adres nie prowadzi do konkretnego", "portal przekierował poza ogłoszenie",
)


def _norm_url(url: str) -> str:
    return urldefrag(str(url or "").strip()).url.rstrip("/")


def _klucz_ats(url: str) -> tuple[str, str, str] | None:
    rozp = zwiad_api.rozpoznaj(url)
    return (rozp[0].lower(), rozp[1].lower(), rozp[2].lower()) if rozp else None


def _ten_sam_cel(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if _norm_url(a) == _norm_url(b):
        return True
    ka, kb = _klucz_ats(a), _klucz_ats(b)
    return bool(ka and kb and ka == kb)


def _brak_w_api(proba: dict) -> bool:
    return (proba.get("zwiad_api") or {}).get("na_liscie") is False


def _niepewna_ocena(proba: dict, prog: float) -> bool:
    pewnosc = proba.get("pewnosc_dopasowania")
    return proba.get("zyje") == "NIEPEWNE" or (isinstance(pewnosc, (int, float)) and pewnosc < prog)


def rola_zgodna(proba: dict, firma: str, tytul: str, pracodawca_researchu: str = "") -> bool:
    """Czy rola na stronie jest zgodna z ofertą po sprawdzeniu HTML."""
    if "rola_zgodna" in proba:
        return bool(proba["rola_zgodna"])
    powod = str(proba.get("powod") or "").lower()
    if any(f in powod for f in _POWODY_ODRZUTU):
        return False
    tytul_strony = str(proba.get("tytul") or "").strip()
    if proba.get("sprzeczny_formularz"):
        return bool(tytul_strony and tytul and any(
            tytul_pasuje(tytul, tytul_strony, n) for n in (firma, proba.get("firma") or "", pracodawca_researchu)
        ))
    if proba.get("kanal_url") and not powod:
        return True
    if proba.get("rola_dopasowana") or isinstance(proba.get("pewnosc_dopasowania"), (int, float)):
        return True
    if tytul_strony and tytul:
        return any(tytul_pasuje(tytul, tytul_strony, n) for n in (firma, proba.get("firma") or "", pracodawca_researchu))
    return bool(proba.get("kanal_url"))


def bramka_pewna(proba: dict, firma: str, tytul: str, prog: float) -> bool:
    """Czy adres przeszedł bramkę HTML z potwierdzoną rolą i firmą (bez potrzeby pytania)."""
    if not rola_zgodna(proba, firma, tytul) or _brak_w_api(proba) or _niepewna_ocena(proba, prog):
        return False
    if proba.get("sprzeczny_formularz"):
        return False
    firma_strony = str(proba.get("firma") or "").strip()
    if firma_strony:
        if not ta_sama_firma(firma, firma_strony):
            return False
        return bool(
            proba.get("kanal_url") or proba.get("pewnosc_dopasowania") is not None or proba.get("rola_dopasowana")
        )
    return bool(proba.get("kanal_url")) and not proba.get("wymaga_potwierdzenia")


def _sprzeczna_firma_formularza(url: str, proba: dict, firma: str) -> bool:
    """Jawnie inna firma w metadanych formularza (sama skrócona nazwa tablicy ATS nie jest sprzecznością)."""
    firma_strony = str(proba.get("firma") or "").strip()
    if not firma_strony or ta_sama_firma(firma, firma_strony) or proba.get("firma_z_tablicy"):
        return False
    tablica = (proba.get("zwiad_api") or {}).get("tablica") or (zwiad_api.rozpoznaj(url) or ("", "", ""))[1]
    return not (tablica and firma_strony.casefold() == str(tablica).casefold())


def _wskazany_ze_strony_pracodawcy(form_url: str, form_proba: dict, strony_pracodawcy: list[dict]) -> bool:
    """Czy do formularza prowadzi odsyłacz ze strony ogłoszenia pracodawcy o zgodnej firmie i roli."""
    cele = [form_url] + ([form_proba["adres_wejsciowy"]] if form_proba.get("adres_wejsciowy") else [])
    for strona in strony_pracodawcy:
        if "odsylacze_formularzy" in strona:
            if any(_ten_sam_cel(link, cel) for link in (strona.get("odsylacze_formularzy") or ()) for cel in cele):
                return True
        else:
            # Zgodność ze starszym `_surowe/zwiad-kanalu.json` bez zapisanych odsyłaczy HTML.
            rozp = zwiad_api.rozpoznaj(form_url)
            if rozp and _UUID_RX.fullmatch(rozp[2]) and rozp[2].lower() in str(strona.get("adres") or "").lower():
                return True
    return False


def _lepsza_proba(nowa: dict, stara: dict, firma: str, tytul: str, prog: float) -> bool:
    def ocena(p: dict) -> tuple:
        u = p["adres"]
        return (
            bramka_pewna(p, firma, tytul, prog), rola_zgodna(p, firma, tytul),
            linki_kanalu._bezposredni_formularz_ats(u), bool(p.get("ma_formularz")),
            bool(p.get("zwiad_api")), bool(p.get("odsylacze_formularzy")),
            bool(p.get("tytul")), bool(p.get("z_researchu")),
            len(str(p.get("powod_techniczny") or p.get("powod") or "")),
        )
    return ocena(nowa) > ocena(stara)


def _scal_proby(proby: list[dict], zrodla_url: dict[str, list[str]], firma: str, tytul: str, prog: float) -> list[dict]:
    """Łączy powtórzone próby tego samego adresu lub ogłoszenia ATS, zachowując najlepszy wynik."""
    zapisy: list[tuple[str, dict, set[str], set[str]]] = []
    for p in proby:
        adres = str(p.get("kanal_url") or p.get("adres") or "").strip()
        if not host(adres):
            continue
        kand = {**p, "adres": adres}
        zr = set(zrodla_url.get(adres) or ()) | ({"research"} if p.get("z_researchu") else set())
        wej = {p["adres_wejsciowy"]} if p.get("adres_wejsciowy") else set()
        znaleziony = next((i for i, (u, _, _, _) in enumerate(zapisy) if u == adres or _ten_sam_cel(u, adres)), None)
        if znaleziony is None:
            zapisy.append((adres, kand, zr, wej))
            continue
        _, p_ist, zr_ist, wej_ist = zapisy[znaleziony]
        zr_ist |= zr
        wej_ist |= wej
        if _lepsza_proba(kand, p_ist, firma, tytul, prog):
            if "odsylacze_formularzy" not in kand and "odsylacze_formularzy" in p_ist:
                kand["odsylacze_formularzy"] = p_ist["odsylacze_formularzy"]
            zapisy[znaleziony] = (adres, kand, zr_ist, wej_ist)
        elif "odsylacze_formularzy" not in p_ist and "odsylacze_formularzy" in kand:
            p_ist["odsylacze_formularzy"] = kand["odsylacze_formularzy"]
    return [{**p, "_zrodla": sorted(zr) or ["zwiad"], "_wejsciowe": wej} for _, p, zr, wej in zapisy]


def _z_wejsciowego(proba: dict, url: str) -> bool:
    return any(_ten_sam_cel(w, url) for w in (proba.get("_wejsciowe") or ()))


def _buduj_kandydatow(
    pasujace: list[dict], *, firma: str, tytul: str, pracodawca: str, zapisany: str, prog: float, dwa_formularze: bool
) -> list[tuple[dict, dict]]:
    def kolejnosc(p: dict) -> tuple:
        u, f = p["adres"], p.get("firma") or ""
        zgodna = bool(f and (ta_sama_firma(firma, f) or (pracodawca and ta_sama_firma(pracodawca, f))))
        return (
            not jest_formularzem(u, p), not bramka_pewna(p, firma, tytul, prog),
            _brak_w_api(p), not zgodna, bool(portal_dla_adresu(u)), not bool(f), u != zapisany,
        )

    wynik = []
    for p in sorted(pasujace, key=kolejnosc)[:MAKS_KANDYDATOW]:
        u = p["adres"]
        opis = opis_kandydata(u, p, firma=firma, dwa_formularze=dwa_formularze)
        wynik.append((p, {
            "url": u, "nazwa": nazwa_dla_czlowieka(u, p), "domena": host(u),
            "opis": opis, "powod": opis, "zrodlo": p["_zrodla"], "pasuje": True,
        }))
    return wynik


@slad.wezel("Kanał: wybór adresu")
def wybierz_kanal(
    proby: list[dict], *, firma: str, tytul: str, zapisany: str = "", zgoda: str = "",
    zrodla_url: dict[str, list[str]] | None = None, pracodawca_researchu: str = "",
    z_researchu: bool = False, prog_pewnosci: float | None = None,
) -> dict:
    """Wybiera adres wysyłki: wybór właściciela → formularz pracodawcy → zapisany → strona pracodawcy → pytanie."""
    prog = polityka_kanalu.DOMYSLNE_KANALU["pewnosc_kanalu"] if prog_pewnosci is None else prog_pewnosci
    kandydaci = _scal_proby(proby, zrodla_url or {}, firma, tytul, prog)

    def _czysty(p: dict, **extra) -> dict:
        return {**{k: v for k, v in p.items() if k not in ("_zrodla", "_wejsciowe")}, "proby": proby, **extra}

    wybrany_niepotw, proba_zgody = "", None
    if host(zgoda):
        wybr = next((c for c in kandydaci if _ten_sam_cel(c["adres"], zgoda) and rola_zgodna(c, firma, tytul, pracodawca_researchu)), None)
        wybr = wybr or next((
            c for c in kandydaci if _z_wejsciowego(c, zgoda)
            and (bramka_pewna(c, firma, tytul, prog) or (host(c["adres"]) == host(zgoda) and rola_zgodna(c, firma, tytul, pracodawca_researchu)))
        ), None)
        if wybr:
            return _czysty(wybr, kanal_url=wybr["adres"], wymaga_potwierdzenia=False, powod="", z_researchu=False)
        wybrany_niepotw = zgoda
        proba_zgody = next((c for c in kandydaci if _ten_sam_cel(c["adres"], zgoda) or _z_wejsciowego(c, zgoda)), None)

    formularze_pewne = []
    if not wybrany_niepotw:
        strony_pracodawcy = [
            c for c in kandydaci
            if not portal_dla_adresu(c["adres"]) and not jest_formularzem(c["adres"], c) and bramka_pewna(c, firma, tytul, prog)
        ]
        for c in kandydaci:
            u = c["adres"]
            if not jest_formularzem(u, c) or not rola_zgodna(c, firma, tytul) or _brak_w_api(c) or _niepewna_ocena(c, prog):
                continue
            if bramka_pewna(c, firma, tytul, prog):
                formularze_pewne.append((c, "formularz tej samej oferty u pracodawcy"))
            elif not _sprzeczna_firma_formularza(u, c, firma) and _wskazany_ze_strony_pracodawcy(u, c, strony_pracodawcy):
                formularze_pewne.append((c, "formularz pracodawcy wskazany ze strony ogłoszenia"))
        if len(formularze_pewne) == 1:
            wybr, powod_wyboru = formularze_pewne[0]
            return _czysty(
                wybr, kanal_url=wybr["adres"], wymaga_potwierdzenia=False, powod="",
                powod_wyboru=powod_wyboru, z_researchu=bool(z_researchu and wybr["adres"] != zapisany),
            )
        zewnetrzny_zapisany = bool(host(zapisany) and not w_domenie(host(zapisany), "linkedin.com"))
        if not formularze_pewne and zewnetrzny_zapisany:
            if zap := next(
                (c for c in kandydaci if (_ten_sam_cel(c["adres"], zapisany) or _z_wejsciowego(c, zapisany)) and bramka_pewna(c, firma, tytul, prog)),
                None,
            ):
                return _czysty(zap, kanal_url=zap["adres"], wymaga_potwierdzenia=False, powod="", z_researchu=False)
        if not formularze_pewne:
            if len(strony_pracodawcy) == 1:
                wybr = strony_pracodawcy[0]
                return _czysty(
                    wybr, kanal_url=wybr["adres"], wymaga_potwierdzenia=False, powod="",
                    powod_wyboru="jedyna strona ogłoszenia pracodawcy ze zgodną firmą i rolą", z_researchu=bool(z_researchu),
                )
            if not zewnetrzny_zapisany and not strony_pracodawcy:
                portale_pewne = [c for c in kandydaci if portal_dla_adresu(c["adres"]) and bramka_pewna(c, firma, tytul, prog)]
                if len(portale_pewne) == 1:
                    wybr = portale_pewne[0]
                    return _czysty(wybr, kanal_url=wybr["adres"], wymaga_potwierdzenia=False, powod="", z_researchu=bool(z_researchu))
            if len(kandydaci) == 1 and kandydaci[0].get("kanal_url") and _niepewna_ocena(kandydaci[0], prog) and not kandydaci[0].get("tytul"):
                return _czysty(kandydaci[0])

    dwa_formularze = len(formularze_pewne) >= 2
    pasujace = [c for c, _ in formularze_pewne] if dwa_formularze else [c for c in kandydaci if rola_zgodna(c, firma, tytul, pracodawca_researchu)]
    if pasujace:
        pary = _buduj_kandydatow(
            pasujace, firma=firma, tytul=tytul, pracodawca=pracodawca_researchu,
            zapisany=zapisany, prog=prog, dwa_formularze=dwa_formularze,
        )
        glowny_p, glowny_k = pary[0]
        if wybrany_niepotw:
            szczegol = (proba_zgody or {}).get("powod_techniczny") or (proba_zgody or {}).get("powod") or "nie potwierdzono oferty pod tym adresem."
            powod_tech = f"Wybrany wcześniej adres ({wybrany_niepotw}): {szczegol}"
            powod_ekranu = powod_wybranego_adresu(wybrany_niepotw, proba_zgody, sa_kandydaci=True)
        else:
            powod_tech = glowny_p.get("powod_techniczny") or glowny_p.get("powod") or glowny_k["opis"]
            powod_ekranu = "Znaleziono kilka pasujących formularzy — wybierz właściwy adres wysyłki." if dwa_formularze else glowny_k["opis"]
        return _czysty(
            glowny_p, adres=glowny_k["url"], kanal_url=None, tytul=glowny_p.get("tytul") or "",
            firma=glowny_p.get("firma") or "", powod=powod_tech, powod_ekranu=powod_ekranu,
            kandydaci=[k for _, k in pary], **({"wybrany_niepotwierdzony": wybrany_niepotw} if wybrany_niepotw else {}),
            wymaga_potwierdzenia=True, z_researchu=z_researchu,
        )

    if wybrany_niepotw:
        glowny = proba_zgody or {"adres": wybrany_niepotw, "tytul": "", "firma": ""}
        szczegol = glowny.get("powod_techniczny") or glowny.get("powod") or "nie potwierdzono oferty pod tym adresem."
        return _czysty(
            glowny, adres=wybrany_niepotw, kanal_url=None, tytul=glowny.get("tytul") or "",
            firma=glowny.get("firma") or "", powod=f"Wybrany wcześniej adres ({wybrany_niepotw}): {szczegol}",
            powod_ekranu=powod_wybranego_adresu(wybrany_niepotw, proba_zgody),
            kandydaci=[], brak_pasujacych=True, wybrany_niepotwierdzony=wybrany_niepotw,
            wymaga_potwierdzenia=False, z_researchu=z_researchu,
        )

    if kandydaci:
        glowny = next(
            (c for c in kandydaci if c.get("sprzeczny_formularz")),
            next((c for c in kandydaci if c["adres"] == zapisany), next((c for c in kandydaci if c.get("tytul")), kandydaci[0])),
        )
        return _czysty(
            glowny, adres=glowny["adres"], kanal_url=None, tytul=glowny.get("tytul") or "",
            firma=glowny.get("firma") or "", powod=glowny.get("powod") or "Nie potwierdzono ogłoszenia pod tym adresem.",
            powod_ekranu=powod_braku_dopasowania(proby), kandydaci=[], brak_pasujacych=True,
            wymaga_potwierdzenia=False, z_researchu=z_researchu,
        )

    return {"powod": next((p["powod"] for p in proby if p.get("powod")), ""), "proby": proby}


__all__ = ["MAKS_KANDYDATOW", "bramka_pewna", "opis_zmiany_adresu", "rola_zgodna", "wybierz_kanal"]
