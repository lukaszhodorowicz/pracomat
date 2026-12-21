"""Skład i kontrola HTML CV po kroku 3: tytuł z oferty, klauzula RODO (D-2026-09-21-01) i kontrola 1. osoby w profilu.

Model pisze treść CV w pierwszej osobie, bez zmiany tytułu stanowiska (wstawia go kod z danych oferty)
i bez klauzuli RODO (kod dokleja gotową klauzulę w języku CV według D-2026-09-21-01: dokument PL albo
pracodawca z Unii). Po wygenerowaniu CV sprawdzenie wykrywa profil napisany w trzeciej osobie.
"""

from __future__ import annotations

import html as html_mod
import re

KLAUZULA_PL = (
    "Wyrażam zgodę na przetwarzanie moich danych osobowych zawartych w tej aplikacji "
    "na potrzeby procesu rekrutacji zgodnie z rozporządzeniem Parlamentu Europejskiego "
    "i Rady (UE) 2016/679 (RODO)."
)
KLAUZULA_EN = (
    "I hereby consent to the processing of my personal data contained in this application "
    "for the purposes of the recruitment process, in accordance with Regulation (EU) 2016/679 (GDPR)."
)

_RX_PL_ZNAKI = re.compile(r"[ąćęłńóśźż]", re.IGNORECASE)
_RX_PL_SLOWA = re.compile(
    r"\b(?:stanowisko|profil\s+zawodowy|doświadczenie|doswiadczenie|kompetencje|umiejętności|"
    r"umiejetnosci|wykształcenie|wyksztalcenie|osiągnięcia|osiagniecia|informacje\s+dodatkowe|"
    r"kontakt|oraz|przez|dla|się|jest|który|która|które|obecnie|zespołów|procesów|"
    r"projektuję|projektuje|buduję|buduje|wdrażam|wdraża|zarządzam|zarządza|"
    r"pracuję|pracuje|prowadzę|prowadzi|tworzę|tworzy|rozwijam|rozwija|"
    r"zaprojektowałem|zaprojektowałam|wdrożyłem|wdrożyłam|zbudowałem|zbudowałam)\b",
    re.IGNORECASE,
)
_RX_EN_SLOWA = re.compile(
    r"\b(?:professional\s+summary|professional\s+profile|profile|summary|position|target\s+role|"
    r"experience|education|skills|contact|and|the|with|for|that|from|this|have|has|"
    r"design|designs|build|builds|workflow|workflows|teams|systems|present|"
    r"himself|herself|their|our|who|my|manage|manages|lead|leads)\b",
    re.IGNORECASE,
)

_RX_RODO_TRESC = re.compile(
    r"wyra[żz]am\s+zgod[ęe]\s+na\s+przetwarzanie"
    r"|przetwarzanie\s+(?:moich\s+)?danych\s+osobowych.*(?:rekrutac|rodo|2016/679|zgod)"
    r"|i\s+hereby\s+consent\s+to\s+the\s+processing"
    r"|consent\s+to\s+the\s+processing\s+of\s+(?:my\s+)?personal\s+data"
    r"|processing\s+of\s+(?:my\s+)?personal\s+data.*(?:recruitment|gdpr|2016/679)"
    r"|regulation\s*\(eu\)\s*2016/679",
    re.IGNORECASE | re.DOTALL,
)
_RX_RODO_BLOK = re.compile(
    r"(?:<h2\b[^>]*>\s*(?:klauzula\s+rodo|rodo|gdpr|data\s+processing(?:\s+consent)?|privacy\s+consent)\s*:?\s*</h2>\s*)?"
    r"<(p|footer)\b[^>]*>.*?</\1>",
    re.IGNORECASE | re.DOTALL,
)

