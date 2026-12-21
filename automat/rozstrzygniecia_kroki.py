"""Rozstrzygnięcia dla kroków kanał, tryb pracy, żywotność oraz odrzuconych uwag piszącego."""

from __future__ import annotations

import hashlib

from automat import rozstrzygniecia as roz

_FILTRY_STYLU_SLOWA = (
    "cv-filtr-jasnosci", "cv-filtr-jezyka", "cv-krytyk-dopasowania",
    "filtr jasności", "filtr języka", "krytyk dopasowania",
)
_FILTRY_DECYZJI_SLOWA = (
    "cv-filtr-faktow", "cv-filtr-deklaracji", "filtr faktów", "filtr faktow",
    "filtr deklaracji", "przekłamane", "brak pokrycia", "niepotwierdzon",
)


def odpowiedzi_dla_kanalu() -> list[dict]:
    """3 odpowiedzi dla niezgodności lub braku potwierdzenia strony docelowej w kroku `kanal`."""
    return [
        {"dzialanie": "ta_sama_oferta", "etykieta": "To ta sama oferta, pisz", "skutek": "Potwierdzasz ten adres — potok ruszy dalej od sprawdzenia żywotności."},
        {"dzialanie": "wlasny_link", "etykieta": "Właściwy link", "skutek": "Zapisze nowy adres formularza i uruchomi krok kanału ponownie z tym linkiem.", "wymaga_wlasne": True},
        {"dzialanie": "odrzuc", "etykieta": "Odrzuć ofertę", "skutek": "Odrzuci tę ofertę wybranym powodem — nic nie zostanie wysłane.", "wymaga_powodu": True},
    ]


def rozstrzygniecie_kanalu(k, powod: str, szczegol: str, strona: dict, url: str, nr: int = 1, *, zaproponuj_link: bool = False) -> dict:
    """Tworzy rozstrzygnięcie dla kroku `kanal` z dwoma linkami (ogłoszenie i strona docelowa)."""
    from automat.rozstrzygniecia_kanal import odpowiedzi_kandydatow

    o = k.oferta
    firma_strony = str(strona.get("firma") or strona.get("tablica") or strona.get("system") or "").strip()
    tytul_strony = str(strona.get("tytul") or "").strip()
    linki = {
        "ogloszenie": {"tytul": str(o.get("tytul") or "").strip(), "firma": str(o.get("firma") or "").strip(), "url": str(o.get("url") or "").strip()},
        "strona": {"tytul": tytul_strony, "firma": firma_strony, "url": str(url or "").strip()},
    }
    kandydaci = [c for c in (strona.get("kandydaci") or []) if c.get("pasuje", True)]
    brak_pasujacych = bool(strona.get("brak_pasujacych")) or ("kandydaci" in strona and not kandydaci)
    wybrany_niepotw = str(strona.get("wybrany_niepotwierdzony") or "").strip()
    odpowiedzi = odpowiedzi_kandydatow(kandydaci, odpowiedzi_dla_kanalu(), brak_pasujacych=brak_pasujacych)
    sporna = str(strona.get("powod_ekranu") or powod).strip() if (brak_pasujacych or wybrany_niepotw) else powod
    wartosc_wlasne = wybrany_niepotw or (url if zaproponuj_link else "")
    return roz.utworz(
        id=f"kanal-{nr}", krok="kanal", zrodlo="kroki_kanal", rodzaj="kanal", dokument="ogłoszenie",
        sporna_rzecz=sporna,
        z_czym_sie_kloci={"cytat_strony": szczegol, "uwaga_filtra": powod},
        odpowiedzi=odpowiedzi, pole_wlasne=True,
        dodatkowe={
            "linki": linki,
            **({"kandydaci": kandydaci} if kandydaci else {}),
            "etykieta_wlasne": "Właściwy link do formularza",
            "placeholder_wlasne": "https://...",
            "typ_wlasne": "url",
            **({"wartosc_wlasne": wartosc_wlasne} if wartosc_wlasne else {}),
            "wybor_powodu": True,
        },
    )


