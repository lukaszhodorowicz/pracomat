"""Ekran kroku 7 kreatora: próba na sucho, mini-cykl do pierwszego procentu i „Napisz pierwsze CV” przy najlepszej ofercie.

Kolejność: próba na sucho (sekundy, bez modelu) → mini-cykl na kilku ofertach z ostatniej godziny (`start_minicykl`,
liczby na ekranie) → przycisk pisania CV dla oferty z najwyższym procentem. Stan próby (`start_proba`) i cyklu
(`start_cykl`) leży w plikach obok stan.db. Tabela kroków powstaje z wydruku cyklu (`[godz] krok status kod=… czas`).
Ekran odświeża się sam fragmentem `fragment/start/7`; bez JavaScriptu zostaje odnośnik „Odśwież”.
"""

from __future__ import annotations

import re
from html import escape

from automat import start_cykl as cykl
from automat import start_minicykl as mini
from automat import start_proba as proba
from automat.dziennik_slowa import KROKI_SZUKANIA, STATUSY_SZUKANIA, opis_dziennika
from automat.ikony import ikona

WIERSZ = re.compile(
    r"^(?P<czas>\[\d\d:\d\d:\d\d\])[ \t]+(?P<krok>" + "|".join(KROKI_SZUKANIA)
    + r")[ \t]+(?P<status>\S+)[ \t]+kod=(?P<kod>\S+)(?=\s|$)",
    re.MULTILINE,
)
NAZWA_LOGU_PROBY = "kreator-proba.log"
OSTRZEZENIE_KOSZTU = (
    "Cykl woła model AI i kosztuje. Szuka ofert, ocenia je i, zależnie od poziomu z kroku 6, dopisuje CV. "
    "Trwa dłużej niż próba i zapisuje oferty."
)
KLASY_STATUSU = {"ok": "is-ok", "blad": "is-err", "na_sucho": "is-dry"}
ADRES_FRAGMENTU = "fragment/start/7"
CO_S = 3
OPIS_MINI = (
    f"Pobiorę świeże oferty z jednego portalu i ocenię do {mini.ILE_OFERT} najnowszych modelem AI, aż zobaczysz pierwszy "
    "procent dopasowania. Trwa to zwykle kilka minut i kosztuje tyle, co ocena kilku ofert. Nic nie wysyłam."
)


def kroki_z_logu(tekst: str) -> dict:
    """{krok: (status, kod)} z wydruku cyklu; przy powtórzeniu kroku liczy się ostatni wiersz."""
    return {m["krok"]: (m["status"], m["kod"]) for m in WIERSZ.finditer(tekst) if m["krok"] != "koniec"}


def opis_wydruku(tekst: str) -> str:
    def etykiety(wiersz: re.Match) -> str:
        krok = KROKI_SZUKANIA[wiersz["krok"]]
        status = STATUSY_SZUKANIA.get(wiersz["status"], "stan nieznany")
        return f'{wiersz["czas"]} {krok}: {status}, kod={wiersz["kod"]}'

    return opis_dziennika(WIERSZ.sub(etykiety, tekst))


def tabela(tekst: str) -> str:
    """Tabela kroków cyklu z wydruku `tekst` albo pusty napis, gdy wydruk nie ma żadnego wiersza kroku."""
    kroki = kroki_z_logu(tekst)
    if not kroki:
        return ""
    wiersze = []
    for k, nazwa in KROKI_SZUKANIA.items():
        if k == "koniec":
            continue
        status_raw = kroki[k][0] if k in kroki else ""
        status_txt = STATUSY_SZUKANIA.get(status_raw, "stan nieznany") if k in kroki else "brak wyniku"
        kod_txt = kroki[k][1] if k in kroki else "–"
        kl = f' class="{KLASY_STATUSU[status_raw]}"' if status_raw in KLASY_STATUSU else ""
        wiersze.append(f"<tr{kl}><td>{nazwa}</td><td>{escape(status_txt)}</td><td>{escape(kod_txt)}</td></tr>")
    return (
        '<div class="dryrun-table-wrap kr-k7-tabela"><table class="dryrun-table" aria-label="Wynik kroków cyklu">'
        f'<thead><tr><th>Krok</th><th>Status</th><th>Kod</th></tr></thead><tbody>{"".join(wiersze)}</tbody></table></div>'
    )


