"""Funkcje pomocnicze ofert (`z_biegu`, `z_aplikacji`, `dubel_blok`) i dawne sekcje stanów ekranu `/oferty`.

Po D-2026-11-18-01 ekran `/oferty` pokazuje jedną listę (`oferty_wszystkie`) zamiast sekcji stanów; `oferta_ekran`
i `oferty_wszystkie` korzystają z `z_biegu`, `z_aplikacji` (dane oferty z magazynu, z biegu albo z aplikacji) oraz
`dubel_blok` (napis o bliźniaku z opcjonalnym przyciskiem „Zaktualizuj CV”). Pozostałe funkcje (`sekcje` i poszczególne
sekcje stanów oraz grupy zwijane) nie są już wyświetlane na `/oferty`.
"""

from __future__ import annotations

from html import escape

from automat import dubel, dubel_teksty, ikony
from automat import oferty_filtry as f, oferty_karta as k, oferty_magazyn as om, oferty_stan as ostan
from automat import rama, stan as st, stan_oferty_opis as opis_stanu, strona_dubel as sd, strona_wysylki as sw
from automat.strona_karty import ocena_z_teczki
from automat.strona_oferty import kolejka_wolna, wynik_biegu
from automat.strona_teczki import akcje_oferty
from automat.strona_widok import STANY_CZEKA, STANY_W_PRACY, STANY_W_WYSYLCE
from odsiew.nieocenione import nieoceniona


def _magazyn(w) -> dict:
    if getattr(w, "_mapa_magazynu", None) is None:
        w._mapa_magazynu = {(o["tab"], o["id"]): o for o in om.oferty_widoku(w)}
    return w._mapa_magazynu


def _pobrano_biegu(w) -> dict:
    if getattr(w, "_pobrano_biegu", None) is None:
        wynik = wynik_biegu(w)
        w._pobrano_biegu = {
            (o["tab"], o["id"]): o.get("pobrano", "")
            for klucz in ("kolejka", "pominiete", "do_potwierdzenia", "nieocenione")
            for o in wynik.get(klucz, [])
        }
    return w._pobrano_biegu


def z_biegu(w, o: dict) -> dict:
    """Oferta z ostatniego biegu uzupełniona danymi z magazynu (tryb pracy, portal, dzień)."""
    m = _magazyn(w).get((o["tab"], o["id"]), {})
    x = {**m, **{k_: v for k_, v in o.items() if v not in (None, "")}}
    x["portal"] = m.get("portal") or f.portal(x)
    x["dzien"] = f.dzien_znalezienia(x.get("pobrano", ""))
    x.setdefault("salary", "")
    return x


def z_aplikacji(w, a: dict) -> dict:
    """Aplikacja ze stan.db w kształcie oferty; dzień znalezienia z magazynu, biegu albo czasu założenia aplikacji."""
    m = _magazyn(w).get((a["tab"], a["wiersz"]), {})
    x = {**m, "tab": a["tab"], "id": a["wiersz"]}
    for pole in ("tytul", "firma", "url"):
        x[pole] = a.get(pole) or m.get(pole, "")
    x["portal"] = m.get("portal") or f.portal(x)
    czas = (
        m.get("pobrano")
        or _pobrano_biegu(w).get((a["tab"], a["wiersz"]))
        or a.get("utworzono", "")
    )
    x["dzien"] = f.dzien_znalezienia(czas)
    return x


def dubel_blok(w, o: dict, z_aktualizacja: bool = True) -> tuple:
    """(HTML napisu o ofercie, która wróciła, z ewentualnym „Zaktualizuj CV”, czy wolno pokazać „Napisz CV”); `z_aktualizacja=False` bez tego przycisku."""
    t = sd.trafienie(w, o)
    if t is None:
        return "", True
    prog = w.kon.dane.get("dni_aktualizacji_cv", dubel.DNI_DOMYSLNIE)
    odnosnik = ""
    if t.tab is not None and t.wiersz is not None:
        napis = "Zobacz CV i list" if t.rodzaj == "cv_napisane" else "Zobacz"
        odnosnik = f' <a href="oferta/{int(t.tab)}/{int(t.wiersz)}">{napis}</a>'
    html = f'<p class="r-dub">{ikony.ikona("info-circle", 16)}{escape(dubel_teksty.etykieta(t, prog))}{odnosnik}</p>'
    if t.rodzaj == "cv_napisane" and z_aktualizacja:
        html += k.przyciski([("aktualizuj", "")], o, w.zn, w.aktywna, w.powody)
    return html, t.rodzaj == "podobne"