_ODPOWIEDZ_HYBRYDA = {
    "dzialanie": "hybryda", "etykieta": "Hybryda — pisz wyjątkowo",
    "skutek": "Akceptujesz hybrydę dla tej oferty. Potok ruszy dalej od sprawdzenia kanału.",
}


def uzupelnij_odpowiedzi_trybu(lista: list[dict]) -> list[dict]:
    """Dodaje odpowiedź o hybrydzie do otwartych decyzji ze starszych teczek."""
    for r in lista:
        if isinstance(r, dict) and r.get("rodzaj") == "tryb" and r.get('zrodlo') != 'odsiew' and not r.get("odpowiedz"):
            odpowiedzi = r.get("odpowiedzi") or []
            if [o.get("dzialanie") for o in odpowiedzi] == ["zdalna", "nie_zdalna"]:
                odpowiedzi.insert(1, dict(_ODPOWIEDZ_HYBRYDA))
    return lista


def odpowiedzi_dla_trybu() -> list[dict]:
    """Odpowiedzi dla niejasnego trybu pracy w kroku `tryb`."""
    return [
        {"dzialanie": "zdalna", "etykieta": "Zdalna, pisz", "skutek": "Potwierdzasz pełną pracę zdalną — potok ruszy dalej od sprawdzenia kanału."},
        dict(_ODPOWIEDZ_HYBRYDA),
        {"dzialanie": "nie_zdalna", "etykieta": "Nie zdalna, odrzuć", "skutek": "Odrzuci ofertę (praca nie jest w pełni zdalna) — nic nie zostanie wysłane."},
    ]


def rozstrzygniecie_trybu(k, cytat: str, nr: int = 1, wynik=None) -> dict:
    """Tworzy rozstrzygnięcie dla niejasnego trybu pracy w kroku `tryb`."""
    o = k.oferta
    linki = {"ogloszenie": {"tytul": str(o.get("tytul") or "").strip(), "firma": str(o.get("firma") or "").strip(), "url": str(o.get("url") or "").strip()}}
    dowod = (wynik or {}).get('dowod_agenta') or {}
    dowod_oferty = (wynik or {}).get('dowod_oferty') or {}
    if dowod_oferty.get('zrodlo'):
        linki['ogloszenie']['url'] = dowod_oferty['zrodlo']
    cytat = dowod_oferty.get('cytat') or cytat
    if dowod and dowod['cytat'] != cytat:
        cytat = f'Ogłoszenie — {cytat}\n{dowod.get("etykieta") or "Źródło sprawdzone przez agenta"} — {dowod["cytat"]}'
    if dowod:
        linki['strona'] = {'url': dowod['zrodlo']}
    profil = (wynik or {}).get('profil') or {}
    preferencje = ', '.join(profil.get('tryby', []))
    if profil.get('miasto'):
        preferencje += f"; dojazd z {profil['miasto']}, maks. {profil['maks_dojazd_km']} km"
    spor = bool((wynik or {}).get("spor_portalu"))
    pyt = (wynik or {}).get("sporna_rzecz") or (("Portal podaje inny tryb pracy niż treść ogłoszenia." if spor else "Agent nie potwierdził, czy tryb pracy pasuje do Twojego Profilu.") + " Czy chcesz pisać CV?")
    return roz.utworz(
        id=f"tryb-{nr}", krok="tryb", zrodlo="odsiew" if wynik is not None else "bramka-zdalna", rodzaj="tryb", dokument="ogłoszenie",
        sporna_rzecz=pyt,
        z_czym_sie_kloci={"cytat_strony": cytat or "Brak jednoznacznej informacji o trybie pracy.", "uwaga_filtra": preferencje},
        odpowiedzi=odpowiedzi_dla_trybu() if wynik is None else [
            {"dzialanie": "zdalna", "etykieta": "Pasuje — pisz CV", "skutek": "Rozpocznie pisanie CV dla tej oferty."},
            {"dzialanie": "nie_zdalna", "etykieta": "Nie pasuje — odrzuć", "skutek": "Odrzuci ofertę, nic nie zostanie wysłane."},
        ], dodatkowe={"linki": linki, **({"spor_portalu": True} if spor else {})},
    )


