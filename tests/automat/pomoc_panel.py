"""Dane próbne panelu: stan.db z ofertami w kilku stanach, teczki z plikami i zdjęciami ekranu, dziennik cykli i portali.

`swiat(katalog)` zakłada wszystko w katalogu tymczasowym i zwraca konfigurację oraz numery ofert; używają go testy stron
i ręczne oglądanie panelu (zrzuty ekranu). Nic nie dotyka prawdziwych danych ani sieci.
"""

import datetime
import json
import struct
import zlib
from pathlib import Path

import pomoc
from pomoc_panel_dziennik import zasiej
from automat import dziennik, stan_wysylki, teczka, wybor
from automat import stan as st

OFERTY_PRAC = (  # (numer, firma, tytuł, lokalizacja, pensja, adres, stan końcowy)
    (
        101,
        "FIRMA ALFA",
        "Analityk Biznesowy AI",
        "Kraków albo z domu",
        "16–21 tys. zł brutto miesięcznie",
        "https://www.pracuj.pl/praca/firmaalfa-101",
        st.CV_GOTOWE,
    ),
    (
        102,
        "FIRMA BETA",
        "Specjalistka e-mail marketingu i automatyzacji",
        "Z domu, cała Polska",
        "",
        "https://justjoin.it/job-offer/firmabeta-102",
        st.CV_GOTOWE,
    ),
    (
        103,
        "MASSIVE ROCKET",
        "Lead CRM Consultant",
        "Zdalnie",
        "",
        "https://www.linkedin.com/jobs/view/103",
        st.WYSLANA,
    ),
    (
        104,
        "N8N",
        "Senior FP&A Manager – Marketing",
        "Berlin lub zdalnie",
        "",
        "https://jobs.ashbyhq.com/n8n/104",
        st.ZATRZYMANA,
    ),
    (
        105,
        "NORDLYS TRAVEL",
        "Specjalistka automatyzacji marketingu",
        "Gdańsk",
        "",
        "https://nofluffjobs.com/job/nordlys-105",
        st.CV_W_TOKU,
    ),
)
ZASADY = {
    st.CV_GOTOWE: "teczka: gotowa",
    st.ZATRZYMANA: "formularz wymagał zalogowania się",
    st.CV_W_TOKU: "teczka: w toku",
}


def png(plik: Path, kolor: tuple, szerokosc: int = 480, wysokosc: int = 300) -> None:
    """Zapisuje prawdziwy plik PNG (jednolity kolor z jaśniejszym paskiem u góry) bez żadnej biblioteki."""
    wiersze = b"".join(
        b"\x00"
        + bytes(
            c for _ in range(szerokosc) for c in (kolor if y > 36 else (230, 230, 230))
        )
        for y in range(wysokosc)
    )

    def blok(typ: bytes, dane: bytes) -> bytes:
        return (
            struct.pack(">I", len(dane))
            + typ
            + dane
            + struct.pack(">I", zlib.crc32(typ + dane))
        )

    plik.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + blok(b"IHDR", struct.pack(">IIBBBBB", szerokosc, wysokosc, 8, 2, 0, 0, 0))
        + blok(b"IDAT", zlib.compress(wiersze))
        + blok(b"IEND", b"")
    )


def _oferta(
    n,
    firma,
    tytul,
    gdzie,
    pensja,
    adres,
    dzis,
    ocena="90% (mediana z 3, wstępna)",
    powod_odsiewu="Rola z marketingu i automatyzacji, pasuje do Twojego CV.",
):
    o = pomoc.oferta(
        kanal="lever",
        id=n,
        firma=firma,
        tytul=tytul,
        lokalizacja=gdzie,
        salary=pensja,
        url=adres,
        kanal_url=f"https://jobs.lever.co/firma/{n}",
        ocena=ocena,
    )
    o.update(posted=dzis.isoformat(), pobrano=f"{dzis.isoformat()}T08:00:00Z", powod_odsiewu=powod_odsiewu)
    return o