def karta_aplikacji(w, a: dict, z_ocena: bool = True) -> str:
    o = z_aplikacji(w, a)
    kat = w.teczki_ofert.get((a["tab"], a["wiersz"]))
    link = (
        f'<a href="oferta/{int(a["tab"])}/{int(a["wiersz"])}">Zobacz CV i list</a>'
        if opis_stanu.ma_cv(kat)
        else ""
    )
    linia, klasa = k.stan_html(
        a, sw.Wysylki(w.s).ostatnie(a["tab"], a["wiersz"]), w.dzis_warszawa, link, kat=kat
    )
    srodek = k.ocena(*ocena_z_teczki(kat)) if z_ocena else ""
    akcje = akcje_oferty(w.s, o, w.poziom, w.milczenie, w.z_panelu, kat=kat, kon=w.kon)
    stopka = linia + k.przyciski(akcje, o, w.zn, w.aktywna, w.powody)
    return k.karta(
        o,
        w.dzis_warszawa,
        srodek,
        stopka,
        nowa=w.dzisiaj(a) and a["stan"] == st.CV_GOTOWE,
        klasa=klasa,
    )


def karta_kolejki(w, o: dict) -> str:
    """Nowa oferta z kolejki albo „do potwierdzenia”: krótka ocena odsiewu, „Nie interesuje mnie” i „Napisz CV”."""
    o = z_biegu(w, o)
    napis, wolno = dubel_blok(w, o)
    akcje = (
        [("odrzuc", "odrzuć"), ("napisz", "napisz CV")]
        if wolno
        else [("odrzuc", "odrzuć")]
    )
    srodek = k.ocena(str(o.get("powod_odsiewu") or ""), "") + napis
    stopka = k.przyciski(akcje, o, w.zn, w.aktywna, w.powody)
    return k.karta(
        o,
        w.dzis_warszawa,
        srodek,
        stopka,
        nowa=o["dzien"] == w.dzis_warszawa.isoformat(),
    )


def _aplikacje(w, filtry: f.Filtry, stany: tuple) -> list:
    return [
        a
        for a in w.aplikacje(stany)
        if filtry.pasuje(ostan.ze_stanem(z_aplikacji(w, a), a["stan"]))
    ]


def _z_biegu(w, filtry: f.Filtry, klucz: str) -> list:
    # oferta z biegu bez własnego stanu w potoku (`kolejka_wolna`): stan bierze z magazynu
    return [
        o
        for o in kolejka_wolna(w, klucz)
        if filtry.pasuje(ostan.ze_stanem(z_biegu(w, o), st.NOWA))
    ]


def czekaja(w, filtry: f.Filtry) -> str:
    apki = _aplikacje(w, filtry, STANY_CZEKA)
    tresc = "".join(karta_aplikacji(w, a) for a in apki) or rama.pusto(
        "Na razie nic nie czeka na Twoją decyzję."
    )
    return rama.sekcja(
        "CV gotowe: wyślij albo odrzuć",
        len(apki),
        tresc,
        kropka=True,
        id_="czekaja",
        podpis="Do tych ofert CV i list są już napisane albo pisanie się zatrzymało. Zdecyduj, co dalej.",
    )


def _sekcja_stanu(
    w, filtry: f.Filtry, tytul: str, stany: tuple, podpis: str = ""
) -> str:
    apki = _aplikacje(w, filtry, stany)
    return (
        rama.sekcja(
            tytul,
            len(apki),
            "".join(karta_aplikacji(w, a) for a in apki),
            podpis=podpis,
        )
        if apki
        else ""
    )


def nowe(w, filtry: f.Filtry) -> str:
    lista = _z_biegu(w, filtry, "kolejka")
    return (
        rama.sekcja(
            "Pasujące oferty bez CV",
            len(lista),
            "".join(karta_kolejki(w, o) for o in lista),
            podpis="Automat uznał te oferty za pasujące. CV jeszcze nie ma: zleć pisanie albo odrzuć.",
        )
        if lista
        else ""
    )


def _bez_werdyktu(o: dict) -> bool:
    return nieoceniona(o.get("triaz"), o.get("powod_odsiewu"))


def niepewne_i_nieocenione(w, filtry: f.Filtry) -> tuple:
    """(niepewne z werdyktem modelu, nieocenione); stary bieg trzyma nieocenione w `do_potwierdzenia`, więc je stamtąd wyjmuje."""
    potw = _z_biegu(w, filtry, "do_potwierdzenia")
    nieoc = _z_biegu(w, filtry, "nieocenione") + [o for o in potw if _bez_werdyktu(o)]
    return [o for o in potw if not _bez_werdyktu(o)], nieoc


