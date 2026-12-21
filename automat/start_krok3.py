"""Krok 3 kreatora („Model AI”): kafelki dróg, pole klucza API i karta „Połącz” ze stanem na żywo.

Każda droga ma przycisk „Połącz” (`start_polaczenie`): konto Claude loguje się linkiem i kodem jak konto ChatGPT,
klucz API zapisuje się w pliku prywatnym jak dotąd. „Dalej” przepuszcza dopiero po udanej próbnej odpowiedzi modelu
dla wybranej drogi. Karta odświeża się sama fragmentem `fragment/start/3`; w fazie wklejania kodu stoi, żeby nie
skasować wpisywanego tekstu, a po „Połączone” odświeża cały ekran. Kod i token Claude nigdy nie wracają w HTML-u.
"""

from __future__ import annotations

from html import escape

from automat import logowanie_claude as lc
from automat import odswiez, rama
from automat import start_podpowiedzi as spw
from automat import start_polaczenie as sp
from automat import start_stan as ss
from automat import start_zapis as sz
from automat import ustawienia_kontrolki as ctl
from automat.ikony import ikona

ADRES_FRAGMENTU = "fragment/start/3"
CO_S = 2
OPIS_KLUCZA_API = (
    "Wklejasz go raz. Zapisuję go w pliku dostępnym tylko dla Ciebie; "
    "w ustawieniach zostaje samo miejsce zapisu, klucz nigdy nie wraca na ekran."
)
BRAK_POLACZENIA = "Najpierw kliknij „Połącz” przy wybranej drodze i poczekaj na „Połączone”. Dopiero wtedy przejdziesz dalej."
OPISY_DROG = {
    "claude-cli": "Abonament Claude. Zaloguję Cię linkiem i kodem; program Claude zainstaluję sam, gdy go nie ma.",
    "chatgpt": "Abonament ChatGPT. Zaloguję Cię kodem na stronie OpenAI; program Codex zainstaluję sam, gdy go nie ma.",
    "api": "Płatność za użycie. Wklej klucz w polu wyżej i kliknij „Połącz”.",
}


def _stan_drogi(kon, dostawca: str, praca) -> tuple[str, str]:
    """(klasa kropki, napis) stanu drogi na liście."""
    if praca and praca.dostawca == dostawca and praca.trwa:
        return " amber", "Łączę…"
    if sp.polaczony(kon, dostawca):
        return "", "Połączone"
    if praca and praca.dostawca == dostawca and praca.faza == "blad":
        return " red", "Nie udało się"
    return " red", "Niepołączone"


def _wiersz(w, dostawca: str, praca, zajete: bool) -> str:
    kropka, napis = _stan_drogi(w.kon, dostawca, praca)
    wyl = " disabled" if zajete or not w.aktywna else ""
    etykieta = "Połącz ponownie" if napis == "Połączone" else "Połącz"
    return (
        f'<li class="kr-lista-wiersz" data-droga="{escape(dostawca, quote=True)}">'
        f'<span class="status-dot-sm{kropka}" aria-hidden="true"></span>'
        f'<span class="kr-lista-tekst"><strong>{escape(sp.DROGI[dostawca])}: {escape(napis)}</strong>'
        f'<span class="meta-note">{escape(OPISY_DROG[dostawca])}</span></span>'
        f'<button type="submit" class="cv-btn-outline cv-btn-sm" name="polacz" value="{escape(dostawca, quote=True)}"'
        f' formnovalidate{wyl}>{escape(etykieta)}</button></li>'
    )