def _teczka(kon, o: dict, dzis: datetime.date) -> Path:
    kat = teczka.zaloz(Path(kon["sciezki.wyniki"]), o, "b", dzis)
    (kat / "raport.html").write_text("<p>raport</p>", encoding="utf-8")
    (kat / "CV-Anna.pdf").write_bytes(b"%PDF-1.4 cv")
    (kat / "Cover-Letter-Anna.pdf").write_bytes(b"%PDF-1.4 list")
    (kat / "do-wysylki.json").write_text(
        json.dumps({"cv": "CV-Anna.pdf", "list": "Cover-Letter-Anna.pdf"}),
        encoding="utf-8",
    )
    (kat / "ocena.md").write_text(
        "# Ocena\n\n**Score: 82%**\n\n## Uzasadnienie\n\n- Szukają kogoś od AI w marketingu, a Ty robisz to od trzech lat.\n- Prowadziłaś takie projekty od pomysłu do końca.\n\n"
        "## Wymagania — dopasowanie\n\n✓ AI w marketingu — trzy lata praktyki\n✗ Praca w turystyce — brak w CV\n~ Salesforce — tylko podstawy\n",
        encoding="utf-8",
    )
    return kat


def _wysylka(s: st.Stan, o: dict, kat: Path, dzien: str, zdjecia: tuple) -> int:
    w = stan_wysylki.Wysylki(s)
    zadanie = w.zlec(o["tab"], o["id"], "wyslij", "ashby", "wlasciciel:strona", "test", o)
    w.przyjmij(zadanie, "mac")
    dowod = kat / "_wysylka" / f"{dzien}-wyslij"
    dowod.mkdir(parents=True)
    (dowod / "wynik.json").write_text(
        json.dumps({"zadanie": {"id": zadanie}}), encoding="utf-8"
    )
    for nazwa, kolor in zdjecia:
        png(dowod / nazwa, kolor)
    w.zakoncz(
        zadanie,
        st.WYSLANA,
        "ok",
        {"potwierdzenie": {"znalezione": True, "cytat": "Dziękujemy, Anno!"}},
        "agent:mac",
    )
    return zadanie


def swiat(
    katalog: Path,
    dzis: datetime.date | None = None,
    poziom: int = 2,
    zdjecia=(("zrzut-przed.png", (96, 150, 190)), ("zrzut-po.png", (110, 180, 130))),
) -> tuple:
    """(konfiguracja, Stan, numer zadania wysyłki oferty 103); zdjęcia puste dają ofertę bez zrzutów."""
    dzis = dzis or datetime.date.today()
    kon = pomoc.kon(poziom)
    kon.dane["sciezki"]["wyniki"] = str(katalog / "wyniki")
    kon.dane["sciezki"]["stan_db"] = str(katalog / "stan.db")
    s = st.Stan(katalog / "stan.db", poziom)
    kolejka = [
        _oferta(
            1,
            "HOTEL BURSZTYN",
            "Kierowniczka marketingu",
            "Kraków",
            "",
            "https://www.pracuj.pl/praca/1",
            dzis,
        ),
        _oferta(
            2,
            "TELEKONSULT",
            "Doradczyni klienta",
            "Zdalnie",
            "",
            "https://nofluffjobs.com/job/2",
            dzis,
            ocena="30%",
        ),
    ]
    s.zapisz_bieg(wybor.wybierz(kolejka, [], [], kon, None, dzis, 0))
    zadanie = 0
    for n, firma, tytul, gdzie, pensja, adres, koncowy in OFERTY_PRAC:
        o = {"tab": 625, "id": n, "firma": firma, "tytul": tytul, "url": adres}
        sciezka = [st.WYBRANA, st.ZWIAD, st.CV_W_TOKU] + (
            [st.CV_GOTOWE] if koncowy in (st.CV_GOTOWE, st.WYSLANA) else []
        )
        for do in sciezka:
            s.przejdz(625, n, do, "automat", ZASADY.get(koncowy, "x"), o)
        if koncowy == st.ZATRZYMANA:
            s.przejdz(625, n, st.ZATRZYMANA, "automat", ZASADY[koncowy], o)
        if koncowy in (st.CV_GOTOWE, st.WYSLANA):
            kat = _teczka(kon, o, dzis)
        if koncowy == st.WYSLANA:
            zadanie = _wysylka(s, o, kat, dzis.strftime("%Y%m%d") + "-084100", zdjecia)
    zasiej(s, dzis)
    return kon, s, zadanie
