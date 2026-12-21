"""Jedyne narzędzie agenta wysyłki (faza 3): polecenia na oknie przeglądarki biegu ze strażnikami w kodzie.

Agent dostaje przez bramkę modelu tylko `Bash(<sys.executable> <repo>/automat/narzedzia_agenta.py:*)`
(ten sam Python co bieg, np. z venv; wzorzec składa `agent_wysylki.uruchom`). Kontekst biegu
(okno, teczka, pliki, tryb, system) leży w pliku JSON wskazanym zmienną CVM_BIEG, zapisanym przez
`wysylka_mac.py`. Strażnicy: wartość tylko z teczki albo kandydat.toml, plik tylko z do-wysylki.json
(sha256, kolejność systemu, w próbie wg `pliki_w_probie`), brak kliknięcia wysyłki, brak zgód
opcjonalnych, sprawdzenie adresu po każdym pliku. Każde polecenie trafia do dziennika biegu.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automat import kontrola_formularza as kf
from automat import obca_tresc as obca
from automat import pliki_agenta as pa
from automat import pracuj_aplikacja
from automat import przegladarka, slad_podproces
from automat import safari_js as sj
from automat.przegladarka import BladPrzegladarki

ZMIENNA = "CVM_BIEG"


Odmowa = pa.Odmowa  # jedna klasa odmowy dla poleceń i plików


class Bieg:
    """Plik kontekstu biegu: odczyt, zapis, dziennik poleceń."""

    def __init__(self, sciezka: str, safari=None):
        self.sciezka = Path(sciezka)
        self.d = json.loads(self.sciezka.read_text(encoding="utf-8"))
        self.safari = safari or przegladarka.z_biegu(self.d)
        self.korp = kf.korpus(Path(self.d["teczka"]), self.d.get("kandydat") or {})

    def zapisz(self) -> None:
        self.sciezka.write_text(
            json.dumps(self.d, ensure_ascii=False, indent=1), encoding="utf-8"
        )

    def dziennik(self, polecenie: str, argumenty: list, wynik: str) -> None:
        wpis = {
            "czas": time.strftime("%H:%M:%S"),
            "polecenie": polecenie,
            "argumenty": [str(a)[:80] for a in argumenty],
            "wynik": wynik[:300],
        }
        with open(self.d["dziennik"], "a", encoding="utf-8") as f:
            f.write(json.dumps(wpis, ensure_ascii=False) + "\n")

    def spis(self) -> dict:
        s = self.safari.js(sj.SPIS)
        self.d["spis"] = s
        self.zapisz()
        return s

    def _szukaj(self, sel: str, klucze: tuple) -> dict:
        s = self.spis()
        for k in klucze:
            for p in s.get(k, []):
                if p.get("sel") == sel:
                    return p
        raise Odmowa(f"nie ma {sel} wśród {'/'.join(klucze)} w spisie strony: najpierw `pola`")

    def pole_formularza(self, sel: str) -> dict:
        """Pole formularza (input, textarea, select) z świeżego spisu; przycisk to Odmowa."""
        return self._szukaj(sel, ("pola",))

    def przycisk(self, sel: str) -> dict:
        """Przycisk albo link z świeżego spisu; pole formularza to Odmowa."""
        return self._szukaj(sel, ("przyciski",))

    def system(self) -> dict:
        return self.d.get("system") or {}

    def sprawdz_przeskok(self) -> str:
        """Po pliku: adres potwierdzenia (np. kwestionariusz.pracuj.pl) znaczy, że zgłoszenie już poszło."""
        adres = self.safari.adres()
        if kf.potwierdzenie(adres, "", self.system().get("wzorzec_potwierdzenia", ()))[
            0
        ]:
            self.d["przeskok"] = adres
            self.zapisz()
            return f"STOP: adres zmienił się na {adres} — zgłoszenie mogło już pójść. Zakończ i zgłoś status stop."
        return ""


def _sekcja(teczka: Path, naglowek: str) -> str:
    """Tekst pod nagłówkiem `## …` z odpowiedzi-formularza*.md (bez linii „Długość:”), do następnego nagłówka."""
    for p in sorted(teczka.glob("odpowiedzi-formularza*.md")):
        linie, w, zebrane = p.read_text(encoding="utf-8").splitlines(), False, []
        for linia in linie:
            if linia.startswith("#"):
                if w:
                    break
                w = kf.norm(naglowek) in kf.norm(linia.lstrip("#"))
                continue
            if w and not re.match(r"\s*(Długość|Length|Dlugosc)\b", linia):
                zebrane.append(linia)
        tekst = "\n".join(zebrane).strip()
        if tekst:
            return tekst
    raise Odmowa(f"brak sekcji „{naglowek}” w odpowiedziach do formularza")


def _skrot(spis: dict) -> dict:
    """Spis dla agenta: bez pustych kluczy, wartości skrócone."""
    pola = []
    for p in spis.get("pola", []):
        q = {
            k: v
            for k, v in p.items()
            if v not in ("", None, [], False) or k in ("wymagane", "zaznaczone")
        }
        if isinstance(q.get("wartosc"), str):
            q["wartosc"] = q["wartosc"][:120]
        q["opcje"] = (q.get("opcje") or [])[:25]
        pola.append(q)
    return {
        **{
            k: spis.get(k)
            for k in ("adres", "tytul", "captcha", "bledy", "wybrane_pliki", "haslo")
        },
        "pola": pola,
        "przyciski": spis.get("przyciski", [])[:60],
    }


def wykonaj(b: Bieg, polecenie: str, argumenty: list) -> str:
    """Wykonuje jedno polecenie agenta; odmowa strażnika to wyjątek Odmowa."""
    if polecenie == "teczka":
        return json.dumps(
            {k: b.d.get(k) for k in ("tryb", "system", "firma", "tytul", "kandydat")}
            | {
                "pliki": {n: {"rola": p["rola"]} for n, p in b.d["pliki"].items()},
                "odpowiedzi": "\n\n".join(
                    p.read_text(encoding="utf-8")
                    for p in sorted(
                        Path(b.d["teczka"]).glob("odpowiedzi-formularza*.md")
                    )
                ),
            },
            ensure_ascii=False,
            indent=1,
        )
    if polecenie == "pola":
        return obca.opakuj(json.dumps(_skrot(b.spis()), ensure_ascii=False), "spis pól strony formularza")
    if polecenie == "tekst":
        return obca.opakuj(b.safari.js(sj.TEKST).get("tekst", ""), "tekst strony formularza")
    if polecenie == "przewin":
        return json.dumps(b.safari.js(sj.PRZEWIN))
    if polecenie == "czekaj":
        time.sleep(min(10.0, float(argumenty[0]) if argumenty else 2.0))
        return "ok"
    if polecenie == "wpisz":
        if len(argumenty) == 3 and argumenty[1] == "--sekcja":
            sel, wartosc = argumenty[0], _sekcja(Path(b.d["teczka"]), argumenty[2])
        elif len(argumenty) == 2:
            sel, wartosc = argumenty
        else:
            raise Odmowa(
                "użycie: wpisz <sel> <wartość>  albo  wpisz <sel> --sekcja <nagłówek z odpowiedzi>"
            )
        p = b.pole_formularza(sel)
        if p.get("typ") in ("checkbox", "radio", "file", "select"):
            raise Odmowa("to pole nie przyjmuje wpisanego tekstu: użyj zaznacz, wybierz albo plik")
        if p.get("readOnly"):
            raise Odmowa("pole tylko do odczytu: zostaw je")
        if not kf.wartosc_dozwolona(wartosc, b.korp):
            raise Odmowa(
                "tej wartości nie ma w teczce ani w kandydat.toml: nie wpisuję"
            )
        if p.get("maxlength", -1) and 0 < p.get("maxlength", -1) < len(wartosc):
            raise Odmowa(
                f"wartość ma {len(wartosc)} znaków, pole przyjmuje {p['maxlength']}: nie ucinam"
            )
        w = b.safari.js(sj.ustaw(sel, wartosc))
        if not w.get("ok"):
            raise Odmowa(f"strona nie przyjęła wartości: {w}")
        return json.dumps({"ok": True, "dlugosc": w.get("dlugosc")})
    if polecenie in ("wybierz", "zaznacz", "odznacz", "klik", "plik", "plik-linkedin"):
        return _akcja(b, polecenie, argumenty)
    raise Odmowa(
        f"nieznane polecenie {polecenie}: teczka, pola, tekst, przewin, czekaj, wpisz, wybierz, "
        "zaznacz, odznacz, klik, plik, plik-linkedin"
    )


def _akcja(b: Bieg, polecenie: str, argumenty: list) -> str:
    if not argumenty:
        raise Odmowa(f"{polecenie}: brak selektora")
    sel = argumenty[0]
    if polecenie == "wybierz":
        if len(argumenty) != 2 or not kf.wartosc_dozwolona(argumenty[1], b.korp):
            raise Odmowa(
                "wybierz <sel> <tekst opcji>: opcji nie ma w teczce ani w kandydat.toml"
            )
        if b.pole_formularza(sel).get("typ") != "select":
            raise Odmowa("to nie jest lista wyboru")
        return json.dumps(
            b.safari.js(sj.wybierz(sel, argumenty[1])), ensure_ascii=False
        )
    if polecenie in ("zaznacz", "odznacz"):
        p = b.pole_formularza(sel)
        if p.get("typ") not in ("checkbox", "radio"):
            raise Odmowa("zaznaczać można tylko pole wyboru albo opcję radio")
        if polecenie == "zaznacz":
            if kf.zgoda_opcjonalna(p):
                raise Odmowa("zgoda opcjonalna albo obserwowanie: nie zaznaczam")
            if p.get("typ") == "radio" and not kf.wartosc_dozwolona(
                p.get("etykieta", ""), b.korp
            ):
                raise Odmowa(
                    "odpowiedzi z tej opcji nie ma w teczce ani w kandydat.toml"
                )
        return json.dumps(b.safari.js(sj.zaznacz(sel, polecenie == "zaznacz")))
    if polecenie == "klik":
        p = b.przycisk(sel)  # pola wyboru, radio i pliki mają własne polecenia ze strażnikami
        if pracuj_aplikacja.ekran_posredni(b.safari.adres()):
            raise Odmowa(
                f"ekran pośredni Pracuj.pl: „{pracuj_aplikacja.PRZYCISK_POSREDNI}” nie wysyła CV, tylko otwiera "
                "formularz pracodawcy w nowej karcie; niczego tu nie klikaj, zakończ ze statusem stop"
            )
        if kf.klik_zabroniony(p, b.system().get("przycisk_wysylki", ()), b.d["spis"]):
            raise Odmowa(
                "to wygląda na przycisk wysyłki: wysyłki agent nie klika, zakończ ze statusem gotowe"
            )
        return json.dumps(b.safari.js(sj.klik(sel)), ensure_ascii=False)
    return pa.wgraj(b, polecenie, argumenty)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    sciezka = os.environ.get(ZMIENNA, "")
    if not argv or not sciezka:
        print(
            f"użycie: narzedzia_agenta.py <polecenie> [argumenty] (zmienna {ZMIENNA} wskazuje bieg)"
        )
        return 2
    with slad_podproces.polecenie_formularza(argv[0], argv[1:]) as zapisz:
        return _wykonaj_cli(Bieg(sciezka), argv, zapisz)


def _wykonaj_cli(b, argv, zapisz):
    try:
        wynik = wykonaj(b, argv[0], argv[1:])
        zapisz(wynik)
        b.dziennik(argv[0], argv[1:], "ok: " + wynik[:200])
        print(wynik)
        return 0
    except Odmowa as e:
        zapisz({"odmowa": str(e)})
        b.dziennik(argv[0], argv[1:], f"odmowa: {e}")
        print(f"ODMOWA: {e}")
        return 3
    except BladPrzegladarki as e:
        zapisz({"błąd przeglądarki": str(e)})
        b.dziennik(argv[0], argv[1:], f"błąd przeglądarki: {e}")
        print(f"BŁĄD PRZEGLĄDARKI: {e}")
        return 4


if __name__ == "__main__":
    sys.exit(main())
