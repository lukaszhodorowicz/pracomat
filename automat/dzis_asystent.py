"""Prawy panel boczny „Asystent [Kontekst]” na ekranie Do zrobienia (`/`), wzorowany 1:1 na `do-zrobienia.html`."""

from __future__ import annotations

from html import escape

from automat import agent_katalogu as ak, dzis_metadane as dm, oferta_brak_linku as obl, powrot, rama
from automat.ikony import ikona
from automat.strona_widok import Widok


def _mini_karta_gotowej(o: dict) -> str:
    tytul = str(o.get("tytul") or "(bez tytułu)")
    firma = str(o.get("firma") or "")
    nag = f"{tytul} · {firma}" if firma else tytul
    salary = dm.stawka(o)
    pod = f"Gotowe CV + list · {salary}" if salary else "Gotowe CV i list"
    adres = powrot.do_oferty(o["tab"], o["id"], "./")
    return (
        '<div class="assistant-mini-card">'
        f'<div><strong>{escape(nag)}</strong><span>{escape(pod)}</span></div>'
        f'<a class="btn-outline assistant-mini-btn" href="{escape(adres, quote=True)}">Wyślij</a></div>'
    )


def _dymki_historii(rozmowa: list[dict]) -> str:
    czesci = []
    for m in rozmowa[-8:]:
        kl = "msg user" if m.get("rola") == "Ty" else "msg bot"
        tekst = escape(str(m.get("tekst") or "")).replace("\n", "<br>")
        mini = ""
        if m.get("rola") != "Ty" and m.get("oferty"):
            o0 = m["oferty"][0]
            if isinstance(o0, dict) and o0.get("link"):
                nag = " · ".join(x for x in (o0.get("tytul"), o0.get("firma")) if x)
                mini = (
                    '<div class="assistant-mini-card">'
                    f'<div><strong>{escape(nag)}</strong><span>{escape(str(o0.get("ocena") or ""))}</span></div>'
                    f'<a class="btn-outline assistant-mini-btn" href="{escape(o0["link"], quote=True)}">Otwórz</a></div>'
                )
        czesci.append(f'<div class="{kl}">{tekst}{mini}</div>')
    return "".join(czesci)


def _podpowiedz(zadania: dict) -> str:
    # Gdy wątek jest pusty, pokaż kontekstową podpowiedź opartą o prawdziwe dane kolejki.
    gotowe = zadania.get("gotowe") or []
    blokady = zadania.get("blokady") or []
    if not gotowe:
        return ""
    o0 = gotowe[0]
    oc = f" ({o0['ocena_num']:.0f}%)" if o0.get("ocena_num", -1) >= 0 else ""
    reszta = ""
    if blokady:
        b0 = blokady[0]
        boc = f" ({b0['ocena_num']:.0f}%)" if b0.get("ocena_num", -1) >= 0 else ""
        reszta = f" Potem warto odblokować <strong>{escape(str(b0.get('firma') or b0.get('tytul') or ''))}{boc}</strong>."
    return (
        '<div class="msg bot">'
        f"Zacznij od <strong>{escape(str(o0.get('firma') or o0.get('tytul') or ''))}{oc}</strong>"
        f" — pakiet jest gotowy do wysyłki.{reszta}"
        f"{_mini_karta_gotowej(o0)}</div>"
    )


def _chipy_pytan(zadania: dict, odpadlo: int) -> list[tuple[str, str]]:
    chipy: list[tuple[str, str]] = []
    if odpadlo > 0:
        chipy.append((f"Dlaczego odrzucono {odpadlo}?", f"Dlaczego odrzuciłeś {odpadlo} ofert?"))
    else:
        chipy.append(("Stan kolejki", "Co teraz robi automat i co czeka w kolejce?"))
    nowe = zadania.get("nowe") or []
    if len(nowe) >= 2 and nowe[0].get("firma") and nowe[1].get("firma"):
        f1, f2 = str(nowe[0]["firma"]).split()[0], str(nowe[1]["firma"]).split()[0]
        if f1 != f2:
            chipy.append((f"Porównaj {f1} i {f2}", f"Porównaj {nowe[0]['firma']} i {nowe[1]['firma']}"))
    if len(chipy) < 2:
        chipy.append(("Którą wysłać pierwszą?", "Którą ofertę wysłać jako pierwszą?"))
    return chipy[:2]


