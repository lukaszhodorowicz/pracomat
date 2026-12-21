"""Sekcja zarządzania tokenami zewnętrznego agenta na zakładce Ustawienia → Samodzielność.

Pozwala utworzyć token z nazwą i wybranymi zakresami (odczyt, decyzje, baza), wyświetla surowy token
dokładnie raz tuż po utworzeniu oraz umożliwia wyłączenie dowolnego aktywnego tokena.
"""

from __future__ import annotations

from html import escape

from automat import agent_tokeny, rama
from automat.ikony import ikona
from automat.strona_widok import Widok

ETYKIETY_ZAKRESOW = (
    ("odczyt", "Odczyt (oferty, pytania, strumień zdarzeń, baza)"),
    ("decyzje", "Decyzje (rozstrzygnięcia, napisz, odrzuć, wznów, kanał)"),
    ("baza", "Baza faktów (dodaj, zastąp, usuń wpis)"),
)


def _plakietki_zakresow(zakresy: list[str]) -> str:
    nazwy = {"odczyt": "Odczyt", "decyzje": "Decyzje", "baza": "Baza"}
    return " ".join(
        f'<span class="static-badge blue">{escape(nazwy.get(z, z))}</span>' for z in zakresy
    )


def adres_panelu(w: Widok) -> str:
    """Pełny adres panelu z tokenem w ścieżce (np. `http://127.0.0.1:8898/<token>`)."""
    bind = str(w.kon["strona.bind"] or "127.0.0.1").strip()
    if bind in ("", "0.0.0.0", "::"):
        bind = "127.0.0.1"
    elif ":" in bind and not bind.startswith("["):
        bind = f"[{bind}]"
    port = int(w.kon["strona.port"])
    return f"http://{bind}:{port}/{w.token}"


def polecenie_mcp(adres: str, token: str = "<token-agenta>") -> str:
    """Gotowe polecenie rejestracji serwera MCP cv-match w Claude Code."""
    return (
        f'claude mcp add cv-match -e CV_MATCH_PANEL_URL="{adres}" '
        f'-e CV_MATCH_AGENT_TOKEN="{token}" -- python3 -m automat.mcp_agenta'
    )


def polecenie_kanalu() -> str:
    """Polecenie uruchomienia stałej sesji Claude Code z kanałem cv-match."""
    return "claude --dangerously-load-development-channels server:cv-match"


def _blok_kopiowania(id_kodu: str, etykieta: str, tresc: str) -> str:
    return (
        '<div class="mt-2">'
        '<div class="d-flex justify-content-between align-items-center mb-1">'
        f'<span class="small fw-semibold">{escape(etykieta)}</span>'
        f'<button type="button" class="cv-btn-outline cv-btn-sm" data-kopiuj-cel="{escape(id_kodu, quote=True)}">Kopiuj</button>'
        "</div>"
        f'<pre class="ust-code-pre"><code id="{escape(id_kodu, quote=True)}">{escape(tresc, quote=False)}</code></pre>'
        "</div>"
    )


def formularze(w: Widok) -> str:
    znacznik = f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
    return "".join(
        f'<form id="ust-token-{akcja}" method="post" action="ustawienia/samodzielnosc">'
        f'{znacznik}<input type="hidden" name="agent_token_akcja" value="{akcja}"></form>'
        for akcja in ("utworz", "wylacz")
    )