def _przycisk_form(
    w,
    akcja: str,
    przycisk: str,
    klasa: str = "cv-btn-primary",
    ik: str = "wizard-play",
    rozmiar: int = 14,
    grubosc: float | None = 2.4,
) -> str:
    zn = escape(w.zn, quote=True)
    return (
        f'<form method="post" action="{akcja}"><input type="hidden" name="znacznik" value="{zn}">'
        f'<button class="{klasa}" type="submit">{ikona(ik, rozmiar, grubosc=grubosc)}<span>{przycisk}</span></button></form>'
    )


def _hero_proby(w) -> str:
    return (
        '<div class="kr-k7-stack">'
        '<div class="callout-box amber" role="note">'
        f'{ikona("wizard-alert-circle", 18, grubosc=2.2)}'
        '<div><span class="callout-title">Próba jest bezpłatna i nic nie wysyła do pracodawców</span>'
        "<span>Próba sprawdza, czy można pobrać oferty. Niczego nie zapisuje i nie wysyła. Trwa zwykle kilka sekund.</span>"
        "</div></div>"
        '<div class="field-input-row" style="justify-content:space-between;">'
        + _przycisk_form(w, "start/7", "Uruchom próbę na sucho", "cv-btn-primary kr-btn-proba")
        + '<span class="meta-note">Bez opłat za AI i bez zapisywania ofert</span>'
        "</div></div>"
    )


def _odswiez(tytul: str, opis: str) -> str:
    return (
        '<div class="progress-panel" role="status" aria-live="polite">'
        '<div class="progress-panel-head">'
        '<span class="progress-title-row">'
        '<span class="spinner" aria-hidden="true"></span>'
        f"<span><strong>{escape(tytul)}</strong> {escape(opis)}</span>"
        "</span>"
        f'<a class="cv-btn-outline cv-btn-sm" href="start/7">{ikona("refresh", 15)}<span>Odśwież</span></a>'
        "</div></div>"
    )


def _po_cyklu(kon, w, s: dict) -> str:
    kod = s.get("kod")
    wydruk = cykl.tekst_logu(kon)
    if kod == 0:
        return (
            '<div class="kr-k7-stack">'
            '<div class="callout-box green" role="status">'
            f'{ikona("wizard-check", 18, grubosc=2.4)}'
            f'<div><span class="callout-title">Cykl zakończył się (kod 0).</span>'
            f"<span>{escape(cykl.opis_kodu(0))}</span></div></div>"
            f"{tabela(wydruk)}"
            '<div class="kr-k7-akcje">'
            f'<a class="cv-btn-primary" href="">{ikona("sun", 17)}Przejdź do panelu</a>'
            "</div></div>"
        )
    return (
        '<div class="kr-k7-stack">'
        '<div class="callout-box red" role="alert">'
        f'{ikona("alert-triangle", 18)}'
        f'<div><span class="callout-title">Cykl nie zakończył się dobrze (kod {escape(str(kod))}).</span>'
        f"<span>{escape(cykl.opis_kodu(kod))}</span></div></div>"
        f'{tabela(wydruk)}<pre class="kr-log">{escape(opis_wydruku(cykl.koniec_logu(kon)))}</pre>'
        '<div class="callout-box amber" role="note">'
        f'{ikona("wizard-alert-circle", 18, grubosc=2.2)}<span>{escape(OSTRZEZENIE_KOSZTU)}</span></div>'
        '<div class="kr-k7-akcje">'
        + _przycisk_form(w, "start/7/cykl", "Uruchom cykl jeszcze raz", "cv-btn-primary", "refresh", 16, None)
        + f'<a class="cv-btn-outline" href="">{ikona("sun", 16)}Przejdź do panelu</a>'
        + "</div></div>"
    )