def odpowiedzi_dla_odrzuconej_uwagi() -> list[dict]:
    """2 odpowiedzi dla odrzuconej przez piszącego uwagi filtra faktów albo deklaracji."""
    return [
        {"dzialanie": "przyjmij_uwage", "etykieta": "Przyjmij uwagę filtra", "skutek": "Piszący wprowadzi tę uwagę filtra do dokumentu."},
        {"dzialanie": "zostaw_jak_jest", "etykieta": "Zostaw jak jest", "skutek": "Dokument zostaje bez tej zmiany; uwaga zostaje odrzucona."},
    ]


def _filtr_odrzuconej(o: dict, uwagi: list) -> str:
    jawny = str(o.get("filtr") or o.get("zrodlo") or "").strip().lower()
    if any(s in jawny for s in _FILTRY_STYLU_SLOWA):
        return jawny
    if any(s in jawny for s in ("fakt", "deklaracj")):
        return "cv-filtr-deklaracji" if "deklaracj" in jawny else "cv-filtr-faktow"
    tekst = f"{o.get('uwaga', '')} {o.get('powod', '')}".lower()
    if any(s in tekst for s in _FILTRY_STYLU_SLOWA):
        return "styl"
    if any(s in tekst for s in _FILTRY_DECYZJI_SLOWA):
        return "cv-filtr-deklaracji" if ("deklaracj" in tekst or "niepotwierdzon" in tekst) else "cv-filtr-faktow"
    for u in uwagi or ():
        f = str(u.get("filtr") or "").lower()
        if f in ("cv-filtr-faktow", "cv-filtr-deklaracji") and o.get("uwaga") and str(o["uwaga"])[:40].lower() in str(u.get("uwagi") or "").lower():
            return f
    return "styl"


def rozstrzygniecia_z_odrzuconych(
    odrzucone: list, *, uwagi: list = (), krok: str = "weryfikacja", istniejace: list[dict] = (), start_nr: int = 1
) -> tuple[list[dict], list[dict]]:
    """Rozdziela odrzucone przez piszącego uwagi: fakty/deklaracje -> rozstrzygnięcia, styl -> zostają decyzją automatu."""
    nowe, styl, nr = [], [], start_nr
    for o in odrzucone or ():
        if not isinstance(o, dict):
            continue
        filtr = _filtr_odrzuconej(o, uwagi)
        if filtr not in ("cv-filtr-faktow", "cv-filtr-deklaracji"):
            styl.append(o)
            continue
        uwaga = str(o.get("uwaga") or "").strip()
        powod = str(o.get("powod") or "").strip()
        dok = str(o.get("dokument") or "CV")
        dok = dok if dok in roz.DOKUMENTY else "CV"
        if not uwaga or roz.czy_rozstrzygniete_zdanie(list(istniejace) + nowe, dok, uwaga):
            continue
        nowe.append(
            roz.utworz(
                id=f"{krok}-o{nr}", krok=krok, zrodlo=filtr, rodzaj="odrzucona_uwaga", dokument=dok,
                sporna_rzecz=uwaga,
                z_czym_sie_kloci={"cytat_bazy": f"Piszący odrzucił uwagę ({filtr}): {powod or 'bez podanego powodu'}", "uwaga_filtra": uwaga},
                odpowiedzi=odpowiedzi_dla_odrzuconej_uwagi(),
            )
        )
        nr += 1
    return nowe, styl


