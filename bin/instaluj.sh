#!/usr/bin/env bash
# cv-match: instalacja i aktualizacja jednym poleceniem (macOS arm64 i x64, Linux x64 i arm64).
#
#   curl -fsSL https://github.com/lu'kaszho'dorowicz/cv-match-wydania/releases/latest/download/instaluj.sh | bash
#
# Skrypt nie wymaga Gita, Homebrew ani Pythona w systemie: pobiera własnego Pythona 3.12 przez uv, najnowsze wydanie
# programu (ze sprawdzeniem sumy SHA-256), zakłada środowisko, uruchamia `automat.instaluj`, instaluje model lokalny,
# rejestruje panel jako usługę użytkownika i otwiera kreator. Ponowne uruchomienie to aktualizacja: ustawienia i dane
# zostają. Opcje: --bez-przegladarki, --bez-modelu, --port N, --aktualizacja.
# Zmienne: CV_MATCH_WYDANIE (adres albo katalog z plikami wydania), CV_MATCH_KATALOG (inny katalog instalacji).
# Zgodny z bash 3.2 (macOS). Całość działa w funkcjach wołanych z ostatniej linii: urwane pobranie niczego nie uruchomi.
set -euo pipefail

REPO_WYDAN="lu""kaszho""dorowicz/cv-match-wydania"
ARCHIWUM="cv-match.tar.gz"
PYTHON_WERSJA="3.12"
UV_INSTALATOR="${CV_MATCH_UV_INSTALATOR:-https://github.com/astral-sh/uv/releases/latest/download/uv-installer.sh}"
ETYKIETA_PANELU="pl.cv-match.panel"
JEDNOSTKA_PANELU="cv-match-panel.service"
ETYKIETA_MODELU="pl.cv-match.model"
JEDNOSTKA_MODELU="cv-match-model.service"
LIMIT_PANELU_S=30

info() { printf '%s\n' "$*"; }
uwaga() { printf 'UWAGA: %s\n' "$*" >&2; }
blad() { printf 'BŁĄD: %s\n' "$*" >&2; exit 1; }

ustal_system() {
  SYSTEM=$(uname -s)
  case "$(uname -m)" in
    arm64 | aarch64) PROCESOR=arm64 ;;
    x86_64 | amd64) PROCESOR=x64 ;;
    *) blad "cv-match działa na procesorach arm64 i x64; ten komputer zgłasza $(uname -m)." ;;
  esac
  case "$SYSTEM" in
    Darwin) KAT="$HOME/Library/Application Support/cv-match"; USLUGA="$HOME/Library/LaunchAgents/$ETYKIETA_PANELU.plist" ;;
    Linux) KAT="${XDG_DATA_HOME:-$HOME/.local/share}/cv-match"; USLUGA="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$JEDNOSTKA_PANELU" ;;
    *) blad "cv-match instaluje się na macOS i Linuksie; ten system to $SYSTEM." ;;
  esac
  KAT="${CV_MATCH_KATALOG:-$KAT}"
  PROGRAM="$KAT/program"
  PY="$KAT/venv/bin/python"
  UV="$KAT/uv/uv"
  CONFIG="$KAT/config"
  STAN="$HOME/.local/state/cv-automat"
  POLECENIE="$HOME/.local/bin/cv-match"
}

adres_wydania() {
  local a="${CV_MATCH_WYDANIE:-https://github.com/$REPO_WYDAN/releases/latest/download}"
  case "$a" in
    http://* | https://* | file://*) ;;
    *) a="file://$(cd "$a" 2>/dev/null && pwd -P)" || blad "Katalog wydania nie istnieje: ${CV_MATCH_WYDANIE:-}" ;;
  esac
  printf '%s' "${a%/}"
}

pobierz() { # pobierz ADRES PLIK
  curl -fsSL --retry 3 -o "$2" "$1" || blad "Nie udało się pobrać $1. Sprawdź połączenie z internetem i uruchom polecenie jeszcze raz."
}

suma_pliku() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'; else shasum -a 256 "$1" | awk '{print $1}'; fi
}

