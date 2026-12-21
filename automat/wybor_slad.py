"""Ślad decyzji wyboru: jedna obserwacja na ofertę z powodem miejsca w kolejce albo pominięcia."""

from __future__ import annotations

from automat import slad
from odsiew.nieocenione import nieoceniona


def zapisz(oferty, wynik, progi, limit, zuzyte, okno, dzis, bez_daty, *, kandydaci, prefiks_worka):
    """Zapisuje ślad każdej oferty rozpatrzonej w biegu wyboru."""
    statusy = {
        (o["tab"], o["id"]): (nazwa, pozycja, o)
        for nazwa in ("kolejka", "pominiete", "do_potwierdzenia", "nieocenione")
        for pozycja, o in enumerate(wynik[nazwa], 1)
    }
    kolejnosc = [f'{o["tab"]}/{o["id"]}' for o in wynik["kolejka"]]
    for o in oferty:
        klucz = o["tab"], o["id"]
        grupa, pozycja, rozpatrzona = statusy.get(klucz, ("poza kolejką", None, o))
        if grupa == "poza kolejką":
            triaz = o["triaz"]
            z_oknem = triaz in kandydaci or triaz.startswith(prefiks_worka) or nieoceniona(triaz, o.get("powod_odsiewu"))
            powod = f"Data publikacji poza oknem {okno} dni" if z_oknem else f"Triaż {triaz!r} poza listą kandydatów"
        else:
            powod = {
                "kolejka": f"Bramki spełnione, pozycja {pozycja} mieści się w limicie {limit} (zużyto {zuzyte})",
                "pominiete": rozpatrzona.get("powod"),
                "do_potwierdzenia": o["triaz"],
                "nieocenione": o.get("powod_odsiewu") or o["triaz"],
            }[grupa]
        with slad.oferta(*klucz, o["firma"]), slad.obserwacja(
            "Wybór: kolejka dnia", {"oferta": o, "okno_dni": okno, "bez_daty": bez_daty, "dzień": dzis,
                                  "limit": limit, "zużyte": zuzyte, "progi": progi, "poziom": wynik["poziom"]}
        ):
            slad.dane({"decyzja": grupa, "powód": powod, "oferta": rozpatrzona,
                       "pozycja": pozycja, "kolejka": kolejnosc, "liczby": wynik["liczby"]})
