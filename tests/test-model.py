#!/usr/bin/env python3
"""Test bramy modelu (vps/model.py).

Zamiast prawdziwego `claude` używa atrapy (skrypt zapisany w katalogu tymczasowym, wskazany
przez CLAUDE_BIN), więc działa bez sieci, bez kosztów i bez serwera. Sprawdza ustawienia z sekcji
`model` odsiew.json, flagi wywołania obu funkcji publicznych, zliczanie zużycia (tokeny,
total_cost_usd), odrzucanie komunikatów błędu CLI oraz błąd przy nieznanym dostawcy.

Użycie: PYTHONDONTWRITEBYTECODE=1 python3 tests/test-model.py
Wyjście: 0 = wszystko przeszło, 1 = są błędy.
"""

import atexit
import json
import os
import stat
import sys
import tempfile

KORZEN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VPS = os.path.join(KORZEN, "vps")
sys.path.insert(0, VPS)

_TMP_DIR = tempfile.TemporaryDirectory()
atexit.register(_TMP_DIR.cleanup)
TMP = _TMP_DIR.name
ARGV_PLIK = os.path.join(TMP, "argv.json")
CALLS_PLIK = os.path.join(TMP, "calls.txt")
ATRAPA = os.path.join(TMP, "claude-atrapa")
with open(ATRAPA, "w") as f:
    f.write(f"""#!/usr/bin/env python3
import json, os, sys
tryb = os.environ.get('ATRAPA_TRYB', 'ok')
wej = sys.stdin.read()
flaga = '--system-prompt-file' if '--system-prompt-file' in sys.argv else '--append-system-prompt-file'
sf = sys.argv[sys.argv.index(flaga) + 1] if flaga in sys.argv else ''
polityka = {{}}
if '--mcp-config' in sys.argv:
    serwer = json.loads(sys.argv[sys.argv.index('--mcp-config') + 1])['mcpServers']['cv_match_narzedzia']
    polityka = json.load(open(serwer['args'][1]))
json.dump({{'argv': sys.argv[1:], 'stdin': wej, 'system': open(sf).read() if sf else '', 'cwd': os.getcwd(),
           'polityka': polityka}}, open({ARGV_PLIK!r}, 'w'))
open({CALLS_PLIK!r}, 'a').write('x\\n')
u = {{'input_tokens': 10, 'cache_read_input_tokens': 200, 'cache_creation_input_tokens': 30, 'output_tokens': 7}}
if tryb == 'ok':
    print(json.dumps({{'result': '{{"wyniki": [{{"id": 1, "verdict": "KANDYDAT"}}]}}', 'is_error': False,
                      'usage': u, 'total_cost_usd': 0.25}}))
elif tryb == 'blad':
    print(json.dumps({{'result': 'API Error: overloaded', 'is_error': True, 'subtype': 'error', 'usage': u}}))
    sys.exit(1)
elif tryb == 'hook':
    print(json.dumps({{'result': 'UserPromptSubmit hook error: operation blocked by hook', 'is_error': False, 'usage': u}}))
else:
    print('to nie jest JSON')
""")
os.chmod(ATRAPA, os.stat(ATRAPA).st_mode | stat.S_IEXEC)
os.environ["CLAUDE_BIN"] = ATRAPA

import model as mc  # noqa: E402

bledy = []


def sprawdz(nazwa, got, exp):
    if got != exp:
        bledy.append(f"{nazwa}: dostałem {got!r}, oczekiwane {exp!r}")
    else:
        print(f"OK  {nazwa}")


def liczba_wywolan():
    try:
        return len(open(CALLS_PLIK).read().split())
    except OSError:
        return 0


def zeruj_wywolania():
    open(CALLS_PLIK, "w").close()


def wywolanie():
    return json.load(open(ARGV_PLIK))


