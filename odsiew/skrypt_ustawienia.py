"""Ustawienia konta w pamięci dla odsiewu skryptem: tłumaczenie ustawień prototypu ofert i nałożenie ich na moduł ustawień.

Porównanie z prototypem (bin/porownaj-odsiew-skryptem.py) liczy kroki kodem produkcji na ustawieniach konta, bez plików
konta, CV i promptów. `z_prototypu` zamienia sekcje pliku odsiew-prototypu.toml na klucze odsiew.toml z panelu
(sekcja `[bramki]`: `wzorce.firmy_blokowane`, `progi.prog_opisu_znakow`, `wzorce.klucze_duplikatu.odsiew_wyslane`),
a `kandydat_z_prototypu` sekcję `[tryb]` na preferencje Profilu (`preferencje.tryb_pracy`, `preferencje.miasto_pracy`,
`preferencje.maks_dojazd_km`). Słowa sita trybu pochodzą z panelu (`odsiew_skrypt.tryb.*`); `[tryb] slowa_zdalnosci`
tłumaczy na `odsiew_skrypt.tryb.slowa_zdalnosci`, `[kraj] kod_kraju` na pole Profilu `kraj_kod`, a `[stanowisko]
obszary_pasuja` i `obszary_odpadaja` na `odsiew.obszary_*` (decyzje z wartości modelu, `odsiew/model_decyzje.py`).
Mapa `przyklady_obszaru` ustala etykiety przykładów porównania w szablonie modelu.
Sekcję `[jezyk]` (lista `jezyki`) tłumaczy na języki akceptowane `triaz.jezyk.dopuszczone`.
Sekcję `[pensja]` tłumaczy na pola `stawka.*` (godziny, dni, kursy małymi literami), `odsiew_skrypt.pensja.bez_widelek`
i próg Profilu (`preferencje.prog_stawki`, `waluta_stawki`, `rozliczenie_stawki`).
Sekcję `[stanowisko]` tłumaczy na listy tytułów z sekcji `[filtry]` w czujka.toml, a `[model].weryfikuj_odrzucenia`
na `odsiew_skrypt.weryfikuj_odrzucenia` (także pustą listę). `zastosuj` ustawia w `odsiew.ustawienia` te same wartości,
które `ustawienia.wczytaj()` wylicza z plików konta dla czytanych tu kluczy; `z_ustawieniami` nakłada je tylko na czas
bloku `with` i przywraca poprzedni stan modułu.
"""

from contextlib import contextmanager
import json

from automat import polityka_duplikatow as dedup
from automat.firmy_konta import PREFIKS
from odsiew import ustawienia as ust
from odsiew.skrypt_kraj import DOMYSLNE as DOMYSLNE_KRAJU
from odsiew.filtry_zrodla import wczytaj_wzorce_portali
from odsiew.wzorce import DOMYSLNE_PROGI

# Atrybuty modułu ustawień zmieniane przez `zastosuj` (testy przywracają je po sobie).
POLA = ("DANE", "DANE_CZUJKI", "WZORCE", "WZORCE_PORTALI", "KONCOWKI_FIRM",
        "FIRMY_BLOKOWANE", "PROGI", "PROG_OPISU", "KANDYDAT")


