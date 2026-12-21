#!/usr/bin/env python3
"""Raport ofert cv-match → interaktywny HTML (sortowanie + filtrowanie).

Skanuje wyniki/ i buduje jedną tabelę: oferty ocenione + oferty do oceny ręcznej.
Wynik zapisywany domyślnie do cv-match/raport-oferty-RRRR-MM-DD.html.
"""
import argparse
import datetime
import json
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request

TABELE = (625, 624)
# Adres instancji Baserow i wskazanie tokenu (plik:/env:/keychain:) z zmiennych środowiska; bez nich raport powstaje bez statusów z Baserow.
BASEROW = os.environ.get("CV_MATCH_BASEROW_URL", "https://baserow.example.com").rstrip("/") + "/api/database/rows/table"
# Ręczne domknięcia: katalog oferty → powód. Dla przypadków, których Baserow nie obejmuje
# (duplikat wysłanego ogłoszenia w drugim kanale, oferta wycofana, decyzja właściciela).
DOMKNIETE = os.environ.get("CV_MATCH_DOMKNIETE") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "domkniete.json")

BASE_DEFAULT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))  # katalog repozytorium

PATTERNS = [
    r'"[a-z_]*score[a-z_]*"\s*:\s*"?(\d{1,3})',
    # „Wynik: 72%", „Score pełny: 90%", „Wynik końcowy — 85%", „Ocena pełna: 93%"
    r'\b(?:Wynik|Score|Ocena)\b[^\n:]{0,20}:\s*\*{0,2}\s*(\d{1,3})\s*%',
    r'\bWerdykt bramki[^0-9\n]{0,30}(\d{1,3})\s*%',
]


def token():
    """Token Baserow ze wskazania w CV_MATCH_BASEROW_TOKEN (plik:/env:/keychain:); brak to wyjątek."""
    wskazanie = os.environ.get("CV_MATCH_BASEROW_TOKEN", "")
    if not wskazanie:
        raise RuntimeError("brak zmiennej CV_MATCH_BASEROW_TOKEN (np. plik:~/.config/cv-match/baserow-token)")
    sys.path.insert(0, BASE_DEFAULT)
    from automat import sekret
    return sekret.odczytaj(wskazanie)


def klucze_wiersza(job_id, job_url, firma, tytul):
    """Klucze dopasowania oferty: ID, adres bez ozdobników, firma+tytuł."""
    k = set()
    if job_id:
        k.add("id:" + str(job_id).strip())
    if job_url:
        u = re.sub(r'^https?://(www\.)?', '', str(job_url).strip().lower()).rstrip('/')
        u = u.split('?')[0]
        if u:
            k.add("url:" + u)
    if firma and tytul:
        norm = lambda s: re.sub(r'[^a-z0-9]+', ' ', str(s).lower()).strip()
        # tytuł bez dopisków typu „(m/f/d)" — te same etaty bywają zapisane różnie
        t = norm(re.sub(r'\([^)]*\)', ' ', str(tytul)))
        # firma: wariant pełny i wariant bez nawiasów oraz sufiksów prawnych
        warianty = {norm(firma)}
        goła = re.sub(r'\([^)]*\)', ' ', str(firma))
        goła = re.sub(r'\b(sp\.?\s*z\s*o\.?\s*o\.?|s\.?a\.?|ltd\.?|limited|gmbh|inc\.?|llc|b\.?v\.?)\b',
                      ' ', goła, flags=re.I)
        warianty.add(norm(goła))
        for w in warianty:
            if w and t:
                k.add("ft:" + w + "|" + t)
    return k


def slowa(tekst):
    """Zbiór znaczących słów: małe litery, bez znaków obcych, bez sufiksów prawnych."""
    t = re.sub(r'\([^)]*\)', ' ', str(tekst or ''))
    t = re.sub(r'\b(sp|z|o|o o|s a|ltd|limited|gmbh|inc|llc|b v|polska)\b', ' ', t, flags=re.I)
    t = re.sub(r'[^0-9a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ]+', ' ', t).lower()
    zam = str.maketrans('ąćęłńóśźż', 'acelnoszz')
    return {w.translate(zam) for w in t.split() if len(w) > 2}