def sekcja(w: Widok, *, nowy_token: tuple[str, str] | None = None, blad: str = "") -> str:
    """Karta „Tokeny zewnętrznego agenta” wyświetlana w ustawieniach dodatkowych Samodzielności."""
    tokeny = agent_tokeny.lista(w.s)
    adres = adres_panelu(w)
    wyl = "" if w.aktywna else ' disabled title="podgląd bez zapisu"'
    komunikaty = []
    if nowy_token:
        nazwa_t, surowy_t = nowy_token
        komunikaty.append(
            '<div class="alert alert-success" role="status" id="agent-nowy-token">'
            f'<div class="fw-semibold mb-1">{ikona("shield-check", 18)}Utworzono token dla agenta: {escape(nazwa_t)}</div>'
            '<p class="mb-2 small">Skopiuj ten token albo gotowe polecenie teraz — surowy token nie zostanie już pokazany ponownie.</p>'
            + _blok_kopiowania("agent-nowy-token-kod", "Token agenta", surowy_t)
            + _blok_kopiowania("agent-nowy-mcp-dodaj", "Podłącz w Claude Code (MCP)", polecenie_mcp(adres, surowy_t))
            + _blok_kopiowania("agent-nowy-mcp-kanal", "Uruchom stały kanał Claude Code", polecenie_kanalu())
            + '<p class="small mt-2 mb-0">Kanał wymaga terminala (np. <code>tmux</code>) i zatwierdzenia okna potwierdzenia przy starcie; na kontach Team/Enterprise administrator musi włączyć <code>channelsEnabled: true</code> w ustawieniach zarządzanych.</p>'
            + "</div>"
        )
    if blad:
        komunikaty.append(
            '<div class="alert alert-danger" role="alert">'
            f'{ikona("alert-triangle", 18)}<span>{escape(blad)}</span></div>'
        )

    pola_zakresow = "".join(
        '<label class="form-check">'
        f'<input class="form-check-input" type="checkbox" form="ust-token-utworz" name="agent_zakres" value="{kod}"'
        f'{" checked" if kod == "odczyt" else ""}{wyl}>'
        f'<span class="form-check-label">{escape(et)}</span></label>'
        for kod, et in ETYKIETY_ZAKRESOW
    )

    nazwa_tip = rama.atrybuty_podpowiedzi("Ta nazwa pojawi się jako podpis decyzji i zmian w bazie.", kotwica=".ust-label")
    formularz_nowy = (
        '<div class="ust-card-stack">'
        f'<div class="ust-pole field"{nazwa_tip}>'
        f'<label class="ust-label field-label" for="agent-nazwa-pole">Nazwa agenta{rama.ikona_podpowiedzi()}</label>'
        f'<input id="agent-nazwa-pole" type="text" form="ust-token-utworz" name="agent_nazwa" class="text-input form-control" '
        f'placeholder="np. asystent" maxlength="40"{wyl}>'
        "</div>"
        '<div class="ust-pole field">'
        '<span class="ust-label field-label">Zakres uprawnień</span>'
        f'<div class="ust-chips">{pola_zakresow}</div>'
        "</div>"
        f'<div><button type="submit" form="ust-token-utworz" class="cv-btn-primary"{wyl}>'
        f'{ikona("plus", 16)}<span>Utwórz token agenta</span></button></div>'
        "</div>"
    )

    if tokeny:
        wiersze = []
        for t in tokeny:
            stan_html = (
                '<span class="static-badge green"><span class="badge-dot" aria-hidden="true"></span>Aktywny</span>'
                if t["aktywny"]
                else '<span class="static-badge gray">Wyłączony</span>'
            )
            akcja_html = (
                f'<button type="submit" form="ust-token-wylacz" name="agent_token_id" value="{t["id"]}"'
                f' class="cv-btn-outline cv-btn-sm danger-soft"{wyl}>Wyłącz</button>'
                if t["aktywny"]
                else '<span class="text-secondary small">—</span>'
            )
            kiedy = t["utworzono"][:16].replace("T", " ")
            wiersze.append(
                "<tr>"
                f"<td><strong>{escape(t['nazwa'])}</strong></td>"
                f"<td>{_plakietki_zakresow(t['zakresy'])}</td>"
                f"<td class=\"text-secondary small\">{escape(kiedy)}</td>"
                f"<td>{stan_html}</td>"
                f"<td class=\"text-end\">{akcja_html}</td>"
                "</tr>"
            )
        tabela = (
            '<div class="table-scroll"><table class="cv-table ust-table">'
            "<thead><tr><th>Agent</th><th>Zakresy</th><th>Utworzono</th><th>Stan</th><th></th></tr></thead>"
            f"<tbody>{''.join(wiersze)}</tbody></table></div>"
        )
    else:
        tabela = '<p class="text-secondary mb-0">Brak utworzonych tokenów agenta.</p>'

    instrukcja_tip = rama.atrybuty_podpowiedzi(
        "Po utworzeniu tokena podstaw jego wartość w miejscu <token-agenta> i uruchom w katalogu repozytorium cv-match. "
        "Kanał wymaga terminala (np. tmux) i otwiera okno potwierdzenia przy starcie; na kontach Team/Enterprise administrator włącza channelsEnabled: true."
    )
    podlaczenie_html = (
        '<div class="pt-3 border-top" id="agent-mcp-instrukcja">'
        f'<div class="card-title-row mb-1"{instrukcja_tip}><span class="fw-semibold">Podłączenie przez MCP i kanał Claude Code</span>{rama.ikona_podpowiedzi()}</div>'
        + _blok_kopiowania("agent-mcp-szablon-dodaj", "Dodaj serwer MCP (Claude Code)", polecenie_mcp(adres))
        + _blok_kopiowania("agent-mcp-szablon-kanal", "Uruchom stały kanał zdarzeń", polecenie_kanalu())
        + "</div>"
    )

    sekcja_tip = rama.atrybuty_podpowiedzi(
        "Podłącz własnego agenta przez nagłówek Bearer albo serwer MCP. Możesz mieć kilka aktywnych tokenów naraz i każdy wyłączyć osobno.",
        kotwica=".ust-sec-h2",
    )
    return (
        f'<section class="cv-card ust-card" id="ust-tokeny-agenta"{sekcja_tip}>'
        f'<h2 class="ust-sec-h2">{ikona("shield-check", 20)}<span>Tokeny zewnętrznego agenta</span>{rama.ikona_podpowiedzi()}</h2>'
        f'{"".join(komunikaty)}{formularz_nowy}{tabela}{podlaczenie_html}'
        "</section>"
    )


