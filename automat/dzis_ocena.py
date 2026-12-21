"""Panel oceny dopasowania (`.score-panel`), czas relatywny dla ekranu Do zrobienia (`/`)."""

from __future__ import annotations

import datetime
import json
from html import escape
from pathlib import Path

from automat import dzis_kryteria, dzis_metadane, ocena_wyglad, strona_cykl

OBWOD_PIERSCIENIA = 201  # 2 * pi * 32 ≈ 201.06


def czas_lokalny(iso: str) -> datetime.datetime | None:
    """Parsuje zapis ISO i przelicza na strefę Europe/Warsaw (None przy błędzie)."""
    s = str(iso or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    if strona_cykl.STREFA is not None:
        dt = dt.astimezone(strona_cykl.STREFA) if dt.tzinfo is not None else dt.replace(tzinfo=strona_cykl.STREFA)
    return dt


def czas_relatywny(iso: str, dzis: datetime.date, *, teraz: datetime.datetime | None = None) -> str:
    """Krótki podpis czasu do tagu na karcie („35 min temu”, „2 godz. temu”, „Wczoraj”, „14.11”)."""
    dt = czas_lokalny(iso)
    if dt is None:
        return ""
    data = dt.date()
    if data == dzis:
        ref = teraz
        if ref is None:
            ref = datetime.datetime.now(strona_cykl.STREFA) if strona_cykl.STREFA else datetime.datetime.now()
        if ref.date() == dzis and ref >= dt:
            minuty = int((ref - dt).total_seconds() // 60)
            if minuty < 2:
                return "przed chwilą"
            if minuty < 60:
                return f"{minuty} min temu"
            godz = minuty // 60
            return f"{godz} godz. temu"
        return f"dziś {dt:%H:%M}"
    if data == dzis - datetime.timedelta(days=1):
        return "Wczoraj"
    return f"{data.day:02d}.{data.month:02d}"


def czas_cyklu_krotki(iso: str, dzis: datetime.date) -> str:
    """Zwięzły czas ostatniego szukania w karcie Hero („dziś 05:30”, „wczoraj 18:10”, „06.12 09:00”)."""
    dt = czas_lokalny(iso)
    if dt is None:
        return ""
    data = dt.date()
    if data == dzis:
        return f"dziś {dt:%H:%M}"
    if data == dzis - datetime.timedelta(days=1):
        return f"wczoraj {dt:%H:%M}"
    return f"{data.day:02d}.{data.month:02d} {dt:%H:%M}"


def _czytaj_do_wysylki(kat: Path | None) -> dict:
    if not kat:
        return {}
    try:
        dane = json.loads((kat / "do-wysylki.json").read_text(encoding="utf-8"))
        return dane if isinstance(dane, dict) else {}
    except (OSError, ValueError):
        return {}


def zalaczniki_tooltip(kat: Path | None) -> str:
    """Opis gotowych załączników do podpowiedzi nad przyciskami „Wyślij CV” / „Wyślę sam”."""
    d = _czytaj_do_wysylki(kat)
    pliki = []
    if d.get("cv") or (kat and any(kat.glob("CV-*.pdf"))):
        pliki.append("CV (PDF)")
    if d.get("list") or (kat and (any(kat.glob("*Letter*.pdf")) or any(kat.glob("List-*.pdf")))):
        pliki.append("List motywacyjny (PDF)")
    if not pliki:
        return ""
    return ("Załączniki: " if len(pliki) > 1 else "Załącznik: ") + ", ".join(pliki)


def ma_list_w_teczce(kat: Path | None) -> bool:
    d = _czytaj_do_wysylki(kat)
    if d.get("list"):
        return True
    return bool(kat and (any(kat.glob("*Letter*.pdf")) or any(kat.glob("List-*.pdf"))))


def sprawdzenia_gotowe(o: dict, kat: Path | None, brak_linku: bool) -> list[tuple[str, str]]:
    """Lista 2–3 kryteriów w ciemnozielonym panelu karty „Do wysłania” (`(stan, napis)`)."""
    if brak_linku:
        return [("ok", "CV gotowe (PDF)"), ("warn", "Brak adresu wysyłki")]
    d = _czytaj_do_wysylki(kat)
    wiersze: list[tuple[str, str]] = [("ok", "CV bez przekłamań")]
    if d.get("kanal_url") or o.get("kanal_url"):
        wiersze.append(("ok", "Formularz wykryty"))
    else:
        wiersze.append(("ok", "CV gotowe (PDF)"))
    wiersze.append(("warn", "Ogłoszenie wygasło") if o.get("wygaslo") else ("ok", "Ogłoszenie aktywne"))
    return wiersze[:3]


def _skroc_kryterium(tekst: str) -> str:
    t = " ".join(str(tekst or "").split())
    if len(t) <= 26:
        return t
    return t[:24].rstrip(" ,;:-") + "…"


def sprawdzenia_nowa(w, o: dict) -> list[tuple[str, str]]:
    """Lista do 3 kryteriów w ciemnozielonym panelu karty „Nowe oferty warte uwagi”."""
    lista = dzis_kryteria.lista_kryteriow(w, o)
    tak = [("ok", _skroc_kryterium(k.get("nazwa") or "")) for k in lista if k.get("werdykt") == "tak" and k.get("nazwa")]
    uwagi = [
        ("warn" if k.get("werdykt") == "nie" else "dot", _skroc_kryterium(k.get("nazwa") or ""))
        for k in lista
        if k.get("werdykt") in ("nie", "brak") and k.get("nazwa")
    ]
    wybrane = (tak[:2] + uwagi[:1]) if len(tak) >= 2 else (tak + uwagi)[:3]
    if wybrane:
        return wybrane[:3]
    # Gdy oferta nie ma zapisanych kryteriów, pokaż fakty z ogłoszenia.
    fakty: list[tuple[str, str]] = []
    if tryb := str(o.get("work_mode") or "").strip():
        fakty.append(("ok", _skroc_kryterium(tryb)))
    if str(o.get("salary") or "").strip():
        fakty.append(("ok", "Podana stawka"))
    if br := dzis_metadane.branza(o):
        fakty.append(("ok", _skroc_kryterium(br)))
    if len(fakty) < 2 and not o.get("wygaslo"):
        fakty.append(("ok", "Ogłoszenie aktywne"))
    return fakty[:3]


def etykieta_dopasowania(o: dict) -> str:
    """Etykieta dopasowania wg progów z ustawienia `progi_kolejki` (bez progów na sztywno w kodzie)."""
    ocena = float(o.get("ocena_num", -1.0) if o.get("ocena_num") is not None else -1.0)
    if ocena < 0:
        return "Bez oceny"
    gorny, dolny = ocena_wyglad.progi_oceny(o.get("ocena_progi"))
    if ocena >= gorny:
        return "Mocne dopasowanie"
    return "Dobre dopasowanie" if ocena >= dolny else "Poniżej progu"


def pierscien_oceny(
    ocena: float,
    *,
    rozmiar: int = 76,
    grubosc: int = 5,
    tor: str = "rgba(255,255,255,0.14)",
    kolor: str = "#00e087",
    klasa_wartosci: str = "score-value",
    klasa_wrap: str = "score-ring-wrap",
) -> tuple[str, str]:
    """Rysuje pierścień oceny SVG i zwraca `(html, tekst_procentu)` — jedna funkcja dla kart i szybkich pytań."""
    ma_ocene = ocena >= 0
    procent = f"{ocena:.0f}%" if ma_ocene else "—"
    clamped = max(0.0, min(100.0, ocena)) if ma_ocene else 0.0
    offset = round(OBWOD_PIERSCIENIA * (1.0 - clamped / 100.0))
    luk = (
        f'<circle cx="38" cy="38" r="32" fill="none" stroke="{kolor}" stroke-width="{grubosc}" '
        f'stroke-dasharray="{OBWOD_PIERSCIENIA}" stroke-dashoffset="{offset}" stroke-linecap="round" />'
        if ma_ocene and clamped > 0
        else ""
    )
    html = (
        f'<div class="{klasa_wrap}">'
        f'<svg width="{rozmiar}" height="{rozmiar}" viewBox="0 0 76 76" aria-hidden="true">'
        f'<circle cx="38" cy="38" r="32" fill="none" stroke="{tor}" stroke-width="{grubosc}" />'
        f"{luk}</svg>"
        f'<span class="{klasa_wartosci}">{escape(procent)}</span></div>'
    )
    return html, procent


def ocena_szybka(o: dict) -> str:
    """Pierścień oceny `.quick-score` dla wierszy „Szybkie pytania tak/nie” (bursztynowy z oceną, szary bez)."""
    ocena = float(o.get("ocena_num", -1.0) if o.get("ocena_num") is not None else -1.0)
    ring, procent = pierscien_oceny(
        ocena, rozmiar=60, grubosc=6, tor="#e5e7eb", kolor="#f59e0b", klasa_wrap="score-ring-wrap quick-score-ring"
    )
    etykieta = f"Ocena {procent}" if ocena >= 0 else "Bez oceny"
    klasa = "quick-score" if ocena >= 0 else "quick-score quick-score-empty"
    return f'<div class="{klasa}" role="img" aria-label="{escape(etykieta, quote=True)}">{ring}</div>'


def panel_oceny(
    o: dict,
    *,
    etykieta: str = "",
    sprawdzenia: list[tuple[str, str]] | None = None,
    decyzja: bool = False,
) -> str:
    """Prawy panel oceny `.score-panel` (ciemnozielony dla gotowych/nowych, jasny `.light-decision` dla decyzji)."""
    ocena = float(o.get("ocena_num", -1.0) if o.get("ocena_num") is not None else -1.0)

    if decyzja:
        rozmiar = 70
        tor, kolor = "#e5e7eb", "#f59e0b"
        klasa = "score-panel light-decision"
        val_cls = "score-value score-value-sm"
        napis = etykieta or "Decyzja"
    else:
        rozmiar = 76
        tor, kolor = "rgba(255,255,255,0.14)", "#00e087"
        klasa = "score-panel"
        val_cls = "score-value"
        napis = etykieta or etykieta_dopasowania(o)

    ring, procent = pierscien_oceny(ocena, rozmiar=rozmiar, grubosc=5, tor=tor, kolor=kolor, klasa_wartosci=val_cls)
    lista_html = ""
    if not decyzja and sprawdzenia:
        pozycje = []
        for stan_k, tekst in sprawdzenia:
            if stan_k == "ok":
                znak = '<span class="chk">✓</span>'
            elif stan_k == "dot":
                znak = '<span class="warn-mark">•</span>'
            else:
                znak = '<span class="warn-mark">!</span>'
            pozycje.append(f"<li>{znak} {escape(tekst)}</li>")
        lista_html = f'<ul class="score-checks">{"".join(pozycje)}</ul>'

    return (
        f'<div class="{klasa}" role="img" aria-label="Ocena {escape(procent)}: {escape(napis)}">'
        f'{ring}<div class="score-label">{escape(napis)}</div>{lista_html}</div>'
    )
