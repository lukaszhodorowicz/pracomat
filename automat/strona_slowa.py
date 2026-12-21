"""Zwykłe słowa panelu: etykiety powodów odrzucenia po polsku i link do ogłoszenia na portalu.

Wartość wysyłana formularzem zostaje techniczna (`value` opcji = powód z listy konfiguracji, serwer sprawdza go
na liście); zmienia się tylko napis, który widzi człowiek. Link do ogłoszenia ma `rel="noopener noreferrer"`.
"""

from __future__ import annotations

import datetime
import re
from html import escape

from automat.zapisy_wlasciciela import opis_decyzji
from automat.konfiguracja import modele_plik  # noqa: F401 — dodaje `vps/` do sys.path
from automat.strona_szablon import ikona, liczebnik
from model_codex import ODMOWA_MCP, czy_odmowa_mcp

ETYKIETY_POWODOW = {
    "tryb pracy: nie w pełni zdalna": "Praca nie jest w pełni zdalna",
    "dziedzina poza profilem": "Dziedzina poza moim profilem",
    "poziom stanowiska": "Poziom stanowiska nie pasuje",
    "rola wygasła": "Oferta już wygasła",
    "konkurent albo zakaz AI u pracodawcy": "Konkurent albo zakaz AI",
    "kanał płatny lub martwy": "Ogłoszenie płatne lub martwe",
    "inny powód": "Inny powód",
}

ETAPY_POTOKU = {
    "wiersz": "pobierania treści ogłoszenia",
    "tryb": "sprawdzania trybu pracy",
    "kanal": "sprawdzania formularza zgłoszeniowego",
    "zywotnosc": "sprawdzania, czy ogłoszenie jest aktualne",
    "formularz": "sprawdzania pól formularza",
    "oferta": "czytania ogłoszenia",
    "ocena": "oceny dopasowania",
    "research": "sprawdzania firmy",
    "cv": "pisania CV",
    "list": "pisania listu motywacyjnego",
    "odpowiedzi": "przygotowania odpowiedzi do formularza",
    "jak-aplikowac": "opisywania sposobu zgłoszenia",
    "weryfikacja": "sprawdzania faktów i języka",
    "pdf": "tworzenia plików PDF",
    "wyjscie": "składania gotowych dokumentów",
    "start": "uruchamiania przygotowania CV",
}