def do_potwierdzenia(w, filtry: f.Filtry) -> str:
    lista = niepewne_i_nieocenione(w, filtry)[0]
    if not lista:
        return ""
    return rama.grupa(
        "Niepewne: sprawdź sam",
        len(lista),
        "Automat nie był pewien, czy te oferty pasują, na przykład nie wiadomo, czy praca jest zdalna.",
        "".join(karta_kolejki(w, o) for o in lista),
    )


# (tytuł, podpis) sekcji nieocenionych: z ponawianiem i bez (D-2026-11-17-01: domyślnie limit_ponowien_triazu = 0)
NIEOCENIONE_PONAWIANE = (
    "Nieocenione: automat spróbuje jeszcze raz",
    "Model AI nie odpowiedział, więc automat jeszcze nie ocenił tych ofert; przy każdym cyklu ocenia kolejną partię.",
)
NIEOCENIONE_BEZ_PONOWIEN = (
    "Nieocenione: model ich nie ocenił",
    "Model AI nie odpowiedział, więc automat nie ocenił tych ofert i nie oceni ich ponownie. Przejrzyj je sam.",
)


def nieocenione(w, filtry: f.Filtry) -> str:
    lista = niepewne_i_nieocenione(w, filtry)[1]
    if not lista:
        return ""
    ponawia = int(w.kon.dane.get("limit_ponowien_triazu") or 0) > 0
    tytul, podpis = NIEOCENIONE_PONAWIANE if ponawia else NIEOCENIONE_BEZ_PONOWIEN
    return rama.grupa(tytul, len(lista), podpis, "".join(karta_kolejki(w, o) for o in lista))


def _wiersz_pominietej(w, o: dict) -> str:
    o = z_biegu(w, o)
    co = " · ".join(
        escape(x) for x in (o.get("firma", ""), o.get("lokalizacja", "")) if x
    )
    przycisk = ""
    if not str(o.get("powod", "")).startswith("już w toku"):
        napis, wolno = dubel_blok(w, o)
        przycisk = napis + (
            k.przyciski([("mimo", "napisz mimo to")], o, w.zn, w.aktywna, w.powody)
            if wolno
            else ""
        )
    tytul = f'<a href="oferta/{int(o["tab"])}/{int(o["id"])}"><b>{escape(o.get("tytul") or "(bez tytułu)")}</b></a>'
    return (
        f'<div class="r-skip"><div class="r-skip-main">{tytul} <span>· {co}</span>'
        f'<p class="r-skip-why">{escape(k.zrodlo(o, w.dzis_warszawa))}</p></div>'
        f"{k.link_ogloszenia(o, 'r-ext')}{przycisk}</div>"
    )


def pominiete(w, filtry: f.Filtry) -> str:
    """Pominięte oferty ostatniego biegu po powodzie (najliczniejszy pierwszy), każda z „Napisz mimo to”."""
    lista = _z_biegu(w, filtry, "pominiete")
    if not lista:
        return ""
    powody: dict = {}
    for o in lista:
        powody.setdefault(k.powod(o["powod"]), []).append(o)
    tresc = "".join(
        f'<p class="r-sub">{k.ikona("ban", "i-xs")}{escape(p)} ({len(oo)})</p>'
        + "".join(_wiersz_pominietej(w, o) for o in oo)
        for p, oo in sorted(powody.items(), key=lambda x: -len(x[1]))
    )
    return rama.grupa(
        "Pominięte przez automat",
        len(lista),
        "Te oferty automat ocenił jako pasujące, ale ich nie wziął. Powód stoi przy każdej grupie.",
        tresc,
    )


def sekcje(w, filtry: f.Filtry) -> str:
    return (
        czekaja(w, filtry)
        + nowe(w, filtry)
        + _sekcja_stanu(
            w,
            filtry,
            "CV w pisaniu",
            STANY_W_PRACY,
            "Do tych ofert powstaje teraz CV i list.",
        )
        + _sekcja_stanu(
            w,
            filtry,
            "W wysyłce",
            STANY_W_WYSYLCE,
            "Zgłoszenia do tych ofert są w drodze do firm.",
        )
        + do_potwierdzenia(w, filtry)
        + nieocenione(w, filtry)
        + pominiete(w, filtry)
    )