def _praca_html(praca) -> str:
    """Bieżący etap pracy: postęp, link i pole kodu Claude, kod ChatGPT albo wynik."""
    if praca is None:
        return ""
    nazwa = sp.DROGI[praca.dostawca]
    if praca.faza == "polaczone":
        return (
            f'<div class="callout-box green" role="status">{ikona("wizard-check", 18, grubosc=2.4)}'
            f'<div><span class="callout-title">Połączone: {escape(nazwa)}</span><span>{escape(praca.opis)}</span></div></div>'
        )
    if praca.faza == "blad":
        return (
            f'<div class="callout-box red" role="alert">{ikona("alert-triangle", 18)}'
            f'<div><span class="callout-title">{escape(nazwa)}: nie udało się połączyć</span>'
            f"<span>{escape(praca.opis)}</span></div></div>"
        )
    opis = escape(sp.OPISY.get(praca.faza, ""))
    if praca.faza == "kod" and praca.link:
        return (
            '<div class="callout-box amber kr-polacz-kod" role="group" aria-label="Logowanie do konta Claude">'
            f'<div class="kr-polacz-kroki"><span class="callout-title">Zaloguj się do konta Claude</span><span>{opis}</span>'
            f'<a class="cv-btn-primary cv-btn-sm" href="{escape(praca.link, quote=True)}" target="_blank" rel="noopener noreferrer">'
            f'{ikona("external-link", 15)}<span>Otwórz stronę logowania Claude</span></a>'
            '<label class="field-label" for="p-kod-claude">Kod ze strony Claude</label>'
            '<div class="field-input-row"><input type="text" class="form-control" id="p-kod-claude" name="kod_claude" value="" '
            'autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="400" placeholder="wklej kod">'
            '<button type="submit" class="cv-btn-primary cv-btn-sm" name="polacz" value="kod" formnovalidate>Zatwierdź kod</button>'
            "</div></div></div>"
        )
    dodatek = ""
    if praca.faza == "chatgpt" and praca.kod:
        dodatek = (
            f'<p class="m-0"><code class="kr-polacz-kod-chatgpt">{escape(praca.kod)}</code></p>'
            f'<a class="cv-btn-primary cv-btn-sm" href="{escape(praca.link, quote=True)}" target="_blank" rel="noopener noreferrer">'
            f'{ikona("external-link", 15)}<span>Otwórz stronę logowania OpenAI</span></a>'
        )
    elif praca.faza == "chatgpt":
        opis = "Pobieram kod logowania do konta ChatGPT…"
    return (
        '<div class="progress-panel" role="status" aria-live="polite"><div class="progress-panel-head">'
        '<span class="progress-title-row"><span class="spinner" aria-hidden="true"></span>'
        f"<span><strong>{escape(nazwa)}.</strong> {opis}</span></span></div>{dodatek}</div>"
    )


def wnetrze(w) -> tuple[str, bool]:
    """(HTML karty „Połącz”, czy odświeżać dalej)."""
    praca = sp.stan(w.kon)
    zajete = bool(praca and praca.trwa)
    wiersze = "".join(_wiersz(w, d, praca, zajete) for d in sp.DROGI)
    return f'{_praca_html(praca)}<ul class="kr-lista">{wiersze}</ul>', bool(praca and praca.faza in sp.TRWAJACE)


def fragment(w) -> dict:
    """Karta „Połącz”; po „Połączone” cały ekran odświeża się (kafelek, plakietki, `mt.M`), szkic „Wstecz” znika."""
    html, dalej = wnetrze(w)
    praca = sp.stan(w.kon)
    if not (praca and praca.faza == "polaczone"):  # w fazie `kod` ekran stoi, żeby nie skasować wpisywanego kodu
        return {"html": html, "dalej": dalej}
    if w.aktywna and ss.szkic(w.kon, 3) is not None:
        ss.zapisz_szkic(w.kon, 3, None)  # stary wybór drogi ze szkicu nadpisałby zapisaną `model.dostawca`
    return {"html": html, "dalej": dalej, "odswiez_ekran": True}