ZATRZYMANIA = (
    ("status w baserow już jest", "Ta oferta ma już zapisany status w magazynie; sprawdź ją i w razie potrzeby odrzuć ofertę."),
    ("opis oferty za krótki", "Opis ogłoszenia jest za krótki, aby napisać CV; otwórz ogłoszenie i zdecyduj, czy odrzucić ofertę."),
    ("tryb: praca w biurze albo hybryda", "Ogłoszenie wymaga pracy z biura lub hybrydowej; możesz pisać mimo to albo odrzucić ofertę."),
    ("kraj: ogłoszenie wyklucza kandydata z polski", "Ogłoszenie wyklucza kandydatów z Polski; sprawdź warunki w ogłoszeniu albo odrzuć ofertę."),
    ("kanał: brak darmowej ścieżki aplikowania", "Nie znaleziono darmowego formularza zgłoszeniowego, więc nie zacząłem pisać CV; podaj właściwy link do formularza albo odrzuć ofertę."),
    ("kanał płatny", "Link do aplikowania prowadzi przez płatny portal, więc nie zacząłem pisać CV; podaj właściwy link do formularza albo odrzuć ofertę."),
    ("kanał: ogłoszenia nie ma w publicznym api", "Ogłoszenia nie widać już w systemie rekrutacyjnym firmy (mogło wygasnąć), więc nie zacząłem pisać CV; otwórz oba linki i sprawdź, czy oferta jest jeszcze aktualna."),
    ("kanał: firma i tytuł niepotwierdzone", "Nie udało się potwierdzić firmy ani stanowiska na stronie zgłoszenia, więc nie zacząłem pisać CV; otwórz oba linki i sprawdź, czy to właściwy formularz."),
    ("kanał prowadzi do innej oferty", "Link do aplikowania prowadzi do innej oferty, więc nie zacząłem pisać CV; otwórz oba linki i sprawdź, czy to ta sama oferta."),
    ("kanał: firma niepotwierdzona", "Nie udało się potwierdzić nazwy firmy na stronie zgłoszenia, więc nie zacząłem pisać CV; otwórz oba linki i sprawdź, czy to właściwy formularz."),
    ("kanał prowadzi do innej firmy", "Link do aplikowania prowadzi do innej firmy, więc nie zacząłem pisać CV; otwórz oba linki i sprawdź, czy to ta sama oferta."),
    ("ocena: skrypt oceny nie dał wyniku", "Nie udało się policzyć oceny dopasowania; możesz wznowić pisanie albo odrzucić ofertę."),
    ("research: agent nie zapisał", "Nie udało się zapisać informacji o firmie; możesz wznowić pisanie albo odrzucić ofertę."),
    ("research: odpowiedź bez pola", "Sprawdzanie firmy nie dało jednoznacznego wyniku; możesz wznowić pisanie albo odrzucić ofertę."),
    ("research: nieczytelne pole", "Sprawdzanie firmy nie dało jednoznacznego wyniku; możesz wznowić pisanie albo odrzucić ofertę."),
    ("research:", "Sprawdzanie firmy wykryło przeciwwskazanie (np. zakaz AI); możesz pisać mimo to albo odrzucić ofertę."),
    ("filtr ", "Sprawdzanie jakości dokumentów nie dało werdyktu; możesz wznowić pisanie albo odrzucić ofertę."),
    ("spór filtrów", "Kontrola faktów i jakości wymaga Twojej decyzji; przejrzyj raport na stronie oferty i zdecyduj, co dalej."),
    ("nie znaleziono spornego zdania w dokumencie", "Nie udało się znaleźć spornego zdania w dokumencie, więc dokument nie został zmieniony; popraw plik ręcznie albo wznów pisanie."),
    ("nie udało się zastosować rozstrzygnięcia", "Nie udało się zastosować wybranego rozstrzygnięcia w bazie lub dokumencie; sprawdź szczegóły na stronie oferty i popraw ręcznie."),
    ("sprzeczność w bazie: nie udało się wskazać", "Kontrola zgłosiła sprzeczność w bazie, ale nie udało się jednoznacznie wskazać wpisów w bazie faktów; sprawdź raport na stronie oferty i wznów pisanie albo popraw bazę."),
    ("pdf:", "Nie udało się wygenerować pliku PDF z dokumentami; możesz wznowić pisanie albo odrzucić ofertę."),
    ("pdf listu:", "Nie udało się wygenerować pliku PDF z listem motywacyjnym; możesz wznowić pisanie albo odrzucić ofertę."),
    ("skrócenie cv:", "CV wyszło za długie i nie udało się go automatycznie skrócić; przejrzyj pliki na stronie oferty albo odrzuć ofertę."),
    ("cv: profil w trzeciej osobie", "Profil w CV wyszedł w trzeciej osobie także po poprawce; przejrzyj i popraw CV na stronie oferty albo wznów pisanie."),
    ("cv ma ", "CV wyszło za długie i wymaga ręcznego skrócenia; przejrzyj pliki na stronie oferty albo odrzuć ofertę."),
    ("rola wygasła", "Ogłoszenie prawdopodobnie wygasło; sprawdź link do ogłoszenia i w razie potrzeby odrzuć ofertę."),
    ("formularz wymagał zalogowania", "Wysyłka zatrzymała się, bo formularz wymaga zalogowania; zaloguj się na portalu i ponów albo wyślij ręcznie."),
    ("portal odrzucił połączenie", "Portal zablokował automatyczne połączenie; spróbuj ponownie później albo wyślij zgłoszenie ręcznie."),
    ("captcha", "Formularz wymaga ręcznego rozwiązania zabezpieczenia; dokończ wysyłkę ręcznie w przeglądarce."),
    ("przekroczony czas", "Przygotowanie dokumentów przekroczyło limit czasu; możesz wznowić pisanie albo odrzucić ofertę."),
)