def _gotowe_do_wysylki(w: Widok, o: dict) -> bool:
    if o.get("wygaslo"):
        return False
    tab, wid = o["tab"], o["id"]
    aplikacja = w.s.aplikacja(tab, wid) or {}
    return obl.odczytaj(w.teczki_ofert.get((tab, wid)), aplikacja.get("powod") or "") is None


def panel(w: Widok, zadania: dict, odpadlo: int = 0) -> str:
    """Składa prawą kolumnę `<aside class="assistant-panel" id="dzis-asystent">` (336 px)."""
    try:
        rozmowa = ak._historia(ak._plik(w))
    except Exception:  # noqa: BLE001 — brak pliku historii
        rozmowa = []
    zadania_asystenta = dict(zadania, gotowe=[o for o in zadania["gotowe"] if _gotowe_do_wysylki(w, o)])
    podpowiedz_html = "" if rozmowa else _podpowiedz(zadania_asystenta)
    chipy = _chipy_pytan(zadania, odpadlo)
    chipy_html = "".join(
        f'<button type="button" class="prompt-chip" data-dzis-asystent-chip="{escape(pyt, quote=True)}"'
        f'{" disabled" if not w.aktywna else ""}>{escape(et)}</button>'
        for et, pyt in chipy
    )
    wyl = "" if w.aktywna else " disabled"
    tip_id = rama.atrybuty_podpowiedzi("Widzi Twoją kolejkę „Do zrobienia”", "bottom")
    tip_zwin = rama.atrybuty_podpowiedzi("Zwiń panel", "bottom")
    return (
        '<aside class="assistant-panel" id="dzis-asystent" aria-label="Asystent konwersacyjny">'
        '<div class="assistant-header">'
        f'<div class="assistant-id" tabindex="0"{tip_id}>'
        f'<div class="assistant-avatar">{ikona("sparkle", 18)}</div>'
        '<div><div class="assistant-name">Asystent <span class="tag assistant-tag">Kontekst</span></div></div>'
        "</div>"
        f'<button type="button" class="btn-subtle assistant-close-btn" data-dzis-asystent-zwin '
        f'aria-label="Zwiń panel"{tip_zwin}>✕</button>'
        "</div>"
        '<div class="assistant-body" id="assistantChat" role="log" aria-live="polite">'
        '<div class="msg bot">Cześć! Pomogę Ci podjąć decyzje w kolejce. Możesz zapytać o dowolną ofertę, '
        'różnice między ogłoszeniami albo stan dzisiejszego szukania.</div>'
        f'<div id="dzis-asystent-kontekst">{podpowiedz_html}</div>'
        f'{_dymki_historii(rozmowa)}</div>'
        f'<div class="prompt-chips" id="dzis-asystent-chipy">{chipy_html}</div>'
        '<div class="assistant-input-wrap">'
        f'<form class="assistant-input-box" method="post" action="agent-katalogu" data-dzis-asystent-form>'
        f'<input type="hidden" name="znacznik" value="{escape(w.zn, quote=True)}">'
        '<input type="hidden" name="akcja" value="pytanie">'
        f'<input type="text" id="chatInput" name="pytanie" placeholder="Zapytaj o oferty lub stan pracy…"{wyl} required>'
        f'<button type="submit" class="send-circle" aria-label="Wyślij"{wyl}>{ikona("arrow-up", 14)}</button>'
        "</form></div></aside>"
    )