def dopasuj_nazwa(katalog, kandydaci):
    """Dopasowanie zapasowe po nazwie katalogu — dla ofert bez pliku oceny.

    Katalog nazywa się `Firma-Tytul-RRRR-MM-DD`, więc jego słowa zawierają
    firmę i tytuł z Baserow. Warunek celowo ostry: co najmniej połowa słów
    firmy (w tym jedno dłuższe niż trzy znaki, żeby nie łapać skrótów)
    oraz co najmniej 60% słów tytułu. Nazwy katalogów skracają firmę
    („Marsh Risk" → „Marsh"), więc pełne pokrycie firmy byłoby za ostre.
    Fałszywe domknięcie oferty, która jest w grze, kosztuje więcej niż
    pozostawienie znaku zapytania.
    """
    kat = slowa(re.sub(r'-\d{4}-\d{2}-\d{2}$', '', katalog))
    if not kat:
        return None
    for firma_s, tytul_s, status in kandydaci:
        if not firma_s or not tytul_s:
            continue
        wspolne_f = firma_s & kat
        if len(wspolne_f) / len(firma_s) < 0.5:
            continue
        if not any(len(w) > 3 for w in wspolne_f):
            continue
        trafione = len(tytul_s & kat) / len(tytul_s)
        if trafione >= 0.6:
            return status
    return None


def pobierz_domkniete():
    """Zwraca {klucz: status} dla wierszy z NIEPUSTYM `Status aplikacji`.

    Domknięte to nie tylko WYSŁANE — ODRZUCONE i POMINIĘTE też są decyzją, która
    zapadła, więc nie wracają do oceny (Baserow = źródło prawdy).
    """
    tok = token()
    out, kandydaci = {}, []
    for tab in TABELE:
        url = (f"{BASEROW}/{tab}/?user_field_names=true&size=200"
               f"&filter__Status+aplikacji__not_empty=")
        while url:
            req = urllib.request.Request(url, headers={
                "Authorization": f"Token {tok}", "User-Agent": "cv-raport-ofert",
                "Content-Type": "application/json"})
            d = json.load(urllib.request.urlopen(req, timeout=60))
            for r in d["results"]:
                st = str(r.get("Status aplikacji") or "").strip()
                if not st:
                    continue
                for k in klucze_wiersza(r.get("Job ID"), r.get("Job URL"),
                                        r.get("Company"), r.get("Job Title")):
                    out[k] = st
                kandydaci.append((slowa(r.get("Company")),
                                  slowa(r.get("Job Title")), st))
            url = d["next"]
    return out, kandydaci


def liczba(v):
    """Baserow oddaje pola liczbowe jako tekst („21000") — bez tego sortowanie
    po kwocie porównywałoby napisy i „9000" wychodziło wyżej niż „21000"."""
    try:
        return int(float(str(v)))
    except (TypeError, ValueError):
        return None


def pobierz_pule():
    """Wiersze z PUSTYM `Status aplikacji` — pula czekająca na decyzję albo na potok."""
    tok = token()
    out = []
    for tab in TABELE:
        url = (f"{BASEROW}/{tab}/?user_field_names=true&size=200"
               f"&filter__Status+aplikacji__empty=")
        while url:
            req = urllib.request.Request(url, headers={
                "Authorization": f"Token {tok}", "User-Agent": "cv-raport-ofert",
                "Content-Type": "application/json"})
            d = json.load(urllib.request.urlopen(req, timeout=60))
            for r in d["results"]:
                triaz = str(r.get("Triaż") or "").strip()
                if triaz.upper().startswith("ODRZUC"):
                    continue  # odsiew nocny już to odrzucił
                # „35% (mediana z 3, wstępna)" → 35; bierzemy pierwszą liczbę przed %
                m = re.search(r'(\d{1,3})\s*%', str(r.get("Ocena wstępna") or ""))
                ocena = int(m.group(1)) if m else None
                out.append(dict(
                    wiersz=r["id"], tab=tab, triaz=triaz or "brak triażu",
                    nazwa=f"{r.get('Job Title') or '(bez tytułu)'}, {r.get('Company') or '?'}",
                    data=str(r.get("Pobrano") or "")[:10], ocena=ocena,
                    stawka=str(r.get("Salary") or "").strip(),
                    stawka_od=liczba(r.get("Stawka od")),
                    stawka_do=liczba(r.get("Stawka do")),
                    klucze=sorted(klucze_wiersza(r.get("Job ID"), r.get("Job URL"),
                                                 r.get("Company"), r.get("Job Title"))),
                    url=r.get("Job URL") or ""))
            url = d["next"]
    return out


