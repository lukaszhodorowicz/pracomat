"""Atrapa GitHuba dla testów kolejki scaleń: jedna funkcja `wykonaj(argv) -> (kod, stdout, stderr)` zamiast `gh` i `git`.

UMOWA DLA KODERA (`potok/kolejka.py` woła `gh` i `git` WYŁĄCZNIE przez wstrzykniętą funkcję `wykonaj`):

`wykonaj(lista_argumentów) -> (kod_wyjścia, stdout, stderr)`; pierwszy argument to `git` albo `gh`. Atrapa dopasowuje
wywołania po kluczowych słowach, kolejność i dodatkowe flagi są dowolne. Rozumie tylko poniższe wywołania; każde inne
zapisuje w `nieznane`, zwraca kod 1 i test pada z komunikatem, czego nie rozpoznała.

  git remote get-url origin  (albo: git config --get remote.origin.url)
      → adres origin, np. `https://github.com/przyklad/aplikacja.git` albo `git@github.com:przyklad/aplikacja.git`.
  gh pr view <nr> ... [--json pola]
      → ZAWSZE pełny obiekt (bez względu na listę pól): `number`, `state` (OPEN/CLOSED/MERGED), `isDraft`,
        `headRefOid`, `baseRefName` ("main"), `baseRefOid` (czubek main), `mergeCommit` ({"oid": ...} albo null),
        `mergeStateStatus` (BEHIND gdy gałąź nieaktualna, CLEAN gdy aktualna i zielona, inaczej BLOCKED),
        `statusCheckRollup` (sprawdzenia bieżącej głowy: `name`, `workflowName`, `status`, `conclusion` wielkimi literami).
  gh api repos/<repo>/commits/<sha>/check-runs
      → {"total_count": n, "check_runs": [{"name", "status", "conclusion", "head_sha"}]}; sprawdzenie testów ma
        `name` = "testy / testy"; `status` to queued/in_progress/completed, `conclusion` success/failure/null.
        Obok bywa inne, zawsze zielone sprawdzenie („inne / lint”): liczy się wyłącznie „testy / testy”.
        Brak sprawdzenia „testy / testy” na głowie znaczy „jeszcze nie ma wyniku”, nigdy „zielone”.
  gh api repos/<repo>/commits/<sha>          → {"sha": ..., "parents": [{"sha": ...}, ...]}
  gh api repos/<repo>/branches/main          → {"name": "main", "commit": {"sha": czubek main}}
  gh api repos/<repo>/git/ref/heads/main     → {"ref": ..., "object": {"sha": czubek main}}   (także git/refs/heads/main)
  gh api repos/<repo>/compare/<baza>...<głowa>  (baza i głowa: `main` albo pełny commit)
      → {"status": "behind"|"ahead"|"diverged"|"identical", "behind_by": n, "ahead_by": n}
  gh api -X PUT repos/<repo>/pulls/<nr>/update-branch   (albo: gh pr update-branch <nr>)
      → kod 0; głowa PR od razu staje się nowym commitem (zwykle scalenie: rodzice = poprzednia głowa i czubek main).
  gh pr merge <nr> --merge --match-head-commit <sha>
      → kod 0 i PR scalony; kod 1, gdy <sha> nie jest bieżącą głową (odmowa jak w prawdziwym gh) albo gdy test każe paść.
  gh workflow run wypusc.yml --ref main -f commit=<sha>   → kod 0.

Atrapa nie wykonuje filtrów: `--jq`, `-q`, `--template` są ignorowane (zawsze wraca cały JSON), więc kolejka ich nie używa.
Błąd przejściowy = każde wywołanie `gh` z kodem ≠ 0 poza `gh pr merge` (o scaleniu rozstrzyga odczyt stanu PR).
"""

import hashlib
import json
import re

TESTY = "testy / testy"
_STANY_TESTOW = {
    "zielone": ("completed", "success"),
    "czerwone": ("completed", "failure"),
    "w toku": ("in_progress", None),
}


def sha(nazwa: str) -> str:
    """Pełny, 40-znakowy identyfikator commita wyliczony z nazwy (powtarzalny między testami)."""
    return hashlib.sha1(nazwa.encode()).hexdigest()