pobierz_wydanie() {
  local baza oczekiwana rzeczywista
  baza=$(adres_wydania)
  info "Pobieram wydanie cv-match: $baza"
  pobierz "$baza/$ARCHIWUM.sha256" "$TMP/$ARCHIWUM.sha256"
  pobierz "$baza/$ARCHIWUM" "$TMP/$ARCHIWUM"
  oczekiwana=$(awk 'NR==1 {print $1}' "$TMP/$ARCHIWUM.sha256")
  rzeczywista=$(suma_pliku "$TMP/$ARCHIWUM")
  if [ "${#oczekiwana}" -ne 64 ] || [ "$oczekiwana" != "$rzeczywista" ]; then
    blad "Suma SHA-256 pobranego wydania nie zgadza się z opublikowaną (jest ${rzeczywista:-brak}, miało być ${oczekiwana:-brak}). Niczego nie zmieniłem. Uruchom polecenie jeszcze raz."
  fi
  info "Suma SHA-256 wydania zgodna."
}

zainstaluj_pythona() {
  export UV_PYTHON_INSTALL_DIR="$KAT/python" UV_CACHE_DIR="$KAT/uv/pamiec" UV_NO_CONFIG=1 UV_PYTHON_PREFERENCE=only-managed
  if [ ! -x "$UV" ]; then
    info "Instaluję uv (własny Python programu, bez Homebrew i bez Pythona systemowego)."
    pobierz "$UV_INSTALATOR" "$TMP/uv-instalator.sh"
    env UV_UNMANAGED_INSTALL="$KAT/uv" INSTALLER_NO_MODIFY_PATH=1 sh "$TMP/uv-instalator.sh" >"$TMP/uv.log" 2>&1 || { cat "$TMP/uv.log" >&2; blad "Instalacja uv nie powiodła się."; }
    [ -x "$UV" ] || blad "Instalator uv nie zostawił programu w $KAT/uv."
  fi
  info "Instaluję Pythona $PYTHON_WERSJA."
  # --no-bin: Python zostaje w katalogu programu, nic nie trafia do ~/.local/bin
  "$UV" python install --no-bin "$PYTHON_WERSJA" || blad "Nie udało się pobrać Pythona $PYTHON_WERSJA."
}

rozpakuj_program() {
  local nowy="$KAT/program.nowy"
  rm -rf "$nowy" "$KAT/program.stary"
  mkdir -p "$nowy" "$CONFIG"
  tar -xzf "$TMP/$ARCHIWUM" -C "$nowy" --strip-components 1 || blad "Nie udało się rozpakować wydania."
  [ -f "$nowy/automat/instaluj.py" ] && [ -d "$nowy/config/przyklad" ] || blad "Pobrane wydanie jest niepełne."
  # Ustawienia leżą poza programem i przeżywają aktualizację; program widzi je pod swoim zwykłym adresem config/.
  rm -rf "$CONFIG/przyklad"
  mv "$nowy/config/przyklad" "$CONFIG/przyklad"
  rmdir "$nowy/config"
  ln -s ../config "$nowy/config"
  zatrzymaj_panel
  if [ -d "$PROGRAM" ]; then mv "$PROGRAM" "$KAT/program.stary"; fi
  mv "$nowy" "$PROGRAM"
  rm -rf "$KAT/program.stary"
  info "Program w wersji $(cat "$PROGRAM/WERSJA" 2>/dev/null || echo nieznanej): $PROGRAM"
}

zaloz_srodowisko() {
  if ! "$PY" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' >/dev/null 2>&1; then
    rm -rf "$KAT/venv"
    "$UV" venv --seed --python "$PYTHON_WERSJA" "$KAT/venv" || blad "Nie udało się założyć środowiska Pythona."
  fi
  info "Instaluję biblioteki (bez pęku kluczy i bez pytań)."
  PIP_NO_INPUT=1 PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring "$PY" -m pip install --no-input --keyring-provider disabled \
    --disable-pip-version-check -q -r "$PROGRAM/requirements.txt" || blad "Instalacja bibliotek nie powiodła się."
}

znajdz_chrome() {
  local p korzen="${CV_MATCH_KORZEN_SYSTEMU:-}"
  for p in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" "/Applications/Chromium.app/Contents/MacOS/Chromium" \
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser" "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" \
    /usr/bin/google-chrome-stable /usr/bin/chromium; do
    if [ -x "$korzen$p" ]; then printf '%s' "$p"; return 0; fi
  done
  return 1
}

