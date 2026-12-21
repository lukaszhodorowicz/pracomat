"""Karta „Historia decyzji i koszty przygotowania” na ekranie Teczka oferty.

Pobiera prawdziwą historię z tabeli `decyzje` oraz kroki, czas, tokeny i koszt USD z tabeli `kroki` (`stan.db`).
Rozbicie kosztów działa jako jednozwijany `<details class="cost-disclosure">` bez skryptów.
"""

from __future__ import annotations

import json
import tomllib
from html import escape
from pathlib import Path

from automat import oferty_filtry as of
from automat import postep_pisania
from automat import rama
from automat import stan as st
from automat import stan_oferty_opis as opis_stanu
from automat.ikony import ikona
from odsiew import kopie, kopie_wyniki

_MIESIACE = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")

_TYTULY_STANOW = {
    st.WYBRANA: "Wybrano ofertę do napisania CV",
    st.ZWIAD: "Rozpoczęto zwiad formularza",
    st.CV_W_TOKU: "Rozpoczęto pisanie CV i listu",
    st.CV_GOTOWE: "CV i list gotowe do wysyłki",
    st.DECYZJA: "Wstrzymano — wymaga rozstrzygnięcia",
    st.CZEKA: "Czeka na Twoje odpowiedzi",
    st.ZATRZYMANA: "Zatrzymano przygotowanie",
    st.DO_WYSYLKI: "Zlecono wysyłkę zgłoszenia",
    st.W_WYSYLCE: "Rozpoczęto wysyłkę zgłoszenia",
    st.PROBA: "Próba wypełnienia zakończona",
    st.WYSLANA: "Wysłano zgłoszenie",
    st.WYSLANA_NIEPOTW: "Wysłano zgłoszenie (bez potwierdzenia)",
    st.ODRZUCONA: "Odrzucono ofertę",
    st.POMINIETA: "Pominięto ofertę",
}


def _format_czas(iso: str) -> str:
    txt = str(iso or "").strip()
    if len(txt) < 10:
        return txt
    try:
        m = int(txt[5:7])
        d = int(txt[8:10])
        mies = _MIESIACE[m - 1] if 1 <= m <= 12 else txt[5:7]
        godz = f", {txt[11:16]}" if len(txt) >= 16 and txt[10] in ("T", " ") else ""
        return f"{d} {mies}{godz}"
    except ValueError:
        return txt[:16].replace("T", " ")


def _format_trwanie(sek: float) -> str:
    s = max(0, int(round(float(sek or 0))))
    if s < 60:
        return f"{s} s"
    m, r = divmod(s, 60)
    return f"{m} min {r} s" if r else f"{m} min"


KURS_USD_PLN_AWARYJNY = 4.0


def _kurs_usd_pln_zrodlo(kon) -> tuple[float, bool]:
    """(kurs USD→PLN, czy z tabeli A NBP z `koszty.jsonl`); bez pliku zwraca `(4.0, False)` jak `odsiew/koszty.py`."""
    katalogi: list[Path] = []
    try:
        sc = (kon.dane.get("sciezki") or {}) if hasattr(kon, "dane") else {}
        if sc.get("odsiew_toml"):
            ods = Path(sc["odsiew_toml"]).expanduser()
            if ods.is_file():
                kat_ods = tomllib.loads(ods.read_text(encoding="utf-8")).get("sciezki", {}).get("katalog")
                if kat_ods:
                    katalogi.append(Path(kat_ods).expanduser())
        if sc.get("stan_db"):
            katalogi.append(Path(sc["stan_db"]).expanduser().parent / "odsiew")
    except (OSError, ValueError, TypeError, tomllib.TOMLDecodeError):
        pass
    for kat in katalogi:
        plik = kat / "koszty.jsonl"
        if not plik.is_file():
            continue
        try:
            for linia in reversed(plik.read_text(encoding="utf-8").splitlines()):
                if not linia.strip():
                    continue
                wpis = json.loads(linia)
                kurs = float(wpis.get("kurs_nbp") or 0)
                if kurs > 0:
                    return kurs, True
        except (OSError, ValueError, TypeError):
            continue
    return KURS_USD_PLN_AWARYJNY, False


def _kurs_usd_pln(kon) -> float:
    return _kurs_usd_pln_zrodlo(kon)[0]


def _format_pln(usd: float, kurs: float = KURS_USD_PLN_AWARYJNY) -> str:
    val = float(usd or 0.0) * float(kurs or KURS_USD_PLN_AWARYJNY)
    if val == 0:
        return "0,00 zł"
    if val < 0.01:
        return f"{val:.4f}".replace(".", ",") + " zł"
    return f"{val:.2f}".replace(".", ",") + " zł"