class AtrapaGh:
    """Mały model repozytorium na GitHubie: czubek main, commity z rodzicami, PR-y i wyniki testów głów."""

    def __init__(self, repo: str = "przyklad/aplikacja", adres: str | None = None):
        self.repo = repo
        self.adres = adres or f"https://github.com/{repo}.git"
        self.main = sha("main-0")
        self.commity: dict[str, list[str]] = {self.main: []}
        self.pr: dict[int, dict] = {}
        self.testy: dict[
            str, str
        ] = {}  # commit → zielone / czerwone / w toku; brak klucza = brak sprawdzenia
        self.wywolania: list[list[str]] = []
        self.nieznane: list[list[str]] = []
        self.awaria = False  # każde wywołanie gh kończy się błędem sieci
        self.brak_origin = False  # git nie zna origin
        self.scalenie = "ok"  # ok | blad (nie scala) | blad-ale-scalone (scala, ale polecenie zwraca błąd)
        self.aktualizacja = "scalenie"  # scalenie | zwykly-commit | obcy-rodzic
        self.testy_po_aktualizacji: str | None = "w toku"
        self.w_trakcie = None  # funkcja wołana raz, w środku pierwszego wywołania gh (test „jeden obrót naraz”)
        self._licznik = 0

    # --- przygotowanie stanu przez test ---
    def nowy_commit(self, nazwa: str, rodzice: list[str]) -> str:
        c = sha(nazwa)
        self.commity[c] = list(rodzice)
        return c

    def dodaj_pr(
        self,
        nr: int,
        testy: str | None = "zielone",
        szkic: bool = False,
        stan: str = "OPEN",
    ) -> str:
        """Zakłada PR z głową wyrastającą z bieżącego czubka main; zwraca commit głowy."""
        glowa = self.nowy_commit(f"pr-{nr}-glowa", [self.main])
        self.pr[nr] = {"state": stan, "isDraft": szkic, "head": glowa, "merge": None}
        if testy:
            self.testy[glowa] = testy
        return glowa

    def przesun_main(self) -> str:
        """Ktoś scalił coś innego: main dostaje nowy czubek, otwarte PR-y robią się nieaktualne."""
        self._licznik += 1
        self.main = self.nowy_commit(f"main-{self._licznik}", [self.main])
        return self.main

    def nowa_glowa(self, nr: int, testy: str | None = "zielone") -> str:
        """Autor dopchnął commit do PR po zgłoszeniu."""
        self._licznik += 1
        glowa = self.nowy_commit(
            f"pr-{nr}-dopchniete-{self._licznik}", [self.pr[nr]["head"]]
        )
        self.pr[nr]["head"] = glowa
        if testy:
            self.testy[glowa] = testy
        return glowa

    # --- odczyty dla asercji ---
    def gh(self, *slowa: str) -> list[list[str]]:
        """Wywołania `gh`, w których wystąpiły wszystkie podane słowa (jako argument albo fragment argumentu)."""
        return [
            a
            for a in self.wywolania
            if a[:1] == ["gh"] and all(any(s in x for x in a) for s in slowa)
        ]

    def scalenia(self) -> list[list[str]]:
        return [
            a for a in self.wywolania if a[:1] == ["gh"] and "pr" in a and "merge" in a
        ]

    def wydania(self) -> list[list[str]]:
        return [
            a
            for a in self.wywolania
            if a[:1] == ["gh"] and "workflow" in a and "run" in a
        ]

    def aktualizacje(self) -> list[list[str]]:
        return [
            a
            for a in self.wywolania
            if a[:1] == ["gh"] and any("update-branch" in x for x in a)
        ]

    # --- wywołanie ---
    def __call__(self, argv):
        a = [str(x) for x in argv]
        self.wywolania.append(a)
        if a[:1] == ["git"]:
            if ("remote" in a and "get-url" in a) or "remote.origin.url" in a:
                return (
                    (2, "", "error: No such remote 'origin'")
                    if self.brak_origin
                    else (0, self.adres + "\n", "")
                )
            return self._nieznane(a)
        if a[:1] != ["gh"]:
            return self._nieznane(a)
        if self.w_trakcie:
            funkcja, self.w_trakcie = self.w_trakcie, None
            funkcja()
        if self.awaria:
            return 1, "", "error connecting to api.github.com"
        return self._gh(a)

    def _nieznane(self, a):
        self.nieznane.append(a)
        return 1, "", "atrapa: nieznane wywołanie " + " ".join(a)

    def _nr(self, a) -> int | None:
        liczby = [int(x) for x in a if x.isdigit()]
        return liczby[0] if liczby and liczby[0] in self.pr else None

    def _gh(self, a):
        sciezka = next((x.split("?")[0].lstrip("/") for x in a if "repos/" in x), "")
        if any("update-branch" in x for x in a):
            m = re.search(r"pulls/(\d+)/update-branch", sciezka)
            nr = int(m[1]) if m else self._nr(a)
            return self._aktualizuj(nr) if nr in self.pr else self._nieznane(a)
        if "pr" in a and "view" in a and self._nr(a):
            return 0, json.dumps(self._widok(self._nr(a))), ""
        if "pr" in a and "merge" in a and self._nr(a):
            return self._scal(self._nr(a), a)
        if "workflow" in a and "run" in a:
            return 0, "", ""
        if "api" in a and sciezka.startswith(f"repos/{self.repo}/"):
            wynik = self._api(sciezka[len(f"repos/{self.repo}/") :])
            if wynik is not None:
                return 0, json.dumps(wynik), ""
        return self._nieznane(a)

    def _przodkowie(self, c: str) -> set[str]:
        znane, stos = set(), [c]
        while stos:
            x = stos.pop()
            if x not in znane:
                znane.add(x)
                stos.extend(self.commity.get(x, []))
        return znane

    def aktualna(self, glowa: str) -> bool:
        return self.main in self._przodkowie(glowa)

    def _sprawdzenia(self, c: str) -> list[dict]:
        lista = [
            {
                "name": "inne / lint",
                "status": "completed",
                "conclusion": "success",
                "head_sha": c,
            }
        ]
        if c in self.testy:
            status, wynik = _STANY_TESTOW[self.testy[c]]
            lista.append(
                {"name": TESTY, "status": status, "conclusion": wynik, "head_sha": c}
            )
        return lista

    def _widok(self, nr: int) -> dict:
        p = self.pr[nr]
        zielone = self.testy.get(p["head"]) == "zielone"
        return {
            "number": nr,
            "state": p["state"],
            "isDraft": p["isDraft"],
            "headRefOid": p["head"],
            "baseRefName": "main",
            "baseRefOid": self.main,
            "mergeCommit": {"oid": p["merge"]} if p["merge"] else None,
            "mergeStateStatus": "BEHIND"
            if not self.aktualna(p["head"])
            else "CLEAN"
            if zielone
            else "BLOCKED",
            "statusCheckRollup": [
                {
                    "__typename": "CheckRun",
                    "name": s["name"],
                    "workflowName": s["name"].split(" / ")[0],
                    "status": s["status"].upper(),
                    "conclusion": (s["conclusion"] or "").upper(),
                }
                for s in self._sprawdzenia(p["head"])
            ],
        }

    def _api(self, reszta: str):
        if m := re.fullmatch(r"commits/([0-9a-f]{40})/check-runs", reszta):
            lista = self._sprawdzenia(m[1])
            return {"total_count": len(lista), "check_runs": lista}
        if (m := re.fullmatch(r"commits/([0-9a-f]{40})", reszta)) and m[
            1
        ] in self.commity:
            return {"sha": m[1], "parents": [{"sha": r} for r in self.commity[m[1]]]}
        if reszta == "branches/main":
            return {"name": "main", "commit": {"sha": self.main}}
        if reszta in ("git/ref/heads/main", "git/refs/heads/main"):
            return {
                "ref": "refs/heads/main",
                "object": {"sha": self.main, "type": "commit"},
            }
        if m := re.fullmatch(r"compare/(.+?)\.\.\.(.+)", reszta):
            baza, glowa = (self.main if x == "main" else x for x in (m[1], m[2]))
            if baza not in self.commity or glowa not in self.commity:
                return None
            za = len(self._przodkowie(baza) - self._przodkowie(glowa))
            przed = len(self._przodkowie(glowa) - self._przodkowie(baza))
            stan = (
                "identical"
                if not (za or przed)
                else "diverged"
                if za and przed
                else "behind"
                if za
                else "ahead"
            )
            return {"status": stan, "behind_by": za, "ahead_by": przed}
        return None

    def _aktualizuj(self, nr: int):
        p = self.pr[nr]
        rodzice = {
            "scalenie": [p["head"], self.main],
            "zwykly-commit": [p["head"]],
            "obcy-rodzic": [self.nowy_commit(f"pr-{nr}-obcy", [p["head"]]), self.main],
        }[self.aktualizacja]
        self._licznik += 1
        p["head"] = self.nowy_commit(f"pr-{nr}-aktualizacja-{self._licznik}", rodzice)
        if self.testy_po_aktualizacji:
            self.testy[p["head"]] = self.testy_po_aktualizacji
        return 0, json.dumps({"message": "Updating pull request branch."}), ""

    def _scal(self, nr: int, a):
        p = self.pr[nr]
        podana = (
            a[a.index("--match-head-commit") + 1]
            if "--match-head-commit" in a[:-1]
            else None
        )
        if p["state"] != "OPEN" or p["isDraft"]:
            return 1, "", "Pull request is not mergeable"
        if podana is not None and podana != p["head"]:
            return 1, "", "Head branch was modified. Review and try the merge again."
        if self.scalenie == "blad":
            return 1, "", "GraphQL: Something went wrong while merging"
        p["merge"] = self.nowy_commit(f"pr-{nr}-scalenie", [self.main, p["head"]])
        p["state"], self.main = "MERGED", p["merge"]
        if self.scalenie == "blad-ale-scalone":
            return 1, "", "unexpected EOF"
        return 0, "", ""
