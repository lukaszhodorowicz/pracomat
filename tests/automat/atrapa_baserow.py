"""Atrapa serwera Baserow w pamięci dla testów magazynu: lista z filtrami i stronicowaniem, wiersz, wsadowy PATCH i POST."""

import copy
import re
import urllib.parse

from automat.magazyn_wspolne import POLA_WSZYSTKIE, POLE_STATUSU


def wiersz_baserow(o: dict) -> dict:
    """Oferta w kształcie magazynu (klucze automatu) jako wiersz Baserow (nazwy kolumn)."""
    w = {nazwa: o.get(k, "") for k, nazwa in POLA_WSZYSTKIE.items() if k not in ("wymogi", "dopasowanie")}
    w.update({"id": o["id"], POLE_STATUSU: o.get("status", "")})
    return w


class AtrapaBaserow:
    """Wywoływana jak `Magazyn.otworz(metoda, url, dane, naglowki)`; `wywolania` zapisuje wszystko, co przyszło."""

    def __init__(self, tabele: dict, na_strone: int = 200):
        self.tabele = copy.deepcopy(tabele)  # {numer tabeli: [wiersz Baserow, ...]}
        self.na_strone = na_strone
        self.wywolania = []

    def zapisy(self) -> list:
        return [w for w in self.wywolania if w[0] != "GET"]

    def __call__(self, metoda, url, dane, naglowki):
        self.wywolania.append((metoda, url, dane, naglowki))
        adres = urllib.parse.urlparse(url)
        m = re.search(r"/table/(\d+)/(?:(\d+)/|(batch)/)?$", adres.path)
        tab = int(m.group(1))
        wiersze = self.tabele[tab]
        q = urllib.parse.parse_qs(adres.query, keep_blank_values=True)
        if metoda == "GET" and m.group(2):
            for w in wiersze:
                if w["id"] == int(m.group(2)):
                    return copy.deepcopy(w)
            raise OSError(f"HTTP 404: brak wiersza {m.group(2)}")
        if metoda == "GET":
            return self._lista(tab, adres, q)
        if metoda == "PATCH":
            wynik = []
            for it in dane["items"]:
                w = next(x for x in wiersze if x["id"] == it["id"])
                w.update({k: v for k, v in it.items() if k != "id"})
                wynik.append(copy.deepcopy(w))
            return {"items": wynik}
        nowe = []
        for it in dane["items"]:
            w = {"id": max([x["id"] for x in wiersze] + [0]) + 1, **it}
            wiersze.append(w)
            nowe.append(copy.deepcopy(w))
        return {"items": nowe}

    def _lista(self, tab, adres, q) -> dict:
        wiersze = self.tabele[tab]
        if f"filter__{POLE_STATUSU}__empty" in q:
            wiersze = [w for w in wiersze if not str(w.get(POLE_STATUSU) or "").strip()]
        if f"filter__{POLE_STATUSU}__contains" in q:
            ciag = q[f"filter__{POLE_STATUSU}__contains"][0].casefold()
            wiersze = [
                w for w in wiersze if ciag in str(w.get(POLE_STATUSU) or "").casefold()
            ]
        if "include" in q:
            pola = q["include"][0].split(",")
            wiersze = [
                {k: v for k, v in w.items() if k == "id" or k in pola} for w in wiersze
            ]
        nr = int(q.get("page", ["1"])[0])
        czesc = wiersze[(nr - 1) * self.na_strone : nr * self.na_strone]
        dalej = None
        if nr * self.na_strone < len(wiersze):
            parametry = {k: v[0] for k, v in q.items() if k != "page"}
            dalej = adres._replace(
                query=urllib.parse.urlencode({**parametry, "page": nr + 1})
            ).geturl()
        return {"count": len(wiersze), "next": dalej, "results": copy.deepcopy(czesc)}
