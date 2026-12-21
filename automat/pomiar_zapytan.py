"""Porównaj prefiksy promptów, odtwarzając wywołania na zapisanych teczkach bez modelu."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def wczytaj_json(plik):
    return json.loads(plik.read_text(encoding="utf-8"))


def oferty_z_bazy(stan, wyniki, identyfikatory):
    from automat import teczka
    from automat.pomiar_ocena import dopasowanie_z_teczki

    indeks = teczka.indeks(wyniki)
    wiersze = subprocess.check_output(
        ["sqlite3", "-readonly", "-json", str(stan),
         "SELECT tab, wiersz AS id, firma, tytul, url FROM aplikacje ORDER BY zmieniono DESC, tab, id"],
        text=True,
    )
    wybrane = []
    for oferta in json.loads(wiersze or "[]"):
        identyfikator = f'{oferta["tab"]}/{oferta["id"]}'
        if identyfikatory and identyfikator not in identyfikatory:
            continue
        kat = indeks.get((oferta["tab"], oferta["id"]))
        wymagane = (
            "_surowe/opis-oferty.txt", "ocena.md", "oferta.md", "formularz.json",
            "research-firmy.md", "cv-dopasowane.html", "cv-dopasowane.md", "list-motywacyjny.md",
        )
        if kat is None or any(not (kat / nazwa).is_file() for nazwa in wymagane) or not dopasowanie_z_teczki(kat):
            continue
        formularz = wczytaj_json(kat / "formularz.json")
        if formularz.get("werdykt_kanalu") == "TYLKO CV" or not any(
            p.get("kategoria") in ("otwarte", "demografia") for p in formularz.get("pola", [])
        ):
            continue
        wybrane.append((identyfikator, oferta, kat, formularz))
        if len(wybrane) == 5:
            break
    if len(wybrane) != 5:
        raise ValueError(f"Znaleziono {len(wybrane)} z 5 teczek z CV, listem i pytaniami otwartymi")
    return wybrane


class Rejestrator:
    """Przechowuje wyłącznie statystyki. Treść poprzedniego promptu zostaje w RAM."""

    BladModelu = RuntimeError

    def __init__(self, odpowiedzi, sufiks, przechwyt=None, modele=None):
        self.odpowiedzi = odpowiedzi
        self.sufiks = sufiks
        self.przechwyt = przechwyt
        self.modele = modele or {}
        self.poprzedni = ""
        self.poprzedni_krok = ""
        self.poprzednie_punkty = set()
        self.poprzednia_konfiguracja = None
        self.wczesniejsze_punkty = {}
        self.wyniki = []

    def zapisz(self, krok, prompt, punkty=None, konfiguracja=None, chwila=None):
        wspolne = len(os.path.commonprefix((self.poprzedni, prompt)))
        self.wyniki.append({
            "krok": krok, "poprzedni_krok": self.poprzedni_krok,
            "znaki": len(prompt), "wspolne": wspolne,
            "procent": round(100 * wspolne / len(prompt), 2),
        })
        if punkty is not None:
            chwila = time.monotonic() if chwila is None else chwila
            self.wczesniejsze_punkty = {
                podpis: wpis for podpis, wpis in self.wczesniejsze_punkty.items()
                if wpis[1] > chwila
            }
            self.wyniki[-1]["do_wspolnego_punktu"] = max(
                (p for p in (punkty.keys() & self.poprzednie_punkty)
                 if konfiguracja == self.poprzednia_konfiguracja and p <= wspolne), default=0,
            )
            self.poprzednie_punkty = punkty.keys()
            self.poprzednia_konfiguracja = konfiguracja
            podpisy = {p: (konfiguracja, hashlib.sha256(prompt[:p].encode()).digest()) for p in punkty}
            najdluzszy = max((p for p, podpis in podpisy.items() if podpis in self.wczesniejsze_punkty), default=0)
            if najdluzszy:
                self.wyniki[-1]["do_wczesniejszego_punktu"] = najdluzszy
                self.wyniki[-1]["wczesniejszy_krok"] = self.wczesniejsze_punkty[podpisy[najdluzszy]][0]
            self.wyniki[-1]["procent_w_oknie_ttl"] = round(100 * najdluzszy / len(prompt), 2)
            for pozycja, podpis in podpisy.items():
                poprzedni = self.wczesniejsze_punkty.get(podpis)
                termin = chwila + punkty[pozycja]
                self.wczesniejsze_punkty[podpis] = (krok, max(termin, poprzedni[1]) if poprzedni else termin)
        self.poprzedni, self.poprzedni_krok = prompt, krok

    def zapytaj(self, krok, system, tresc, model=None, timeout=None, prob=1, system_staly=""):
        if self.przechwyt:
            import model as brama

            chwila = time.monotonic()
            cialo = self.przechwyt(
                brama._cli_zapytaj, system, tresc, self.model_cli(krok), "medium", 1, krok, None,
                timeout=15, system_staly=system_staly,
            )
            self.zapisz_cli(krok, cialo, chwila)
        else:
            bloki = (system_staly,) if isinstance(system_staly, str) else system_staly
            self.zapisz(krok, "\n\n".join(filter(None, (*bloki, system + self.sufiks, tresc))))
        return json.dumps(self.odpowiedzi[krok], ensure_ascii=False), {}

    def zapisz_cli(self, krok, cialo, chwila=None):
        from automat.pomiar_claude import tresc_zapytania
        self.zapisz(krok, *tresc_zapytania(cialo), chwila=chwila)
        self.wyniki[-1]["model"] = cialo["model"]

    def model_cli(self, krok):
        return self.modele.get(krok, "claude-sonnet-5-5")

    def zapisz_agenta(self, krok, zadanie, narzedzia, model=None, katalog=None, timeout=None, *, dozwolone=None, env=None):
        if self.przechwyt:
            import model as brama

            chwila = time.monotonic()
            cialo = self.przechwyt(
                brama._cli_agent, zadanie, narzedzia, self.model_cli(krok), "medium", katalog, 15, krok, None,
                dozwolone=dozwolone, env=env,
            )
            self.zapisz_cli(krok, cialo, chwila)
        else:
            self.zapisz(krok, zadanie)
        return self.odpowiedzi.get(krok, "WERDYKT: OK BEZ ZMIAN"), {}

    agent = zapisz_agenta  # interfejs atrapy Brama


def odtworz(r, repo, dane, oferta, teczka, formularz):
    from automat import agent_wysylki, baza_odpowiedz, baza_paczki, baza_wyciag
    from automat import baza_tekst, kroki_modelu, kroki_pisanie, pomiar_ocena, weryfikacja
    from odsiew import ustawienia, worek, zwiad

    kat = teczka
    opis = (kat / "_surowe/opis-oferty.txt").read_text(encoding="utf-8")
    oferta_md = (kat / "oferta.md").read_text(encoding="utf-8")
    cv = (kat / "cv-dopasowane.html").read_text(encoding="utf-8")
    dopasowanie = pomiar_ocena.dopasowanie_z_teczki(kat)
    oferta = {**oferta, "dopasowanie": json.dumps(dopasowanie, ensure_ascii=False)}
    tekst_cv = baza_tekst.wczytaj(dane)
    r.odpowiedzi.update({
        "ocena-dowody": {"dowody": {str(p["nr"]): "Zapisane zdanie" for p in dopasowanie["pozycje"]}, "luki": []},
        "oferta": {"oferta_md": oferta_md},
        "research": '{"blokada": null}', "cv": {"cv_html": cv}, "cv-poprawka": {"cv_html": cv},
        "list": {"list_md": "Zapisany list"}, "odpowiedzi": {"odpowiedzi_md": "Zapisane odpowiedzi"},
        "jak-aplikowac": {"jak_aplikowac_md": "Zapisany dokument"}, "poprawka": {"poprawiono": []},
        "baza_wyciag": {"fakty": []}, "baza_pytania": {"pytania": []},
        "baza_odpowiedz": {}, "wysylka": '{"status": "stop"}',
        "zwiad": '{"id": %d}' % oferta["id"], "3b": "https://example.invalid",
    })

    def tekst_modelu(system, tresc, *, rodzaj, system_staly="", **kw):
        return r.zapytaj(rodzaj, system, tresc, system_staly=system_staly)[0]

    def tekst_agenta(zadanie, narzedzia, *, rodzaj, katalog=None, dozwolone=None, env=None, **kw):
        r.zapisz_agenta(rodzaj, zadanie, narzedzia, katalog=katalog or kat, dozwolone=dozwolone, env=env)
        if rodzaj == "ocena_wymogow" and katalog:
            (Path(katalog) / "ocena.json").write_text(r.odpowiedzi[rodzaj], encoding="utf-8")
        return r.odpowiedzi[rodzaj]

    kon = {"sciezki": {"dane": str(dane)}, "sciezki.repo": str(repo), "potok": {"prog_oceny": 0},
           "modele": dict.fromkeys(("cv", "research", "nowy_system", "wysylka", "wysilek", "filtry"), "atrapa"),
           "limity": {"agent_s": 1}}
    narzedzia = SimpleNamespace(
        repo=repo, baza=lambda: tekst_cv,
        czytaj_strone=lambda url: {"status": "ok", "markdown": oferta_md},
    )
    class Konfiguracja(dict):
        dane = {}

    k = SimpleNamespace(
        kon=Konfiguracja(kon), kat=kat, oferta=oferta, narzedzia=narzedzia, brama=r, limit=lambda _: 1,
        dane={"opis": opis, "kanal_url": oferta["url"], "formularz": formularz},
        uzycie={}, model="",
    )

    wejscie_odsiewu = dict(id=oferta["id"], title=oferta["tytul"], company=oferta["firma"], url=oferta["url"], desc=opis)
    ustawienia.KORZEN = repo
    ustawienia.TEKST_BAZY_FAKTOW = tekst_cv
    worek.AGENCI_3B = 0

    with (
        patch.object(ustawienia.brama_modelu, "zapytaj_model", side_effect=tekst_modelu),
        patch.object(ustawienia.brama_modelu, "uruchom_agenta", side_effect=tekst_agenta),
        patch.object(kroki_modelu.teczka, "zapisz"),
        patch.object(kroki_modelu.op, "dodaj_luki_oceny"),
        patch.object(kroki_pisanie.op, "oznacz_fakty_uzyte_w_cv"),
        patch.object(kroki_pisanie, "zapisz_cv", return_value=cv),
        patch.object(kroki_pisanie.cv_sklad, "sprawdz_osobe_profilu", return_value=[]),
    ):
        pomiar_ocena.zmierz(r, dane, oferta, dopasowanie)
        worek.agent_3b({"id": oferta["id"], "Job Title": oferta["tytul"], "Company": oferta["firma"], "Job URL": oferta["url"]})
        zwiad.kanal_recon_modelem(wejscie_odsiewu)
        kroki_modelu.krok_oferta(k)
        kroki_modelu.krok_ocena(k)
        kroki_modelu.krok_research(k)
        kroki_pisanie.krok_cv(k)
        kroki_pisanie.krok_list(k)
        kroki_pisanie.krok_odpowiedzi(k)
        kroki_modelu.krok_jak_aplikowac(k)
        for filtr in (*weryfikacja.FILTRY_STYLU, *weryfikacja.FILTRY_DECYZJI):
            weryfikacja._filtr(k, filtr, 1, [])
        kroki_pisanie.poprawka(k, "poprawka", [], [])
        agent_wysylki.uruchom(k.kon, r, kat / "bieg.json", kat, "proba", formularz.get("system") or "", False)
        baza_wyciag.wyciagnij(tekst_cv, r, "atrapa")
        baza_paczki.paczka_5(dane, [oferta["tytul"]], 5, r, "atrapa")
        baza_odpowiedz.zaproponuj(
            dane, {"tresc": "Jakie jest Twoje doświadczenie na tym stanowisku?", "rodzaj": "skala",
                   "kontekst": {"plik": "00-rdzen/profil.md", "stanowisko": oferta["tytul"]}},
            "Odpowiedź do pomiaru długości zapytania.", r, "atrapa",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--stan", type=Path, required=True)
    parser.add_argument("--wyniki", type=Path, required=True, help="katalog zapisanych teczek")
    parser.add_argument("--dane", type=Path, required=True, help="katalog CV i bazy faktów")
    parser.add_argument("--oferta", action="append", default=[], help="tab/wiersz; podaj pięć razy, aby powtórzyć próbę")
    parser.add_argument("--claude", action="store_true", help="przechwyć ładunek Claude CLI na lokalnej atrapie")
    parser.add_argument("--model-kroku", action="append", default=[], metavar="KROK=MODEL",
                        help="nadpisz model Claude CLI w wybranym kroku; opcję można powtarzać")
    args = parser.parse_args()
    modele = {}
    for wpis in args.model_kroku:
        krok, _, model = wpis.partition("=")
        if not (args.claude and krok and model):
            parser.error("--model-kroku wymaga trybu --claude i pary KROK=MODEL")
        modele[krok] = model
    if args.claude:
        from automat.pomiar_claude import przechwytuj
    else:
        przechwytuj = contextlib.nullcontext
    repo, dane = args.repo.resolve(), args.dane.resolve()
    sys.path[:0] = [str(repo), str(repo / "bin"), str(repo / "vps")]
    os.environ["CV_MATCH_DANE"] = str(dane)
    if __package__:
        sys.modules[__package__].__path__ = [str(repo / "automat")]
    sys.dont_write_bytecode = True
    zebrane = {}
    with contextlib.redirect_stdout(sys.stderr), przechwytuj() as przechwyt:
        from model import SUFIKS_JSON

        for identyfikator, oferta, kat, formularz in oferty_z_bazy(args.stan, args.wyniki, args.oferta):
            r = Rejestrator({}, SUFIKS_JSON, przechwyt, modele)
            # Pisanie korzysta tylko z odczytu
            # zapisanych dokumentów; w teczce tymczasowej nie ma stanu użytkownika do modyfikacji.
            with tempfile.TemporaryDirectory(prefix="cv-match-pomiar-") as tmp:
                robocza = Path(tmp) / kat.name
                robocza.mkdir()
                (robocza / "_surowe").mkdir()
                for plik in (*kat.glob("*.md"), *kat.glob("*.html"), kat / "formularz.json",
                             *kat.glob("_surowe/wiersz-baserow.json"), kat / "_surowe/opis-oferty.txt"):
                    (robocza / plik.relative_to(kat)).write_bytes(plik.read_bytes())
                odtworz(r, repo, dane, oferta, robocza, formularz)
            zebrane[identyfikator] = r.wyniki
    print(json.dumps(zebrane, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
