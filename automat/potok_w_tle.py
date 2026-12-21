"""Start potoku w tle po kliknięciu w panelu: pisanie CV rusza od razu, bez czekania na cykl."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

KORZEN = Path(__file__).resolve().parents[1]
CZEKAJ_S = 3600  # tyle potok czeka na zwolnienie blokady, gdy trwa inny bieg
LOG = "potok-klik.log"


def uruchom(kon, tab: int, wiersz: int, popen=subprocess.Popen) -> bool:
    """Uruchamia `potok --oferta tab/wiersz` odłączony od panelu; True po starcie, False przy błędzie systemu."""
    polecenie = [sys.executable, "-m", "automat.uruchom", "potok", "--config", str(kon.plik),
                 "--oferta", f"{tab}/{wiersz}", "--czekaj", str(CZEKAJ_S)]
    if sys.platform == "win32":
        odlacz = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
    else:
        odlacz = {"start_new_session": True}
    try:
        log_plik = Path(kon["sciezki.stan_db"]).expanduser().parent / LOG
        with open(log_plik, "ab") as log:
            popen(polecenie, cwd=str(KORZEN), stdin=subprocess.DEVNULL, stdout=log, stderr=log, **odlacz)
    except OSError as e:
        print(f"potok_w_tle: nie mogę uruchomić potoku dla {tab}/{wiersz}: {e}", file=sys.stderr)
        return False
    return True
