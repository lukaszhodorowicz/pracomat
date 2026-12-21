"""Renderowanie komórek i wierszy tabeli ofert ekranu `/oferty` (makieta `docs/wyglad-2026-12/oferty.html`).

Zawiera mini-kartę oceny (`.score-card`), wskaźnik stanu (`.status-indicator`) z powodem w `data-tooltip`,
komórkę trybu pracy i lokalizacji, równe prostokątne przyciski akcji w wierszu oraz stronicowanie `.pagination`.
"""

from __future__ import annotations

from html import escape

from automat import agent_oferty, dzis_szczegoly, odlozone, oferta_brak_linku as obl, oferta_wybor_linku as owl, ponow_triaz_panel, postep_pisania, powrot
from automat import oferta_publikacja as opublikowana
from automat import oferty_filtry as f
from automat import oferty_karta as k
from automat import oferty_magazyn as om
from automat import oferty_stan as ostan
from automat import rama, stan as st, stan_oferty_opis as opis_stanu
from automat.ikony import ikona as ikona_tabler
from automat.oferty_sekcje import dubel_blok
from automat.oferty_komorki import czas as czas, komorka_stawki, komorka_trybu

WOLNE = ostan.WOLNE_DO_NAPISANIA
KOLORY_PORTALI = {
    "linkedin": "#0a66c2",
    "pracuj": "#2563eb",
    "justjoin": "#db2777",
    "rocketjobs": "#4f46e5",
    "nofluffjobs": "#0d9488",
    "euremotejobs": "#0f766e",
    "himalayas": "#4f46e5",
    "jobicy": "#0284c7",
    "remoteok": "#d97706",
    "weworkremotely": "#dc2626",
    "workingnomads": "#2563eb",
    "n8n_zlecenia": "#ea580c",
    "remoterocketship": "#7c3aed",
}
KOLOR_PORTALU_DOMYSLNY = "#64748b"

_IKONA_OCENY: dict[str, tuple[str, int, float]] = {
    "fit": ("check", 13, 2.8),
    "confirm": ("alert-circle", 13, 2.4),
    "below": ("minus", 13, 2.4),
    "mismatch": ("x", 12, 2.5),
    "unrated": ("circle-question", 13, 2.3),
}


def _wariant_oceny(slowo: str, procent: float) -> str:
    if procent < 0:
        return "unrated"
    return {
        "Pasuje": "fit",
        "Do potwierdzenia": "confirm",
        "Poniżej progu": "below",
        "Nie pasuje": "mismatch",
    }.get(slowo, "unrated")


def znacznik_oceny(o: dict, progi=None) -> str:
    """Mini-karta kolumny „Ocena” (`.score-card`) z procentem, ikoną, werdyktem, paskiem i `data-tooltip`."""
    werdykt = om.ocena_slowem(o.get("triaz", ""), o.get("powod_odsiewu", ""))
    slowo = "Bez oceny" if werdykt == "Bez oceny" else om.ocena_oferty(o, progi)
    procent = f.ocena_procent(o)
    wariant = _wariant_oceny(slowo, procent)
    ik_nazwa, ik_rozmiar, ik_grubosc = _IKONA_OCENY[wariant]
    ik = ikona_tabler(ik_nazwa, ik_rozmiar, grubosc=ik_grubosc)
    if wariant != "unrated":
        zaokr = round(procent)
        szer = min(100, max(0, zaokr))
        val_html = f'<span class="score-card-val">{zaokr}%</span>'
        bar_style = f"width:{szer}%"
        if slowo == "Poniżej progu":
            aria = f"Poniżej progu ({zaokr}%)"
            tip_tekst = f"Poniżej progu ({zaokr}%) — ocena poniżej ustawionego progu dopasowania"
        else:
            aria = f"{zaokr}% — {slowo}"
            tip_tekst = f"Dopasowanie {zaokr}% — {slowo}"
    else:
        val_html = '<span class="score-card-val">—</span>'
        bar_style = "width:0"
        aria = "Bez oceny"
        tip_tekst = (
            "Brak wyniku automatycznej oceny dla ogłoszenia"
            if slowo == "Bez oceny"
            else f"Werdykt automatu: {slowo}"
        )
    etykieta = "Bez oceny" if wariant == "unrated" else "Do potw." if wariant == "confirm" else slowo
    tip = rama.atrybuty_podpowiedzi(tip_tekst, "top")
    return (
        f'<div class="score-card {wariant}" aria-label="{escape(aria, quote=True)}"{tip}>'
        f'<div class="score-card-top">{val_html}<span class="score-card-icon">{ik}</span></div>'
        f'<div class="score-card-label">{escape(etykieta)}</div>'
        f'<div class="score-card-bar"><div class="score-card-bar-fill" style="{bar_style}"></div></div>'
        "</div>"
    )