def z_prototypu(proto):
    """Dane odsiewu i czujki z ustawień prototypu, z domyślną wartością dla pominiętych kluczy."""
    bramki = proto.get("bramki") or {}
    dane = {"wzorce": {}, "progi": {}}
    if "firmy_blokowane" in bramki:
        dane["wzorce"]["firmy_blokowane"] = [
            PREFIKS + json.dumps(wpis, ensure_ascii=False, separators=(",", ":")) for wpis in bramki["firmy_blokowane"]
        ]
    if "prog_opisu_znakow" in bramki:
        dane["progi"]["prog_opisu_znakow"] = int(bramki["prog_opisu_znakow"])
    if "duplikat_wyslanego" in bramki:
        klucze = list(dedup.DOMYSLNE["odsiew_wyslane"]) if bramki["duplikat_wyslanego"] else []
        dane["wzorce"]["klucze_duplikatu"] = {"odsiew_wyslane": klucze}
    stanowisko = proto.get("stanowisko") or {}
    filtry = {
        klucz: stanowisko[pole]
        for pole, klucz in {"tytul_odpada": "tytul_zakazane", "tytul_wyjatki": "tytul_wyjatki",
                            "tytul_pasuje": "tytul_rdzen"}.items()
        if pole in stanowisko
    }
    kraj = proto.get("kraj") or {}
    if kraj:
        pola_kraju = {pole: kraj[pole] for pole in DOMYSLNE_KRAJU if pole in kraj}
        if "regiony_dopuszczone" in pola_kraju:
            # Prototyp dopuszczał kod po przecinku niezależnie od listy regionów.
            kody = [fraza for fraza in DOMYSLNE_KRAJU["regiony_dopuszczone"] if fraza.startswith(",")]
            pola_kraju["regiony_dopuszczone"] = [*pola_kraju["regiony_dopuszczone"], *kody]
        dane.setdefault("odsiew_skrypt", {})["kraj"] = pola_kraju
    jezyk = proto.get("jezyk") or {}
    if "jezyki" in jezyk:
        dane["triaz"] = {"jezyk": {"dopuszczone": list(jezyk["jezyki"])}}
    pensja = proto.get("pensja") or {}
    pola_stawki = {"godzin_w_miesiacu": "godziny_miesiaca", "dni_w_miesiacu": "dni_miesiaca"}
    stawka = {klucz: int(pensja[pole]) for pole, klucz in pola_stawki.items() if pole in pensja}
    if "kursy_pln" in pensja:
        stawka["kursy_pln"] = {waluta.lower(): float(kurs) for waluta, kurs in pensja["kursy_pln"].items()}
    if stawka:
        dane["stawka"] = stawka
    if "bez_widelek" in pensja:
        dane.setdefault("odsiew_skrypt", {})["pensja"] = {"bez_widelek": pensja["bez_widelek"]}
    model = proto.get("model") or {}
    if "weryfikuj_odrzucenia" in model:
        dane.setdefault("odsiew_skrypt", {})["weryfikuj_odrzucenia"] = list(model["weryfikuj_odrzucenia"])
    tryb = proto.get("tryb") or {}
    if "slowa_zdalnosci" in tryb:
        dane.setdefault("odsiew_skrypt", {})["tryb"] = {"slowa_zdalnosci": list(tryb["slowa_zdalnosci"])}
    obszary = {pole: list(stanowisko[pole]) for pole in ("obszary_pasuja", "obszary_odpadaja") if pole in stanowisko}
    if "przyklady_obszaru" in stanowisko:
        obszary["przyklady_obszaru"] = dict(stanowisko["przyklady_obszaru"])
    if obszary:
        dane["odsiew"] = obszary
    return {**dane, "czujka": {"filtry": filtry}}


def kandydat_z_prototypu(proto):
    """Plik kandydata (jak kandydat.toml) z sekcji `[tryb]`, `[kraj]`, `[umowa]` i `[pensja]` prototypu."""
    tryb = proto.get("tryb") or {}
    pola = {"tryby": "tryb_pracy", "miasto_pracy": "miasto_pracy", "maks_dojazd_km": "maks_dojazd_km"}
    kandydat = {"preferencje": {pole: tryb[klucz] for klucz, pole in pola.items() if klucz in tryb}}
    kraj = proto.get("kraj") or {}
    if "kraj_zamieszkania" in kraj:
        kandydat["kraj"] = kraj["kraj_zamieszkania"]
    if "kod_kraju" in kraj:
        kandydat["kraj_kod"] = kraj["kod_kraju"]
    umowa = proto.get("umowa") or {}
    if "formy" in umowa:
        kandydat["preferencje"]["forma_umowy"] = list(umowa["formy"])
    pensja = proto.get("pensja") or {}
    pola_progu = {"prog_miesieczny": "prog_stawki", "waluta": "waluta_stawki", "rozliczenie": "rozliczenie_stawki"}
    kandydat["preferencje"].update({pole: pensja[klucz] for klucz, pole in pola_progu.items() if klucz in pensja})
    return kandydat


def zastosuj(dane, kandydat=None, *, zachowaj_czujke=False):
    """Nakłada dane konta (i plik kandydata, gdy podany) na `odsiew.ustawienia` z walidacją jak przy odczycie plików."""
    if kandydat is not None:
        ust.KANDYDAT = kandydat
    if not zachowaj_czujke or "czujka" in dane:
        ust.DANE_CZUJKI = dane.get("czujka") or {}
    ust.DANE = {klucz: wartosc for klucz, wartosc in dane.items() if klucz != "czujka"}
    ust.WZORCE = ust._sprawdz_wzorce(dane.get("wzorce"))
    ust.WZORCE_PORTALI = wczytaj_wzorce_portali(dane.get("wzorce_portali"), ust._sprawdz_wzorce, ust._blad)
    ust.KONCOWKI_FIRM = list(ust.WZORCE["koncowki_firm"])
    ust.FIRMY_BLOKOWANE = list(ust.WZORCE["firmy_blokowane"])
    ust.PROGI = {**DOMYSLNE_PROGI, **dict(dane.get("progi") or {})}
    ust.PROG_OPISU = ust._prog_int(ust.PROGI, "prog_opisu_znakow", minimum=0)


@contextmanager
def z_ustawieniami(dane, kandydat=None):
    """Tymczasowo nakłada dane konta na `odsiew.ustawienia` i przywraca poprzedni stan po wyjściu.

    Gdy `dane` nie zawiera klucza `czujka`, zachowuje obecne `ust.DANE_CZUJKI` (dane czujka.toml).
    """
    poprzednie = {pole: getattr(ust, pole) for pole in POLA}
    try:
        zastosuj(dane, kandydat, zachowaj_czujke="czujka" not in dane)
        yield
    finally:
        for pole, wartosc in poprzednie.items():
            setattr(ust, pole, wartosc)