ZNACZKI_ZATRZYMAN: tuple[tuple[str, str], ...] = (
    ("kanał prowadzi do innej oferty", "Link do innej oferty"),
    ("kanał prowadzi do innej firmy", "Link do innej firmy"),
    ("kanał: brak darmowej ścieżki aplikowania", "Brak formularza"),
    ("kanał płatny", "Płatny portal"),
    ("kanał: ogłoszenia nie ma w publicznym api", "Ogłoszenie mogło wygasnąć"),
    ("kanał: firma i tytuł niepotwierdzone", "Niepotwierdzony formularz"),
    ("kanał: firma niepotwierdzona", "Niepotwierdzony formularz"),
    ("czeka na odpowiedzi:", "Czeka na Twoje odpowiedzi"),
    ("spór filtrów", "Kontrola CV"),
    ("nie znaleziono spornego zdania w dokumencie", "Nie znaleziono zdania do zmiany"),
    ("nie udało się zastosować rozstrzygnięcia", "Nie zastosowano rozstrzygnięcia"),
    ("sprzeczność w bazie: nie udało się wskazać", "Nie wskazano wpisów w bazie"),
    ("filtr ", "Kontrola CV"),
    ("skrócenie cv:", "Kontrola CV"),
    ("cv: profil w trzeciej osobie", "Kontrola CV"),
    ("cv ma ", "CV wyszło za długie"),
    ("status w baserow już jest", "Już obsłużona w magazynie"),
    ("opis oferty za krótki", "Za krótki opis ogłoszenia"),
    ("tryb: praca w biurze albo hybryda", "Praca nie jest zdalna"),
    ("kraj: ogłoszenie wyklucza kandydata z polski", "Wyklucza kandydatów z Polski"),
    ("ocena: skrypt oceny nie dał wyniku", "Błąd oceny"),
    ("research: agent nie zapisał", "Błąd sprawdzania firmy"),
    ("research: odpowiedź bez pola", "Błąd sprawdzania firmy"),
    ("research: nieczytelne pole", "Błąd sprawdzania firmy"),
    ("research:", "Przeciwwskazanie w firmie"),
    ("pdf listu:", "Błąd tworzenia PDF"),
    ("pdf:", "Błąd tworzenia PDF"),
    ("rola wygasła", "Ogłoszenie wygasło"),
    ("formularz wymagał zalogowania", "Wymaga zalogowania"),
    ("portal odrzucił połączenie", "Portal zablokował połączenie"),
    ("captcha", "Wymaga rozwiązania CAPTCHA"),
    ("przekroczony czas", "Przekroczony limit czasu"),
)


FRAZY_ODWOLANEJ_ZGODY_CHATGPT = (
    "zgoda dla konta chatgpt",
    "zgoda na używanie planu chatgpt",
    "konto chatgpt wymaga ponownego zalogowania",
    "konto chatgpt nie jest zalogowane",
    "sesja konta chatgpt wygasła",
)


def czy_odwolana_zgoda_chatgpt(powod: str) -> bool:
    """Czy zatrzymanie wynika z wygasłego lub odwołanego logowania konta ChatGPT (wymaga „Zaloguj ponownie”)."""
    low = " ".join(str(powod or "").split()).lower()
    return any(f in low for f in FRAZY_ODWOLANEJ_ZGODY_CHATGPT)


def _zdanie_kroku(krok: str, szczegol: str) -> str:
    etap = ETAPY_POTOKU.get(krok.lower(), "przygotowania dokumentów")
    s = szczegol.lower()
    if ODMOWA_MCP.lower() in s:
        return ODMOWA_MCP
    if czy_odwolana_zgoda_chatgpt(s):
        return (
            f"Zgoda dla konta ChatGPT została odwołana albo sesja wygasła podczas {etap}; "
            "kliknij „Zaloguj ponownie” i wróć, aby wznowić pisanie."
        )
    if "bladmodelu" in s:
        return f"Model AI nie odpowiedział podczas {etap}; możesz wznowić pisanie albo odrzucić ofertę."
    if any(f in s for f in ("przekroczony czas", "timeouterror", "timeoutexpired", "limit czasu")):
        return f"Przygotowanie dokumentów przekroczyło limit czasu podczas {etap}; możesz wznowić pisanie albo odrzucić ofertę."
    if "bladodpowiedzi" in s:
        return f"Model AI zwrócił nieczytelną odpowiedź podczas {etap}; możesz wznowić pisanie albo odrzucić ofertę."
    return f"Automat napotkał błąd podczas {etap}; możesz wznowić pisanie albo odrzucić ofertę."


def zdanie_zdjetego_ogloszenia(tekst: str) -> str:
    """Zdanie „Ogłoszenie zostało zdjęte (<cytat>). Nic nie wysłano.” z powodu wysyłki; pusty tekst, gdy to inny powód."""
    m = re.match(r"Ogłoszenie zostało zdjęte \(.*?\)\. Nic nie wysłano\.", " ".join((tekst or "").split()))
    return m.group(0) if m else ""