# 1. udane wywołanie: tekst, flagi, prompt systemowy z sufiksem JSON, treść przez stdin
os.environ["ATRAPA_TRYB"] = "ok"
t = mc.zapytaj_model("SYSTEM-X", "UZYTKOWNIK-Y", prob=1, rodzaj="triaz")
sprawdz("zwraca result", json.loads(t)["wyniki"][0]["verdict"], "KANDYDAT")
w = wywolanie()
a = w["argv"]
sprawdz("model domyślny", a[a.index("--model") + 1], "claude-sonnet-5-5")
sprawdz("wysiłek", a[a.index("--effort") + 1], "medium")
sprawdz("format json", a[a.index("--output-format") + 1], "json")
sprawdz('bez narzędzi (--tools "")', a[a.index("--tools") + 1], "")
sprawdz("system zastępuje domyślny", "--system-prompt-file" in a, True)
sprawdz("--safe-mode", "--safe-mode" in a, True)
sprawdz("bez hooków i konektorów", json.loads(a[a.index("--settings") + 1]),
        {"disableAllHooks": True, "disableClaudeAiConnectors": True})
sprawdz("treść użytkownika na stdin", w["stdin"], mc._WSTEP_CLI + "\n\nUZYTKOWNIK-Y")
sprawdz("system z sufiksem JSON", w["system"], "SYSTEM-X" + mc.SUFIKS_JSON)

# 2. zużycie liczone z odpowiedzi
u = mc.UZYCIE
sprawdz("wywołania", u["wywolania"], 1)
sprawdz(
    "tokeny wej.", (u["we"], u["we_cache_odczyt"], u["we_cache_zapis"]), (10, 200, 30)
)
sprawdz("tokeny wyj.", u["wy"], 7)
sprawdz("koszt USD", round(u["usd"], 2), 0.25)
sprawdz("podział na rodzaje", mc.RODZAJE["triaz"]["wywolania"], 1)
p = mc.pola_kosztow()
sprawdz(
    "pola z przedrostkiem claude_ (i model_dostawca)",
    all(k.startswith("claude_") or k == "model_dostawca" for k in p),
    True,
)
sprawdz("model_dostawca", p["model_dostawca"], "claude-cli")
sprawdz("pole claude_usd", p["claude_usd"], 0.25)

# 1b. wywołujący może podać inny model i wysiłek (np. Opus 5.5)
mc.zapytaj_model("S", "U", model="claude-opus-5-5", wysilek="high", prob=1, rodzaj="triaz")
a = wywolanie()["argv"]
sprawdz("model podany przez wołającego", a[a.index("--model") + 1], "claude-opus-5-5")
sprawdz("wysiłek podany przez wołającego", a[a.index("--effort") + 1], "high")
sprawdz("ustawienia domyślne", mc.USTAWIENIA, mc.DOMYSLNE)
sprawdz("domyślny prosty", mc.DOMYSLNE["prosty"], "claude-sonnet-5-5")

# 1c. ustawienia z sekcji `model` odsiew.json: osobny model dla pytań i dla agenta
mc.skonfiguruj({"dostawca": "claude-cli", "prosty": "model-p", "agent": "model-a", "wysilek": "low"})
mc.zapytaj_model("S", "U", prob=1)
pytanie = wywolanie()
a = pytanie["argv"]
sprawdz("prosty z ustawień", (a[a.index("--model") + 1], a[a.index("--effort") + 1]), ("model-p", "low"))
mc.uruchom_agenta("zad", "Bash", katalog=TMP, dozwolone="Bash(python3 x.py:*)")
w = wywolanie()
a = w["argv"]
sprawdz("agent z ustawień", a[a.index("--model") + 1], "model-a")
sprawdz("agent: katalog oferty w polityce", w["polityka"]["katalog"], os.path.realpath(TMP))
sprawdz("agent: izolowany katalog procesu", w["cwd"] != os.path.realpath(TMP), True)
sprawdz("agent: stały katalog procesu między krokami", w["cwd"], pytanie["cwd"])
sprawdz("agent: treść zadania na stdin", w["stdin"].startswith(mc._WSTEP_CLI + "\n\nzad\n"), True)
mc.skonfiguruj({"prosty": "a", "agent": "b"})
pk = mc.pola_kosztow()
sprawdz("koszty: model prosty i model agenta osobno", (pk["claude_model"], pk["claude_model_agent"]), ("a/medium", "b/medium"))
mc.skonfiguruj({"limit_agentow_3b": "2"})
sprawdz("limit agentów 3b z ustawień", mc.USTAWIENIA["limit_agentow_3b"], 2)
try:
    mc.skonfiguruj({"limit_agentow_3b": "dużo"})
    sprawdz("zły limit → SystemExit", "brak wyjątku", "SystemExit")
