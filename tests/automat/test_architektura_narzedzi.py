"""Test architektury: spis narzędzi agentów, pochodzenie argumentów, brak gołego Bash i brak danger-full-access.

Zasada (cv-match-42):
- Każde wywołanie bramy agenta (`brama.agent`, `uruchom_agenta`) w kodzie rozwiązania bierze
  zarówno `narzedzia`, jak i `dozwolone` bezpośrednio z jednego wywołania `uprawnienia(...)`
  ze spisu (`automat/narzedzia_agentow.py` / `vps/model_narzedzia.py`) — weryfikowane przez
  śledzenie pochodzenia zmiennych w AST, nie tylko obecność importu.
- Agenci z definicjami narzędzi funkcyjnych (np. DeepSeek `bin/zwiad-model-deepseek.py`) również
  pobierają swoje narzędzia ze spisu `vps/model_narzedzia.py`, bez ręcznych list w kodzie.
- Żadne wywołanie modelu czytającego obcą treść nie dostaje wolnego `Bash`, `Write`, `Edit`
  ani nieograniczonego `Read`/`Glob`/`Grep`.
- Bezpośrednie wywołania `claude -p` żyją wyłącznie w bramie modelu (`vps/model.py`).
- Flagi `--dangerously-skip-permissions`, `--dangerously-bypass-approvals-and-sandbox`
  oraz tryb `danger-full-access` są zakazane w całym kodzie rozwiązania i skryptach `bin/`.
"""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

import pomoc

KORZEN = pomoc.KORZEN
sys.path.insert(0, str(KORZEN / "vps"))
import model as brama_vps  # noqa: E402
import model_narzedzia as mn  # noqa: E402

KATALOGI_ROZWIAZANIA = ("automat", "odsiew", "vps", "czujka", "potok")
# Historyczne, samodzielne skrypty pomiarowe w bin/ (nieużywane przez kod rozwiązania).
SKRYPTY_POMIAROWE_BIN = (
    "bin/bench-kanal.py",
    "bin/bench-research.py",
    "bin/test-haiku-zwiad.py",
)
# Moduły samej bramy modelu, które definiują albo przesyłają dalej `uruchom_agenta` / `claude -p`.
PLIKI_BRAMY = {
    "automat/brama.py",
    "vps/model.py",
    "vps/model_api.py",
    "vps/model_codex.py",
    "vps/model_cli.py",
    "vps/codex_narzedzia_mcp.py",
}
ZAKAZANE_FLAGI = (
    "--dangerously-skip-permissions",
    "--dangerously-bypass-approvals-and-sandbox",
    "danger-full-access",
)
MODULY_SPISU = ("automat.narzedzia_agentow", "model_narzedzia", "vps.model_narzedzia")


def _nazwy_wywolania(wezel: ast.expr) -> str | None:
    """Kropkowana nazwa wywoływanego obiektu (np. 'uprawnienia', 'mn.uprawnienia') albo None."""
    czesci: list[str] = []
    cur: ast.AST = wezel
    while isinstance(cur, ast.Attribute):
        czesci.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        czesci.append(cur.id)
        return ".".join(reversed(czesci))
    return None


def _importy_spisu(drzewo: ast.Module) -> tuple[set[str], set[str]]:
    """(nazwy_funkcji_uprawnienia, nazwy_funkcji_narzedzia_funkcyjne) zaimportowane ze spisu."""
    upr: set[str] = set()
    funk: set[str] = set()
    for n in ast.walk(drzewo):
        if isinstance(n, ast.ImportFrom) and n.module:
            if n.module in MODULY_SPISU:
                for a in n.names:
                    cel = a.asname or a.name
                    if a.name == "uprawnienia":
                        upr.add(cel)
                    elif a.name == "narzedzia_funkcyjne":
                        funk.add(cel)
            elif n.module == "automat":
                for a in n.names:
                    if a.name == "narzedzia_agentow":
                        alias = a.asname or a.name
                        upr.add(f"{alias}.uprawnienia")
                        funk.add(f"{alias}.narzedzia_funkcyjne")
        elif isinstance(n, ast.Import):
            for a in n.names:
                if a.name in MODULY_SPISU:
                    alias = a.asname or a.name
                    upr.add(f"{alias}.uprawnienia")
                    funk.add(f"{alias}.narzedzia_funkcyjne")
    return upr, funk


