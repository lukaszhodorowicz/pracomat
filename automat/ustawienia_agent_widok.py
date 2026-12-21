"""Karty połączenia i modeli na ekranie Agent AI."""

from html import escape

from automat import rama
from automat import strona_agent_ai as sai
from automat import ustawienia_klucze_modele as ukm
from automat import ustawienia_kontrolki as ctl
from automat import ustawienia_modele as um
from automat import ustawienia_podpowiedzi as upod
from automat import ustawienia_schemat as us
from automat.ustawienia_rama import dodatkowe_blok as _dodatkowe_blok
from automat.ustawienia_widok_cz2 import _grupa_inline, _reszta, _siatka


def modele(klucze, dane: dict, wprowadzone, bledy: dict, info: dict, polaczenie=None, aktywna: bool = True, kon=None, komunikat_listy="") -> str:
    """Zakładka Agent AI (`/ustawienia/modele`): dostawca, model i ustawienia zaawansowane."""
    mapa, uzyte, czesci = {k.nazwa: k for k in klucze if k.plik in dane}, set(), []

    def wez(n: str):
        if (k := mapa.get(n)) is not None:
            uzyte.add(n)
        return k

    konfiguracja = []
    pola_klucza = dict(wprowadzone or {})
    for kod, nazwa in (("api", um.KLUCZ), ("openai", um.KLUCZ_OPENAI)):
        if not (klucz := wez(nazwa)):
            continue
        wskazanie = (pola_klucza.get(nazwa) or [""])[-1]
        if wskazanie and not wskazanie.startswith(("keychain:", "plik:", "env:")):
            pola_klucza[nazwa] = [""]
        pole = _siatka([klucz], dane, pola_klucza, bledy, info).replace('type="text"', 'type="password"', 1)
        konfiguracja.append(
            f'<div class="ust-ai-klucz" data-ust-ai-klucz="{kod}" data-ust-js="klucz-ai">'
            f'{pole}<div class="ust-ai-klucz-akcje">'
            '<button type="button" class="cv-btn-outline cv-btn-sm" data-ust-klucz-pokaz>Pokaż</button>'
            '<button type="button" class="cv-btn-outline cv-btn-sm" data-ust-klucz-wyczysc>Wyczyść</button></div></div>'
        )
    if adres := wez(um.OLLAMA_URL):
        kontrolka_adresu = _siatka([adres], dane, wprowadzone, bledy, info)
        konfiguracja.append(f'<div class="ust-ai-klucz" data-ust-ai-klucz="ollama">{kontrolka_adresu}</div>')
    if dostawca := wez(sai.POLE):
        czesci.append(sai.sekcja(
            dostawca, dane[dostawca.plik], wprowadzone, bledy.get(dostawca.nazwa, ""), polaczenie,
            aktywna, kon=kon, konfiguracja="".join(konfiguracja),
        ))

    wiersze = []
    for etykieta, etapy in um.GRUPY_MODELI:
        nazwa = f"nadpisania.{etapy[0]}"
        if k := wez(nazwa):
            opcje = _grupa_inline(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(nazwa, ""), etykieta, limit=3, bez_pustej=True)
            wiersze.append(f'<div class="control-row"><span class="control-label">{etykieta}</span>{opcje}</div>')
    if k := wez("model.pula_ofert"):
        wiersze.append(_siatka([k], dane, wprowadzone, bledy, info))
    if k := wez("model.cache_promptow"):
        wiersze.append(upod.przelacznik_karta(
            ctl.przelacznik_karta(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, "")), k.opis,
        ))
    komunikat = f'<p class="alert alert-warning" role="status">{escape(komunikat_listy)}</p>' if komunikat_listy else ""
    tytul = "Modele przypisane do etapów"
    tip = rama.atrybuty_podpowiedzi("Modele używane przez poszczególne etapy pracy.")
    czesci.append(
        f'<section class="cv-card ust-card" id="ust-modele-glowny">'
        f'<input type="hidden" name="{um.ZNACZNIK_GRUP}" value="1">'
        f'<h3 class="ust-sec-h2"{tip}>{tytul}{rama.ikona_podpowiedzi()}</h3>'
        f'{komunikat}<div class="control-rows">{"".join(wiersze)}</div></section>'
    )

    dodatkowe = []
    ile_dod = 0
    if k := wez("model.model"):
        pole = _grupa_inline(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), "Model domyślny", limit=3, bez_pustej=True)
        dodatkowe.append(f'<div class="control-row"><span class="control-label">Model domyślny</span>{pole}</div>')
        ile_dod += 1
    if k := wez(ukm.WYSILEK):
        dodatkowe.append(
            upod.przystosuj_pole(
                ctl.grupa_przyciskow(
                    k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(ukm.WYSILEK, ""), bez_pustej=True
                ),
                k,
            )
        )
        ile_dod += 1
    nadpisania = [k for k in klucze if k.plik in dane and k.nazwa not in uzyte and k.nazwa.startswith("nadpisania.")]
    uzyte.update(k.nazwa for k in nadpisania)
    nadpisania_html = "".join(
        f'<div class="control-row"><span class="control-label">{escape(k.etykieta)}</span>'
        + _grupa_inline(k, us.obecna(k, dane[k.plik]), wprowadzone, bledy.get(k.nazwa, ""), limit=3, bez_pustej=True)
        + "</div>" for k in nadpisania
    )
    reszta_html, reszta_bl, reszta_n = _reszta(klucze, uzyte, dane, wprowadzone, bledy, info)
    czesci.append(
        '<div id="ust-modele-etapy">' + _dodatkowe_blok(
            "".join(dodatkowe) + nadpisania_html + reszta_html,
            otwarte=bool({"model.model", ukm.WYSILEK} & bledy.keys()) or any(k.nazwa in bledy for k in nadpisania) or reszta_bl,
            ile=ile_dod + len(nadpisania) + reszta_n,
            opis="Zawiera: wybór osobnego modelu dla każdego etapu pracy automatu i poziom myślenia.",
        ) + "</div>"
    )
    return "".join(czesci)