def obsluz_post(w: Widok, pola: dict) -> tuple[str, tuple[str, str] | None, str]:
    """Obsługuje POST `agent_token_akcja` (`utworz` / `wylacz`); zwraca `(stan, nowy_token, blad)`."""
    akcja = (pola.get("agent_token_akcja") or [""])[-1].strip()
    if akcja == "utworz":
        nazwa = (pola.get("agent_nazwa") or [""])[-1]
        zakresy = [z for z in (pola.get("agent_zakres") or []) if z]
        try:
            rec, surowy = agent_tokeny.utworz(w.s, nazwa, zakresy)
        except agent_tokeny.BladTokena as e:
            return "blad", None, str(e)
        return "utworzono", (rec["nazwa"], surowy), ""
    if akcja == "wylacz":
        try:
            tid = int((pola.get("agent_token_id") or [""])[-1])
        except ValueError:
            return "blad", None, "Nieprawidłowy numer tokena."
        if agent_tokeny.wylacz(w.s, tid):
            return "wylaczono", None, ""
        return "blad", None, "Ten token jest już wyłączony albo nie istnieje."
    return "blad", None, "Nieznana czynność dla tokena agenta."


def _fragment_sekcji(w: Widok, *, nowy_token: tuple[str, str] | None = None, blad: str = "") -> str:
    """Fragment sekcji tokenów do podmiany bez przeładowania strony (`X-Fragment: 1`)."""
    return sekcja(w, nowy_token=nowy_token, blad=blad).replace(
        'id="ust-tokeny-agenta"',
        'id="ust-tokeny-agenta" data-podmien="ust-tokeny-agenta"',
        1,
    )


def odpowiedz_post(w: Widok, adres: str, pola: dict, renderuj, odp_cls, *, fragment: bool = False):
    """Zwraca obiekt `Odp` dla akcji tokena agenta na zakładce Samodzielność."""
    stan_t, nowy_tok, blad_t = obsluz_post(w, pola)
    if fragment:
        if stan_t == "utworzono":
            return odp_cls(200, _fragment_sekcji(w, nowy_token=nowy_tok), True)
        if stan_t == "wylaczono":
            return odp_cls(200, _fragment_sekcji(w), True)
        return odp_cls(400, _fragment_sekcji(w, blad=blad_t), True)
    if stan_t == "utworzono":
        return odp_cls(200, renderuj(w, adres, nowy_token_agenta=nowy_tok), True)
    if stan_t == "wylaczono":
        return odp_cls(303, location=f"/{w.token}/ustawienia/samodzielnosc")
    return odp_cls(400, renderuj(w, adres, blad_tokena_agenta=blad_t), True)