def _ton_stanu(klasa_stanu: str, stan: str) -> tuple[str, str]:
    if stan in ostan.STANY_W_TRAKCIE:
        return "blue", '<span class="cv-pulse-dot is-blue is-running" aria-hidden="true"></span>'
    if stan == st.CV_GOTOWE or "bg-green-lt" in klasa_stanu:
        return "green", ikona_tabler("circle-check", 15, grubosc=2.3)
    if "bg-yellow-lt" in klasa_stanu:
        return "amber", ikona_tabler("alert-circle", 15, grubosc=2.3)
    if "bg-purple-lt" in klasa_stanu:
        return "purple", ikona_tabler("send", 14, grubosc=2.2)
    if "bg-blue-lt" in klasa_stanu or "bg-azure-lt" in klasa_stanu:
        return "blue", ikona_tabler("send" if stan == st.DO_WYSYLKI else "clock", 15, grubosc=2.2)
    return "gray", ikona_tabler("x" if stan == st.ODRZUCONA else "ban", 14, grubosc=2.3 if stan == st.ODRZUCONA else 2.2)


def _powod_podpowiedzi(o: dict, stan: str, powod: str) -> tuple[str, bool, bool]:
    d = opis_stanu.opisz(stan, powod, o=o)
    powod_odsiewu = str(o.get("powod_odsiewu") or "").strip()
    if stan in (st.ZATRZYMANA, st.CZEKA, st.DECYZJA):
        tresc = " ".join(x for x in (d.co_sie_stalo, d.co_zrobic) if x)
        return tresc or d.znaczek, True, True
    if stan == st.CV_GOTOWE and d.brak_linku:
        return " ".join(x for x in (d.co_sie_stalo, d.co_zrobic) if x), True, True
    if ostan.klucz(o, stan) == "pominieta":
        if powod_odsiewu:
            return powod_odsiewu, True, False
        if powod:
            return powod, True, False
        return d.co_sie_stalo or d.znaczek, True, False
    tresc = " ".join(x for x in (d.co_sie_stalo, d.co_zrobic) if x)
    return tresc or d.znaczek, False, False


def _wskaznik_stanu(o: dict, stan: str, powod: str, tekst_stanu: str, klasa_stanu: str, *, tylko_kanal: bool = False) -> tuple[str, str, bool]:
    ton, ik_html = _ton_stanu(klasa_stanu, stan)
    tip_tekst, ma_powod, bursztyn = (owl.ZDANIE_WYBIERZ, True, True) if tylko_kanal else _powod_podpowiedzi(o, stan, powod)
    klasa = f"status-indicator {ton} has-reason" if ma_powod else f"status-indicator {ton}"
    tab = ' tabindex="0"' if ma_powod else ""
    info_ik = (
        f'<span class="status-indicator-info" aria-hidden="true">{ikona_tabler("info-circle", 12, grubosc=2.2)}</span>'
        if ma_powod
        else ""
    )
    html = (
        f'<span class="{klasa}"{tab}{rama.atrybuty_podpowiedzi(tip_tekst, "top")}>'
        f'<span class="status-indicator-icon">{ik_html}</span>'
        f'<span class="status-text">{escape(tekst_stanu)}</span>{info_ik}</span>'
    )
    return html, (tip_tekst if ma_powod else ""), bursztyn


def _przycisk_napisz(o: dict, zn: str, aktywna: bool, wariant: str = "write", *, odrzucona: bool = False) -> str:
    mimo = wariant == "secondary"
    etykieta = "Pisz mimo to" if mimo else "Pisz CV"
    akcja = ostan.AKCJA_PISZ_PO_ODRZUCENIU if odrzucona else "mimo" if mimo else "napisz"
    tip = "Cofa odrzucenie i zleca napisanie CV oraz listu." if odrzucona else k.OPISY[akcja]
    ik = "" if mimo else ikona_tabler("pencil", 15)
    klasa = f"row-action-btn {wariant} cv-act-btn cv-act-napis"
    atryb = (
        f' aria-label="{escape(etykieta, quote=True)}"'
        f'{rama.atrybuty_podpowiedzi(tip, "top")}'
        if aktywna
        else f' aria-label="{escape(etykieta, quote=True)}" disabled title="podgląd bez zapisu (--na-sucho)"'
    )
    return (
        '<form method="post" action="klik" class="cv-act-form">'
        f"{k._ukryte(akcja, o, zn)}"
        f'<button type="submit" class="{klasa}" data-zaczynam="Zaczynam…"{atryb}>'
        f'{ik}<span class="cv-btn-label">{escape(etykieta)}</span></button>'
        "</form>"
    )