def _migawka_dokumentow(k) -> dict[str, str]:
    from automat.kroki_pisanie import plik_odpowiedzi

    stan_plikow = {}
    for nazwa in ("cv-dopasowane.html", "list-motywacyjny.md", plik_odpowiedzi(k), "jak-aplikowac.md"):
        sc = k.kat / nazwa
        if sc.is_file():
            stan_plikow[nazwa] = sc.read_text(encoding="utf-8", errors="replace")
    return stan_plikow


def _dopasuj_ponowne_odrzucenia(do_przyjecia: list[dict], odrzucone: list) -> tuple[dict[str, dict], list[dict]]:
    """Przypisuje ponowne odrzucenia z `poprawka` do pozycji `do_przyjecia` (najpierw po treści, potem nieprzypisane)."""
    slowniki = [o for o in odrzucone if isinstance(o, dict)]
    wynik: dict[str, dict] = {}
    uzyte: set[int] = set()
    for r in do_przyjecia:
        cel = roz.normalizuj_tekst(r.get("sporna_rzecz", ""))
        for o in slowniki:
            if id(o) in uzyte:
                continue
            nu = roz.normalizuj_tekst(o.get("uwaga", ""))
            if cel and nu and (cel == nu or (min(len(cel), len(nu)) >= 12 and (cel in nu or nu in cel))):
                wynik[r["id"]] = o
                uzyte.add(id(o))
                break
    reszta_o = [o for o in slowniki if id(o) not in uzyte]
    if len(do_przyjecia) == 1 and reszta_o and do_przyjecia[0]["id"] not in wynik:
        wynik[do_przyjecia[0]["id"]] = reszta_o[0]
        uzyte.add(id(reszta_o[0]))
    else:
        for r in do_przyjecia:
            if r["id"] in wynik:
                continue
            filtr = str(r.get("zrodlo") or "").strip().lower()
            for o in slowniki:
                if id(o) not in uzyte and filtr and filtr in str(o.get("filtr") or "").strip().lower():
                    wynik[r["id"]] = o
                    uzyte.add(id(o))
                    break
    return wynik, [o for o in slowniki if id(o) not in uzyte]


def zastosuj_odrzucone_uwagi(k, lista: list[dict]) -> tuple[list[str], list[str]]:
    """Stosuje decyzje dla odrzuconych uwag piszącego („Przyjmij uwagę filtra” / „Zostaw jak jest”)."""
    from automat.kroki_pisanie import poprawka

    zastosowane_ids, podsumowanie, bledy, do_przyjecia = [], [], [], []
    for r in lista:
        if r.get("rodzaj") != "odrzucona_uwaga" or not r.get("odpowiedz") or r.get("zastosowano"):
            continue
        if r["odpowiedz"] == "zostaw_jak_jest":
            podsumowanie.append(f"{r['dokument']}: zostawiono bez zmian (uwaga {r.get('zrodlo') or 'filtra'} odrzucona decyzją użytkownika)")
            zastosowane_ids.append(r["id"])
        elif r["odpowiedz"] == "przyjmij_uwage":
            do_przyjecia.append(r)
    if do_przyjecia:
        przed = _migawka_dokumentow(k)
        uwagi = [{"filtr": r.get("zrodlo") or "cv-filtr-faktow", "uwagi": f"OBOWIĄZKOWO PRZYJMIJ (decyzja użytkownika): {r['sporna_rzecz']}"} for r in do_przyjecia]
        wynik = poprawka(k, "poprawka-decyzja", uwagi, [], wymus_decyzje=True) or {}
        po = _migawka_dokumentow(k)
        zmienione = {n for n in set(przed) | set(po) if przed.get(n) != po.get(n)}
        odrzucone = wynik.get("odrzucono") or []
        ponowne_po_id, nieprzypisane = _dopasuj_ponowne_odrzucenia(do_przyjecia, odrzucone)
        for r in do_przyjecia:
            ponowne = ponowne_po_id.get(r["id"])
            if ponowne is not None:
                powod_odrz = str(ponowne.get("powod") or "bez podanego powodu").strip()
                bledy.append(f"{r['dokument']}: piszący ponownie odrzucił uwagę filtra „{r['sporna_rzecz'][:120]}” ({powod_odrz})")
                continue
            if not zmienione:
                bledy.append(f"{r['dokument']}: piszący nie wprowadził uwagi filtra „{r['sporna_rzecz'][:120]}” (brak zmian w dokumentach)")
                continue
            podsumowanie.append(f"{r['dokument']}: przyjęto uwagę filtra decyzją użytkownika")
            zastosowane_ids.append(r["id"])
        for o in nieprzypisane:
            powod_odrz = str(o.get("powod") or "bez podanego powodu").strip()
            bledy.append(f"piszący ponownie odrzucił uwagę filtra „{str(o.get('uwaga') or '')[:120]}” ({powod_odrz})")
    if zastosowane_ids:
        roz.oznacz_zastosowane(k.kat, zastosowane_ids)
    return podsumowanie, bledy


