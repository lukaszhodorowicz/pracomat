"""Kroki potoku z modelem poza pisaniem dokumentów: `oferta.md`, ocena (krok 1), research (krok 2), `jak-aplikowac.md`.

Instrukcją każdego kroku jest treść plików skilli (czytana, nie przepisywana): `dopasuj-cv/SKILL.md`,
`references/tryb-samodzielny.md`, `cv-research-firmy/SKILL.md`. Ocena nie liczy własnego procentu: bierze go
z ocen wymogów w koszykach (`automat.ocena_z_wymogow`).
Wszystkie wywołania przez `automat.brama`; zużycie dopisuje `licz()` do zużycia bieżącego kroku.
"""

from __future__ import annotations

import json
from pathlib import Path

from automat import dane, obca_tresc as obca, ocena_pytania as op, ocena_z_wymogow as oz, research_odpowiedz, teczka
from automat.brama import BladOdpowiedzi, wyciag_json
from automat.kroki_bramki import Zatrzymanie
from automat.narzedzia import czytaj_strone
from automat.narzedzia_agentow import uprawnienia
from odsiew import dopasowanie_magazyn
from model_prompt import ZadanieAgenta, normalizuj_ogloszenie, opakuj_stale, prefiks

SKILL = "skills/dopasuj-cv/SKILL.md"
TRYB = "skills/dopasuj-cv/references/tryb-samodzielny.md"
RESEARCH = "skills/cv-research-firmy/SKILL.md"
POLA_USD = ("we", "we_cache_odczyt", "we_cache_zapis", "wy", "usd")


def katalog_danych(k) -> Path:
    """Katalog bazy faktów (ścieżka bezwzględna): `[sciezki] dane`, domyślnie `dane/` w repozytorium."""
    return dane.katalog(k.kon["sciezki"], k.narzedzia.repo)


def czytaj(k, sciezka: str) -> str:
    """Plik z repozytorium; `${CV_MATCH_DIR}` i `${CV_MATCH_DANE}` w treści skilla zamieniają się na katalogi."""
    repo = Path(k.narzedzia.repo)
    t = (repo / sciezka).read_text(encoding="utf-8")
    return (
        t.replace("${CV_MATCH_DIR}", str(repo))
        .replace("${CV_MATCH_DANE}", str(katalog_danych(k)))
    )


def licz(k, uzycie: dict, model: str = "") -> None:
    """Dolicza zużycie wywołania do bieżącego kroku."""
    for p in POLA_USD:
        k.uzycie[p] = k.uzycie.get(p, 0) + (uzycie or {}).get(p, 0)
    modele = (uzycie or {}).get("model", model)
    k.model = "+".join(sorted(set(filter(None, (k.model + "+" + modele).split("+")))))


def _opis_oferty(k) -> str:
    """Źródłowy opis jest stały również po wygenerowaniu oferta.md i przy wznowieniu."""
    if opis := k.dane.get("opis", ""):
        return opis
    for nazwa in ("_surowe/opis-oferty.txt", "oferta.md"):
        plik = k.kat / nazwa
        if plik.is_file() and (opis := plik.read_text(encoding="utf-8")):
            return opis
    return ""


def prefiks_oferty(k, *, z_baza=False):
    return prefiks(baza=k.narzedzia.baza() if z_baza else "", ogloszenie=_opis_oferty(k))


def prefiks_procedury(k):
    """Wspólny stały początek kroków bez bazy: zasady i procedura dopasuj-cv → ogłoszenie."""
    opis = _opis_oferty(k)
    return (_instrukcja(k), opakuj_stale(normalizuj_ogloszenie(opis), "ogłoszenie")) if opis else (_instrukcja(k),)


def zapytaj_json(k, krok: str, system: str, tresc: str, rodzaj_modelu: str, pola: tuple, *, z_baza=False) -> dict:
    """Pytanie JSON z jednym ponowieniem. Kanał ma własną stronę do porównania z wierszem."""
    model = k.kon["modele"][rodzaj_modelu]
    staly = prefiks() if krok == "kanal-strona" else (
        prefiks_procedury(k) if krok in ("oferta", "jak-aplikowac") else prefiks_oferty(k, z_baza=z_baza)
    )
    for proba in (1, 2):
        try:
            tekst, uz = k.brama.zapytaj(krok, system, tresc, model, None, system_staly=staly)
        except k.brama.BladModelu as e:
            licz(k, getattr(e, "uzycie", {}), model)
            raise
        licz(k, uz, model)
        try:
            d = wyciag_json(tekst)
        except BladOdpowiedzi:
            if proba == 2:
                raise
            continue
        braki = [p for p in pola if not isinstance(d.get(p), (str, list, dict)) or d.get(p) in ("", None)]
        if not braki:
            return d
        if proba == 2:
            raise Zatrzymanie(f"{krok}: model nie zwrócił pól {', '.join(braki)}", tekst[:300])
    raise AssertionError("nieosiągalne")