def _link_postepu(w, o: dict, adres: str, stan: str) -> str:
    if stan in (st.DO_WYSYLKI, st.W_WYSYLCE):
        procent = 100
    else:
        kroki = postep_pisania.kroki(w.s, o["tab"], o["id"])
        gotowe = sum(krok["stan"] == "gotowe" for krok in kroki)
        procent = round(100 * gotowe / len(kroki)) if kroki else 0
    tip = rama.atrybuty_podpowiedzi("Zobacz aktualny postęp na stronie oferty", "top")
    return (
        f'<a href="{adres}" class="row-action-btn progress"{tip}>Postęp {procent}%'
        f'<span class="btn-progress-track" aria-hidden="true"><span class="btn-progress-fill" style="width:{procent}%"></span></span></a>'
    )


def _link_akcji(adres: str, styl: str, ik: str, napis: str, tip: str) -> str:
    return (
        f'<a href="{adres}" class="row-action-btn {styl}"{rama.atrybuty_podpowiedzi(tip, "top")}>'
        f"{ikona_tabler(ik, 14)}{escape(napis)}</a>"
    )


def _akcja_wiersza(w, o: dict, stan: str, adres_oferty: str, powod: str, *, tylko_kanal: bool = False) -> tuple[str, str]:
    if o.get("zakladka") == "odlozone":
        btn = dzis_szczegoly.formularz_klik(
            odlozone.PRZYWROC,
            o,
            w.zn,
            w.aktywna,
            klasa="row-action-btn secondary",
            klasa_form="cv-act-form",
            atrybuty=rama.atrybuty_podpowiedzi("Przywróć ofertę z odłożonych", "top"),
        )
        return btn, ""
    odrzucona = ostan.klucz(o, stan) == "odrzucona"
    if odrzucona or (stan in WOLNE and not om.zajeta(o)):
        napis, wolno = dubel_blok(w, o, z_aktualizacja=False)
        if not wolno:
            return "", f'<div class="cv-dubel">{napis}</div>' if napis else ""
        pominieta = stan == st.POMINIETA or om.pominieta_w_magazynie(o)
        wariant = "secondary" if pominieta or odrzucona else "write"
        return _przycisk_napisz(o, w.zn, w.aktywna, wariant, odrzucona=odrzucona), ""
    if stan == st.CV_GOTOWE:
        if obl.odczytaj(None, powod):
            return _link_akcji(adres_oferty + owl.KOTWICA, "primary", "external-link", "Podaj link", "CV gotowe — podaj link do formularza na stronie oferty"), ""
        return _link_akcji(adres_oferty + "#oferta-decyzja", "primary", "send", "Wyślij CV", "Przejrzyj gotowe CV i wyślij ze strony oferty"), ""
    if tylko_kanal:
        return _link_akcji(adres_oferty + owl.KOTWICA, "attention", "link", owl.ETYKIETA_WYBIERZ, owl.ZDANIE_WYBIERZ), ""
    if stan in (st.CZEKA, st.DECYZJA, st.ZATRZYMANA):
        tip = (
            "Sprawdź powód zatrzymania i zdecyduj, co dalej" if stan == st.ZATRZYMANA
            else "Otwórz ofertę, aby odpowiedzieć i dokończyć CV"
        )
        return _link_akcji(adres_oferty, "attention", "message-square", "Odpowiedz", tip), ""
    if stan in ostan.STANY_W_TRAKCIE:
        return _link_postepu(w, o, adres_oferty, stan), ""
    return _link_akcji(adres_oferty, "secondary", "file-text", "Teczka", "Otwórz teczkę oferty"), ""