def skanuj(wyniki):
    rows = []
    for d in sorted(os.listdir(wyniki)):
        if d.startswith("."):  # ukryte katalogi, np. .stfolder Syncthinga
            continue
        p = os.path.join(wyniki, d)
        if not os.path.isdir(p):
            continue
        pliki = set(os.listdir(p))
        ocena_p = os.path.join(p, "ocena.md")
        score = None
        tytul = None
        job_id = job_url = firma = tytul_of = None
        if os.path.exists(ocena_p):
            t = open(ocena_p, encoding="utf-8", errors="ignore").read()
            m = re.search(r'"job_id"\s*:\s*"?(\d{5,})', t)
            if not m:
                m = re.search(r'linkedin\.com/jobs/view/(\d{5,})', t)
            if m:
                job_id = m.group(1)
            m = re.search(r'"job_url"\s*:\s*"([^"]+)"', t)
            job_url = m.group(1) if m else None
            m = re.search(r'"company_name"\s*:\s*"([^"]+)"', t)
            firma = m.group(1) if m else None
            m = re.search(r'"job_title"\s*:\s*"([^"]+)"', t)
            tytul_of = m.group(1) if m else None
            for pat in PATTERNS:
                m = re.search(pat, t, re.I)
                if m:
                    score = int(m.group(1))
                    break
            m = re.search(r'^#\s*(?:Ocena dopasowania\s*[—-]\s*)?(.+)', t, re.M)
            if m:
                tytul = m.group(1).strip()
        # Uzupełnienie z oferta.md — wiele katalogów ma ocenę bez bloku JSON,
        # ale nagłówek oferty niesie firmę i adres ogłoszenia.
        oferta_p = os.path.join(p, "oferta.md")
        if os.path.exists(oferta_p) and not (job_url and firma):
            t2 = open(oferta_p, encoding="utf-8", errors="ignore").read()
            if not job_url:
                m = re.search(r'\*\*Job URL:\*\*\s*(\S+)', t2) or \
                    re.search(r'(https?://\S{10,})', t2)
                if m:
                    job_url = m.group(1).rstrip('.,)')
            if not firma:
                m = re.search(r'\*\*Company:\*\*\s*(.+)', t2)
                if m:
                    firma = m.group(1).strip()
            if not tytul_of:
                m = re.search(r'\*\*Job Title:\*\*\s*(.+)', t2)
                if m:
                    tytul_of = m.group(1).strip()
        # Kanał wysyłki bywa jedynym adresem, jaki został — też jako klucz.
        wys_p = os.path.join(p, "do-wysylki.json")
        kanal_url = None
        if os.path.exists(wys_p):
            try:
                kanal_url = json.load(open(wys_p, encoding="utf-8")).get("kanal_url")
            except Exception:
                pass

        m = re.search(r'-(\d{4}-\d{2}-\d{2})$', d)
        data = m.group(1) if m else ""
        nazwa = tytul or re.sub(r'-\d{4}-\d{2}-\d{2}$', '', d).replace('-', ' ')
        cv = any(f.startswith("cv-dopasowane") and f.endswith(".pdf") for f in pliki)
        lst = any(f.startswith("list-motywacyjny") and f.endswith(".pdf") for f in pliki)
        wys = "do-wysylki.json" in pliki
        if score is not None:
            status = "oceniona"
            powod = ""
        elif os.path.exists(ocena_p):
            status = "do sprawdzenia"
            powod = "ocena bez wyniku liczbowego"
        else:
            status = "do sprawdzenia"
            powod = "brak pliku oceny"
        rows.append(dict(katalog=d, nazwa=nazwa, data=data, ocena=score, job_id=job_id,
                         klucze=sorted(klucze_wiersza(job_id, job_url, firma, tytul_of)
                                       | klucze_wiersza(None, kanal_url, None, None)),
                         status=status, powod=powod, cv=cv, list=lst, gotowe=wys,
                         wyslane=False, status_wysylki="", etap="potok",
                         stawka="", stawka_od=None, stawka_do=None,
                         url=job_url or ""))
    return rows