def _napisy_w_liscie(wezel: ast.AST) -> list[str]:
    """Dosłowne napisy z listy/krotki argumentów subprocess."""
    if isinstance(wezel, (ast.List, ast.Tuple)):
        return [el.value for el in wezel.elts if isinstance(el, ast.Constant) and isinstance(el.value, str)]
    return []


def _czy_wywolanie_agenta(call: ast.Call, sciezka: str, aliasy_agentow: set[str]) -> str | None:
    """Rozpoznaje bramę także wtedy, gdy zmienna odbiorcy ma inną nazwę niż brama."""
    nazwa = _nazwy_wywolania(call.func)
    if not nazwa:
        return None
    if nazwa.split(".")[-1] == "uruchom_agenta" or nazwa in aliasy_agentow:
        return "uruchom_agenta"
    if nazwa.endswith(".agent"):
        return "brama.agent"
    return None


def _pochodzenie_wyrazenia(wezel: ast.expr, powiazania: dict[str, tuple[str, int]], nazwy_upr: set[str]) -> tuple[str, int] | None:
    """Zwraca ('uprawnienia'|'narzedzia'|'dozwolone', id_zrodla) gdy wyrażenie pochodzi z `uprawnienia(...)`, inaczej None."""
    if isinstance(wezel, ast.Call):
        nazwa = _nazwy_wywolania(wezel.func)
        if nazwa in nazwy_upr:
            return ("uprawnienia", id(wezel))
        return None
    if isinstance(wezel, ast.Name):
        return powiazania.get(wezel.id)
    if isinstance(wezel, ast.Attribute) and wezel.attr in ("narzedzia", "dozwolone"):
        baz = _pochodzenie_wyrazenia(wezel.value, powiazania, nazwy_upr)
        if baz and baz[0] == "uprawnienia":
            return (wezel.attr, baz[1])
        return None
    if isinstance(wezel, ast.Subscript):
        baz = _pochodzenie_wyrazenia(wezel.value, powiazania, nazwy_upr)
        if baz and baz[0] == "dozwolone":
            return ("dozwolone", baz[1])
        return None
    return None


def _zaktualizuj_przypisanie(cel: ast.expr, wartosc: ast.expr | None, powiazania: dict[str, tuple[str, int]], nazwy_upr: set[str]) -> None:
    """Śledzi przypisania zmiennych z `uprawnienia(...)` i unieważnia je przy nadpisaniu inną wartością."""
    if isinstance(cel, ast.Name):
        poch = _pochodzenie_wyrazenia(wartosc, powiazania, nazwy_upr) if wartosc is not None else None
        if poch:
            powiazania[cel.id] = poch
        else:
            powiazania.pop(cel.id, None)
    elif isinstance(cel, (ast.Tuple, ast.List)):
        poch = _pochodzenie_wyrazenia(wartosc, powiazania, nazwy_upr) if wartosc is not None else None
        if poch and poch[0] == "uprawnienia" and len(cel.elts) == 2 and all(isinstance(e, ast.Name) for e in cel.elts):
            powiazania[cel.elts[0].id] = ("narzedzia", poch[1])
            powiazania[cel.elts[1].id] = ("dozwolone", poch[1])
        else:
            for e in cel.elts:
                _zaktualizuj_przypisanie(e, None, powiazania, nazwy_upr)