except SystemExit:
    sprawdz("zły limit → SystemExit", "SystemExit", "SystemExit")
mc.skonfiguruj(None)
sprawdz("brak sekcji = domyślne", mc.USTAWIENIA, mc.DOMYSLNE)
sprawdz("domyślny limit agentów 3b", mc.USTAWIENIA["limit_agentow_3b"], 5)
try:
    mc.skonfiguruj({"dostawca": "inny-dostawca"})
    sprawdz("nieznany dostawca → SystemExit", "brak wyjątku", "SystemExit")
except SystemExit as e:
    sprawdz("nieznany dostawca → SystemExit z listą", "claude-cli" in str(e) and "inny-dostawca" in str(e), True)
sprawdz("po błędzie ustawienia bez zmian", mc.USTAWIENIA, mc.DOMYSLNE)

# 3. błąd CLI, komunikat hooka i nie-JSON to BladModelu (nie wynik), także dla agenta
for tryb in ("blad", "hook", "smiec"):
    os.environ["ATRAPA_TRYB"] = tryb
    for nazwa, wywolaj in (
        ("zapytaj_model", lambda: mc.zapytaj_model("s", "u", prob=1)),
        ("uruchom_agenta", lambda: mc.uruchom_agenta("p", rodzaj="zwiad")),
    ):
        try:
            wywolaj()
            sprawdz(f"{nazwa}, tryb {tryb} → BladModelu", "brak wyjątku", "BladModelu")
        except mc.BladModelu:
            sprawdz(f"{nazwa}, tryb {tryb} → BladModelu", "BladModelu", "BladModelu")
sprawdz("BladModelu jest RuntimeError", issubclass(mc.BladModelu, RuntimeError), True)
sprawdz("błędy zliczone", mc.UZYCIE["bledy"] >= 6, True)

# 4. Agent dostaje tylko pośrednika MCP. Goły Bash to BladModelu.
os.environ["ATRAPA_TRYB"] = "ok"
try:
    mc.uruchom_agenta("p", "Bash", rodzaj="zwiad")
    sprawdz("agent: goły Bash bez wzorca → BladModelu", "brak wyjątku", "BladModelu")
except mc.BladModelu:
    sprawdz("agent: goły Bash bez wzorca → BladModelu", "BladModelu", "BladModelu")
mc.uruchom_agenta("p", "Bash", rodzaj="zwiad", dozwolone="Bash(python3 x.py:*)")
a = wywolanie()["argv"]
sprawdz("agent: bez wbudowanych narzędzi", a[a.index("--tools") + 1], "")
sprawdz("agent: zgoda MCP", a[a.index("--allowedTools") + 1], "mcp__cv_match_narzedzia__bash")
sprawdz("agent: ścisła konfiguracja MCP", "--strict-mcp-config" in a, True)
sprawdz("agent: model z ustawień `agent`", a[a.index("--model") + 1], "claude-sonnet-5-5")

if bledy:
    print("\nBŁĘDY:")
    for b in bledy:
        print(" -", b)
    sys.exit(1)
print("\nWSZYSTKO PRZESZŁO")