SZABLON = """<!doctype html><html lang=pl><meta charset=utf-8>
<title>Raport ofert pracy — cv-match</title>
<style>
:root{--bg:#fff;--fg:#141414;--mut:#6b6b6b;--lin:#e6e6e6;--acc:#0b5cad;--pas:#f6f8fa}
@media(prefers-color-scheme:dark){:root{--bg:#15171a;--fg:#e9e9e9;--mut:#9aa0a6;--lin:#2b2f34;--acc:#7fb2ee;--pas:#1c1f23}}
*{box-sizing:border-box}
body{margin:0;padding:24px;font:14px/1.5 -apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,sans-serif;background:var(--bg);color:var(--fg)}
h1{font-size:22px;margin:0 0 4px}
.meta{color:var(--mut);font-size:12px;margin-bottom:16px}
.panel{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:14px;padding:12px;background:var(--pas);border:1px solid var(--lin);border-radius:8px}
.stw{white-space:nowrap;font-variant-numeric:tabular-nums}
input,select{font:inherit;padding:6px 9px;border:1px solid var(--lin);border-radius:6px;background:var(--bg);color:var(--fg)}
input[type=search]{min-width:230px}
.licznik{color:var(--mut);font-size:12px;margin-left:auto}
.wrap{overflow-x:auto;border:1px solid var(--lin);border-radius:8px}
table{border-collapse:collapse;width:100%;min-width:760px}
th{position:sticky;top:0;background:var(--pas);text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.03em;color:var(--mut);padding:9px 10px;border-bottom:1px solid var(--lin);cursor:pointer;white-space:nowrap}
th:hover{color:var(--acc)}
th .ar{opacity:.35;font-size:10px}
th.on .ar{opacity:1;color:var(--acc)}
td{padding:7px 10px;border-bottom:1px solid var(--lin);vertical-align:top}
tr:hover td{background:var(--pas)}
.num{color:var(--mut);width:34px;text-align:right}
.dat{color:var(--mut);white-space:nowrap}
.oc{font-weight:700;text-align:right;white-space:nowrap}
.ce{text-align:center;width:44px}
.tag{display:inline-block;font-size:11px;padding:2px 8px;border-radius:99px;border:1px solid var(--lin)}
.tag.ok{color:#1a7f37;border-color:#1a7f3755}
.tag.sp{color:#a05a00;border-color:#a05a0055}
a{color:var(--acc);text-decoration:none} a:hover{text-decoration:underline}
.pusto{padding:26px;text-align:center;color:var(--mut)}
.st{white-space:nowrap;font-size:12px;width:auto;text-align:left}
.w-wys{color:#1a7f37} .w-got{color:#0b5cad;font-weight:600} .w-niep{color:#a05a00} .w-nic{color:var(--mut)}
.e-potwierdzenie{color:#a05a00;border-color:#a05a0055;font-weight:600}
.e-pula{color:#0b5cad;border-color:#0b5cad55}
.e-potok{color:var(--mut)}
.odrz{display:flex;gap:4px;white-space:nowrap}
.odrz button{font:11px/1 inherit;padding:5px 7px;border:1px solid var(--lin);border-radius:6px;background:var(--bg);color:var(--mut);cursor:pointer}
.odrz button:hover{border-color:#b3261e;color:#b3261e}
.odrz button[disabled]{opacity:.35;cursor:not-allowed}
#cofnij{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);display:none;gap:14px;align-items:center;padding:11px 16px;background:var(--fg);color:var(--bg);border-radius:9px;font-size:13px;box-shadow:0 6px 22px #0004;z-index:9}
#cofnij button{font:inherit;font-weight:600;background:none;border:1px solid currentColor;color:inherit;border-radius:6px;padding:4px 10px;cursor:pointer}
.chk{font-size:13px;color:var(--mut);display:flex;align-items:center;gap:6px;cursor:pointer}
</style>
<h1>Raport ofert pracy — cv-match</h1>
<div class=meta id=meta></div>
<div class=panel>
  <input type=search id=q placeholder="Szukaj po nazwie…">
  <select id=fetap><option value="">Etap: wszystkie</option><option value="potwierdzenie">Muszę potwierdzić</option><option value="pula">Do uruchomienia potoku</option><option value="potok">Potok ruszył</option></select>
  <select id=fstatus><option value="">Status: wszystkie</option><option value="oceniona">Tylko ocenione</option><option value="do sprawdzenia">Tylko do sprawdzenia</option></select>
  <select id=fstawka><option value="">Stawka: dowolna</option><option value="jest">Tylko ze stawką</option><option value="brak">Tylko bez stawki</option></select>
  <select id=fkwota><option value="">Pensja: dowolna</option><option value="8000">od 8 tys./mies</option><option value="12000">od 12 tys./mies</option><option value="17000">od 17 tys./mies</option><option value="25000">od 25 tys./mies</option></select>
  <select id=focena><option value="">Ocena: dowolna</option><option value="80">≥ 80%</option><option value="70">≥ 70%</option><option value="60">≥ 60%</option><option value="brak">Bez oceny</option></select>
  <input type=date id=dod title="Data od"><input type=date id=ddo title="Data do">
  <label class=chk><input type=checkbox id=fwys> pokaż też domknięte</label>
  <span class=licznik id=licznik></span>
</div>
<div class=wrap><table>
<thead><tr>
<th class=num data-k=i>#</th>
<th data-k=nazwa>Oferta <span class=ar>↕</span></th>
<th data-k=data>Data <span class=ar>↕</span></th>
<th data-k=ocena>Ocena <span class=ar>↕</span></th>
<th data-k=stawka_do>Stawka <span class=ar>↕</span></th>
<th data-k=etap>Etap <span class=ar>↕</span></th>
<th data-k=status>Status <span class=ar>↕</span></th>
<th data-k=cv>CV <span class=ar>↕</span></th>
<th data-k=list>List <span class=ar>↕</span></th>
<th data-k=gotowe>Stan wysyłki <span class=ar>↕</span></th>
<th>Odrzuć</th>
</tr></thead>
<tbody id=body></tbody></table></div>
<div id=cofnij><span id=cofnij-txt></span><button id=cofnij-btn>Cofnij</button></div>
<div class=pusto id=pusto hidden>Brak ofert spełniających filtry.</div>
<script>
const DANE = __DANE__, INFO = __INFO__, TOKEN = __TOKEN__, API = __BASEROW__;
const ETAPY = {potwierdzenie:'muszę potwierdzić', pula:'do uruchomienia potoku', potok:'potok ruszył'};
const POWODY = {DO_POTWIERDZENIA_TRYB:'tryb pracy nierozstrzygnięty', DO_POTWIERDZENIA_WYMOG:'wymóg do sprawdzenia', DO_POTWIERDZENIA:'dane oferty niepełne', KANDYDAT:'przeszła odsiew'};
const opis = p => POWODY[p] || p || '';
document.getElementById('meta').textContent = INFO;
let sortK = 'ocena', sortD = -1;
const el = id => document.getElementById(id);
function tys(n){return n>=1000?Math.round(n/1000)+' tys.':String(n)}
function kolor(o){return o>=80?'#1a7f37':o>=60?'#a05a00':'#b3261e'}
function filtruj(){
  const q = el('q').value.trim().toLowerCase(), st = el('fstatus').value, oc = el('focena').value;
  const od = el('dod').value, dd = el('ddo').value;
  const pokazWys = el('fwys').checked;
  return DANE.filter(r=>{
    if(r.wyslane && !pokazWys) return false;
    if(q && !r.nazwa.toLowerCase().includes(q) && !r.katalog.toLowerCase().includes(q)) return false;
    if(st && r.status !== st) return false;
    if(el('fetap').value && r.etap !== el('fetap').value) return false;
    const kw = el('fkwota').value;
    // Próg mierzymy górną widełką: oferta „8-12 tys." przechodzi przy progu 12 tys.,
    // bo tyle da się z niej wynegocjować.
    if(kw && !(r.stawka_do !== null && r.stawka_do >= +kw)) return false;
    const sw = el('fstawka').value;
    if(sw === 'jest' && !r.stawka) return false;
    if(sw === 'brak' && r.stawka) return false;
    if(oc === 'brak'){ if(r.ocena !== null) return false; }
    else if(oc){ if(r.ocena === null || r.ocena < +oc) return false; }
    if(od && (!r.data || r.data < od)) return false;
    if(dd && (!r.data || r.data > dd)) return false;
    return true;
  });
}
function rysuj(){
  const w = filtruj();
  w.sort((a,b)=>{
    let x=a[sortK], y=b[sortK];
    if(x===null) x = -1; if(y===null) y = -1;
    if(typeof x==='boolean'){x=+x;y=+y}
    if(typeof x==='string') return sortD*x.localeCompare(y,'pl');
    return sortD*(x-y);
  });
  el('body').innerHTML = w.map((r,i)=>`<tr>
    <td class=num>${i+1}</td>
    <td>${r.url?`<a href="${r.url}" target="_blank" rel="noopener">${r.nazwa.replace(/[<>&]/g,'')}</a>`:r.nazwa.replace(/[<>&]/g,'')}</td>
    <td class=dat>${r.data||'—'}</td>
    <td class=oc ${r.ocena!==null?`style="color:${kolor(r.ocena)}"`:''}>${r.ocena!==null?r.ocena+'%':'—'}</td>
    <td class=stw title="${(r.stawka||'').replace(/[<>&"]/g,'')} — cytat z ogłoszenia">${r.stawka_od!==null&&r.stawka_od!==undefined?(r.stawka_od===r.stawka_do?tys(r.stawka_od):tys(r.stawka_od)+'–'+tys(r.stawka_do)):((r.stawka||'').replace(/[<>&]/g,'')||'—')}</td>
    <td><span class="tag e-${r.etap}">${ETAPY[r.etap]||r.etap}</span></td>
    <td><span class="tag ${r.status==='oceniona'?'ok':'sp'}" title="${opis(r.powod)}">${r.status==='do potwierdzenia'?opis(r.powod):r.status}</span></td>
    <td class=ce>${r.cv?'✓':'·'}</td><td class=ce>${r.list?'✓':'·'}</td>
    <td class=odrz>${przyciski(r)}</td>
    <td class="ce st ${r.wyslane?'w-wys':(r.niepewne?'w-niep':(r.gotowe?'w-got':'w-nic'))}" title="${r.status_wysylki|| (r.niepewne?'brak identyfikatora oferty — nie dało się sprawdzić w Baserow':'')}">${r.wyslane?(r.status_wysylki.split(' ')[0]||'domknięte').toLowerCase():(r.niepewne?'⚠ niepewne':(r.gotowe?'kanał ustalony':'—'))}</td>
  </tr>`).join('');
  el('pusto').hidden = w.length>0;
  const ocen = w.filter(r=>r.ocena!==null).length;
  const wys = DANE.filter(r=>r.wyslane).length;
  const zes = w.filter(r=>r.stawka).length;
  el('licznik').textContent = `${w.length} widocznych · ${ocen} z oceną · ${zes} ze stawką · ${w.length-ocen} bez oceny · ${wys} domkniętych ${el('fwys').checked?'(pokazane)':'(ukryte)'}`;
  document.querySelectorAll('th').forEach(th=>th.classList.toggle('on', th.dataset.k===sortK));
}
const ODRZUTY = [
  ['tryb', 'tryb pracy', 'odrzuć: tryb pracy'],
  ['wymog', 'wymogi poza profilem', 'odrzuć: wymogi poza profilem'],
  ['inny', 'inny powód', 'odrzuć: inny powód'],
];
function przyciski(r){
  if(r.wyslane) return '<span class=w-nic>—</span>';
  if(!r.baserow) return '<span class=w-nic title="brak wiersza w bazie — odrzuć ręcznie">—</span>';
  if(!TOKEN) return '<span class=w-nic title="brak tokenu Baserow (CV_MATCH_BASEROW_TOKEN) — przyciski wyłączone">—</span>';
  return ODRZUTY.map(([k,,tyt])=>`<button data-o="${r.baserow[0]}/${r.baserow[1]}" data-p="${k}" title="${tyt}">${k}</button>`).join('');
}
function dzis(){return new Date().toISOString().slice(0,10)}
async function zapisz(tab, wiersz, status){
  const o = await fetch(`${API}/${tab}/${wiersz}/?user_field_names=true`, {
    method:'PATCH',
    headers:{'Authorization':'Token '+TOKEN, 'Content-Type':'application/json'},
    body: JSON.stringify({'Status aplikacji': status})
  });
  if(!o.ok) throw new Error('Baserow '+o.status+' '+(await o.text()).slice(0,140));
}
let cofnijTimer = null;
function pasek(tekst, akcja){
  clearTimeout(cofnijTimer);
  const p = el('cofnij');
  el('cofnij-txt').textContent = tekst;
  p.style.display = 'flex';
  el('cofnij-btn').onclick = async () => { p.style.display='none'; clearTimeout(cofnijTimer); await akcja(); };
  cofnijTimer = setTimeout(()=>{p.style.display='none'}, 10000);
}
document.getElementById('body').addEventListener('click', async e=>{
  const b = e.target.closest('button[data-p]');
  if(!b) return;
  const [tab, wiersz] = b.dataset.o.split('/');
  const rec = DANE.find(r=>r.baserow && r.baserow[0]==tab && r.baserow[1]==wiersz);
  const opisP = (ODRZUTY.find(x=>x[0]===b.dataset.p)||[])[1];
  const status = `ODRZUCONE ${dzis()} (decyzja właściciela w raporcie: ${opisP})`;
  b.parentNode.querySelectorAll('button').forEach(x=>x.disabled=true);
  try{
    await zapisz(tab, wiersz, status);
  }catch(err){
    b.parentNode.querySelectorAll('button').forEach(x=>x.disabled=false);
    pasek('Nie zapisało się: '+err.message, async()=>{});
    return;
  }
  rec.wyslane = true; rec.status_wysylki = status;
  rysuj();
  pasek(`Odrzucone: ${rec.nazwa} — ${opisP}`, async()=>{
    try{ await zapisz(tab, wiersz, ''); rec.wyslane=false; rec.status_wysylki=''; rysuj(); }
    catch(err){ alert('Cofnięcie nie przeszło: '+err.message); }
  });
});
document.querySelectorAll('th[data-k]').forEach(th=>th.onclick=()=>{
  const k = th.dataset.k;
  if(k==='i') return;
  if(sortK===k) sortD*=-1; else {sortK=k; sortD = (k==='nazwa'||k==='status')?1:-1;}
  rysuj();
});
// Każde pole filtra odświeża tabelę od razu — nowe filtry trzeba dopisać TUTAJ,
// inaczej zmiana wyboru nic nie robi.
['q','fetap','fstatus','focena','fstawka','fkwota','dod','ddo','fwys']
  .forEach(id=>{const e=el(id); e.addEventListener('input',rysuj); e.addEventListener('change',rysuj);});
rysuj();
</script></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE_DEFAULT)
    ap.add_argument("--out")
    ap.add_argument("--json", help="dodatkowo zapisz surowe dane do pliku JSON")
    ap.add_argument("--bez-baserow", action="store_true",
                    help="pomiń odpytanie Baserow (raport bez statusu wysłania)")
    a = ap.parse_args()

    wyniki = os.path.join(a.base, "wyniki")
    if not os.path.isdir(wyniki):
        raise SystemExit(f"Brak katalogu: {wyniki}")
    rows = skanuj(wyniki)

    # Twardy wskaźnik wysyłki: wyslano.json w katalogu ma pierwszeństwo nad
    # zgadywaniem po Job ID/URL/tytule. Kanały bez LinkedIn Job ID (strona
    # kariery, eRecruiter) rozjeżdżały dopasowanie do Baserow i pokazywały
    # wysłane oferty jako niewysłane. Ten plik trzyma numer wiersza wprost.
    for r in rows:
        wp = os.path.join(wyniki, r["katalog"], "wyslano.json")
        if os.path.exists(wp):
            try:
                st = str(json.load(open(wp, encoding="utf-8")).get("status") or "").strip()
                if st:
                    r["wyslane"] = True
                    r["status_wysylki"] = st
            except Exception:
                pass

    dzis = datetime.date.today().isoformat()
    out = a.out or os.path.join(a.base, f"raport-oferty-{dzis}.html")

    zrodlo_wys = "pominięte (--bez-baserow)"
    if not a.bez_baserow:
        try:
            domkn, kandydaci = pobierz_domkniete()
            for r in rows:
                for k in r["klucze"]:
                    if k in domkn:
                        r["wyslane"] = True
                        r["status_wysylki"] = domkn[k]
                        break
                # Zapas dla katalogów bez pliku oceny (odrzut przed oceną):
                # dopasowanie po nazwie katalogu, firma + tytuł.
                if not r["wyslane"]:
                    st = dopasuj_nazwa(r["katalog"], kandydaci)
                    if st:
                        r["wyslane"] = True
                        r["status_wysylki"] = st + " [dopasowane po nazwie katalogu]"
            zrodlo_wys = f"Baserow, tabele {'+'.join(map(str, TABELE))}"
        except Exception as e:  # brak sieci / tokenu — raport i tak ma powstać
            zrodlo_wys = f"NIEDOSTĘPNE ({type(e).__name__}) — wysłane mogą być widoczne"

    if os.path.exists(DOMKNIETE):
        reczne = json.load(open(DOMKNIETE, encoding="utf-8"))
        for r in rows:
            if r["katalog"] in reczne:
                r["wyslane"] = True
                r["status_wysylki"] = reczne[r["katalog"]]

    for r in rows:
        r.setdefault("baserow", None)

    # Pula z bazy: wiersze bez decyzji, dla których potok jeszcze nie ruszył.
    n_pula = 0
    if not a.bez_baserow:
        try:
            znane = set()
            for r in rows:
                znane.update(r["klucze"])
            pula = pobierz_pule()
            # Katalog oferty też dostaje numer wiersza — bez niego przycisk
            # odrzucenia nie miałby czego zapisać w bazie.
            po_kluczu = {k: [w["tab"], w["wiersz"]] for w in pula for k in w["klucze"]}
            for r in rows:
                if r["baserow"]:
                    continue
                for k in r["klucze"]:
                    if k in po_kluczu:
                        r["baserow"] = po_kluczu[k]
                        break
            for w in pula:
                if znane & set(w["klucze"]):
                    continue  # ta oferta ma już katalog — jest wyżej w tabeli
                trzeba = w["triaz"].upper().startswith("DO_POTW")
                rows.append(dict(
                    katalog=f"[baza {w['tab']}/{w['wiersz']}]", nazwa=w["nazwa"],
                    baserow=[w["tab"], w["wiersz"]],
                    data=w["data"], ocena=w["ocena"], job_id=None, klucze=w["klucze"],
                    status="do potwierdzenia" if trzeba else "do uruchomienia potoku",
                    powod=w["triaz"], cv=False, list=False, gotowe=False,
                    wyslane=False, status_wysylki="", stawka=w["stawka"],
                    stawka_od=w["stawka_od"], stawka_do=w["stawka_do"],
                    etap="potwierdzenie" if trzeba else "pula", url=w["url"]))
                n_pula += 1
        except Exception as e:
            zrodlo_wys += f" · pula NIEDOSTĘPNA ({type(e).__name__})"

    for r in rows:
        r["niepewne"] = (not r["klucze"]) and not r["wyslane"] and r["etap"] == "potok"

    czynne = [r for r in rows if not r["wyslane"]]
    n_wys = len(rows) - len(czynne)
    n_niep = sum(1 for r in czynne if r["niepewne"])
    n_potw = sum(1 for r in czynne if r["etap"] == "potwierdzenie")
    n_pot = sum(1 for r in czynne if r["etap"] == "potok")
    oc = [r["ocena"] for r in czynne if r["ocena"] is not None]
    info = (f"Wygenerowano {dzis} · oferty: {wyniki} + Baserow ({zrodlo_wys}) · "
            f"{len(czynne)} ofert w grze: {n_pot} w potoku · {n_potw} do potwierdzenia · "
            f"{n_pula - n_potw} do uruchomienia potoku · "
            f"{n_wys} domkniętych ukrytych · {n_niep} bez klucza dopasowania" +
            ("" if os.path.exists(DOMKNIETE) else " · UWAGA: brak domknięć ręcznych (domkniete.json), wysłane poza Baserow mogą być widoczne") +
            (f" · mediana {statistics.median(oc):.0f}% · ≥80%: {sum(1 for s in oc if s>=80)}" if oc else ""))

    try:  # strona wysyła z tym tokenem PATCH do Baserow (przyciski „odrzuć”); bez tokenu przyciski są wyłączone
        tok_strony = "" if a.bez_baserow else token()
    except Exception:  # noqa: BLE001 — brak zmiennej, pliku albo wpisu: raport i tak powstaje
        tok_strony = ""
    html = (SZABLON
            .replace("__DANE__", json.dumps(rows, ensure_ascii=False))
            .replace("__INFO__", json.dumps(info, ensure_ascii=False))
            .replace("__TOKEN__", json.dumps(tok_strony, ensure_ascii=False))
            .replace("__BASEROW__", json.dumps(BASEROW, ensure_ascii=False)))
    open(out, "w", encoding="utf-8").write(html)
    if a.json:
        json.dump(rows, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(out)
    print(info)


if __name__ == "__main__":
    main()