def _sprawdz_argumenty_agenta(
    sciezka: str,
    call: ast.Call,
    rodzaj: str,
    powiazania: dict[str, tuple[str, int]],
    nazwy_upr: set[str],
) -> list[str]:
    bledy: list[str] = []
    if not nazwy_upr:
        bledy.append(f"{sciezka}:{call.lineno}: {rodzaj} bez importu `uprawnienia` ze spisu narzędzi")
    poz_narz = 2 if rodzaj == "brama.agent" else 1
    narz_node = call.args[poz_narz] if len(call.args) > poz_narz else None
    dozw_node = None
    for kw in call.keywords:
        if kw.arg == "narzedzia":
            narz_node = kw.value
        elif kw.arg == "dozwolone":
            dozw_node = kw.value

    poch_narz = _pochodzenie_wyrazenia(narz_node, powiazania, nazwy_upr) if narz_node is not None else None
    poch_dozw = _pochodzenie_wyrazenia(dozw_node, powiazania, nazwy_upr) if dozw_node is not None else None

    if narz_node is None:
        bledy.append(f"{sciezka}:{call.lineno}: {rodzaj} bez jawnego parametru narzędzi ze spisu")
    elif not poch_narz or poch_narz[0] != "narzedzia":
        bledy.append(
            f"{sciezka}:{call.lineno}: {rodzaj} przekazuje `narzedzia` niepochodzące z `uprawnienia(...)`"
        )

    if dozw_node is None:
        bledy.append(f"{sciezka}:{call.lineno}: {rodzaj} bez parametru `dozwolone` ze spisu")
    elif not poch_dozw or poch_dozw[0] != "dozwolone":
        bledy.append(
            f"{sciezka}:{call.lineno}: {rodzaj} przekazuje `dozwolone` niepochodzące z `uprawnienia(...)`"
        )

    if poch_narz and poch_dozw and poch_narz[0] == "narzedzia" and poch_dozw[0] == "dozwolone" and poch_narz[1] != poch_dozw[1]:
        bledy.append(
            f"{sciezka}:{call.lineno}: {rodzaj} miesza `narzedzia` i `dozwolone` z różnych wywołań `uprawnienia(...)`"
        )
    return bledy


def _skanuj_instrukcje(
    instrukcje: list[ast.stmt],
    sciezka: str,
    powiazania: dict[str, tuple[str, int]],
    nazwy_upr: set[str],
    bledy: list[str],
    aliasy_agentow: set[str],
) -> None:
    """Przechodzi ciało bloku z zachowaniem kolejności przypisań i sprawdza wywołania agentów."""
    for stmt in instrukcje:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lokalne = dict(powiazania)
            # Parametry funkcji mogą przysłaniać nazwy z zakresu wyżej.
            for arg in (*stmt.args.posonlyargs, *stmt.args.args, *stmt.args.kwonlyargs):
                lokalne.pop(arg.arg, None)
            if stmt.args.vararg:
                lokalne.pop(stmt.args.vararg.arg, None)
            if stmt.args.kwarg:
                lokalne.pop(stmt.args.kwarg.arg, None)
            _skanuj_instrukcje(stmt.body, sciezka, lokalne, nazwy_upr, bledy, aliasy_agentow)
            continue
        if isinstance(stmt, ast.ClassDef):
            _skanuj_instrukcje(stmt.body, sciezka, dict(powiazania), nazwy_upr, bledy, aliasy_agentow)
            continue

        # Wywołania w wyrażeniach bieżącej instrukcji sprawdzamy przed zaktualizowaniem przypisań po lewej stronie.
        for n in _wywolania_bez_podblokow(stmt):
            rodzaj = _czy_wywolanie_agenta(n, sciezka, aliasy_agentow)
            if rodzaj:
                bledy.extend(_sprawdz_argumenty_agenta(sciezka, n, rodzaj, powiazania, nazwy_upr))

        if isinstance(stmt, ast.Assign):
            for cel in stmt.targets:
                _zaktualizuj_przypisanie(cel, stmt.value, powiazania, nazwy_upr)
        elif isinstance(stmt, ast.AnnAssign):
            _zaktualizuj_przypisanie(stmt.target, stmt.value, powiazania, nazwy_upr)
        elif isinstance(stmt, ast.AugAssign):
            _zaktualizuj_przypisanie(stmt.target, None, powiazania, nazwy_upr)
        elif isinstance(stmt, ast.Delete):
            for cel in stmt.targets:
                _zaktualizuj_przypisanie(cel, None, powiazania, nazwy_upr)

        # Podbloki sterujące dziedziczą powiązania (kopia per gałąź, żeby gałąź nie skaziła sąsiedniej).
        zmienione = set()
        for podblok in _podbloki(stmt):
            lokalne = dict(powiazania)
            _skanuj_instrukcje(podblok, sciezka, lokalne, nazwy_upr, bledy, aliasy_agentow)
            # Po wyjściu z bloku poprzednie pochodzenie musi nadal być możliwe do udowodnienia.
            zmienione.update(n for n, zrodlo in powiazania.items() if lokalne.get(n) != zrodlo)
        for nazwa in zmienione:
            powiazania.pop(nazwa)


