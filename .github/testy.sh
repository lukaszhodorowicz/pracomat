#!/usr/bin/env bash
# Polecenia testów projektu dla wspólnego procesu testy (z repozytorium procesy). Argument = część testów
# (proces puszcza części równolegle, gdy plik wołający poda `czesci`); bez argumentu albo „wszystko” = całość.
# Każdy zestaw idzie do końca, także gdy wcześniejszy padł; kod wyjścia ≠ 0, gdy padł którykolwiek.
set -euo pipefail
cd "$(dirname "$0")/.."

kod=0
zestaw() {
  local nazwa="$1"
  shift
  echo "=== $nazwa"
  if ! "$@"; then
    echo "=== $nazwa: PORAŻKA" >&2
    kod=1
  fi
}

luzne_testy() {
  # Luźny test to zwykły program (kod 1, gdy coś nie przeszło); pytest go nie zbiera.
  zestaw tests/test-model.py env PYTHONDONTWRITEBYTECODE=1 python3 tests/test-model.py
}

case "${1:-wszystko}" in
  wszystko)
    zestaw tests/automat python3 -m pytest tests/automat -q -p no:cacheprovider
    zestaw tests/czujka python3 -m pytest tests/czujka -q -p no:cacheprovider
    zestaw tests/potok python3 -m pytest tests/potok -q -p no:cacheprovider
    luzne_testy
    ;;
  czesc-[1-6])
    zestaw "$1" python3 .github/podziel-testy.py "${1#czesc-}"
    if [[ "$1" == czesc-1 ]]; then
      luzne_testy
    fi
    ;;
  *) echo "Nieznana część testów: $1" >&2; exit 2 ;;
esac
exit "$kod"
