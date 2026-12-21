"""Karta szczegółów wybranej oferty na ekranie Dziś (`/`): ocena, cytat, kryteria ✓/✗/? i przyciski POST `/klik`.

Wszystkie akcje wysyłają te same formularze POST `/klik` ze spisu 2.2 (bez list rozwijanych `<select>`).
Ikona „Zapytaj agenta” to `message-question`, a „Odrzuć ofertę” (ikona `x`) otwiera okno (modal Tablera) wyboru powodu.
"""

from __future__ import annotations

import datetime
import re
from html import escape

from automat import (
    agent_oferty, dubel, dubel_teksty, dzis_kryteria, odrzuc_modal, oferta_brak_linku as obl,
    ogloszenie_wygaslo as ogw, oferta_tresc, oferty_filtry as of,
    odswiez, oferty_karta as ok, postep_karta, postep_pisania, stan as st, stan_oferty_opis as opis_stanu,
    strona_dubel as sd, strona_karty as sk,
)
from automat.ikony import ikona
from automat import oferta_wysle_sam as wysle_sam, powrot, wysylka_obsluga as wo
from automat.oferta_kanal_karta import karta_zatrzymania_kanalu
from automat.strona_szablon import formatuj_date
from automat.strona_teczki import akcje_oferty
from automat.strona_widok import Widok

RX_DATA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def plakietka_oferty(o: dict) -> tuple[str, str]:
    """(napis, klasa CSS) znaczka stanu dla oferty na ekranie Dziś, z jednego źródła (`stan_oferty_opis`)."""
    if ogw.wygaslo(o):
        return ogw.ZNACZEK, "badge bg-secondary-lt"
    if o["stan"] in (st.DECYZJA, st.CV_GOTOWE, st.PROBA, st.ZATRZYMANA, st.CZEKA, *postep_pisania.W_TOKU):
        a = o.get("aplikacja") or {}
        d = opis_stanu.opisz(o["stan"], str(a.get("powod") or ""), kat=o.get("teczka"), o=o)
        return d.znaczek, f"badge {d.klasa_znaczka}"
    if o.get("ocena_klucz") == "do-potwierdzenia":
        d = opis_stanu.opisz(st.NOWA, klucz="do_potwierdzenia", o=o)
        return d.znaczek, f"badge {d.klasa_znaczka}"
    return "", ""

AKCJA_PRZYCISK: dict[str, tuple[str, str, str]] = {
    "odloz_starsze": ("Odłóż wszystkie", "clock", "btn btn-sm"),
    "przywroc_odlozona": ("Cofnij odłożenie", "refresh", "btn btn-sm"),
    "napisz": ("Napisz CV", "file-cv", "btn btn-primary"),
    "aktualizuj": ("Zaktualizuj CV", "file-cv", "btn btn-primary"),
    "mimo": ("Napisz mimo to", "file-cv", "btn btn-primary"),
    "wznow": ("Wznów pisanie", "refresh", "btn btn-primary"),
    "pisz_mimo_to": ("Pisz mimo to", "file-cv", "btn btn-primary"),
    "zapytaj": ("Zapytaj agenta", "message-question", "btn"),
    "odrzuc": ("Odrzuć ofertę", "x", "btn btn-ghost-danger"),
    "wyslij": ("Wyślij", "send", "btn btn-primary"),
    "proba": ("Spróbuj bez wysyłania", "eye", "btn"),
    "reczna": ("Wyślę sam", "send", "btn"),
    "sam": ("Wyślę sam", "user-check", "btn btn-primary"),
    "cofnij": ("Cofnij", "x", "btn"),
    "poszlo": ("Poszło", "check", "btn btn-primary"),
    "nie_poszlo": ("Nie poszło", "alert-triangle", "btn"),
    "zalicz": ("Zalicz system", "check", "btn"),
}


def rozdziel_powod_i_cytat(tekst: str) -> tuple[str, str]:
    """Rozdziela `powod_odsiewu` na (powód, cytat z ogłoszenia) według zapisanego znacznika CYTAT."""
    powod_linie: list[str] = []
    cytat = ""
    for linia in str(tekst or "").splitlines():
        s = linia.strip()
        if not s:
            if powod_linie and powod_linie[-1] != "":
                powod_linie.append("")
            continue
        low = s.lower()
        if low.startswith("cytat:"):
            c = s.split(":", 1)[1].strip().strip('„”"«»\'')
            if c:
                cytat = c
        elif not low.startswith("zadanie:"):
            powod_linie.append(s)
    return "\n".join(powod_linie).strip(), cytat


