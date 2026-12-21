"""Atrapa `claude setup-token` do testów logowania: terminal w pamięci i mały program do pseudoterminala.

`AtrapaTerminala` odtwarza wydruk prawdziwego programu (sekwencje sterujące, odnośnik OSC 8, znak zachęty) bez
uruchamiania czegokolwiek. `PROGRAM` to ten sam scenariusz jako skrypt Pythona dla jedynego testu pseudoterminala.
"""

LINK = "https://claude.ai/oauth/authorize?code=true&client_id=atrapa-0001&state=stanTestowy123"
KOD = "kodTestowy-0001#stanTestowy123"
TOKEN = "sk-ant-oat01-" + "AtrapaTokenuTestowego" * 3
POWITANIE = (
    "\x1b7\x1b8Welcome\x1b[9Gto\x1b[12GClaude\x1b[19GCode\r\r\n"
    "\x1b]11;?\x07\x1b[c\x1b[2GBrowser\x1b[10Gdidn't\x1b[17Gopen?\x1b[23GUse\x1b[27Gthe\x1b[31GURL\x1b[35Gbelow\r\r\n\r\r\n"
    f"\x1b]8;id=abc123;{LINK}\x07{LINK}\x1b]8;;\x07\r\r\n\r\r\n"
    "\x1b[2GPaste\x1b[8Gcode\x1b[13Ghere\x1b[18Gif\x1b[21Gprompted\r\r\n\x1b[2G>\r\r\n"
)
SUKCES = f"\r\n\x1b[32m✓\x1b[39m Long-lived authentication token created successfully!\r\n\r\nYour OAuth token (valid for 1 year):\r\n\r\n{TOKEN}\r\n\r\n"
ODMOWA = "\r\n\x1b[31mOAuth error: Invalid code. Please make sure the full code was copied\x1b[39m\r\n"


class AtrapaTerminala:
    """Terminal z wydrukiem `claude setup-token`: po dobrym kodzie wypisuje token, po złym odmowę i kończy."""

    def __init__(self, polecenie=None, env=None, *, powitanie: str = POWITANIE, porcja: int = 37):
        self.polecenie, self.env = polecenie, env
        self.wpisane, self.zakonczony = [], False
        self._kolejka = [powitanie[i : i + porcja] for i in range(0, len(powitanie), porcja)]  # wydruk przychodzi w kawałkach
        self._koniec = False

    def czytaj(self, limit_s: float):
        if self._kolejka:
            return self._kolejka.pop(0)
        return None if self._koniec else ""

    def pisz(self, tekst: str) -> None:
        self.wpisane.append(tekst)
        if tekst.rstrip("\r") == KOD:
            self._kolejka.append(SUKCES)
        else:
            self._kolejka.append(ODMOWA)
        self._koniec = True

    def zakoncz(self) -> None:
        self.zakonczony = True


PROGRAM = f'''#!/usr/bin/env python3
import sys
if sys.argv[1:] != ["setup-token"] or not sys.stdin.isatty():
    sys.exit(3)
sys.stdout.write({POWITANIE!r})
sys.stdout.flush()
kod = input()
sys.stdout.write({SUKCES!r} if kod == {KOD!r} else {ODMOWA!r})
sys.stdout.flush()
'''