def powod_zatrzymania(tekst: str) -> str:
    """Surowy powód zatrzymania albo oczekiwania z potoku zamienia na jedno zdanie po polsku: co się stało i co można zrobić."""
    p = " ".join((tekst or "").split())
    if not p:
        return ""
    if zdjete := zdanie_zdjetego_ogloszenia(p):  # zdanie gotowe z serwera: bez „wznowić pisanie”, z kropką
        return zdjete
    low = p.lower()
    if low.startswith("czeka na odpowiedzi:"):
        m = re.match(r"^czeka na odpowiedzi:\s*(\d+)", low)
        if m:
            n = int(m.group(1))
            slowo = liczebnik(n, "pytanie", "pytania", "pytań")
            return (
                f"Potrzebne są odpowiedzi na {n} {slowo}; "
                "otwórz plik z pytaniami na stronie oferty i zapisz odpowiedzi, aby dokończyć CV."
            )
        return "Potrzebne są Twoje odpowiedzi; otwórz plik z pytaniami na stronie oferty i zapisz odpowiedzi, aby dokończyć CV."
    if m := re.match(r"^bieg przerwany na kroku\s+([a-z0-9_-]+|\?)", low):
        if m.group(1) == "start":
            return "Przygotowanie dokumentów zostało przerwane przed rozpoczęciem; możesz wznowić pisanie albo odrzucić ofertę."
        etap = ETAPY_POTOKU.get(m.group(1), "przygotowania dokumentów")
        return f"Przygotowanie dokumentów zostało przerwane podczas {etap}; możesz wznowić pisanie albo odrzucić ofertę."
    if m := re.match(r"^krok\s+([a-z0-9_-]+|\?)\s*:\s*(.*)$", p, re.I):
        return _zdanie_kroku(m.group(1), m.group(2))
    if low.startswith("teczka:"):
        return "Dokumenty tej oferty zostały zatrzymane; przejrzyj pliki na stronie oferty i zdecyduj, czy wznowić pisanie albo odrzucić ofertę."
    if m := re.match(r"^([a-z0-9_-]+)\s*:\s*model nie zwrócił pól\b", low):
        etap = ETAPY_POTOKU.get(m.group(1), "przygotowania dokumentów")
        return f"Model AI zwrócił niepełną odpowiedź podczas {etap}; możesz wznowić pisanie albo odrzucić ofertę."
    if m := re.match(r"^ocena\s+(\d+)%", low):
        return f"Ocena dopasowania ({m.group(1)}%) jest poniżej progu automatycznego pisania; możesz pisać mimo to albo odrzucić ofertę."
    if m := re.match(r"^ocena brak procentu[\s:]*(.*?)\.?$", p, re.I):
        powod = f": {m.group(1)}" if m.group(1) else ""
        return f"Oferta nie ma procentu dopasowania{powod}; możesz pisać mimo to albo odrzucić ofertę."
    if low.startswith("research: agent nie zapisał") and czy_odmowa_mcp(low):
        return ODMOWA_MCP
    for poczatek, zdanie in ZATRZYMANIA:
        if low.startswith(poczatek):
            return zdanie
    if low.startswith("sesja ") and "wygasła" in low:
        return "Sesja na portalu wygasła; zaloguj się ponownie i ponów wysyłkę."
    if any(f in low for f in ("spór filtrów", "werdykt:", "cv-filtr-")):
        return "Kontrola faktów i jakości wymaga Twojej decyzji; przejrzyj raport na stronie oferty i zdecyduj, co dalej."
    if "_bezponowien" in low or "codex" in low:
        return "Automat napotkał błąd podczas przygotowania dokumentów; możesz wznowić pisanie albo odrzucić ofertę."
    oczyszczony = re.sub(r"\bteczka\s*:|\b(?:pytania\.md|BladModelu|krok(?:u)?)\b", "", p, flags=re.I)
    oczyszczony = " ".join(oczyszczony.split()).strip(" ,:;-.")
    if not oczyszczony or len(oczyszczony) <= 2:
        return "Przygotowanie dokumentów zostało zatrzymane; możesz wznowić pisanie albo odrzucić ofertę."
    return f"Oferta została zatrzymana ({oczyszczony}); możesz wznowić pisanie albo odrzucić ofertę."