def _data_krotka(dzien_iso: str, dzis: datetime.date) -> str:
    return formatuj_date(dzien_iso) if RX_DATA_ISO.fullmatch(str(dzien_iso or "")) else ""


def formularz_klik(
    akcja: str,
    o: dict,
    zn: str,
    aktywna: bool,
    napis: str = "",
    powod: str = "",
    *,
    etykieta: str = "",
    seria: bool = False,
    z_ikona: bool | None = None,
    klasa: str = "",
    klasa_form: str = "",
    atrybuty: str = "",
) -> str:
    """Jeden formularz POST `klik` z przyciskiem Tablera i ikoną Tabler Icons; `etykieta` zmienia tylko napis na przycisku."""
    if akcja == "zapytaj":
        return agent_oferty.przycisk(o, zn, aktywna)
    if akcja == "sam_formularz":  # odnośnik do karty wysyłki w Teczce (formularz pracodawcy i pliki)
        return wysle_sam.odnosnik(o, klasa or "btn btn-primary")
    dom_et, ik_nazwa, dom_klasa = AKCJA_PRZYCISK[akcja]
    etykieta = etykieta or (napis[:1].upper() + napis[1:] if akcja in ("zalicz", "wznow", "pisz_mimo_to") and napis else dom_et)
    etykieta = wo.etykieta_akcji(akcja, napis, etykieta)
    kl_btn = klasa or dom_klasa
    pokaz_ikone = (not seria) if z_ikona is None else z_ikona
    pola = [("akcja", akcja), ("tab", o["tab"]), ("wiersz", o["id"]), ("znacznik", zn)]
    if seria:
        pola.append(("seria", "1"))
    if powod:
        pola.append(("powod", powod))
    ukryte = "".join(f'<input type="hidden" name="{n}" value="{escape(str(v), quote=True)}">' for n, v in pola)
    wyl = "" if aktywna else ' disabled title="podgląd bez zapisu (--na-sucho)"'
    zacz = ' data-zaczynam="Zaczynam…"' if akcja in postep_karta.AKCJE_PISANIA else ""
    form_attr = f' class="{escape(klasa_form, quote=True)}"' if klasa_form else ""
    extra = f" {atrybuty}" if atrybuty else ""
    ik = ikona(ik_nazwa, 20) if pokaz_ikone else ""
    return (
        f'<form method="post" action="klik"{form_attr}>{ukryte}'
        f'<button type="submit" class="{escape(kl_btn, quote=True)}"{extra}{zacz}{wyl}>{ik}{escape(etykieta)}</button></form>'
    )


def _blok_wygaslo(o: dict) -> str:
    cytat = ogw.cytat_wygasniecia(o)
    return (
        '<div class="cv-dzis-status warn">'
        f'<p class="cv-dzis-status-line">{ikona("alert-triangle", 18)}{escape(ogw.ZNACZEK)}</p>'
        f'<p style="margin:0">{escape(ogw.ZDANIE)}</p>'
        f'<p class="text-secondary" style="margin:0;font-size:13px">Powód: {escape(cytat)}</p>'
        + "</div>"
    )


