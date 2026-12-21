#!/usr/bin/env bash
# Pobiera przypiętą wersję modelu i publikuje plik dopiero po weryfikacji. Działa na Linuksie i na Macu
# (bez opcji GNU). Pełną instalację z usługą robi `python3 -m automat.model_lokalny zainstaluj`.
set -euo pipefail

if (( $# != 1 )); then
    echo "Użycie: $0 KATALOG_MODELU" >&2
    exit 2
fi

nazwa=NuExtract3-Q6_K.gguf
suma=cdd65907b7702d10626a269c009c2b778186608b641f6af87e1bcecee00c5baf
url="https://huggingface.co/numind/NuExtract3-GGUF/resolve/main/$nazwa"
mkdir -p -- "$1"
cd -- "$1"

suma_pliku() {
    # Linux ma sha256sum, macOS shasum; oba wypisują sumę jako pierwsze słowo.
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum -- "$1"
    else
        shasum -a 256 -- "$1"
    fi | cut -d ' ' -f 1
}

sprawdz() {
    [[ "$(suma_pliku "$1")" == "$suma" ]]
}

if [[ -d "$nazwa" ]]; then
    echo "Pod nazwą $nazwa jest katalog, a ma tam trafić plik modelu" >&2
    exit 1
fi

if [[ -f "$nazwa" ]] && sprawdz "$nazwa"; then
    echo "$nazwa jest już pobrany i zweryfikowany"
    exit 0
fi

tymczasowy=$(mktemp "./.$nazwa.XXXXXXXX")
trap 'rm -f -- "$tymczasowy"' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
curl --fail --location --silent --show-error --retry 3 --output "$tymczasowy" "$url"
if ! sprawdz "$tymczasowy"; then
    echo "Błędna suma SHA-256 pobranego modelu $nazwa" >&2
    exit 1
fi
mv -f -- "$tymczasowy" "$nazwa"
echo "Pobrano i zweryfikowano $nazwa"