_DOMYSLNA_UWAGA_KONTROLI = "Kontrola zgłosiła uwagę bez szczegółów."


def skrot_odpowiedzi(tekst: str) -> str:
    """Skrót SHA-256 znormalizowanej treści odpowiedzi filtra (wiąże zgodę „Zostaw mimo uwagi” z treścią)."""
    norm = roz.normalizuj_tekst(roz.usun_wstep_procedury(tekst))
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24] if norm else ""


def czy_zaakceptowana_uwaga(
    lista: list[dict], filtr: str, uwaga: str, *, skrot_odpowiedzi: str = "", staly_tekst: bool = False
) -> bool:
    """Czy użytkownik zaakceptował już („Zostaw mimo uwagi”) tę samą ogólną uwagę tego filtra."""
    cel = roz.normalizuj_tekst((uwaga or "").strip() or _DOMYSLNA_UWAGA_KONTROLI)
    for r in lista:
        if r.get("rodzaj") != "ponowna_kontrola" or r.get("zrodlo") != filtr or r.get("odpowiedz") != "zostaw_mimo_uwagi":
            continue
        zapisany = str(r.get("skrot_odpowiedzi") or "")
        if skrot_odpowiedzi and zapisany:
            if zapisany == skrot_odpowiedzi:
                return True
            continue
        if skrot_odpowiedzi and staly_tekst:
            continue
        if not zapisany and roz.normalizuj_tekst(r.get("sporna_rzecz", "")) == cel:
            return True
    return False


def rozstrzygniecie_ponownej_kontroli(
    filtr: str, uwaga: str, nr: int, *, link_protokolu: bool = False, skrot_odpowiedzi: str = ""
) -> dict:
    """Pokazuje uwagę, której nie można przypisać do konkretnego zdania w dokumentach."""
    uwaga = (uwaga or "").strip() or _DOMYSLNA_UWAGA_KONTROLI
    dod = {**({"link_protokolu": True} if link_protokolu else {}), **({"skrot_odpowiedzi": skrot_odpowiedzi} if skrot_odpowiedzi else {})}
    return roz.utworz(
        id=f"weryfikacja-{nr}", krok="weryfikacja", zrodlo=filtr,
        rodzaj="ponowna_kontrola", dokument="CV", sporna_rzecz=uwaga,
        z_czym_sie_kloci={},
        odpowiedzi=[
            {"dzialanie": "sprawdz_ponownie", "etykieta": "Sprawdź ponownie", "skutek": "Dokumenty przejdą ponowną kontrolę."},
            {"dzialanie": "zostaw_mimo_uwagi", "etykieta": "Zostaw mimo uwagi", "skutek": "Dokumenty zostają bez zmian, a oferta przejdzie do kolejnego kroku."},
        ],
        dodatkowe=dod or None,
    )