_NAGLOWKI_TYTULU = (
    r"stanowisko(?:\s+docelowe)?|rola(?:\s+docelowa)?|tytu[łl](?:\s+(?:stanowiska|roli))?|"
    r"position|target\s+(?:position|role|title)|desired\s+(?:position|role)|job\s+title|role|title|headline"
)
_RX_SEKCJA_TYTULU = re.compile(
    rf"(<h2\b[^>]*>\s*(?:{_NAGLOWKI_TYTULU}))(?:\s*:[^<]*)?(</h2>)(.*?)(?=<h[12]\b|$)",
    re.IGNORECASE | re.DOTALL,
)
_RX_SEKCJA_KONTAKTU = re.compile(
    r"(<h2\b[^>]*>\s*(?:kontakt|dane\s+kontaktowe|contact(?:\s+(?:information|details))?)\s*:?\s*</h2>.*?)(?=<h[12]\b|$)",
    re.IGNORECASE | re.DOTALL,
)
_RX_SEKCJA_PROFILU = re.compile(
    r"<h2\b[^>]*>\s*(?:profil(?:\s+zawodowy)?|podsumowanie(?:\s+zawodowe)?|o\s+mnie|"
    r"profile|professional\s+(?:profile|summary)|executive\s+summary|"
    r"career\s+(?:profile|summary)|summary|about(?:\s+me)?|overview)\s*:?\s*</h2>(.*?)(?=<h[12]\b|$)",
    re.IGNORECASE | re.DOTALL,
)

_PORTALE_PL = ("pracuj.pl", "justjoin.it", "nofluffjobs.com", "rocketjobs.pl", "bulldogjob.pl", "theprotocol.it")
_RX_WYMOG_RODO = re.compile(
    r"klauzul[aęiy]\s+(?:rodo|o\s+przetwarzaniu|zgody)|gdpr\s+clause|include\s+(?:a\s+)?gdpr|"
    r"wyra[żz]am\s+zgod[ęe]\s+na\s+przetwarzanie",
    re.IGNORECASE,
)
_RX_FORMA_PRAWNA_UE = re.compile(
    r"\b(?:sp\.?\s*z\s*o\.?\s*o\.?|sp[óo][łl]ka\s+z\s+o\.?\s*o\.?|sp\.?\s*[kj]\.?|s\.?\s*a\.?\s*s\.?|"
    r"gmbh|b\.?\s*v\.?|s\.?\s*r\.?\s*l\.?|s\.?\s*r\.?\s*o\.?|s\.?\s*p\.?\s*a\.?|sarl|kft\.?|o[üu]|uab|sia|aps|oy)\b",
    re.IGNORECASE,
)
_RX_UE = re.compile(
    r"\b(?:european\s+union|unia\s+europejska|unii\s+europejskiej|eu|ue|"
    r"poland|polsk[aieą]|polsce|germany|niemc(?:y|zech|iec)|france|francj[aię]|"
    r"netherlands|holandi[aię]|niderland(?:y|ach)|spain|hiszpani[aię]|italy|w[łl]och(?:y|ach)|"
    r"sweden|szwecj[aię]|denmark|dani[aię]|finland|finlandi[aię]|ireland|irlandi[aię]|"
    r"austri[aię]|belgium|belgi[aię]|czechia|czech\s+republic|czech(?:y|ach)|"
    r"slovakia|s[łl]owacj[aię]|portugal|portugali[aię]|estoni[aię]|lithuania|litw[aieą]|"
    r"latvia|[łl]otw[aieą]|luxembourg|luksemburg\w*|hungary|w[ęe]gr(?:y|zech)|"
    r"romania|rumuni[aię]|bulgaria|bu[łl]gari[aię]|croatia|chorwacj[aię]|slovenia|s[łl]oweni[aię]|"
    r"greece|grecj[aię]|cyprus|cypr\w*|malt[aieą]|warsaw|warszaw[aieą]|krak[óo]w\w*|cracow|"
    r"wroc[łl]aw\w*|gda[ńn]sk\w*|pozna[ńn]\w*|katowic\w*|[łl][óo]d[źz]\w*|berlin\w*|munich|monachium|"
    r"hamburg\w*|frankfurt\w*|amsterdam\w*|paris|pary[żz]\w*|dublin\w*|madrid|madryt\w*|barcelon\w*|"
    r"stockholm|sztokholm\w*|copenhagen|kopenhag\w*|vienna|wiede[ńn]\w*|prague|prag\w*|tallinn\w*|"
    r"lisbon|lizbon\w*|helsink\w*|brussels|bruksel\w*|milan|mediolan\w*|rome|rzym\w*)\b",
    re.IGNORECASE,
)
_RX_NEGACJA_UE = re.compile(
    r"brak\s+oddzia[łl]u|nie\s+ma\s+oddzia[łl]u|bez\s+oddzia[łl]u|no\s+(?:office|entity|branch)\s+in|"
    r"outside\s+(?:the\s+)?eu\b|non-eu\b|spoza\s+(?:ue|unii|polski)|not\s+(?:based|located)\s+in\s+(?:the\s+)?eu",
    re.IGNORECASE,
)
_RX_LINIA_SIEDZIBY = re.compile(
    r"siedzib|headquarter|\bhq\b|oddzia[łl]|biur|office|based\s+in|located\s+in|registered|"
    r"sp[óo][łl]k|entity|pracodawc|employer|firma|company|founded\s+in|za[łl]o[żz]on|\bkraj\b|\bcountry\b",
    re.IGNORECASE,
)
_RX_POZA_UE = re.compile(
    r"\b(?:usa|u\.s\.a?\.?|us-based|united\s+states|delaware|california|san\s+francisco|new\s+york|austin|texas|"
    r"boston|seattle|uk|uk-based|united\s+kingdom|london|canada|toronto|vancouver|australia|sydney|melbourne|"
    r"switzerland|zurich|geneva|singapore|israel|tel\s+aviv|japan|tokyo|norway|oslo)\b",
    re.IGNORECASE,
)
_RX_RYNEK = re.compile(r"\b(?:clients|customers|klienci|klient[óo]w|hire\s+globally|hiring\s+in|users\s+in)\b", re.IGNORECASE)