def _wywolania_bez_podblokow(stmt: ast.stmt) -> list[ast.Call]:
    """Wywołania `ast.Call` w samej instrukcji, bez schodzenia w ciała podbloków ani definicje funkcji."""
    wynik: list[ast.Call] = []

    def odwiedz(wezel: ast.AST) -> None:
        if isinstance(wezel, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        if isinstance(wezel, ast.Call):
            wynik.append(wezel)
        for nazwa, wart in ast.iter_fields(wezel):
            if isinstance(wezel, ast.stmt) and nazwa in ("body", "orelse", "finalbody", "handlers"):
                continue
            if isinstance(wart, list):
                for el in wart:
                    if isinstance(el, ast.AST):
                        odwiedz(el)
            elif isinstance(wart, ast.AST):
                odwiedz(wart)

    odwiedz(stmt)
    return wynik


def _podbloki(stmt: ast.stmt) -> list[list[ast.stmt]]:
    bloki: list[list[ast.stmt]] = []
    for pole in ("body", "orelse", "finalbody"):
        v = getattr(stmt, pole, None)
        if isinstance(v, list) and v and all(isinstance(x, ast.stmt) for x in v):
            bloki.append(v)
    for h in getattr(stmt, "handlers", ()) or ():
        if h.body:
            bloki.append(h.body)
    return bloki


def _sprawdz_narzedzia_funkcyjne(sciezka: str, drzewo: ast.Module, nazwy_funk: set[str]) -> list[str]:
    """Sprawdza wywołania API z kluczem `'tools'` w słowniku żądania (np. DeepSeek): lista narzędzi musi pochodzić ze spisu."""
    if sciezka in PLIKI_BRAMY or sciezka == "vps/model_narzedzia.py":
        return []
    zrodla_funk: set[str] = set()
    for stmt in drzewo.body:
        if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call):
            if _nazwy_wywolania(stmt.value.func) in nazwy_funk:
                for t in stmt.targets:
                    if isinstance(t, ast.Name):
                        zrodla_funk.add(t.id)
    bledy: list[str] = []
    for n in ast.walk(drzewo):
        if isinstance(n, ast.Dict):
            klucze = {k.value for k in n.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
            if "tools" not in klucze or not ({"model", "messages"} & klucze):
                continue
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "tools":
                    ok = (isinstance(v, ast.Name) and v.id in zrodla_funk) or (
                        isinstance(v, ast.Call) and _nazwy_wywolania(v.func) in nazwy_funk
                    )
                    if not ok:
                        bledy.append(
                            f"{sciezka}:{n.lineno}: klucz `'tools'` nie pochodzi z `narzedzia_funkcyjne(...)` ze spisu"
                        )
    return bledy


def skanuj_zrodlo(sciezka: str, zrodlo: str) -> list[str]:
    """Zwraca listę naruszeń zasad narzędzi i uprawnień w jednym pliku Pythona."""
    bledy: list[str] = []
    for flaga in ZAKAZANE_FLAGI:
        if flaga in zrodlo:
            bledy.append(f"{sciezka}: zakazana flaga/tryb {flaga}")
    if sciezka in PLIKI_BRAMY:
        return bledy

    drzewo = ast.parse(zrodlo, sciezka)
    flagi = {"--tools", "--allowedTools", "--allowed-tools"}
    for wezel in ast.walk(drzewo):
        napisy = _napisy_w_liscie(wezel)
        polecenie = any(Path(s).name == "claude" for s in napisy) and bool({"-p", "--print"}.intersection(napisy))
        flaga = isinstance(wezel, ast.Constant) and isinstance(wezel.value, str) and wezel.value in flagi
        if polecenie or flaga:
            bledy.append(f"{sciezka}:{wezel.lineno}: polecenie lub flaga narzędzi Claude poza bramą")
    nazwy_upr, nazwy_funk = _importy_spisu(drzewo)
    aliasy_agentow = {
        a.asname for n in ast.walk(drzewo)
        if isinstance(n, ast.ImportFrom) and n.module in {"model", "vps.model"}
        for a in n.names if a.name == "uruchom_agenta" and a.asname
    }
    _skanuj_instrukcje(drzewo.body, sciezka, {}, nazwy_upr, bledy, aliasy_agentow)
    bledy.extend(_sprawdz_narzedzia_funkcyjne(sciezka, drzewo, nazwy_funk))
    return bledy


def pliki_rozwiazania() -> list[Path]:
    wynik: list[Path] = []
    for kat in KATALOGI_ROZWIAZANIA:
        wynik.extend(sorted((KORZEN / kat).rglob("*.py")))
    for p in sorted((KORZEN / "bin").rglob("*.py")):
        if p.is_symlink():
            continue
        rel = p.relative_to(KORZEN).as_posix()
        if rel not in SKRYPTY_POMIAROWE_BIN:
            wynik.append(p)
    return wynik


class TestArchitekturaNarzedzi(unittest.TestCase):
    def test_kod_rozwiazania_uzywa_jednego_spisu_i_nie_ma_golego_bash(self):
        bledy: list[str] = []
        for plik in pliki_rozwiazania():
            rel = plik.relative_to(KORZEN).as_posix()
            bledy.extend(skanuj_zrodlo(rel, plik.read_text(encoding="utf-8")))
        self.assertEqual(bledy, [], "Naruszenia architektury narzędzi:\n" + "\n".join(bledy))

    def test_brak_zakazanych_flag_w_calym_repo(self):
        trafienia: list[str] = []
        for kat in (*KATALOGI_ROZWIAZANIA, "bin"):
            for plik in sorted((KORZEN / kat).rglob("*.py")):
                if plik.is_symlink():
                    continue
                rel = plik.relative_to(KORZEN).as_posix()
                tekst = plik.read_text(encoding="utf-8", errors="ignore")
                for flaga in ZAKAZANE_FLAGI:
                    if flaga in tekst:
                        trafienia.append(f"{rel}: {flaga}")
        self.assertEqual(trafienia, [], f"Zakazane flagi/tryby w repo: {trafienia}")

    def test_kod_rozwiazania_nie_importuje_skryptow_pomiarowych(self):
        nazwy_pomiarowe = [Path(p).name for p in SKRYPTY_POMIAROWE_BIN] + ["zwiad-model-agy.py"]
        trafienia: list[str] = []
        for plik in pliki_rozwiazania():
            rel = plik.relative_to(KORZEN).as_posix()
            if rel == "bin/zwiad-model-agy.py":
                continue
            tekst = plik.read_text(encoding="utf-8", errors="ignore")
            for nazwa in nazwy_pomiarowe:
                if nazwa in tekst:
                    trafienia.append(f"{rel} odnosi się do {nazwa}")
        self.assertEqual(trafienia, [], "Kod rozwiązania nie może korzystać ze skryptów pomiarowych/agy:\n" + "\n".join(trafienia))

    def test_kazdy_wpis_spisu_przechodzi_walidacje_i_ma_zawezone_zgody(self):
        repo = KORZEN
        teczka = Path("/tmp/test-teczka")
        dane = Path("/tmp/test-dane")
        for nazwa in mn.SPIS:
            agent = "filtr-cv-filtr-jezyka" if nazwa == "filtr" else nazwa
            u = mn.uprawnienia(agent, repo, teczka, dane)
            self.assertEqual(mn.sprawdz(u.narzedzia, u.dozwolone), list(u.dozwolone))
            for z in u.dozwolone:
                self.assertIn("(", z, f"Agent {agent} ma niezwężoną zgodę {z!r}")
                if z.startswith("Bash("):
                    self.assertIn("python3", z, f"Agent {agent} ma Bash spoza skryptu Pythona: {z!r}")
                    self.assertNotIn("Bash(*)", z)
                    self.assertNotIn("Bash(:*)", z)
        # Agent DeepSeek również jest zarejestrowany w tym samym spisie.
        ds_narz = mn.narzedzia_funkcyjne("odsiew-zwiad-deepseek")
        self.assertEqual([t["function"]["name"] for t in ds_narz], ["web_crawl", "http_head"])

    def test_brama_odmawia_golego_bash_write_i_read(self):
        zle = [
            ("Bash", None),
            ("Bash", "Bash"),
            ("Bash", "Bash(*)"),
            ("Bash", "Bash(:*)"),
            ("Bash,Read,Write", ("Bash(python3 x.py:*)",)),
            ("Write", None),
            ("Edit", "Edit"),
            ("Read,Glob,Grep", None),
            ("Read", ("Read(//**)",)),
        ]
        for narz, dozw in zle:
            with self.subTest(narz=narz, dozw=dozw):
                with self.assertRaises(mn.NiedozwoloneNarzedzia):
                    mn.sprawdz(narz, dozw)
                with self.assertRaises(brama_vps.BladModelu):
                    brama_vps.uruchom_agenta("zadanie", narz, rodzaj="test", dozwolone=dozw)

    def test_skaner_oblewa_po_dodaniu_zlego_wywolania_i_obejscia_zmiennymi(self):
        zly_agent = 'def f(brama):\n    brama.agent("x", "zad", "Bash", "m", "/tmp", 10)\n'
        self.assertTrue(skanuj_zrodlo("automat/probny.py", zly_agent))

        bez_dozwolone = (
            "from automat.narzedzia_agentow import uprawnienia\n"
            'def f(brama):\n    n = uprawnienia("wysylka", "/r")\n    brama.agent("x", "zad", n.narzedzia, "m", "/tmp", 10)\n'
        )
        self.assertTrue(skanuj_zrodlo("automat/probny.py", bez_dozwolone))

        # Obejście: nieużywany import + zmienne spoza uprawnienia(...)
        obejscie_zmienne = (
            "from automat.narzedzia_agentow import uprawnienia\n"
            'NARZ = "Bash"\n'
            'DOZW = ("Bash",)\n'
            'def f(k):\n    k.brama.agent("x", "zad", NARZ, "m", k.kat, 10, dozwolone=DOZW)\n'
        )
        self.assertTrue(skanuj_zrodlo("automat/probny.py", obejscie_zmienne))

        # Obejście: nadpisanie zmiennej po wywołaniu uprawnienia(...)
        nadpisana = (
            "from automat.narzedzia_agentow import uprawnienia\n"
            "def f(k):\n"
            '    n = uprawnienia("research", k.repo, k.kat, k.dane)\n'
            "    n = obiekt_z_zewnatrz\n"
            '    k.brama.agent("research", "zad", n.narzedzia, "m", k.kat, 60, dozwolone=n.dozwolone)\n'
        )
        self.assertTrue(skanuj_zrodlo("automat/probny.py", nadpisana))

        warunkowa = nadpisana.replace(
            "    n = obiekt_z_zewnatrz", "    if warunek:\n        n = obiekt_z_zewnatrz"
        )
        self.assertTrue(skanuj_zrodlo("automat/probny.py", warunkowa))

        # Obejście: narzedzia ze spisu, ale dozwolone ręcznie złożone
        reczne_dozwolone = (
            "from automat.narzedzia_agentow import uprawnienia\n"
            "def f(k):\n"
            '    n = uprawnienia("research", k.repo, k.kat, k.dane)\n'
            '    k.brama.agent("research", "zad", n.narzedzia, "m", k.kat, 60, dozwolone=("Bash(*)",))\n'
        )
        self.assertTrue(skanuj_zrodlo("automat/probny.py", reczne_dozwolone))

        # Obejście: pomieszane dwa różne wywołania uprawnienia(...)
        mieszane = (
            "from automat.narzedzia_agentow import uprawnienia\n"
            "def f(k):\n"
            '    a = uprawnienia("research", k.repo, k.kat, k.dane)\n'
            '    b = uprawnienia("wysylka", k.repo, k.kat)\n'
            '    k.brama.agent("research", "zad", a.narzedzia, "m", k.kat, 60, dozwolone=b.dozwolone)\n'
        )
        self.assertTrue(skanuj_zrodlo("automat/probny.py", mieszane))

        # Obejście: ręczne narzędzia funkcyjne (tools) spoza spisu
        reczne_tools = 'def api():\n    return {"model": "ds", "tools": [{"type": "function"}]}\n'
        self.assertTrue(skanuj_zrodlo("bin/probny.py", reczne_tools))

        zly_odsiew = 'def f(brama_modelu):\n    brama_modelu.uruchom_agenta("p", "Bash", rodzaj="3b")\n'
        self.assertTrue(skanuj_zrodlo("odsiew/probny.py", zly_odsiew))

        zly_claude = (
            "import subprocess\n"
            'subprocess.run(["claude", "-p", "--allowedTools", "Bash"])\n'
        )
        self.assertTrue(skanuj_zrodlo("bin/probny.py", zly_claude))

        claude_w_zmiennej = (
            "from subprocess import run\n"
            'cmd = ["/usr/bin/claude", "-p"]\n'
            'cmd += ["--tools", "Bash"]\n'
            "run(cmd)\n"
        )
        self.assertTrue(skanuj_zrodlo("automat/probny.py", claude_w_zmiennej))

        brama_z_aliasem = 'def f(model):\n    model.agent("x", "zad", "Bash", "m", "/tmp", 10)\n'
        self.assertTrue(skanuj_zrodlo("automat/probny.py", brama_z_aliasem))

        importowana_brama = (
            "from model import uruchom_agenta as odczytaj\n"
            'odczytaj("zad", "Bash")\n'
        )
        self.assertTrue(skanuj_zrodlo("automat/probny.py", importowana_brama))

        zla_flaga = 'CMD = ["agy", "-p", "--dangerously-skip-permissions"]\n'
        self.assertTrue(skanuj_zrodlo("bin/probny.py", zla_flaga))

        zly_codex = 'CMD = ["codex", "exec", "-s", "danger-full-access"]\n'
        self.assertTrue(skanuj_zrodlo("vps/model_codex.py", zly_codex))

        poprawny = (
            "from automat.narzedzia_agentow import uprawnienia\n"
            "def f(k):\n"
            '    n = uprawnienia("research", k.repo, k.kat, k.dane)\n'
            '    k.brama.agent("research", "zad", n.narzedzia, "m", k.kat, 60, dozwolone=n.dozwolone)\n'
        )
        self.assertEqual(skanuj_zrodlo("automat/probny.py", poprawny), [])


if __name__ == "__main__":
    unittest.main()