def _status_i_akcje(w: Widok, o: dict, wroc: str = "") -> tuple[str, list[tuple[str, str]], bool]:
    if ogw.wygaslo(o):
        return _blok_wygaslo(o), [], True
    if o["rodzaj"] == "aplikacja":
        a = o["aplikacja"]
        stan = a["stan"]
        if postep_pisania.w_toku(w.s, a):
            return postep_karta.blok_postepu(w, o["tab"], o["id"], a), [("zapytaj", "Zapytaj agenta")], False
        surowy = str(a.get("powod") or "").strip()
        if opis_stanu.czy_pokazac_link_w_postepie(stan, surowy):
            return postep_karta.blok_postepu(w, o["tab"], o["id"], a), [("zapytaj", "Zapytaj agenta")], False
        kroki = w.s.kroki_oferty(o["tab"], o["id"])
        d = opis_stanu.opisz(stan, surowy, kroki, o.get("teczka"), o=o)
        if d.krok_kanal:
            blok = karta_zatrzymania_kanalu(
                d, o["tab"], o["id"], w.zn, w.aktywna, w.powody, jako_karta=True, id_prefiks="dzis-kanal"
            )
            return blok, [("zapytaj", "Zapytaj agenta")], False
        if d.brak_linku:
            blok = obl.karta_braku_linku(d.brak_linku, o["tab"], o["id"], w.zn, w.aktywna, o=o, id_prefiks="dzis-brak-linku")
            return blok, [("zapytaj", "Zapytaj agenta"), ("odrzuc", "Odrzuć ofertę")], True
        if d.powtorka:
            blok = obl.karta_powtorki(d.powtorka, wroc=wroc)
            return blok, [("zapytaj", "Zapytaj agenta"), ("odrzuc", "Odrzuć ofertę")], True
        podpis = " ".join(c for c in (d.co_sie_stalo, d.co_zrobic) if c) if stan in (st.ZATRZYMANA, st.CZEKA) else ""
        linki = []
        if d.ma_cv:
            linki.append(f'<a href="{escape(powrot.do_oferty(o["tab"], o["id"], wroc), quote=True)}">Zobacz CV i list</a>')
        if stan == st.CZEKA:
            linki.append('<a href="baza/pytania">Odpowiedz na pytania</a>')
        if "zaloguj_ponownie" in d.akcje:
            linki.append('<a href="ustawienia/modele#chatgpt-codex" class="btn btn-primary btn-sm">Zaloguj ponownie</a>')
        linki_html = f'<div style="display:flex;gap:14px;flex-wrap:wrap">{" ".join(linki)}</div>' if linki else ""
        blok = (
            postep_karta.blok_postepu(w, o["tab"], o["id"], a, wroc=wroc) + linki_html
            if stan == st.DECYZJA or (stan in (st.CV_GOTOWE, st.CZEKA) and kroki)
            else postep_karta.blok_zatrzymania(w, o["tab"], o["id"], a, "dzis-postep")
        ) or (
            f'<div class="cv-dzis-status {d.klasa_karty}">'
            f'<p class="cv-dzis-status-line">{ikona(d.ikona, 18)}{escape(d.znaczek)}</p>'
            + (f'<p style="margin:0">{escape(podpis)}</p>' if podpis else "")
            + linki_html
            + "</div>"
        )
        akcje = akcje_oferty(w.s, o, w.poziom, w.milczenie, w.z_panelu, kat=o.get("teczka"), kon=w.kon)
        bez_odrzuc = [(ak, n) for ak, n in akcje if ak != "odrzuc"]
        odrzuc = [(ak, n) for ak, n in akcje if ak == "odrzuc"]
        return blok, [*bez_odrzuc, ("zapytaj", "Zapytaj agenta"), *odrzuc], bool(odrzuc)

    t = sd.trafienie(w, o)
    blok, wolno_napisz, dodatkowe = "", True, []
    if t is not None:
        prog = w.kon.dane.get("dni_aktualizacji_cv", dubel.DNI_DOMYSLNIE)
        odn = (
            f' <a href="{escape(powrot.do_oferty(t.tab, t.wiersz, wroc), quote=True)}">'
            f'{"Zobacz CV i list" if t.rodzaj == "cv_napisane" else "Zobacz"}</a>'
            if t.tab is not None and t.wiersz is not None
            else ""
        )
        blok = (
            '<div class="cv-dzis-status warn">'
            f'<p class="cv-dzis-status-line">{ikona("info-circle", 18)}{escape(dubel_teksty.opis(t, prog))}{odn}</p></div>'
        )
        wolno_napisz = t.rodzaj == "podobne"
        if t.rodzaj == "cv_napisane":
            dodatkowe.append(("aktualizuj", "Zaktualizuj CV"))

    akcje = [
        *(("napisz", "Napisz CV") for _ in range(1) if wolno_napisz),
        *dodatkowe,
        ("zapytaj", "Zapytaj agenta"),
        ("odrzuc", "Odrzuć ofertę"),
    ]
    return blok, akcje, True


