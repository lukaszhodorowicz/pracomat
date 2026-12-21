#!/usr/bin/env bash
# Uruchamia jedno wystąpienie llama-server i zgłasza gotowość po odpowiedzi /health.
# Działa pod systemd (Linux) i launchd (macOS, bash 3.2). MODEL_POL_GPU_WARSTWY (opcjonalne) przenosi
# tyle warstw modelu na kartę, np. przez Metal na Macu; bez tej zmiennej liczy sam procesor.
set -euo pipefail

: "${MODEL_POL_PROGRAM:?Podaj ścieżkę do llama-server}"
: "${MODEL_POL_PLIK:?Podaj ścieżkę do pliku GGUF}"
: "${MODEL_POL_PORT:?Podaj port serwera}"
: "${MODEL_POL_WATKI:?Podaj liczbę wątków}"
: "${MODEL_POL_NICE:?Podaj priorytet nice}"

if [[ ! -f "$MODEL_POL_PROGRAM" || ! -x "$MODEL_POL_PROGRAM" ]]; then
    echo "Nie można uruchomić programu: $MODEL_POL_PROGRAM" >&2
    exit 1
fi
if [[ ! -f "$MODEL_POL_PLIK" || ! -r "$MODEL_POL_PLIK" ]]; then
    echo "Nie można odczytać modelu: $MODEL_POL_PLIK" >&2
    exit 1
fi
if [[ ! "$MODEL_POL_PORT" =~ ^[1-9][0-9]{0,4}$ ]] || (( MODEL_POL_PORT > 65535 )); then
    echo "Nieprawidłowy port: $MODEL_POL_PORT" >&2
    exit 1
fi
if [[ ! "$MODEL_POL_WATKI" =~ ^[1-9][0-9]*$ || ! "$MODEL_POL_NICE" =~ ^(0|-?[1-9][0-9]?)$ ]] ||
   (( MODEL_POL_NICE < -20 || MODEL_POL_NICE > 19 )); then
    echo "Podaj dodatnią liczbę wątków i priorytet nice od -20 do 19" >&2
    exit 1
fi
karta=()
if [[ -n "${MODEL_POL_GPU_WARSTWY:-}" ]]; then
    if [[ ! "$MODEL_POL_GPU_WARSTWY" =~ ^[0-9]+$ ]]; then
        echo "Nieprawidłowa liczba warstw na karcie: $MODEL_POL_GPU_WARSTWY" >&2
        exit 1
    fi
    karta=(-ngl "$MODEL_POL_GPU_WARSTWY")
fi
if (exec 3<>"/dev/tcp/127.0.0.1/$MODEL_POL_PORT") 2>/dev/null; then
    echo "Port $MODEL_POL_PORT jest już zajęty" >&2
    exit 1
fi

(
    # Po exec proces zachowuje PID i ustawienie OOM (tylko Linux; /proc/self to ta podpowłoka).
    if [[ -e /proc/self/oom_score_adj ]]; then
        printf '1000\n' > /proc/self/oom_score_adj
    fi
    exec nice -n "$MODEL_POL_NICE" "$MODEL_POL_PROGRAM" -m "$MODEL_POL_PLIK" \
        --jinja --host 127.0.0.1 --port "$MODEL_POL_PORT" -t "$MODEL_POL_WATKI" \
        -c 32768 -np 1 --checkpoint-min-step 256 ${karta[@]+"${karta[@]}"}
) &
pid_modelu=$!
model_dziala() {
    jobs -pr | grep -Fxq "$pid_modelu"
}
posprzataj() {
    # Jedyny sygnał trafia do potomka uruchomionego powyżej.
    if model_dziala; then
        kill -TERM -- "$pid_modelu" 2>/dev/null || true
    fi
    wait "$pid_modelu" 2>/dev/null || true
}
trap posprzataj EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

koniec=$((SECONDS + 300))
while (( SECONDS < koniec )); do
    if ! model_dziala; then
        echo "llama-server zakończył pracę przed gotowością" >&2
        exit 1
    fi
    if odpowiedz=$(curl --noproxy '*' -fs --max-time 2 "http://127.0.0.1:$MODEL_POL_PORT/health") &&
       [[ "$odpowiedz" =~ \"status\"[[:space:]]*:[[:space:]]*\"ok\" ]]; then
        if [[ -n "${NOTIFY_SOCKET:-}" ]] && command -v systemd-notify >/dev/null 2>&1; then
            systemd-notify --ready
        fi
        echo "Model lokalny gotowy na porcie $MODEL_POL_PORT"
        kod=0
        wait "$pid_modelu" || kod=$?
        trap - EXIT
        exit "$kod"
    fi
    sleep 1
done
echo "Model lokalny nie zgłosił gotowości w ciągu 300 s" >&2
exit 1