_RX_EN_3OS_ZAIMEK = re.compile(r"\b(?:he|him|his|himself|she|her|herself)\b", re.IGNORECASE)
_RX_EN_1OS = re.compile(r"\b(?:I|I['’](?:m|ve|d)|[Mm]y|[Mm]yself)\b")
_RX_EN_WHO_3OS = re.compile(
    r"\bwho\s+(?:designs|builds|leads|manages|creates|develops|delivers|automates|drives|owns|"
    r"implements|architects|specializes|focuses|combines|brings|works|turns|helps|supports|"
    r"optimizes|streamlines|integrates|runs|operates|writes|maintains|oversees|coordinates|transforms)\b",
    re.IGNORECASE,
)

_CZASOWNIKI_PL_3OS = (
    r"projektuje|buduje|wdra[żz]a|zarz[ąa]dza|tworzy|rozwija|pracuje|prowadzi|kieruje|"
    r"automatyzuje|optymalizuje|integruje|analizuje|planuje|koordynuje|raportuje|monitoruje|"
    r"nadzoruje|realizuje|organizuje|opracowuje|przygotowuje|wykorzystuje|stosuje|dostarcza|"
    r"odpowiada|wspiera|wsp[óo][łl]pracuje|szkoli|pisze|programuje|konfiguruje|testuje|utrzymuje|"
    r"administruje|migruje|skaluje|specjalizuje|koncentruje|skupia|[łl][ąa]czy|przek[łl]ada|"
    r"negocjuje|prezentuje|publikuje|doradza|konsultuje|pomaga|uruchamia|wprowadza|przekszta[łl]ca|"
    r"usprawnia|zwi[ęe]ksza|skraca|obni[żz]a|osi[ąa]ga|posiada|"
    r"zaprojektowa[łl]a?|zbudowa[łl]a?|wdro[żz]y[łl]a?|zarz[ąa]dza[łl]a?|stworzy[łl]a?|tworzy[łl]a?|"
    r"rozwija[łl]a?|pracowa[łl]a?|prowadzi[łl]a?|kierowa[łl]a?|automatyzowa[łl]a?|zoptymalizowa[łl]a?|"
    r"zintegrowa[łl]a?|zrealizowa[łl]a?|przygotowywa[łl]a?|uruchomi[łl]a?|wprowadzi[łl]a?|"
    r"zwi[ęe]kszy[łl]a?|zredukowa[łl]a?|osi[ąa]gn[ąa][łl]|osi[ąa]gn[ęe][łl]a?|odpowiada[łl]a?|"
    r"wsp[óo][łl]pracowa[łl]a?|przeprowadzi[łl]a?|wynegocjowa[łl]a?|przekszta[łl]ci[łl]a?|szkoli[łl]a?|wspiera[łl]a?"
)
_RX_PL_3OS = re.compile(rf"\b({_CZASOWNIKI_PL_3OS})\b", re.IGNORECASE)
_RX_PL_SAM_3OS = re.compile(rf"\b(?:sam|sama)\s+({_CZASOWNIKI_PL_3OS})\b", re.IGNORECASE)
_RX_PL_1OS = re.compile(
    r"\b(?:ja|mój|moja|moje|moim|moją|moich|moimi|mojego|mojej|mnie|mną|mi|jestem|mam|"
    r"(?!dzia[łl]em|udzia[łl]em|oddzia[łl]em|podzia[łl]em|przedzia[łl]em|materia[łl]em|kana[łl]em|"
    r"potencja[łl]em|sygna[łl]em|kapita[łl]em|cia[łl]em|kawa[łl]em|wa[łl]em|strza[łl]em)"
    r"[a-ząćęłńóśźż]{3,}(?:łem|łam|uję)|"
    r"wdrażam|zarządzam|tworzę|rozwijam|prowadzę|szukam|łączę|wspieram|dostarczam|odpowiadam|"
    r"szkolę|piszę|pomagam|wprowadzam|uruchamiam|przekształcam|zwiększam|skracam|usprawniam|"
    r"uczę|doradzam|skupiam|posiadam|osiągam|obniżam|przekładam)\b",
    re.IGNORECASE,
)
_RX_PODMIOT_RZECZ = re.compile(
    r"\b(?:co|kt[óo]re|system|narz[ęe]dzie|rozwi[ąa]zanie|aplikacja|platforma|firma|zesp[óo][łl]|proces|projekt)\s+$",
    re.IGNORECASE,
)


