"""Podmiana domyślnego CV na koncie pracuj.pl przed wysyłką: lista CV, usunięcie najstarszego, wgranie z teczki, domyślne.

Formularz pracuj.pl podpina CV domyślne z konta, więc kod (nie model) ustawia je przed otwarciem ogłoszenia.
Strona Dokumenty (zwiad 20.11.2026, fixtures w tests/automat/fixtures/pracuj-konto/): sekcja z nagłówkiem `h2`
„CV” ma kafelki `li` z nazwą w `h3`, datą dodania (DD.MM.RRRR) i znaczkiem `[aria-label="Domyślne do aplikowania"]`
przy domyślnym. Przycisk „Więcej” (`aria-controls` = id menu) otwiera menu z pozycjami `role=treeitem`: „Pobierz CV”,
„Ustaw jako domyślne” (tylko przy niedomyślnym) i „Usuń”. Usunięcie wgranego pliku idzie bez okna potwierdzenia,
z 3-sekundowym paskiem „Twój plik jest usuwany.” (przycisk „Anuluj”), więc czekamy i czytamy listę od nowa.
„Dodaj CV” (`data-test="div-addCvTile"`, przy komplecie `aria-disabled="true"`) otwiera okno dialogowe z polem
pliku; plik wchodzi przez `safari_js.plik` (DataTransfer). Wgranie na tej stronie nie wysyła zgłoszenia.
Nie usuwamy: CV domyślnego, CV z Kreatora (link „Edytuj”; nie ma kopii w teczce) ani niczego z „Inne dokumenty”.
Każde niepowodzenie to `Stop` z powodem dla strony przeglądu; `dowod` (klucz `konto_cv`) wypełnia się po drodze.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import time
from pathlib import Path

from automat import pracuj_aplikacja as pa
from automat import safari_js as sj
from automat import sesja_portalu
from automat.agent_wysylki import Stop

MAKS_NAZWY = pa.MAKS_NAZWY_PLIKU  # pracuj.pl odrzuca dłuższe nazwy plików
LIMIT = 6  # limit CV na koncie, gdy licznik „liczba plików N/M” jest nieczytelny
DOMYSLNE, USUN = "Ustaw jako domyślne", "Usuń"
CO_S = 2  # co ile sekund czytamy listę od nowa
# Ile odczytów co CO_S s: strona konta, okno „Dodaj CV”, wgranie, usunięcie, domyślne.
PROBY = {"strona": 10, "okno": 5, "wgranie": 20, "usuniecie": 10, "domyslne": 10}

_TX = r"const tx = t => (t || '').replace(/\s+/g, ' ').trim();"
LISTA = r"""(function(){ %TX%
 const d = document.querySelector('[data-test="div-addCvTile"]'); if (d) d.dataset.cvk = 'dodaj';
 const sek = [...document.querySelectorAll('section')].find(s => { const h = s.querySelector('h2'); return h && tx(h.innerText) === 'CV'; });
 if (!sek) return JSON.stringify({adres: location.href, sekcja: false, kafelki: []});
 const kafelki = [];
 sek.querySelectorAll('li').forEach(li => { const h = li.querySelector('h3'); if (!h) return;
   const i = kafelki.length, w = [...li.querySelectorAll('button')].find(b => tx(b.innerText) === 'Więcej');
   if (w) w.dataset.cvk = 'w' + i;
   const data = [...li.querySelectorAll('p,span')].map(e => tx(e.innerText)).find(t => /^\d{2}\.\d{2}\.\d{4}$/.test(t)) || '';
   kafelki.push({nazwa: tx(h.innerText), data: data, domyslne: !!li.querySelector('[aria-label="Domyślne do aplikowania"]'),
     kreator: [...li.querySelectorAll('a')].some(a => tx(a.innerText) === 'Edytuj'), wiecej: w ? '[data-cvk="w' + i + '"]' : ''}); });
 const m = tx(sek.innerText).match(/liczba plików (\d+)\s*\/\s*(\d+)/);
 return JSON.stringify({adres: location.href, sekcja: true, kafelki: kafelki, limit: m ? +m[2] : 0,
   dodaj: d ? '[data-cvk="dodaj"]' : '', dodaj_wylaczone: !d || d.getAttribute('aria-disabled') === 'true' || !!d.disabled});
})()""".replace("%TX%", _TX)
OKNA = r"""(function(){ %TX%
 const vis = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
 document.querySelectorAll('[data-cvk="plik"]').forEach(e => { delete e.dataset.cvk; });
 const okna = [...document.querySelectorAll('dialog,[role=dialog]')].filter(d => d.open || vis(d));
 const pola = [...new Set(okna.flatMap(d => [...d.querySelectorAll('input[type=file]')]))];
 if (pola.length === 1) pola[0].dataset.cvk = 'plik';
 return JSON.stringify({okna: okna.map(d => tx(d.innerText).slice(0, 300)), plik: pola.length === 1 ? '[data-cvk="plik"]' : '',
   pola_plikow: pola.length});
})()""".replace("%TX%", _TX)
_MENU = r"""(function(sel){ %TX%
 document.querySelectorAll('[data-cvk^="m"]').forEach(e => { delete e.dataset.cvk; });
 const b = document.querySelector(sel);
 if (!b) return JSON.stringify({ok: false, blad: 'brak przycisku Więcej'});
 const m = document.getElementById(b.getAttribute('aria-controls') || '');
 if (!m) return JSON.stringify({ok: false, blad: 'menu się nie otworzyło'});
 const poz = [...m.querySelectorAll('[role=treeitem],[role=menuitem]')].map((el, i) => { el.dataset.cvk = 'm' + i;
   return {tekst: tx(el.innerText), sel: '[data-cvk="m' + i + '"]', wylaczone: el.getAttribute('aria-disabled') === 'true'}; });
 return JSON.stringify({ok: true, pozycje: poz});
})""".replace("%TX%", _TX)


def menu(sel_wiecej: str) -> str:
    """Skrypt: pozycje otwartego menu „Więcej” (przycisk `sel_wiecej`) ze znacznikami."""
    return f"{_MENU}({json.dumps(sel_wiecej)})"


def opis(lista: dict) -> list:
    """Lista CV do dowodu: nazwa, data, domyślne."""
    klucze = ("nazwa", "data", "domyslne")
    return [{k: x.get(k) for k in klucze} for x in lista.get("kafelki", [])]


def kafelek(lista: dict, nazwa: str) -> dict | None:
    """Kafelek CV o tej nazwie (pierwszy) albo None."""
    return next((x for x in lista.get("kafelki", []) if x["nazwa"] == nazwa), None)


def domyslne(lista: dict) -> str:
    """Nazwa CV domyślnego albo pusty tekst."""
    return next((x["nazwa"] for x in lista.get("kafelki", []) if x["domyslne"]), "")


def pelne(lista: dict) -> bool:
    """Czy konto ma komplet CV („Dodaj CV” wyłączone albo licznik na limicie)."""
    limit = lista.get("limit") or LIMIT
    return bool(lista.get("dodaj_wylaczone")) or len(lista["kafelki"]) >= limit


def _data(x: dict) -> datetime.date:
    try:
        dzien, mies, rok = (int(c) for c in x.get("data", "").split("."))
        return datetime.date(rok, mies, dzien)
    except ValueError:
        powod = f"pracuj.pl: nieczytelna data CV {x.get('nazwa')}: {x.get('data')!r}"
        raise Stop(powod) from None


def najstarszy(kafelki: list) -> dict | None:
    """Najstarsze CV, które wolno usunąć (nie domyślne, nie z Kreatora).

    Przy równej dacie to niżej na liście, bo strona układa CV od najnowszych.
    """
    wolno = [
        (_data(x), -i, x)
        for i, x in enumerate(kafelki)
        if not x.get("domyslne") and not x.get("kreator")
    ]
    return min(wolno, key=lambda t: t[:2])[2] if wolno else None


def _czekaj(s, warunek, proby: int, spij) -> dict | None:
    """Czyta listę co CO_S s, aż `warunek(lista)`; ta lista albo None po `proby` odczytach."""
    for _ in range(proby):
        lista = s.js(LISTA)
        if warunek(lista):
            return lista
        spij(CO_S)
    return None


def otworz_konto(s, adres: str, spij=time.sleep) -> dict:
    """Otwiera stronę Dokumenty, sprawdza sesję i czeka na sekcję CV; zwraca listę."""
    s.idz(adres) if getattr(s, "okno", None) else s.otworz(adres)
    for _ in range(20):
        spij(1)
        if not s.czy_laduje():
            break
    tekst = s.js(sj.TEKST).get("tekst", "")
    powod = sesja_portalu.powod_sesji(s.js(sj.SPIS), tekst, "pracuj")
    if powod:  # ekran logowania albo odmowa portalu
        raise Stop(powod)
    lista = _czekaj(s, lambda x: x.get("sekcja"), PROBY["strona"], spij)
    if lista is None:
        raise Stop(f"pracuj.pl: na stronie konta nie widzę sekcji CV ({adres})")
    return lista


def _z_menu(s, x: dict, pozycja: str, spij) -> None:
    """„Więcej” przy kafelku, potem pozycja menu o tym tekście; brak pozycji to Stop."""
    if not x.get("wiecej"):
        raise Stop(f"pracuj.pl: przy CV {x['nazwa']} nie ma przycisku „Więcej”")
    s.js(sj.klik(x["wiecej"]))
    spij(1)
    m = s.js(menu(x["wiecej"]))
    pozycje = m.get("pozycje", [])
    cel = [p for p in pozycje if p["tekst"] == pozycja and not p.get("wylaczone")]
    if not m.get("ok") or len(cel) != 1:
        jest = ", ".join(p["tekst"] for p in pozycje) or m.get("blad", "pusto")
        raise Stop(f"pracuj.pl: menu przy {x['nazwa']} nie ma „{pozycja}” ({jest})")
    s.js(sj.klik(cel[0]["sel"]))


def usun_cv(s, adres: str, x: dict, spij=time.sleep) -> None:
    """„Więcej” → „Usuń”; pytanie o potwierdzenie albo plik dalej na liście to Stop."""
    _z_menu(s, x, USUN, spij)
    for _ in range(PROBY["usuniecie"]):
        spij(CO_S)
        okna = s.js(OKNA).get("okna", [])
        if any("Tak, usuń" in t for t in okna):  # pytanie pada przy CV z Kreatora
            raise Stop(f"pracuj.pl pyta, czy usunąć {x['nazwa']}: nie potwierdzam")
        if kafelek(s.js(LISTA), x["nazwa"]) is None:
            return
    if kafelek(otworz_konto(s, adres, spij), x["nazwa"]) is not None:
        raise Stop(f"pracuj.pl: CV {x['nazwa']} nadal jest na koncie po „Usuń”")


def wgraj_cv(s, adres: str, nazwa: str, plik: dict, spij=time.sleep) -> None:
    """Wgrywa CV z teczki: „Dodaj CV”, pole pliku w oknie, nazwa na liście CV."""
    dane = Path(plik["sciezka"]).read_bytes()
    if hashlib.sha256(dane).hexdigest() != plik["sha256"]:
        raise Stop(f"sha256 pliku {nazwa} różni się od do-wysylki.json")
    lista = s.js(LISTA)
    if lista.get("dodaj_wylaczone") or not lista.get("dodaj"):
        raise Stop("pracuj.pl: „Dodaj CV” jest wyłączone (komplet CV na koncie)")
    s.js(sj.klik(lista["dodaj"]))
    okno = {}
    for _ in range(PROBY["okno"]):
        spij(1)
        okno = s.js(OKNA)
        if okno.get("plik"):
            break
    else:
        ile = okno.get("pola_plikow", 0)
        raise Stop(f"pracuj.pl: po „Dodaj CV” brak okna z jednym polem pliku ({ile})")
    w = s.js(sj.plik(okno["plik"], base64.b64encode(dane).decode(), nazwa))
    if not w.get("ok"):
        raise Stop(f"pracuj.pl: pole pliku nie przyjęło CV: {str(w)[:160]}")
    if _czekaj(s, lambda x: kafelek(x, nazwa), PROBY["wgranie"], spij):
        return
    okna = "; ".join(s.js(OKNA).get("okna", []))[:160]
    if kafelek(otworz_konto(s, adres, spij), nazwa) is None:
        raise Stop(f"pracuj.pl: wgrane CV {nazwa} nie pojawiło się na koncie ({okna})")


def ustaw_domyslne(s, adres: str, nazwa: str, spij=time.sleep) -> None:
    """„Więcej” → „Ustaw jako domyślne” przy CV o tej nazwie; czeka na znaczek domyślnego."""
    x = kafelek(s.js(LISTA), nazwa)
    if x is None:
        raise Stop(f"pracuj.pl: nie ma CV {nazwa} na koncie")
    if x["domyslne"]:
        return
    _z_menu(s, x, DOMYSLNE, spij)
    if _czekaj(s, lambda y: domyslne(y) == nazwa, PROBY["domyslne"], spij):
        return
    if domyslne(otworz_konto(s, adres, spij)) != nazwa:
        raise Stop(f"pracuj.pl: CV {nazwa} nie zostało domyślne po „{DOMYSLNE}”")


def wgrane_z_teczki(plik: dict, nazwa: str, data: str) -> bool:
    """Czy teczka ma dowód, że sama wgrała to CV: `konto_cv` z `wgrane`, tą nazwą, tym sha256 i datą z konta.

    Nazwa pliku zależy od kandydata, firmy i języka, nie od oferty: CV o tej nazwie może pochodzić z innej roli.
    """
    for w in sorted(Path(plik["sciezka"]).parent.glob("_wysylka/*/wynik.json")):
        try:
            k = json.loads(w.read_text(encoding="utf-8")).get("konto_cv") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if k.get("wgrane") and (k.get("cv"), k.get("sha256")) == (nazwa, plik["sha256"]):
            if k.get("data_wgrania") == data:
                return True
    return False


def podmien(
    s,
    adres: str,
    nazwa: str,
    plik: dict,
    usuwaj_najstarsze: bool = False,
    spij=time.sleep,
    dzis: datetime.date | None = None,
    dowod: dict | None = None,
) -> dict:
    """Ustawia CV z teczki jako domyślne na koncie; zwraca dowód (lista przed i po, domyślne, usunięte).

    Przy komplecie CV usuwa najstarsze tylko z przełącznikiem `usuwaj_najstarsze`, bez niego Stop z nazwami.
    CV o tej samej nazwie na koncie bez nowego wgrania zostaje tylko z dowodem w teczce (`wgrane_z_teczki`).
    Inaczej to dubel nazwy z innej oferty: usuwamy go i wgrywamy nasze; gdy jest domyślne albo z Kreatora, Stop.
    """
    d = dowod if dowod is not None else {}
    d.update(adres=adres, cv=nazwa, sha256=plik["sha256"], przed=[], po=[], domyslne="")
    d["usuniete"], d["wgrane"], d["wgrane_wczesniej"] = [], False, False
    if len(nazwa) > MAKS_NAZWY:
        raise Stop(f"pracuj.pl: nazwa pliku dłuższa niż {MAKS_NAZWY} znaków: {nazwa}")
    lista = otworz_konto(s, adres, spij)
    d["przed"], d["domyslne"] = opis(lista), domyslne(lista)
    obecny = kafelek(lista, nazwa)
    dzis_tekst = (dzis or datetime.datetime.now().astimezone().date()).strftime("%d.%m.%Y")
    if obecny is not None and wgrane_z_teczki(plik, nazwa, obecny.get("data", "")):
        d["wgrane_wczesniej"] = True
    elif obecny is not None:
        if obecny["domyslne"] or obecny.get("kreator"):
            data = obecny.get("data")
            raise Stop(f"pracuj.pl: na koncie jest CV o tej samej nazwie z innej oferty ({nazwa}, {data})")
        usun_cv(s, adres, obecny, spij)  # dubel nazwy: kopia leży w teczce tamtej oferty
        d["usuniete"].append(nazwa)
        lista, obecny = s.js(LISTA), None
    if obecny is None:
        if pelne(lista):
            nazwy = ", ".join(x["nazwa"] for x in lista["kafelki"])
            if not usuwaj_najstarsze:
                raise Stop(
                    f"pracuj.pl: komplet CV na koncie ({nazwy}); usuń jedno CV na koncie "
                    "albo włącz [pracuj] usuwaj_najstarsze_cv"
                )
            cel = najstarszy(lista["kafelki"])
            if cel is None:
                raise Stop(f"pracuj.pl: komplet CV, żadnego do usunięcia: {nazwy}")
            usun_cv(s, adres, cel, spij)
            d["usuniete"].append(cel["nazwa"])
        wgraj_cv(s, adres, nazwa, plik, spij)
        d["wgrane"], d["data_wgrania"] = True, dzis_tekst
    ustaw_domyslne(s, adres, nazwa, spij)
    lista = s.js(LISTA)
    d["po"], d["domyslne"] = opis(lista), domyslne(lista)
    if d["domyslne"] != nazwa:
        raise Stop(f"pracuj.pl: domyślne na koncie to {d['domyslne'] or 'brak'}")
    return d