def _format_liczba(n: int) -> str:
    return f"{int(n):,}".replace(",", " ")


def _opis_zdarzenia(w: dict) -> tuple[str, str, str]:
    """(ikona: done|info|warn|sent, tytuł, podpowiedź do data-tooltip)."""
    akcja = str(w.get("akcja") or "")
    do = str(w.get("do_stanu") or "")
    powod = str(w.get("powod") or "").strip()
    zrodlo = str(w.get("zrodlo") or "").strip()
    uzas = str(w.get("uzasadnienie") or "").strip()

    if akcja == "przejscie":
        tytul = _TYTULY_STANOW.get(do) or opis_stanu.NAZWY_STANOW.get(do, do or akcja)
        if do in (st.WYSLANA,):
            ik = "sent"
        elif do in (st.CV_GOTOWE, st.PROBA):
            ik = "done"
        elif do in (st.ZATRZYMANA, st.DECYZJA, st.CZEKA, st.ODRZUCONA, st.WYSLANA_NIEPOTW):
            ik = "warn"
        else:
            ik = "info"
    elif akcja == "potwierdzenie":
        ik, tytul = "sent", "Potwierdzenie odbioru na poczcie"
    elif akcja == "cofnij-odrzucenie":
        ik, tytul = "info", "Cofnięto odrzucenie oferty"
    elif akcja == "kanal-url":
        ik, tytul = "done", "Zapisano link do formularza"
    elif akcja == "zmiana-kanalu":
        ik, tytul = "info", powod or "Automat zmienił adres wysyłki"
    elif akcja == "pomin-kontrole":
        ik, tytul = "warn", "Pominięto kontrolę przed pisaniem"
    elif akcja == kopie.AKCJA_HISTORII:
        return "info", powod or "Wynik wzięty z tego samego ogłoszenia", ""
    elif akcja == "rozstrzygniecie":
        ik = "done"
        try:
            d = json.loads(powod)
        except (TypeError, ValueError):
            d = {}
        if isinstance(d, dict) and d.get("dzialanie"):
            tytul = f"Rozstrzygnięcie: {d['dzialanie']}"
            if not uzas and d.get("uzasadnienie"):
                uzas = str(d["uzasadnienie"])
        else:
            tytul = "Zapisano rozstrzygnięcie"
    else:
        ik, tytul = "info", f"{akcja}: {powod}".strip(": ")

    szczegoly = []
    if zrodlo:
        szczegoly.append(f"Źródło: {zrodlo}")
    if powod and akcja != "rozstrzygniecie":
        szczegoly.append(powod[:160])
    if uzas:
        szczegoly.append(f"Uzasadnienie: {uzas[:200]}")
    return ik, tytul, " · ".join(szczegoly)


def _kropka_osi(ik: str) -> str:
    if ik == "done":
        return f'<span class="tl-dot done" aria-hidden="true">{ikona("check", 12)}</span>'
    if ik == "sent":
        return f'<span class="tl-dot sent" aria-hidden="true">{ikona("send", 11)}</span>'
    if ik == "warn":
        return '<span class="tl-dot warn" aria-hidden="true">!</span>'
    return '<span class="tl-dot info" aria-hidden="true"></span>'


def _os_czasu(decyzje: list[dict], o: dict) -> str:
    wiersze = []
    ma_kopie = any(w.get("akcja") == kopie.AKCJA_HISTORII for w in decyzje)
    for w in decyzje[:20]:
        ik, tytul, tip = _opis_zdarzenia(w)
        czas = _format_czas(w.get("czas", ""))
        atr = f' tabindex="0"{rama.atrybuty_podpowiedzi(tip)}' if tip else ""
        wiersze.append(
            f'<li class="timeline-item"{atr}>'
            f'{_kropka_osi(ik)}'
            f'<div class="tl-title">{escape(tytul)}</div>'
            f'<span class="tl-time">{escape(czas)}</span></li>'
        )
    if not ma_kopie and (nr_kopii := kopie_wyniki.zrodlo_kopii_oferty(o)):
        wiersze.append(
            '<li class="timeline-item">'
            f'{_kropka_osi("info")}'
            f'<div class="tl-title">{escape(kopie.komunikat_kopii(nr_kopii))}</div>'
            '<span class="tl-time"></span></li>'
        )
    pobrano = str(o.get("pobrano") or "").strip()
    if pobrano:
        portal = of.nazwa_portalu(o.get("portal") or of.portal(o))
        wiersze.append(
            '<li class="timeline-item">'
            f'{_kropka_osi("info")}'
            f'<div class="tl-title">Znaleziono ofertę na {escape(portal)}</div>'
            f'<span class="tl-time">{escape(_format_czas(pobrano))}</span></li>'
        )
    if not wiersze:
        return '<p class="text-secondary cv-empty-note">Brak zapisanych zdarzeń dla tej oferty.</p>'
    return '<ol class="timeline">' + "".join(wiersze) + "</ol>"


