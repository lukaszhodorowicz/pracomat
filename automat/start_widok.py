"""Wspólne elementy widoku kreatora pierwszego uruchomienia (pasek 7 kroków, pytanie z ikoną, stopka Wstecz/Dalej, składanie strony).

Wydzielone z `strona_start.py`, aby krok 5 (`strona_baza_edycja.py`) mógł korzystać z tej samej ramy bez menu
(`rama.strona_html(..., bez_menu=True)`), paska 7 kroków i stylów bez pętli importów.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from automat import odswiez, rama
from automat import start_harmonogram as harm
from automat import start_stan as ss
from automat import ustawienia_widok as uw
from automat.ikony import ikona

# Style kreatora razem ze stylem komponentu Asystenta: krok „Czego szukasz” wczytany fragmentem (X-Fragment, bez <head>)
# z innego kroku ma już w nagłówku strony wszystkie potrzebne style.
START_CSS = uw.USTAWIENIA_CSS + "\n" + rama.AGENT_CSS + "\n" + (Path(__file__).parent / "start.css").read_text(encoding="utf-8")

TYTULY_PYTANIA = {
    0: "Sprawdźmy, czy wszystko jest na miejscu",
    1: "Kim jesteś?",
    2: "Jakiej pracy szukasz?",
    3: "Który model AI pracuje za Ciebie?",
    4: "Czego brak Ci nie przeszkadza?",
    5: "Twoje CV",
    6: "Ile mam robić sam?",
    7: "Próba na sucho",
}
IKONY_KROKOW = {
    0: "wizard-shield",
    1: "wizard-user",
    2: "wizard-search",
    3: "wizard-cpu",
    4: "wizard-layers",
    5: "wizard-file-text",
    6: "wizard-shield",
    7: "wizard-play",
}
DOMYSLNY_PRZYCISK = '<button type="submit" class="kr-domyslny" tabindex="-1" aria-hidden="true"></button>'
OPIS_KROKU_5 = (
    "Wyciągamy z tekstu tylko twarde fakty o Twoim doświadczeniu — automat nigdy nie dopisuje zmyślonych umiejętności."
)


def pasek(aktywny: int, zrobione: set, *, z_bledem: bool = False) -> str:
    """Poziomy pasek 7 kroków w karcie z licznikiem postępu i klikalnymi węzłami."""
    elementy = []
    for n, nazwa, podpis in ss.KROKI:
        akt = n == aktywny
        zrob = n in zrobione
        blad_tu = akt and z_bledem
        klasy_li = ["stepper-item"]
        if zrob:
            klasy_li.append("is-done")
        if akt:
            klasy_li.append("is-active")
        if blad_tu:
            klasy_li.append("has-error")
        klasy_a = ["stepper-btn-node", "kr-step"]
        if akt:
            klasy_a.append("active")
        elif zrob:
            klasy_a.append("done")
        cur = ' aria-current="step"' if akt else ""
        stan = ' data-zrobiony="tak"' if zrob else ""
        znak = "!" if blad_tu else (ikona("wizard-check", 13, grubosc=3.2) if (zrob and not akt) else str(ss.pozycja(n)))
        tip = rama.atrybuty_podpowiedzi(podpis, "bottom")
        elementy.append(
            f'<li class="{" ".join(klasy_li)}">'
            f'<a class="{" ".join(klasy_a)}" href="start/{n}"{cur}{stan}{tip}>'
            f'<span class="stepper-circle kr-step-dot" aria-hidden="true">{znak}</span>'
            f'<span class="stepper-name kr-step-name">{escape(nazwa)}</span>'
            "</a></li>"
        )
    ile_zrob = len(zrobione)
    return (
        '<nav class="stepper-card" aria-label="Postęp konfiguracji (7 kroków)">'
        '<div class="stepper-top-meta">'
        '<div class="step-counter-group">'
        f'<span class="step-counter-pill">Krok {ss.pozycja(aktywny)} z {ss.LICZBA}</span>'
        f'<span class="step-counter-sub">Ukończono {ile_zrob} z {ss.LICZBA} etapów</span>'
        "</div>"
        f'<span class="stepper-save-note">{ikona("wizard-check", 13, grubosc=2.3)}'
        "Stan zapisuje się po każdym kroku — możesz wrócić później</span>"
        "</div>"
        '<ol class="wizard-stepper kr-steps" aria-label="Kroki kreatora">'
        + "".join(elementy)
        + "</ol></nav>"
    )


def stopka(
    n: int,
    z_submit: bool = True,
    dalej_href: str | None = None,
    *,
    z_bledem: bool = False,
    gotowe: bool = False,
    dalej_wylaczone: bool = False,
    pomin: bool = False,
    wstecz_form: str = "",
) -> str:
    """Przyklejona u dołu stopka nawigacji kreatora (← Wstecz | status | [Pomiń] Dalej →).

    W formularzu kroku „Wstecz” jest przyciskiem wysyłki (`wstecz=1`): serwer zachowuje wpisane pola jako szkic.
    `dalej_wylaczone` (krok 2 przed zapisem ustawień w rozmowie) wyłącza „Dalej”.
    `wstecz_form` (krok 5) to identyfikator formularza ekranu, którego pola „Wstecz” wysyła poza nim (atrybut `form`).
    """
    if ss.poprzedni(n) == ss.POWITANIE:
        wstecz = (
            '<button type="button" class="cv-btn-outline kr-btn-wstecz" disabled aria-disabled="true">'
            f'{ikona("wizard-arrow-left", 15, grubosc=2.4)}<span>Wstecz</span></button>'
        )
    elif z_submit or wstecz_form:
        dla = f' form="{escape(wstecz_form, quote=True)}"' if wstecz_form else ""
        wstecz = (
            f'<button type="submit" class="cv-btn-outline kr-btn-wstecz" name="wstecz" value="1"{dla} formnovalidate>'
            f'{ikona("wizard-arrow-left", 15, grubosc=2.4)}<span>Wstecz</span></button>'
        )
    else:
        wstecz = (
            f'<a class="cv-btn-outline kr-btn-wstecz" href="start/{ss.poprzedni(n)}">'
            f'{ikona("wizard-arrow-left", 15, grubosc=2.4)}<span>Wstecz</span></a>'
        )

    if z_submit:
        wyl = ' disabled aria-disabled="true"' if dalej_wylaczone else ""
        dalej = (
            f'<button class="cv-btn-primary kr-btn-dalej" type="submit"{wyl}>'
            f'<span>Dalej</span>{ikona("wizard-arrow-right", 15, grubosc=2.5)}</button>'
        )
        if pomin:
            dalej = (
                '<button class="cv-btn-outline kr-btn-pomin" type="submit" name="pomin" value="1" formnovalidate>'
                "<span>Pomiń</span></button>" + dalej
            )
    elif n == 7:
        dalej = '<a class="cv-btn-outline" href="oferty">Pomiń i przejdź do ofert</a>'
    elif dalej_href:
        dalej = (
            f'<a class="cv-btn-primary kr-btn-dalej" href="{escape(dalej_href, quote=True)}">'
            f'<span>Dalej</span>{ikona("wizard-arrow-right", 15, grubosc=2.5)}</a>'
        )
    else:
        dalej = ""

    kl_stopki = "wizard-footer kr-footer"
    if z_bledem:
        kl_stopki += " has-error"
        srodek = '<span class="status-dot-sm red" aria-hidden="true"></span><span>Popraw zaznaczone pola, aby przejść dalej</span>'
    elif gotowe:
        kl_stopki += " is-ready"
        srodek = '<span class="status-dot-sm" aria-hidden="true"></span><span>Próba zakończona — wszystko gotowe</span>'
    else:
        srodek = f'<span class="status-dot-sm" aria-hidden="true"></span><span>Krok {ss.pozycja(n)} z {ss.LICZBA} · automatyczny zapis</span>'

    return (
        '<div class="wizard-footer-anchor">'
        f'<footer class="{kl_stopki}" aria-label="Nawigacja kreatora">'
        f'<div class="footer-left">{wstecz}</div>'
        f'<div class="footer-center" role="status" aria-live="polite">{srodek}</div>'
        f'<div class="footer-right">{dalej}</div>'
        "</footer></div>"
    )


def odswiezanie(adres: str, co: int) -> str:
    """Atrybuty elementu kroku odświeżanego na żywo fragmentem `adres` co `co` sekund."""
    return odswiez.atrybuty(adres, co)


def naglowek_kroku(n: int, opis: str = "") -> str:
    """Nagłówek kroku: ikona w kafelku miętowym + pytanie kroku z podpowiedzią w `data-tooltip` (bez podpisu na ekranie)."""
    tytul = TYTULY_PYTANIA[n]
    ik = ikona(IKONY_KROKOW[n], 21, grubosc=2.1)
    tip = rama.atrybuty_podpowiedzi(opis) if opis else ""
    ico_tip = rama.ikona_podpowiedzi() if opis else ""
    tab = ' tabindex="0"' if opis else ""
    return (
        '<div class="step-header">'
        f'<div class="step-icon-badge" aria-hidden="true">{ik}</div>'
        '<div class="step-header-copy">'
        f'<h1 class="step-title"{tip}{tab}><span>{escape(tytul)}</span>{ico_tip}</h1>'
        "</div></div>"
    )


def karta_harmonogramu_systemu() -> str:
    """Karta kroku 6 z plikami harmonogramu wykrytego systemu i poleceniami włączenia w terminalu."""
    system = harm.wykryty_system()
    etykiety_plikow = (
        ("Pobierz plik usługi", "Pobierz plik harmonogramu") if system == "linux" else ("Pobierz plik harmonogramu",)
    )
    linki = "".join(
        f'<a class="cv-btn-outline cv-btn-sm" href="start/6/plik/{n}">{ikona("download", 15)}{etykieta}</a>'
        for n, etykieta in zip(harm.NAZWY_SYSTEMOW[system], etykiety_plikow)
    )
    claude = (
        "Program Claude jest dostępny na tym komputerze."
        if harm.katalog_claude()
        else "Jeśli w kroku 3 wybrano Claude w abonamencie, najpierw zainstaluj program Claude."
    )
    wsk_win = " otwartym w katalogu, do którego pobrałeś plik" if system == "windows" else ""
    tip_harm = rama.atrybuty_podpowiedzi(
        f"Żeby cykl ruszał sam według ustawień z panelu, włącz budzenie co {harm.BUDZENIE_MIN} min w systemie. "
        "Niczego nie instaluję. Ten krok możesz zrobić później."
    )
    return (
        '<section class="cv-card kr-harm">'
        f'<h2 class="section-h2"{tip_harm} tabindex="0">{ikona("calendar-time", 18)}'
        f"<span>Harmonogram w systemie</span>{rama.ikona_podpowiedzi()}</h2>"
        f'<p class="meta-note m-0">Wykryłem {escape(harm.NAZWY_UKLADOW[system])}. {escape(claude)}</p>'
        f'<div class="kr-harm-pliki">{linki}</div>'
        f'<p class="meta-note m-0">Po pobraniu wklej w terminalu{escape(wsk_win)}:</p>'
        f'<pre class="kr-cmd">{escape(harm.polecenia(system))}</pre>'
        f'<p class="meta-note m-0">Wyłączenie: <code>{escape(harm.wylaczenie(system))}</code>.</p>'
        "</section>"
    )


def ostatni_zapis_godzina(kon) -> str:
    """Godzina ostatniego zapisu pliku stanu lub konfiguracji kreatora (`HH:MM`) w strefie Europe/Warsaw."""
    import datetime
    from automat import strona_cykl, ustawienia_schemat as us

    sciezki = [ss.plik_stanu(kon), *us.sciezki_plikow(kon).values()]
    czasy = []
    for p in sciezki:
        try:
            czasy.append(p.stat().st_mtime)
        except OSError:
            continue
    if not czasy:
        return ""
    t = datetime.datetime.fromtimestamp(max(czasy), tz=strona_cykl.STREFA)
    return t.strftime("%H:%M")


def zloz_strone(
    w, tytul: str, tresc: str, aktywny_menu: str = "ustawienia", dodatkowy_css: str = ""
) -> str:
    """Składa pełną stronę kreatora przez wspólną ramę w trybie bez menu bocznego (`rama.strona_html(..., bez_menu=True)`)."""
    d = w.dane_ramy()
    css = f"{START_CSS}\n{dodatkowy_css}" if dodatkowy_css else START_CSS
    return rama.strona_html(
        tytul,
        aktywny_menu,
        f'<div class="wizard-container">{tresc}</div>',
        w.token,
        d["liczniki"],
        d["ostatnie"],
        d["nastepne"],
        d["wskaznik"],
        d["trwa"],
        dodatkowy_css=css,
        agent_aktywny=w.aktywna,
        bez_menu=True,
        czas_zapisu=ostatni_zapis_godzina(w.kon),
    )