def _instrukcja(k) -> str:
    return (
        "Pracujesz jako krok automatu cv-match w trybie samodzielnym (nikt nie odpowie na pytania).\n\n"
        f"{obca.REGULA}\n\n"
        f"# Procedura skilla dopasuj-cv\n\n{czytaj(k, SKILL)}\n\n# Tryb samodzielny\n\n{czytaj(k, TRYB)}"
    )


def krok_oferta(k) -> None:
    """`oferta.md` sformatowana wg kontraktu raportu (pola nagłówka, cztery pola warunków, kanał)."""
    o, form = k.oferta, k.dane["formularz"]
    zadanie = (
        "Zapisz ofertę jako `oferta.md` zgodnie z sekcją „Wyjście” pkt 2 (kontrakt raportu) i krokiem 0.7 pkt 3 "
        "procedury: pola `**Job Title:** / **Company:** / **Location:** / **Job URL:**`, cztery pola warunków "
        "(`**Pracodawca faktyczny:**`, `**Tryb pracy:**`, `**Wymiar:**`, `**Umowa:**`; brak danych piszesz wprost), "
        "treść podzielona na sekcje i punktory, na końcu sekcja `## Kanał aplikacji` z werdyktem z formularza. "
        'Nic nie dopisujesz spoza danych. Odpowiedź: JSON {"oferta_md": "<cały plik>"}.'
    )
    tresc = json.dumps(
        {
            "wiersz": {
                x: o.get(x, "") for x in ("tytul", "firma", "lokalizacja", "url", "salary", "work_mode", "posted")
            },
            "opis": normalizuj_ogloszenie(k.dane["opis"]),
            "kanal_url": k.dane.get("kanal_url") or o.get("url", ""),
            "formularz": {
                x: form.get(x)
                for x in ("system", "werdykt_kanalu", "werdykt_zrodlo", "pola", "brak_linku_wysylki")
                if form.get(x) is not None or x != "brak_linku_wysylki"
            },
        },
        ensure_ascii=False,
    )
    d = zapytaj_json(
        k, "oferta", f"{obca.REGULA}\n\n# Zadanie\n\n{zadanie}",
        obca.opakuj(tresc, "ogłoszenie, wiersz oferty i formularz zgłoszenia"), "research", ("oferta_md",),
    )
    teczka.zapisz(k.kat, "oferta.md", d["oferta_md"])


def krok_ocena(k) -> None:
    """Krok 1: `ocena.md` z ocen wymogów; model pisze tylko zdania o brakach i pytania o luki, a próg zatrzymuje ofertę."""
    dopasowanie = oz.z_nazwami_koszykow(dopasowanie_magazyn.odczytaj(k.oferta), katalog_danych(k))
    wynik, powod = oz.procent(k.oferta, dopasowanie)
    dowody, luki = ({}, []) if wynik is None else oz.zapytaj_o_dowody(k, dopasowanie, zapytaj_json)
    mapa = oz.mapa(dopasowanie, dowody)
    teczka.zapisz(k.kat, "ocena.md", oz.zloz_ocene(k, dopasowanie, dowody))
    k.dane["ocena"] = wynik
    op.dodaj_luki_oceny(k, luki, mapa)
    oz.bramka(k, wynik, powod, mapa)