def _po_probie(kon, w, s: dict) -> str:
    return (
        '<div class="kr-k7-stack">'
        '<div class="callout-box green" role="status">'
        f'{ikona("wizard-check", 18, grubosc=2.4)}'
        '<div><span class="callout-title">Próba udała się: wszystko jest połączone.</span>'
        f'<span>Próba kończy się kodem {escape(str(s.get("kod")))}.</span></div></div>'
        f"{tabela(cykl.tekst_logu(kon, NAZWA_LOGU_PROBY))}"
        '<div class="callout-box amber" role="note">'
        f'{ikona("wizard-alert-circle", 18, grubosc=2.2)}<span>{escape(OSTRZEZENIE_KOSZTU)}</span></div>'
        '<div class="kr-k7-akcje">'
        + _przycisk_form(w, "start/7/mini", "Sprawdź kilka ofert", "cv-btn-primary kr-btn-mini")
        + _przycisk_form(w, "start/7/cykl", "Uruchom pierwszy prawdziwy cykl", "cv-btn-outline")
        + _przycisk_form(w, "start/7", "Powtórz próbę na sucho", "cv-btn-outline", "refresh", 16, None)
        + f'</div><p class="meta-note m-0">{escape(OPIS_MINI)}</p></div>'
    )


def _liczba(wartosc, podpis: str) -> str:
    return f'<div class="kr-liczba"><strong>{escape(str(wartosc))}</strong><span>{escape(podpis)}</span></div>'


def _po_mini(kon, w, s: dict) -> str:
    """Wynik mini-cyklu: liczby, najlepsza oferta z przyciskiem „Napisz pierwsze CV” albo przyczyna braku procentu."""
    kod, liczby = s.get("kod"), mini.wynik(kon) or {}
    najlepsza = liczby.get("najlepsza") if liczby.get("cykl") and kod == 0 else None
    kafle = (
        '<div class="kr-liczby" role="group" aria-label="Wynik sprawdzenia ofert">'
        + _liczba(liczby.get("pobrane", 0), "pobranych ofert")
        + _liczba(liczby.get("do_oceny", 0), "wziętych do oceny")
        + _liczba(liczby.get("z_procentem", 0), "z procentem dopasowania")
        + _liczba(f'{najlepsza["procent"]}%' if najlepsza else "–", "najlepsze dopasowanie")
        + "</div>"
    )
    ponow = _przycisk_form(w, "start/7/mini", "Sprawdź oferty jeszcze raz", "cv-btn-outline", "refresh", 16, None)
    if najlepsza:
        pola = "".join(
            f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">'
            for n, v in (("akcja", "napisz"), ("tab", najlepsza["tab"]), ("wiersz", najlepsza["id"]), ("znacznik", w.zn))
        )
        wyl = "" if w.aktywna else " disabled"
        opis = " · ".join(x for x in (najlepsza.get("tytul"), najlepsza.get("firma")) if x) or "Najlepsza oferta"
        return (
            '<div class="kr-k7-stack"><div class="callout-box green" role="status">'
            f'{ikona("wizard-check", 18, grubosc=2.4)}'
            f'<div><span class="callout-title">Pierwszy procent: {najlepsza["procent"]}%</span>'
            f"<span>{escape(opis)}</span></div></div>{kafle}"
            '<div class="kr-k7-akcje">'
            f'<form method="post" action="klik" data-bez-fragmentu="1">{pola}<button class="cv-btn-primary kr-btn-cv" type="submit" '
            f'data-zaczynam="Zaczynam…"{wyl}>{ikona("file-cv", 16)}<span>Napisz pierwsze CV</span></button></form>'
            f'<a class="cv-btn-outline" href="oferta/{najlepsza["tab"]}/{najlepsza["id"]}">{ikona("eye", 16)}Zobacz ofertę</a>'
            f"{ponow}</div>"
            '<p class="meta-note m-0">Powstanie CV i list do tej oferty. Nic nie zostanie wysłane.</p></div>'
        )
    if kod == 0:
        powod = (
            "Portal nie miał teraz nowych ofert z ostatniej godziny." if not liczby.get("do_oceny")
            else "Żadna ze sprawdzonych ofert nie dostała procentu (model odrzucił je albo nie ocenił)."
        )
        return (
            '<div class="kr-k7-stack"><div class="callout-box amber" role="status">'
            f'{ikona("wizard-alert-circle", 18, grubosc=2.2)}'
            f'<div><span class="callout-title">Sprawdzenie zakończone bez procentu.</span><span>{powod} '
            "Spróbuj ponownie za chwilę albo uruchom pełny cykl.</span></div></div>"
            f"{kafle}{tabela(cykl.tekst_logu(kon))}"
            f'<div class="kr-k7-akcje">{ponow}'
            + _przycisk_form(w, "start/7/cykl", "Uruchom pierwszy prawdziwy cykl", "cv-btn-outline")
            + "</div></div>"
        )
    return (
        '<div class="kr-k7-stack"><div class="callout-box red" role="alert">'
        f'{ikona("alert-triangle", 18)}'
        f'<div><span class="callout-title">Sprawdzenie ofert nie udało się (kod {escape(str(kod))}).</span>'
        f"<span>{escape(cykl.opis_kodu(kod))}</span></div></div>"
        f'{tabela(cykl.tekst_logu(kon))}<pre class="kr-log">{escape(opis_wydruku(cykl.koniec_logu(kon)))}</pre>'
        f'<div class="kr-k7-akcje">{ponow}</div></div>'
    )