def szczegoly_oferty(w: Widok, o: dict, wroc: str = "", *, adres_listy: str = "./") -> str:
    """Prawa karta ekranu Dziś: pełne szczegóły wybranej oferty, kryteria i akcje."""
    portal_nazwa = of.nazwa_portalu(o.get("portal", ""))
    data_str = _data_krotka(o.get("dzien", ""), w.dzis_warszawa)
    meta_tekst = f"{portal_nazwa} · znaleziona {data_str}" if data_str else portal_nazwa
    et, kl_s = plakietka_oferty(o)
    stan_plak = f'<span class="{kl_s}">{escape(et)}</span>' if et else ""
    stan_plak = odswiez.stan_zywy(o["tab"], o["id"], "dzis-plakietka", stan_plak)

    oc = o["ocena_num"]
    etykieta_oceny = f"Poniżej progu ({oc:.0f}%)" if 0 <= oc < of.progi_oceny(w.kon)[1] else f"{oc:.0f}%"
    ocena_blok = (
        f'<div style="text-align:right"><div class="{of.klasa_oceny(oc, w.kon)} cv-dzis-score-big">{etykieta_oceny}</div>'
        '<div class="text-secondary" style="font-size:12px;margin-top:4px">dopasowanie</div></div>'
        if oc >= 0
        else ""
    )

    miejsce_txt = ok.miejsce(o)
    pensja_txt = str(o.get("salary") or "").strip()
    plakietki = []
    if miejsce_txt:
        plakietki.append(f'<span class="badge bg-azure-lt cv-dzis-badge">{ikona("map-pin", 16)}{escape(miejsce_txt)}</span>')
    plakietki.append(
        f'<span class="badge {"bg-green-lt" if pensja_txt else "bg-secondary-lt"} cv-dzis-badge">'
        f'{ikona("cash", 16)}{escape(pensja_txt or "Firma nie podała")}</span>'
    )

    dlaczego_t, braki_t = sk.ocena_z_teczki(o.get("teczka"))
    powod_ods, cytat = rozdziel_powod_i_cytat(o.get("powod_odsiewu", ""))
    if not cytat and o.get("cytat"):
        cytat = str(o["cytat"]).strip().strip('„”"«»\'')
    dlaczego = dlaczego_t or powod_ods
    if not dlaczego and not ogw.wygaslo(o):
        dlaczego = "Szczegółowa ocena powstanie razem z CV."
    braki_html = (
        f'<p class="text-secondary" style="margin:0;font-size:14px"><b>Czego może brakować:</b> {escape(braki_t)}</p>'
        if braki_t
        else ""
    )
    cytat_html = f'<blockquote class="cv-dzis-quote">„{escape(cytat)}”</blockquote>' if cytat else ""

    status_html, akcje, z_powodami = _status_i_akcje(w, o, wroc)
    modal_id = odrzuc_modal.id_modala(o)
    przyciski_html = "".join(
        odrzuc_modal.przycisk(modal_id, w.aktywna, klasa="btn btn-ghost-danger", rozmiar_ikony=20)
        if ak == "odrzuc"
        else formularz_klik(ak, o, w.zn, w.aktywna, napis)
        for ak, napis in akcje
    )
    modal_html = odrzuc_modal.modal(o, w.zn, w.aktywna, w.powody, modal_id) if z_powodami else ""
    url = str(o.get("url") or o.get("kanal_url") or "")
    link_ogl = (
        f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" class="cv-dzis-ext">'
        f'Otwórz ogłoszenie{ikona("external-link", 16)}</a>'
        if url.startswith(("http://", "https://"))
        else ""
    )
    return (
        '<article class="card cv-dzis-detail" id="cv-dzis-podglad"><div class="card-body cv-dzis-detail-body">'
        f'<a href="{escape(adres_listy, quote=True)}#cv-dzis-oferta-{o["tab"]}-{o["id"]}" class="btn btn-sm cv-dzis-wroc">'
        f'{ikona("arrow-left", 16)}Wróć do listy</a>'
        '<div class="cv-dzis-detail-top"><div class="cv-dzis-detail-main">'
        f'<div class="text-secondary cv-dzis-meta">{ikona("calendar", 16)}{escape(meta_tekst)}{stan_plak}</div>'
        f'<h2 class="cv-dzis-detail-title"><a href="{escape(powrot.do_oferty(o["tab"], o["id"], wroc), quote=True)}">'
        f'{escape(o.get("tytul") or "(bez tytułu)")}</a></h2>'
        f'<div class="cv-dzis-company">{escape(o.get("firma") or "")}</div>'
        f"</div>{ocena_blok}</div>"
        f'<div class="cv-dzis-badges">{"".join(plakietki)}</div>'
        f"{status_html}"
        '<div class="cv-dzis-sec">'
        f'<h3><span style="color:#b35900;display:inline-flex">{ikona("sparkles", 20)}</span>Dlaczego pasuje</h3>'
        f'{oferta_tresc.tresc_oceny(dlaczego, "tresc cv-dzis-why")}'
        f"{braki_html}{cytat_html}</div>"
        f"{dzis_kryteria.sekcja(w, o)}"
        f'<div class="cv-dzis-acts">{przyciski_html}{link_ogl}</div>'
        f"{modal_html}{agent_oferty.okno() if any(ak == 'zapytaj' for ak, _ in akcje) else ''}"
        "</div></article>"
    )