def wiersz(w, o: dict, stany: dict, wroc: str = "") -> str:
    """Wiersz 7-kolumnowej tabeli; `wroc` to adres listy z filtrami, żeby ekran oferty umiał do niej wrócić."""
    wpis = stany.get((o["tab"], o["id"]))
    stan = wpis["stan"] if isinstance(wpis, dict) else (wpis or o.get("stan") or st.NOWA)
    powod = wpis.get("powod", "") if isinstance(wpis, dict) else str(o.get("powod") or "")
    dzien, godzina = czas(o.get("pobrano", ""))
    kiedy = f"{dzien}, {godzina}" if (dzien and godzina) else (dzien or "–")
    stawka = komorka_stawki(str(o.get("salary") or "").strip())
    tekst_stanu, klasa_stanu = ostan.plakietka_stanu(o, stan, powod)
    tekst_stanu = opis_stanu.etykieta_tabeli(stan, ostan.klucz(o, stan), tekst_stanu)
    if o.get("zakladka") == "odlozone":
        tekst_stanu, klasa_stanu = "Odłożona", "badge bg-secondary-lt"
    tylko_kanal = stan == st.DECYZJA and owl.tylko_pytanie_o_adres(w.teczki_ofert.get((o["tab"], o["id"])))
    stan_html, powod_cue, bursztyn_cue = _wskaznik_stanu(o, stan, powod, tekst_stanu, klasa_stanu, tylko_kanal=tylko_kanal)
    if trwa := postep_pisania.aktywny(w.s, o["tab"], o["id"]):
        stan_html = (
            '<span class="spinner-border spinner-border-sm" role="status" aria-label="krok w toku"></span> '
            f'{escape(trwa["nazwa"])} · {escape(postep_pisania.szczegoly(trwa, w.kon))}'
        )
        powod_cue = bursztyn_cue = ""
        if stan not in postep_pisania.W_TOKU:
            stan = st.CV_W_TOKU

    adres_oferty = escape(powrot.do_oferty(o["tab"], o["id"], wroc), quote=True)
    glowna_akcja, dubel_html = _akcja_wiersza(w, o, stan, adres_oferty, powod, tylko_kanal=tylko_kanal)
    zapytaj = agent_oferty.przycisk(
        o, w.zn, w.aktywna, podpis="", klasa="cv-act-btn btn-assistant-icon", tooltip="Zapytaj agenta o tę ofertę"
    )

    cue_html = ""
    if powod_cue:
        cue_kl = "reason-cue amber" if bursztyn_cue else "reason-cue"
        cue_ik = ikona_tabler("alert-circle" if bursztyn_cue else "info-circle", 12, grubosc=2.3 if bursztyn_cue else 2.2)
        cue_html = (
            f'&#8288;<span class="reason-cue-glue">&#8288;<span class="{cue_kl}" tabindex="0" '
            f'aria-label="{escape(powod_cue, quote=True)}"'
            f'{rama.atrybuty_podpowiedzi(powod_cue, "top")}>{cue_ik}</span></span>'
        )

    portal_kl = o.get("portal", "")
    portal_nazwa = f.nazwa_portalu(portal_kl)
    portal_kolor = KOLORY_PORTALI.get(portal_kl, KOLOR_PORTALU_DOMYSLNY)
    meta_czesci = []
    if firma := str(o.get("firma") or "").strip():
        meta_czesci.append(f'<span class="company-name">{escape(firma)}</span>')
    if portal_nazwa:
        meta_czesci.append(
            f'<span class="portal-inline"><span class="portal-dot" style="background:{portal_kolor}" aria-hidden="true"></span>'
            f"{escape(portal_nazwa)}</span>"
        )
    meta_czesci.append(f'<span class="offer-id-tag">#{int(o["id"])}</span>')

    return (
        '<tr class="wiersz-oferty">'
        f"<td>{znacznik_oceny(o, w.kon)}</td>"
        f'<td><div class="role-cell">'
        f'<div class="role-title-row"><a class="tytul" href="{adres_oferty}">'
        f'{escape(o.get("tytul") or "(bez tytułu)")}</a>{cue_html}</div>'
        f'<div class="company-sub">{"<span>·</span>".join(meta_czesci)}</div>{dubel_html}</div></td>'
        f"<td>{komorka_trybu(o)}</td>"
        f'<td class="num">{stawka}</td>'
        f"<td>{stan_html}</td>"
        f'<td class="num cv-oferty-data"><span class="date-cell">{escape(kiedy)}</span>{opublikowana.linia_tabeli(o)}</td>'
        f'<td class="col-actions"><div class="actions-cell cv-acts">{glowna_akcja}{zapytaj}{ponow_triaz_panel.checkbox(w, o, stan)}</div></td>'
        "</tr>"
    )