def etykieta_powodu(powod: str) -> str:
    """Pełne zdanie po polsku dla powodu z listy; powód spoza tabeli (własna lista w konfiguracji) zostaje jak jest."""
    return ETYKIETY_POWODOW.get(powod, powod[:1].upper() + powod[1:])


_RX_STATUS_ODRZUCENIA = re.compile(r"^ODRZUCONE\s+(\d{4}-\d{2}-\d{2})\s*(?:\((.*)\))?\s*$", re.I)


def kiedy_dzien(zmieniono: str, dzis: datetime.date | None) -> str:
    """„dziś”, „wczoraj” albo „20.11.2026” z daty ISO; pusty tekst, gdy daty brak."""
    if not zmieniono or not dzis:
        return ""
    try:
        x = datetime.date.fromisoformat(str(zmieniono)[:10])
    except ValueError:
        return ""
    if x == dzis:
        return "dziś"
    if x == dzis - datetime.timedelta(days=1):
        return "wczoraj"
    return f"{x.day}.{x.month}.{x.year}"


def powod_odrzucenia_czytelnie(powod: str) -> str:
    """Powód odrzucenia jako zwykłe zdanie bez „auto:” i cytatu (pusty tekst, gdy powodu nie ma)."""
    p = re.sub(r"^auto:\s*", "", " ".join((powod or "").split()), flags=re.IGNORECASE)
    p = re.split(r"\s+—\s+", p, maxsplit=1)[0].strip()
    if p in ETYKIETY_POWODOW:
        return ETYKIETY_POWODOW[p]
    if p.lower().startswith("rola wygasła"):
        return ETYKIETY_POWODOW["rola wygasła"]
    return p[:1].upper() + p[1:]


def zdanie_odrzucenia(powod: str, zmieniono: str = "", dzis: datetime.date | None = None) -> str:
    """„Odrzucona 20.11.2026. Powód: …” (albo zdanie o zdjętym ogłoszeniu): data i powód odrzucenia po polsku."""
    if zdjete := zdanie_zdjetego_ogloszenia(powod):
        return zdjete
    kiedy, p = kiedy_dzien(zmieniono, dzis), powod_odrzucenia_czytelnie(powod)
    return " ".join((f"Odrzucona {kiedy}." if kiedy else "Odrzucona.", f"Powód: {p}." if p else "")).strip()


def odrzucenie_z_magazynu(status: str, dzis: datetime.date | None = None) -> str:
    """Zdanie o odrzuceniu z wpisu magazynu „ODRZUCONE 2026-11-20 (decyzja właściciela: strona, powód)”."""
    m = _RX_STATUS_ODRZUCENIA.match(" ".join(str(status or "").split()))
    if not m:
        return ""
    w_nawiasie = opis_decyzji((m.group(2) or "").strip())
    powod = re.sub(r"^(?:decyzja właściciela:\s*strona,\s*|auto:\s*)", "", w_nawiasie, flags=re.I)
    return zdanie_odrzucenia(powod, m.group(1), dzis)


def link_ogloszenia(o: dict) -> str:
    """Odnośnik „Otwórz ogłoszenie” do adresu oferty (albo kanału); pusty tekst, gdy adres nie jest http(s)."""
    url = str(o.get("url") or o.get("kanal_url") or "")
    if not url.startswith(("http://", "https://")):
        return ""
    return (
        f'<p class="ogloszenie"><a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">'
        f"{ikona('ext', 'i-xs')}Otwórz ogłoszenie</a></p>"
    )


KONTROLE_KANALU: tuple[tuple[str, str], ...] = (
    ("kanał prowadzi do innej oferty", "kanal:inna_oferta"),
    ("kanał prowadzi do innej firmy", "kanal:inna_firma"),
    ("kanał: firma i tytuł niepotwierdzone", "kanal:niepotwierdzone"),
    ("kanał: firma niepotwierdzona", "kanal:firma_niepotwierdzona"),
    ("kanał: ogłoszenia nie ma w publicznym api", "kanal:brak_w_api"),
    ("kanał płatny", "kanal:platny"),
    ("kanał: brak darmowej ścieżki aplikowania", "kanal:brak_sciezki"),
    ("kraj:", "kanal:kraj"),
)