sprawdz_chrome() {
  local chrome
  if chrome=$(znajdz_chrome); then
    info "Chrome do zamiany CV na PDF: $chrome"
  elif [ "$SYSTEM" = Darwin ]; then
    uwaga "Nie znalazłem Chrome. Bez niego działa wszystko oprócz zamiany CV na PDF. Pobierz Chrome z https://www.google.com/chrome/ i przeciągnij go do Programów; cv-match znajdzie go sam."
  else
    uwaga "Nie znalazłem Chrome ani Chromium. Bez niego działa wszystko oprócz zamiany CV na PDF. Zainstaluj Chrome z https://www.google.com/chrome/ (pakiet google-chrome-stable) albo Chromium tak, żeby był pod /usr/bin/chromium; cv-match znajdzie go sam."
  fi
}

zaloz_konfiguracje() {
  local wynik
  if [ -n "${PORT:-}" ]; then
    wynik=$(cd "$PROGRAM" && "$PY" -m automat.instaluj --katalog-config "$CONFIG" --bez-serwera --port "$PORT") || blad "Zakładanie konfiguracji nie powiodło się."
  else
    wynik=$(cd "$PROGRAM" && "$PY" -m automat.instaluj --katalog-config "$CONFIG" --bez-serwera) || blad "Zakładanie konfiguracji nie powiodło się."
  fi
  printf '%s\n' "$wynik"
  ADRES=$(printf '%s\n' "$wynik" | grep -o 'http://127\.0\.0\.1:[^ ]*' | tail -n 1 || true)
  [ -n "$ADRES" ] || blad "Instalator nie podał adresu kreatora."
}

xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

zapisz_plist() {
  cat >"$USLUGA" <<KONIEC
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$ETYKIETA_PANELU</string>
  <key>ProgramArguments</key>
  <array>
    <string>$(xml "$PY")</string>
    <string>-m</string>
    <string>automat.uruchom</string>
    <string>serwuj</string>
    <string>--config</string>
    <string>$(xml "$CONFIG/automat.toml")</string>
  </array>
  <key>WorkingDirectory</key><string>$(xml "$PROGRAM")</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$(xml "$HOME/.local/bin"):/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$(xml "$KAT/panel.log")</string>
  <key>StandardErrorPath</key><string>$(xml "$KAT/panel.log")</string>
</dict>
</plist>
KONIEC
}

zapisz_jednostke() {
  cat >"$USLUGA" <<KONIEC
[Unit]
Description=cv-match: panel
After=network-online.target

[Service]
WorkingDirectory=$PROGRAM
Environment="PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
ExecStart="$PY" -m automat.uruchom serwuj --config "$CONFIG/automat.toml"
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
KONIEC
}

