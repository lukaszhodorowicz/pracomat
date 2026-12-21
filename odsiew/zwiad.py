"""Zwiad kanału aplikacji dla kandydata: warstwy bez modelu (bin/zwiad-kanal-bez-ai.py), potem agent modelu.

Przeniesione ze starego vps/odsiew-nocny.py bez zmiany kolejności domyślnej drogi; usunięte przełączniki
silników i drogi zapasowe innych dostawców (plan bez n8n). Awaria modelu to BladModelu dla wołającego.
"""

import importlib.util
import json
import re

from automat.narzedzia import czytaj_strone
from automat.narzedzia_agentow import uprawnienia
from model_prompt import ZadanieAgenta
from odsiew import log, ustawienia as ust
from odsiew.prompty import prompt_kanal
from odsiew.ustawienia import KORZEN, brama_modelu
from automat import slad


def _modul(nazwa, plik):
    """Moduł z pliku w bin/ (myślnik w nazwie wyklucza zwykły `import`); brak pliku = None."""
    try:
        sp = importlib.util.spec_from_file_location(nazwa, str(KORZEN / "bin" / plik))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        return m
    except Exception:
        return None


# warstwowy zwiad kanału bez modelu (D-2026-08-01-06); brak pliku nie może położyć odsiewu
warstwy = _modul("zwiad_warstwy", "zwiad-kanal-bez-ai.py")

def _z_warstw(o, w):
    """Wynik skryptu albo potwierdzonej strony z pamięci tablicy w formacie kroku (`geo` zostaje „NIEPEWNE”)."""
    wynik = {'id': o['id'], 'zyje': w.get('zyje'), 'ats': w.get('ats'),
             'kanal_url': w.get('kanal_url'),
             # warstwy nie czytają treści ogłoszenia, więc o geo nie orzekają;
             # „NIEPEWNE" nie odrzuca wiersza, tylko zostawia go sesji
             'geo': 'NIEPEWNE',
             'dowody': (w.get('dowody') or [])[:5],
             'uwagi': f'zwiad bez modelu: {w.get("zrodlo")}'
                      + (f'; rola „{w["rola_dopasowana"]}”' if w.get('rola_dopasowana') else '')}
    for klucz in ('_html', 'zwiad_api', 'rola_dopasowana'):
        if w.get(klucz):
            wynik[klucz] = w[klucz]
    return wynik


def _warstwy(o):
    """Surowy wynik warstw bez modelu (bin/zwiad-kanal-bez-ai.py); potwierdzenie i spór ocenia `zwiad_pamieci`."""
    if warstwy is None:
        return None
    try:
        w = warstwy.zwiad(str(o.get('company') or ''), str(o.get('title') or ''), str(o.get('url') or ''))
    except Exception as e:
        log(f'  warstwy {o["id"]} padły: {type(e).__name__}')
        return None
    if w and (w.get('kanal_url') or w.get('sprzeczny_formularz') or w.get('wymaga_potwierdzenia')):
        log(f'  [warstwy] {o["id"]}: {w.get("zrodlo")} ({w.get("czas_s")}s)')
    return w if isinstance(w, dict) else None


def _z_pamieci(o, w):
    return _z_warstw(o, {**w, 'zrodlo': 'pamięć tablicy firmy'})


def _model(o, tablica=''):
    # warstwa 6 — agent modelu z powłoką Bash (model `odsiew_agent` z modele.toml)
    k = kanal_recon_modelem(o, tablica=tablica)
    if k is not None:
        log(f"  [model] {o['id']}: {k.get('ats') or 'brak'}")
    return k


@slad.wezel('Szukanie kanału')
def kanal_recon(o):
    """Zwiad kanału aplikacji: zapamiętana tablica firmy, warstwy bez modelu, na końcu agent modelu z Bash.

    Pamięć tablic (automat/pamiec_tablic.py, D-2026-12-16-07) działa, gdy krok ustawi bazę stanu; warstwy
    (bin/zwiad-kanal-bez-ai.py): wykazy API systemów rekrutacyjnych, lista PeopleForce, mapa strony, linki do systemów
    ze stron firmowych, agregator z własnym formularzem. Model wchodzi dopiero, gdy nic z tego nie da kanału.
    """
    from automat import pamiec_tablic, tablice_ats, zwiad_pamieci
    from odsiew import tryb_pracodawcy

    pamiec = pamiec_tablic.biezaca()
    return zwiad_pamieci.szukaj(
        o, warstwy_fn=_warstwy, model_fn=_model, z_pamieci_fn=_z_pamieci, ze_skryptu_fn=_z_warstw, pamiec=pamiec,
        sprawdz=getattr(warstwy, 'sprawdz_link', None), pobierz=getattr(warstwy, 'pobierz', None),
        wyslij=tablice_ats.wyslij_json,
        crawl=tryb_pracodawcy._domyslny_crawl4ai() if pamiec is not None else None, log=log,
    )


@slad.wezel('Szukanie kanału agentem')
def kanal_recon_modelem(o, tablica=''):
    """Zwiad kanału jednym agentem z Bash (model `odsiew_agent` z modele.toml); `tablica` to punkt startu z pamięci."""
    oferta = {'id': o['id'], 'title': o['title'], 'company': o['company'], 'source_url': o.get('url'),
              'desc': o['desc'], **({'company_job_board': tablica} if tablica else {})}
    prompt = prompt_kanal(json.dumps(oferta, ensure_ascii=False), o['id'], tablica=tablica)
    narz = uprawnienia("odsiew-zwiad", KORZEN)
    for proba in range(2):
        # zwiad bywa długi i bywa, że wisi — timeout NIE MOŻE wywalić całego biegu
        # (25.07: TimeoutExpired zabił bieg po 40 min pracy, przed zapisem do Baserow);
        # uruchom_agenta łapie timeout i błąd dostawcy i oddaje pusty tekst
        zadanie = (
            prompt
            if proba == 0
            else ZadanieAgenta(
                prompt.bloki,
                prompt.tresc + "\n\nUWAGA: poprzednia odpowiedź nie była czystym JSON. Zwróć WYŁĄCZNIE obiekt JSON.",
            )
        )
        tekst = brama_modelu.uruchom_agenta(
            zadanie,
            narz.narzedzia,
            timeout=600,
            rodzaj="zwiad",
            log=log,
            dozwolone=narz.dozwolone,
            env=czytaj_strone.srodowisko(ust.OPISY, bez_plikow=True),
        )
        m = re.search(r'\{.*\}', tekst, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                continue
    log(f'  zwiad kanału {o["id"]}: agent modelu nie zwrócił poprawnego JSON')
    return None