def render(w, wprowadzone, bledy: dict) -> str:
    """Pola kroku 3: kafelki wyboru drogi, pole klucza API i karta „Połącz”."""
    dane, _, _ = sz.wczytaj(w.kon, "M")
    k_dost = sz.klucze(3)[0]
    kafle = (
        '<div class="field"><span class="field-label">Dostawca modeli AI</span>'
        + spw.kafle_modelu_z_tooltipem(
            ctl.dostawca_kafle(k_dost, dane.get("M", {}), wprowadzone, bledy.get(k_dost.nazwa, ""))
        )
        + "</div>"
    )
    blad_klucza = bledy.get("klucz_api", "")
    klasa_klucza = "conditional-block kr-klucz-wrap kr-klucz-widoczny" if blad_klucza else "conditional-block kr-klucz-wrap"
    blad_html = f'<p class="blad ust-blad" role="alert">{escape(blad_klucza)}</p>' if blad_klucza else ""
    klucz = (
        f'<div class="{klasa_klucza}">'
        '<span class="conditional-block-title">Połączenie dla: Klucz API Anthropic</span>'
        f'<div class="field"{rama.atrybuty_podpowiedzi(OPIS_KLUCZA_API, kotwica=".field-label")}>'
        f'<label class="field-label" for="p-klucz-api"><span>Klucz API Anthropic</span>{rama.ikona_podpowiedzi()}</label>'
        f'<input type="password" class="form-control{" is-invalid" if blad_klucza else ""}" id="p-klucz-api" '
        'name="klucz_api" value="" autocomplete="off" maxlength="300" placeholder="np. sk-ant-api03-…">'
        f"{blad_html}</div></div>"
    )
    html, dalej = wnetrze(w)
    odsw = odswiez.atrybuty(ADRES_FRAGMENTU, CO_S) if dalej else ""
    polacz = (
        '<div class="card-section-divider"></div>'
        f'<div class="field"><span class="field-label">Połącz i sprawdź</span>'
        f'<div id="kr-polacz" class="kr-polacz"{odsw}>{html}</div></div>'
    )
    return f'<div class="cv-card"><div class="kr-model-wrap">{kafle}{klucz}</div>{polacz}</div>'


def polacz(w, pola: dict, zaleznosci=None) -> dict:
    """Przycisk „Połącz” albo „Zatwierdź kod”; zwraca błędy formularza albo pusty słownik, gdy praca ruszyła."""
    akcja = (pola.get("polacz") or [""])[-1]
    if akcja == "kod":
        if not sp.podaj_kod(w.kon, (pola.get("kod_claude") or [""])[-1]):
            return {"": "Wklej kod ze strony Claude. Jeśli logowanie wygasło, kliknij „Połącz” jeszcze raz."}
        return {}
    if akcja not in sp.DROGI:
        return {"": "Nieznana droga połączenia."}
    if akcja == "api":  # klucz trafia do pliku prywatnego jak przy zwykłym zapisie kroku, potem próbna odpowiedź
        bledy = sz.zapisz(w.kon, 3, {**pola, "model.dostawca": ["api"]})
        if bledy:
            return bledy
    if not sp.rozpocznij(w, akcja, zaleznosci):
        return {"": "Poprzednie łączenie jeszcze trwa. Poczekaj na jego wynik."}
    return {}


def blad_dalej(kon, pola: dict) -> dict:
    """Błąd blokujący „Dalej”: wybrana droga nie ma jeszcze udanej próbnej odpowiedzi."""
    dostawca = (pola.get("model.dostawca") or [""])[-1]
    if dostawca == "api":  # najpierw kłopot z samym kluczem: to jego trzeba poprawić przed „Połącz”
        dane, _, _ = sz.wczytaj(kon, "M")
        nowy = (pola.get("klucz_api") or [""])[-1].strip()
        if blad := sz.blad_klucza(dane.get("M", {}), nowy):
            return {"klucz_api": blad}
        if not nowy:
            return {} if sp.polaczony(kon, "api") else {"": BRAK_POLACZENIA}
        p = ss.polaczenie(kon)  # klucz z pola musi być tym, który przeszedł próbę (inny, niesprawdzony: stop)
        return {} if p.get("dostawca") == "api" and p.get("odcisk") == sp.odcisk(nowy) else {"": BRAK_POLACZENIA}
    if dostawca in sp.DROGI and not sp.polaczony(kon, dostawca):
        return {"": BRAK_POLACZENIA}
    return {}


def program_claude() -> str:
    """Ścieżka programu Claude dla podpowiedzi w panelu (pusta, gdy brak)."""
    return lc.znajdz()
