"""Domyślna polityka zwiadu i odrzuty wymagające dowodu."""

POLITYKA_ZWIADU = """2. `ats` + `kanal_url` — DARMOWY kanał aplikacji bezpośrednio u pracodawcy (Workable / Greenhouse / Lever / Ashby / BambooHR / Zoho / careers.<firma>). Płatny apply agregatora (np. Himalayas Plus) NIE jest kanałem. Jeśli ogłoszenie wystawia pośrednik (Jobgether, agencja) i nie widać pracodawcy — podaj kanał pośrednika i wpisz w uwagi "kanał pośrednika — pogłębić w sesji".
3. `geo` — czy z treści/strony wynika, że kandydat z {kraj} może aplikować."""

ODRZUTY_PO_ZWIADZIE = ("wygasla", "blokada_geo")


def polityka(dane, kandydat):
    """Instrukcja zwiadu po podstawieniu kraju z ustawień Profilu."""
    kraj = kandydat.get("kraj") or "Polska"
    kraj = "Polski" if kraj.casefold() in {"polska", "poland"} else f'kraju „{kraj}”'
    return dane.get("kanal", {}).get("polityka_zwiadu", POLITYKA_ZWIADU).replace("{kraj}", kraj)


DOMYSLNE_KANALU = {
    "regiony_kanalu_ok": ["europe", "european", "eu", "emea", "cet", "worldwide", "anywhere", "global"],
    "ograniczenia_kanalu": [
        r"(?:must|need to|required to|should)\s+(?:be\s+)?(?:reside|residing|live|living|located|based)\s+in\s+"
        r"(?:the\s+)?([^.;\n]{2,80})"
        r"|\b(US|USA|U\.S\.|UK|Canada|Canadian|American|LATAM|India|Australia)[- ]only\b",
    ],
    "platne_kanaly": ["himalayas.app"],
    "opis_platnego_kanalu": ["płatn"],
    "pewnosc_kanalu": 0.6,
    "brak_dowodu_geo": "pytanie",
}


def prog_pewnosci(kon):
    """Minimalna pewność dopasowania kanału z ustawień odsiewu konta."""
    from automat.polityka_oceny import wczytaj_dane_konta

    dane = wczytaj_dane_konta(kon)
    return dane.get("progi", {}).get("pewnosc_kanalu", DOMYSLNE_KANALU["pewnosc_kanalu"])


class ZasadyKanalu:
    """Dopuszczone regiony, płatne kanały i postępowanie przy braku dowodu."""

    def __init__(self, kraj, regiony, ograniczenia, platne, opisy, pytaj):
        import re

        self.kraj = "Polski" if kraj.casefold() in {"polska", "poland"} else f'kraju „{kraj}”'
        nazwy_kraju = ["poland", "polska"] if self.kraj == "Polski" else [kraj]
        self.regiony = re.compile(r"\b(?:" + "|".join(re.escape(r) for r in (*nazwy_kraju, *regiony)) + r")\b", re.I)
        self.ograniczenia = [re.compile(wzorzec, re.I) for wzorzec in ograniczenia]
        self.domeny, self.opisy, self.pytaj = platne, opisy, pytaj

    def dopuszcza(self, region):
        return bool(self.regiony.search(region))

    def platny(self, url, opis):
        return any(d in url for d in self.domeny) or any(t.casefold() in opis.casefold() for t in self.opisy)


def zasady_potoku(kon):
    """Wczytuje O i kraj z K dla bieżącego konta potoku."""
    from automat import kryteria, ustawienia_schemat
    from automat.polityka_oceny import wczytaj_dane_konta

    sciezka = ustawienia_schemat.sciezki_plikow(kon)["K"] if hasattr(kon, "katalog") else None
    kraj = kryteria.wczytaj_kandydata(sciezka).get("kraj") or "Polska"
    dane = wczytaj_dane_konta(kon)
    wzorce = dane.get("wzorce", {})
    return ZasadyKanalu(
        kraj,
        wzorce.get("regiony_kanalu_ok", DOMYSLNE_KANALU["regiony_kanalu_ok"]),
        wzorce.get("ograniczenia_kanalu", DOMYSLNE_KANALU["ograniczenia_kanalu"]),
        wzorce.get("platne_kanaly", DOMYSLNE_KANALU["platne_kanaly"]),
        wzorce.get("opis_platnego_kanalu", DOMYSLNE_KANALU["opis_platnego_kanalu"]),
        dane.get("kanal", {}).get("brak_dowodu_geo", DOMYSLNE_KANALU["brak_dowodu_geo"]) == "pytanie",
    )