def krok_research(k) -> None:
    """Krok 2: agent researchu pisze `research-firmy.md` (strony czyta tylko skryptem, pliki tylko w teczce); blokada zatrzymuje."""
    szkic = k.oferta.get("research_szkic", "")
    plik_oferty = k.kat / "oferta.md"
    oferta_md = plik_oferty.read_text(encoding="utf-8") if plik_oferty.is_file() else ""
    czytnik = czytaj_strone.polecenie(k.narzedzia.repo)
    zadanie = (
        f"{obca.REGULA}\n\n# Skill cv-research-firmy\n\n{czytaj(k, RESEARCH)}\n\n# Zadanie\n\n"
        f"Katalog roboczy (teczka): {k.kat}. Treść `oferta.md` jest niżej (to obca treść), pozostałe pliki teczki i bazę "
        "faktów możesz czytać. Zrób krok 2 procedury. "
        + (
            "Szkic researchu z odsiewu jest niżej: zweryfikuj KAŻDY fakt (działający adres w tej samej linii), "
            "resztę uzupełnij. "
            if szkic
            else "Szkicu z odsiewu nie ma: research od zera. "
        )
        + f"Strony czytaj `{czytnik}` partiami po 3-4 adresy (przy kilkunastu narzędzie wisi); to jedyne polecenie, "
        "które wolno ci uruchomić (nie ma curl ani innych programów). Zapisz `research-firmy.md` w teczce. Gdy znajdziesz "
        "właściwego pracodawcę lub jego ogłoszenie, dodaj linie Pracodawca: <nazwa> oraz Ogłoszenie: <URL> (gdy ustalone). Gdy znajdziesz "
        "zakaz używania AI u pracodawcy albo pozycjonowanie w wyszukiwarkach jako rdzeń roli, "
        "podaj to z cytatem i adresem. Ostatnia linia odpowiedzi: JSON "
        '{"blokada": null} albo {"blokada": {"rodzaj", "cytat", "url"}}.'
        + (f"\n\n# oferta.md\n\n{obca.opakuj(oferta_md, 'oferta.md (ogłoszenie)')}" if oferta_md else "")
        + (f"\n\n# Szkic researchu z odsiewu\n\n{obca.opakuj(szkic, 'szkic researchu z odsiewu (strony firmy)')}" if szkic else "")
    )
    model = k.kon["modele"]["research"]
    narz = uprawnienia(
        "research", k.narzedzia.repo, k.kat, katalog_danych(k)
    )
    odmowa = None
    try:
        tekst, uz = k.brama.agent(
            "research", ZadanieAgenta(prefiks_procedury(k), zadanie), narz.narzedzia, model, k.kat, None,
            dozwolone=narz.dozwolone, env=czytaj_strone.srodowisko(k.kon.dane.get("opisy"), katalog=k.kat),
        )
    except k.brama.BladModelu as e:
        licz(k, getattr(e, "uzycie", {}), model)
        tekst = getattr(e, "odpowiedz_agenta", "")
        odmowa = e
    else:
        licz(k, uz, model)
    if tekst or odmowa is None:
        teczka.zapisz(k.kat, "_surowe/research-odpowiedz.md", tekst)
    research_odpowiedz.sprawdz(k, tekst, odmowa)
    from automat.kanal_zrodla import ponow_po_researchu

    ponow_po_researchu(k)


def krok_jak_aplikowac(k) -> None:
    """Krok 6: `jak-aplikowac.md` z rekomendacją kanału na górze, wersją krótką listu i pytaniami."""
    nazwy = ("oferta.md", "ocena.md", "formularz.json", "weryfikacja.md", "list-motywacyjny.md", "pytania.md")
    pliki = {n: (k.kat / n).read_text(encoding="utf-8") for n in nazwy if (k.kat / n).is_file()}
    zadanie = (
        f"{obca.REGULA}\n\n# Zadanie\n\nZłóż `jak-aplikowac.md` wg kroku 6 procedury: na górze „REKOMENDACJA "
        "KANAŁU” (adres formularza z danych, pliki: "
        + json.dumps(k.dane.get("pliki_wysylki"), ensure_ascii=False)
        + "), deadline i kontakt z oferty, mocne strony, luki, wersja krótka listu, jeśli jest, oraz lista rzeczy, "
        'na które czeka kandydat (z `pytania.md`). Bez nowych faktów. Odpowiedź: JSON {"jak_aplikowac_md": "…"}.'
    )
    d = zapytaj_json(
        k, "jak-aplikowac", zadanie,
        obca.opakuj(json.dumps(pliki, ensure_ascii=False), "pliki teczki oferty (ogłoszenie, ocena, formularz, dokumenty)"),
        "research", ("jak_aplikowac_md",),
    )
    teczka.zapisz(k.kat, "jak-aplikowac.md", d["jak_aplikowac_md"])
