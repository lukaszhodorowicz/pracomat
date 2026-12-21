#!/usr/bin/env python3
"""Audyt wspólnego formatu ofert w żywej bazie SQLite (tylko odczyt): podane i zgubione pola według źródła i pola.

Zgubione pole używane przez włączone kryterium z Profilu daje ostrzeżenie (kod wyjścia 3).
Przykład: bin/audyt-formatu-ofert.py --config config/automat.toml --od 2026-12-14
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from odsiew.audyt_formatu import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
