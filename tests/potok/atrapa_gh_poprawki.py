"""Rozszerzenie atrapy GitHuba o programowalne błędy i kształty odpowiedzi (testy poprawek po przeglądzie).

`AtrapaGhPoprawki` dziedziczy po `AtrapaGh` z `atrapa_gh.py`; umowa z tamtego nagłówka obowiązuje w całości.
Bez ustawienia pól poniżej zachowuje się tak samo jak atrapa podstawowa, poza dwiema odmowami update-branch.

UMOWA DLA KODERA (co dochodzi):

1. Wiele przebiegów „testy / testy” na jednym commicie: `dodaj_przebieg(commit, wynik, minuta)`.
   `gh api repos/<repo>/commits/<sha>/check-runs` zwraca wtedy dla każdego przebiegu osobny wpis:
     {"id": liczba, "name": "testy / testy", "head_sha": sha, "status": "completed" | "in_progress",
      "conclusion": "success" | "failure" | "timed_out" | "skipped" | "cancelled" | "neutral" | null,
      "started_at": "2026-01-01T10:MM:00Z", "completed_at": "2026-01-01T10:MM:30Z" | null}
   Kolejność wpisów na liście jest DOWOLNA (testy puszczają obie); `id` nie rośnie z czasem. O tym, który przebieg
   jest nowszy, mówi wyłącznie `completed_at` (tekst ISO 8601 w UTC, porównywalny jako tekst).
   Commit z przebiegami dodanymi tą metodą nie korzysta ze słownika `testy` atrapy podstawowej.

2. update-branch, pole `aktualizacja_wynik`:
     "ok"                 → jak w atrapie podstawowej (kod 0, głowa PR zmieniona);
     "blad"               → kod 1, głowa PR BEZ zmiany (GitHub nie przyjął polecenia);
     "blad-ale-wykonane"  → głowa PR ZMIENIONA jak przy "ok" (scalenie: poprzednia głowa + czubek main, testy nowej
                            głowy wg `testy_po_aktualizacji`), ale polecenie zwraca kod 1 i stderr „unexpected EOF”
                            (odpowiedź zginęła po drodze). Kod polecenia nie mówi więc, czy aktualizacja się odbyła;
                            mówi o tym odczyt głowy PR i jej rodziców.
   Pole `aktualizacja_z_glowy` (commit albo None): gdy ustawione, pierwszym rodzicem commita aktualizacji jest ten
   commit zamiast bieżącej głowy PR (kształt „scalenie, ale nie z poprzednio przyjętej głowy”).
   Dwie odmowy jak w prawdziwym GitHubie (kod 1, HTTP 422 w stderr), sprawdzane przed wszystkim innym:
     - argument `expected_head_sha=<sha>` inny niż bieżąca głowa PR;
     - gałąź PR już zawiera czubek main („There are no new commits on the base branch”).

3. `gh workflow run`, pole `wydanie_bledy` (liczba): tyle następnych wywołań zwraca kod 1 („HTTP 502”) i NIE zleca
   wydania; każde wywołanie, także nieudane, jest widoczne w `wydania()`. Udane trafiają też do `wydania_udane`.
"""

import json

from atrapa_gh import TESTY, AtrapaGh

ROZSTRZYGAJACE = ("success", "failure", "timed_out")


class AtrapaGhPoprawki(AtrapaGh):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.przebiegi: dict[str, list[dict]] = {}
        self.aktualizacja_wynik = "ok"  # ok | blad | blad-ale-wykonane
        self.aktualizacja_z_glowy: str | None = None
        self.wydanie_bledy = 0
        self.wydania_udane: list[list[str]] = []
        self._id_przebiegu = 9000

    # --- przygotowanie stanu przez test ---
    def dodaj_przebieg(self, commit: str, wynik: str | None, minuta: int) -> None:
        """Przebieg „testy / testy” na commicie; `wynik` None = jeszcze trwa. `minuta` ustawia czas startu i końca."""
        self._id_przebiegu -= (
            7  # id celowo maleje: nie wolno po nim zgadywać, który przebieg jest nowszy
        )
        self.testy.pop(commit, None)
        self.przebiegi.setdefault(commit, []).append(
            {
                "id": self._id_przebiegu,
                "name": TESTY,
                "head_sha": commit,
                "status": "completed" if wynik else "in_progress",
                "conclusion": wynik,
                "started_at": f"2026-01-01T10:{minuta:02d}:00Z",
                "completed_at": f"2026-01-01T10:{minuta:02d}:30Z" if wynik else None,
            }
        )

    def odwroc_przebiegi(self) -> None:
        for lista in self.przebiegi.values():
            lista.reverse()

    # --- odpowiedzi ---
    def _sprawdzenia(self, c: str) -> list[dict]:
        if c not in self.przebiegi:
            return super()._sprawdzenia(c)
        inne = [s for s in super()._sprawdzenia(c) if s["name"] != TESTY]
        return inne + [dict(p) for p in self.przebiegi[c]]

    def _zielona(self, c: str) -> bool:
        if c not in self.przebiegi:
            return self.testy.get(c) == "zielone"
        if any(p["status"] != "completed" for p in self.przebiegi[c]):
            return False
        rozstrzygniete = [
            p for p in self.przebiegi[c] if p["conclusion"] in ROZSTRZYGAJACE
        ]
        if not rozstrzygniete:
            return False
        return (
            max(rozstrzygniete, key=lambda p: p["completed_at"])["conclusion"]
            == "success"
        )

    def _widok(self, nr: int) -> dict:
        widok = super()._widok(nr)
        if widok["mergeStateStatus"] != "BEHIND":
            widok["mergeStateStatus"] = (
                "CLEAN" if self._zielona(self.pr[nr]["head"]) else "BLOCKED"
            )
        return widok

    def _gh(self, a):
        if "workflow" in a and "run" in a:
            if self.wydanie_bledy > 0:
                self.wydanie_bledy -= 1
                return 1, "", "could not create workflow dispatch event: HTTP 502"
            self.wydania_udane.append(a)
        return super()._gh(a)

    def _aktualizuj(self, nr: int):
        p = self.pr[nr]
        oczekiwana = next(
            (
                x.split("=", 1)[1]
                for x in self.wywolania[-1]
                if x.startswith("expected_head_sha=")
            ),
            None,
        )
        if oczekiwana is not None and oczekiwana != p["head"]:
            return (
                1,
                "",
                "gh: expected head sha didn't match current head ref. (HTTP 422)",
            )
        if self.aktualna(p["head"]):
            return 1, "", "gh: There are no new commits on the base branch. (HTTP 422)"
        if self.aktualizacja_wynik == "blad":
            return 1, "", "gh: Server Error (HTTP 502)"
        if self.aktualizacja_z_glowy:
            self._licznik += 1
            p["head"] = self.nowy_commit(
                f"pr-{nr}-aktualizacja-{self._licznik}",
                [self.aktualizacja_z_glowy, self.main],
            )
            if self.testy_po_aktualizacji:
                self.testy[p["head"]] = self.testy_po_aktualizacji
            wynik = 0, json.dumps({"message": "Updating pull request branch."}), ""
        else:
            wynik = super()._aktualizuj(nr)
        if self.aktualizacja_wynik == "blad-ale-wykonane":
            return 1, "", "unexpected EOF"
        return wynik