systemd_uzytkownika() { XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" systemctl --user "$@"; }

zarejestruj_usluge() { # 0 = panel wstaje sam po restarcie komputera
  local cel proba
  mkdir -p "$(dirname "$USLUGA")" || return 1
  if [ "$SYSTEM" = Darwin ]; then
    command -v launchctl >/dev/null 2>&1 || return 1
    zapisz_plist
    cel="gui/$(id -u)"
    launchctl bootout "$cel/$ETYKIETA_PANELU" >/dev/null 2>&1 || true
    for proba in 1 2 3 4 5; do
      if launchctl bootstrap "$cel" "$USLUGA" >/dev/null 2>&1; then return 0; fi
      sleep 1 # poprzednia usługa wyładowuje się chwilę
    done
    return 1
  fi
  command -v systemctl >/dev/null 2>&1 || return 1
  zapisz_jednostke
  loginctl enable-linger "$(id -un)" >/dev/null 2>&1 || true
  systemd_uzytkownika daemon-reload >/dev/null 2>&1 && systemd_uzytkownika enable "$JEDNOSTKA_PANELU" >/dev/null 2>&1 \
    && systemd_uzytkownika restart "$JEDNOSTKA_PANELU" >/dev/null 2>&1
}

zatrzymaj_panel() {
  if [ "$SYSTEM" = Darwin ]; then
    launchctl bootout "gui/$(id -u)/$ETYKIETA_PANELU" >/dev/null 2>&1 || true
  elif command -v systemctl >/dev/null 2>&1; then
    systemd_uzytkownika stop "$JEDNOSTKA_PANELU" >/dev/null 2>&1 || true
  fi
  # panel uruchomiony bez usługi (np. system bez sesji systemd użytkownika)
  pkill -f "automat.uruchom serwuj --config $CONFIG/automat.toml" >/dev/null 2>&1 || true
}

panel_odpowiada() { curl -fsS -o /dev/null --max-time 2 "$ADRES" >/dev/null 2>&1; }

uruchom_panel() { # uruchom_panel [opcje automat.instaluj]: usługa, a gdy się nie da, panel w tle; potem model lokalny
  local i
  if zarejestruj_usluge; then
    info "Panel zarejestrowany jako usługa użytkownika: wstaje sam po restarcie komputera."
    for i in $(seq 1 "$LIMIT_PANELU_S"); do
      if panel_odpowiada; then break; fi
      sleep 1
    done
  else
    rm -f "$USLUGA"
    uwaga "Nie udało się zarejestrować usługi użytkownika, więc panel uruchamiam bez niej. Po restarcie komputera uruchom go poleceniem: cv-match uruchom"
  fi
  # Gdy panel już odpowiada, to polecenie tylko zaczyna instalację modelu lokalnego w tle; inaczej uruchamia też panel.
  (cd "$PROGRAM" && "$PY" -m automat.instaluj --katalog-config "$CONFIG" --bez-przegladarki ${1+"$@"}) || blad "Panel cv-match nie wystartował. Log: $STAN/strona.log"
}

otworz_kreator() {
  if [ "$SYSTEM" = Darwin ]; then
    open "$ADRES" >/dev/null 2>&1 || true
  elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open >/dev/null 2>&1; then
    (xdg-open "$ADRES" >/dev/null 2>&1 &) || true
  fi
}

podlacz_polecenie() {
  mkdir -p "$(dirname "$POLECENIE")"
  ln -sf "$PROGRAM/bin/cv-match" "$POLECENIE"
  case ":$PATH:" in
    *":$(dirname "$POLECENIE"):"*) info "Polecenia: cv-match zaktualizuj, cv-match odinstaluj" ;;
    *) info "Polecenia: $POLECENIE zaktualizuj, $POLECENIE odinstaluj" ;;
  esac
}

main() {
  local przegladarka=1 model=1 aktualizacja=0
  PORT=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --bez-przegladarki) przegladarka=0 ;;
      --bez-modelu) model=0 ;;
      --aktualizacja) aktualizacja=1; przegladarka=0 ;;
      --port) shift; PORT="${1:-}"; [ -n "$PORT" ] || blad "Opcja --port wymaga numeru." ;;
      *) blad "Nieznana opcja: $1 (znane: --bez-przegladarki, --bez-modelu, --port N, --aktualizacja)" ;;
    esac
    shift
  done
  ustal_system
  command -v curl >/dev/null 2>&1 || blad "Potrzebny jest program curl."
  command -v tar >/dev/null 2>&1 || blad "Potrzebny jest program tar."
  info "cv-match: system $SYSTEM $PROCESOR, katalog $KAT"
  TMP="${CV_MATCH_TMP:-}"
  if [ -z "$TMP" ]; then TMP=$(mktemp -d "${TMPDIR:-/tmp}/cv-match.XXXXXX"); fi
  trap 'rm -rf "$TMP"' EXIT
  mkdir -p "$KAT"
  pobierz_wydanie
  zainstaluj_pythona
  rozpakuj_program
  zaloz_srodowisko
  sprawdz_chrome
  zaloz_konfiguracje
  if [ "$model" = 1 ]; then uruchom_panel; else uruchom_panel --bez-modelu; fi
  podlacz_polecenie
  if [ "$aktualizacja" = 1 ]; then
    info "Aktualizacja zakończona. Ustawienia i dane zostały bez zmian. Panel: $ADRES"
  else
    info "Gotowe. Kreator cv-match: $ADRES"
    if [ "$przegladarka" = 1 ]; then otworz_kreator; fi
  fi
}

if [ "${CV_MATCH_TYLKO_FUNKCJE:-}" != 1 ]; then
  main ${1+"$@"}
fi