def _aktualny_cykl(kon, s_proba) -> dict | None:
    """Stan cyklu, o ile jest zakończony i nie starszy od ostatniej próby (po nowej próbie pokazujemy próbę)."""
    s = cykl.stan(kon)
    if not s or not s.get("koniec"):
        return None
    return s if not s_proba or s["start"] >= s_proba["start"] else None


def formularz(w) -> str:
    """Treść kroku 7 (wewnątrz karty kroku) zależnie od stanu próby i cyklu."""
    kon = w.kon
    if proba.trwa(kon):
        return _odswiez("Próba trwa.", "Zwykle zajmuje kilka sekund.")
    if cykl.trwa(kon):
        if (cykl.stan(kon) or {}).get("mini"):
            return _odswiez("Sprawdzam kilka ofert.", "Zwykle zajmuje kilka minut. Wynik pojawi się tutaj sam.") + tabela(cykl.tekst_logu(kon))
        return _odswiez("Cykl trwa.", "Zajmuje dłużej niż próba. Odśwież, żeby zobaczyć koniec.")
    s_proba = proba.stan(kon)
    s_cykl = _aktualny_cykl(kon, s_proba)
    if s_cykl:
        return _po_mini(kon, w, s_cykl) if s_cykl.get("mini") else _po_cyklu(kon, w, s_cykl)
    if s_proba and s_proba.get("koniec") and s_proba.get("kod") == 0:
        return _po_probie(kon, w, s_proba)
    if s_proba and s_proba.get("koniec"):
        kod = s_proba.get("kod")
        wyjasnienie = f" {escape(cykl.opis_kodu(kod))}" if kod in (2, cykl.KOD_BLOKADY) else ""
        return (
            '<div class="kr-k7-stack">'
            '<div class="callout-box red" role="alert">'
            f'{ikona("alert-triangle", 18)}'
            f'<div><span class="callout-title">Próba nie udała się (kod {escape(str(kod))}).</span>'
            f"<span>{wyjasnienie} Ostatnie linie wydruku:</span></div></div>"
            f"{tabela(cykl.tekst_logu(kon, NAZWA_LOGU_PROBY))}"
            f'<pre class="kr-log">{escape(opis_wydruku(proba.koniec_logu(kon)))}</pre>'
            '<div class="kr-k7-akcje">'
            + _przycisk_form(w, "start/7", "Uruchom próbę na sucho", "cv-btn-primary kr-btn-proba")
            + "</div></div>"
        )
    return _hero_proby(w)


def trwa(kon) -> bool:
    return proba.trwa(kon) or cykl.trwa(kon)


def fragment(w) -> dict:
    """Treść kroku 7 dla `fragment/start/7`; po zakończeniu biegu panel odświeża cały ekran (stopka i pasek kroków)."""
    dalej = trwa(w.kon)
    return {"html": formularz(w), "dalej": dalej, "odswiez_ekran": not dalej}