def _czysty_tekst(fragment: str) -> str:
    return " ".join(html_mod.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def usun_klauzule_rodo(cv_html: str) -> str:
    """Usuwa z HTML klauzulę RODO/GDPR dopisaną przez model, zostawiając resztę dokumentu bez zmian."""
    return _RX_RODO_BLOK.sub(
        lambda m: "" if _RX_RODO_TRESC.search(_czysty_tekst(m.group(0))) else m.group(0),
        cv_html or "",
    ).strip()


def _jezyk_tekstu(tekst: str) -> str:
    pl_znaki = len(_RX_PL_ZNAKI.findall(tekst))
    pl_slowa, en_slowa = len(_RX_PL_SLOWA.findall(tekst)), len(_RX_EN_SLOWA.findall(tekst))
    if pl_slowa > en_slowa:
        return "pl"
    if en_slowa > pl_slowa:
        return "pl" if pl_znaki >= 5 and pl_znaki * 100 >= max(len(tekst), 1) else "en"
    return "pl" if pl_znaki * 200 >= max(len(tekst), 1) else "en"


def jezyk_cv(cv_html: str) -> str:
    """Język CV („pl” albo „en”) ustalony bez wpływu klauzuli RODO i imienia w `<h1>`."""
    bez_h1 = re.sub(r"<h1\b[^>]*>.*?</h1>", " ", usun_klauzule_rodo(cv_html), flags=re.I | re.S)
    return _jezyk_tekstu(_czysty_tekst(bez_h1))


def wstaw_tytul(cv_html: str, tytul: str, jez: str = "en") -> str:
    """Wstawia dokładny tytuł z danych oferty do sekcji Stanowisko/Position w `cv_html`."""
    czysty = (tytul or "").strip()
    if not czysty:
        return cv_html
    bezpieczny = html_mod.escape(czysty, quote=False)
    if _RX_SEKCJA_TYTULU.search(cv_html):
        return _RX_SEKCJA_TYTULU.sub(
            lambda m: f"{m.group(1)}{m.group(2)}\n<p>{bezpieczny}</p>\n", cv_html, count=1
        )
    blok = f"\n<h2>{'Stanowisko' if jez == 'pl' else 'Position'}</h2>\n<p>{bezpieczny}</p>\n"
    if _RX_SEKCJA_KONTAKTU.search(cv_html):
        return _RX_SEKCJA_KONTAKTU.sub(lambda m: m.group(1).rstrip() + blok, cv_html, count=1)
    if re.search(r"</h1>", cv_html, re.IGNORECASE):
        return re.sub(r"(</h1>)", lambda m: m.group(1) + blok, cv_html, count=1, flags=re.IGNORECASE)
    return blok.lstrip("\n") + cv_html


def _pole_md(oferta_md: str, etykieta: str) -> str:
    m = re.search(rf"\*\*{re.escape(etykieta)}:\*\*\s*(.+)", oferta_md or "", re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _linia_ue(linia: str) -> bool:
    return bool(linia and not _RX_NEGACJA_UE.search(linia) and _RX_UE.search(linia))


def wymaga_rodo(jez_cv: str, oferta: dict, oferta_md: str = "", research_md: str = "") -> bool:
    """Reguła D-2026-09-21-01: klauzula RODO, gdy dokument jest po polsku albo pracodawca jest z Unii."""
    if jez_cv == "pl":
        return True
    o = oferta or {}
    adresy = f"{o.get('url', '')} {o.get('kanal_url', '')}".lower()
    if o.get("tab") == 624 or str(o.get("kanal", "")).lower() == "pracuj" or any(p in adresy for p in _PORTALE_PL):
        return True
    opis = str(o.get("opis") or "")
    if _RX_WYMOG_RODO.search(opis) or _RX_WYMOG_RODO.search(oferta_md or "") or (opis and _jezyk_tekstu(opis) == "pl"):
        return True
    pracodawca = " ".join(filter(None, (str(o.get("firma") or ""), _pole_md(oferta_md, "Company"), _pole_md(oferta_md, "Pracodawca faktyczny"))))
    if _RX_FORMA_PRAWNA_UE.search(pracodawca):
        return True
    hq_poza_ue = False
    for linia in (research_md or "").splitlines():
        if not _RX_LINIA_SIEDZIBY.search(linia):
            continue
        if _linia_ue(linia):
            return True
        if _RX_POZA_UE.search(linia):
            hq_poza_ue = True
    for lok in (str(o.get("lokalizacja") or ""), _pole_md(oferta_md, "Location"), _pole_md(oferta_md, "Pracodawca faktyczny")):
        if _linia_ue(lok):
            return True
    return not hq_poza_ue and any(not _RX_RYNEK.search(l) and _linia_ue(l) for l in (research_md or "").splitlines())


def ustaw_rodo(cv_html: str, jez_cv: str, potrzebna: bool, klauzula_pl: str = "") -> str:
    """Usuwa ewentualną klauzulę od modelu i dokleja gotową w języku CV, jeśli reguła tego wymaga."""
    czysty = usun_klauzule_rodo(cv_html).rstrip()
    if not potrzebna:
        return czysty
    klauzula = KLAUZULA_EN
    if jez_cv == "pl":
        klauzula = html_mod.escape(klauzula_pl, quote=False) if klauzula_pl else KLAUZULA_PL
    return f"{czysty}\n<p><em>{klauzula}</em></p>"


def zloz_cv(cv_html: str, oferta: dict, oferta_md: str = "", research_md: str = "", *, klauzula_pl: str = "") -> str:
    """Pełny skład HTML CV po modelu: czysta klauzula, język CV, tytuł z oferty i RODO wg D-2026-09-21-01."""
    czysty = usun_klauzule_rodo(cv_html)
    jez = jezyk_cv(czysty)
    z_tytulem = wstaw_tytul(czysty, (oferta or {}).get("tytul", ""), jez)
    return ustaw_rodo(z_tytulem, jez, wymaga_rodo(jez, oferta or {}, oferta_md, research_md), klauzula_pl)


def wyciagnij_profil(cv_html: str) -> str:
    """Zwraca czysty tekst sekcji profilu zawodowego z `cv_html` (bez klauzuli RODO; pusty ciąg, gdy sekcji brak)."""
    m = _RX_SEKCJA_PROFILU.search(usun_klauzule_rodo(cv_html))
    return _czysty_tekst(m.group(1)) if m else ""


def sprawdz_osobe_profilu(cv_html: str, jez: str | None = None) -> list[str]:
    """Wykrywa 3. osobę w sekcji profilu CV (EN: he/his/himself; PL: 3. os. bez 1. osoby); pusta lista = OK."""
    profil = wyciagnij_profil(cv_html)
    if not profil:
        return []
    jezyk = jez or jezyk_cv(cv_html)
    trafienia: list[str] = []
    if jezyk == "en":
        trafienia.extend(m.group(0) for m in _RX_EN_3OS_ZAIMEK.finditer(profil))
        if not _RX_EN_1OS.search(profil):
            trafienia.extend(m.group(0) for m in _RX_EN_WHO_3OS.finditer(profil))
    else:
        trafienia.extend(m.group(0) for m in _RX_PL_SAM_3OS.finditer(profil))
        if not _RX_PL_1OS.search(profil):
            trafienia.extend(
                m.group(1) for m in _RX_PL_3OS.finditer(profil) if not _RX_PODMIOT_RZECZ.search(profil[: m.start()])
            )
    return list({t.lower(): t for t in reversed(trafienia)}.values())[::-1]