def _koszty_html(kroki: list[dict], koszt: dict, tab: int, wiersz: int, kurs: float, z_nbp: bool = False) -> str:
    if not kroki and not koszt.get("n"):
        return ""
    razem_czas = _format_trwanie(koszt.get("czas_s", 0))
    razem_tok = int(koszt.get("we", 0)) + int(koszt.get("wy", 0))
    razem_pln = _format_pln(koszt.get("usd", 0.0), kurs)

    wiersze_tabeli = []
    for r in kroki:
        nazwa = postep_pisania.NAZWY.get(r.get("krok", ""), r.get("krok", ""))
        model = str(r.get("model") or "").strip() or "Automat"
        tok = (
            int(r.get("we") or 0)
            + int(r.get("we_cache_odczyt") or 0)
            + int(r.get("we_cache_zapis") or 0)
            + int(r.get("wy") or 0)
        )
        wiersze_tabeli.append(
            "<tr>"
            f"<td>{escape(nazwa)}</td>"
            f"<td>{escape(model)}</td>"
            f'<td class="num">{escape(_format_trwanie(r.get("czas_s", 0)))}</td>'
            f'<td class="num">{escape(_format_liczba(tok) if tok else "—")}</td>'
            f'<td class="num">{escape(_format_pln(r.get("usd", 0.0), kurs))}</td>'
            "</tr>"
        )
    wiersze_tabeli.append(
        "<tr>"
        f'<td colspan="2">Razem (#{int(wiersz)})</td>'
        f'<td class="num">{escape(razem_czas)}</td>'
        f'<td class="num">{escape(_format_liczba(razem_tok))}</td>'
        f'<td class="num">{escape(razem_pln)}</td>'
        "</tr>"
    )
    kurs_txt = f"{kurs:.2f}".replace(".", ",")
    opis_kursu = f"kurs NBP: {kurs_txt} zł" if z_nbp else f"kurs awaryjny: {kurs_txt} zł"
    tip = rama.atrybuty_podpowiedzi(
        f"Rozwiń lub zwiń rozbicie czasu, tokenów i kosztu AI na poszczególne kroki ({opis_kursu})."
    )
    return (
        '<details class="cost-disclosure">'
        f'<summary class="cost-toggle-btn"{tip}>'
        '<div class="cost-summary-metrics tabular">'
        f'<span class="cost-metric-item">{ikona("clock", 14)}<span>Czas: <strong>{escape(razem_czas)}</strong></span></span>'
        '<span style="color:var(--border-strong);">·</span>'
        f'<span class="cost-metric-item">{ikona("coins", 14)}<span>Koszt AI: <strong>{escape(razem_pln)}</strong> ({escape(_format_liczba(razem_tok))} tokenów)</span></span>'
        "</div>"
        f'<span class="cost-chevron">Szczegóły{ikona("chevron-down", 14)}</span>'
        "</summary>"
        '<div class="cost-details-panel">'
        '<table class="cost-table">'
        "<thead><tr><th>Krok</th><th>Narzędzie</th>"
        '<th class="num">Czas</th><th class="num">Tokeny</th><th class="num">Koszt</th></tr></thead>'
        f'<tbody>{"".join(wiersze_tabeli)}</tbody>'
        "</table></div></details>"
    )


def karta_historii_i_kosztow(w, o: dict, tab: int, wiersz: int, kroki: list[dict], decyzje: list[dict]) -> str:
    """Karta „Historia decyzji i koszty przygotowania” z osią czasu decyzji oraz zwijanym rozbiciem kosztów."""
    koszt = w.s.koszt_oferty(tab, wiersz) if kroki else {"n": 0, "czas_s": 0, "usd": 0.0, "we": 0, "wy": 0}
    kurs, z_nbp = _kurs_usd_pln_zrodlo(w.kon)
    return (
        '<section class="cv-card" aria-label="Historia decyzji i koszty przygotowania">'
        '<div class="card-head">'
        '<div class="card-title-row">'
        f'<span class="card-icon">{ikona("history", 15)}</span>'
        '<h2 class="card-title">Historia decyzji i koszty przygotowania</h2></div></div>'
        f"{_os_czasu(decyzje, o)}"
        f"{_koszty_html(kroki, koszt, tab, wiersz, kurs, z_nbp)}"
        "</section>"
    )
