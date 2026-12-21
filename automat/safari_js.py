"""Skrypty JavaScript wstrzykiwane do strony formularza przez `do JavaScript` w Safari (faza 3).

Każdy skrypt zwraca tekst JSON. Spis (`SPIS`) nadaje polom i przyciskom znacznik `data-cvm`, po którym
agent wskazuje element (`[data-cvm="p3"]`). Wartości ustawia natywny setter ze zdarzeniami input/change
(sprawdzone na Ashby 06.10), pliki wchodzą przez DataTransfer z base64, a LinkedIn przez podmianę
`HTMLInputElement.prototype.click` (pamięć projektu). Parametry trafiają do kodu jako literały JSON.
Pola, przyciski i błędy w otwartym shadow DOM (SmartRecruiters) widzi i obsługuje ten sam kod: `SPIS` schodzi rekurencyjnie
do `shadowRoot`, a znacznik `data-cvm` wskazuje element także w cieniu (`znajdz` szuka go w dokumencie i we wszystkich cieniach).
"""

from __future__ import annotations

import json

# Wszystkie elementy pasujące do selektora: najpierw dokument (kolejność jak w `querySelectorAll`), potem każdy otwarty cień.
_WSZYSTKIE = r"""const wszystkie = (sel, k, w) => { k = k || document; w = w || [];
 k.querySelectorAll(sel).forEach(e => w.push(e));
 k.querySelectorAll('*').forEach(g => { if (g.shadowRoot) wszystkie(sel, g.shadowRoot, w); });
 return w; };"""
# Pierwszy element pasujący do selektora w dokumencie albo w którymkolwiek otwartym cieniu (null, gdy go nie ma).
_ZNAJDZ = r"""const znajdz = (sel, k) => { k = k || document;
 const t = k.querySelector(sel); if (t) return t;
 for (const g of k.querySelectorAll('*')) { if (g.shadowRoot) { const r = znajdz(sel, g.shadowRoot); if (r) return r; } }
 return null; };"""

SPIS = r"""(function(){
 %WSZYSTKIE%
 window.__cvmN = window.__cvmN || 0;
 const zn = el => { if(!el.dataset.cvm){ window.__cvmN += 1; el.dataset.cvm = 'p' + window.__cvmN; }
   return '[data-cvm="' + el.dataset.cvm + '"]'; };
 const tx = t => (t || '').replace(/\s+/g, ' ').trim();
 const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
   return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
 const lab = el => { let t = ''; const rt = el.getRootNode();
   if (el.id) { const l = rt.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) t = l.innerText; }
   if (!t && el.closest('label')) t = el.closest('label').innerText;
   if (!t) t = el.getAttribute('aria-label') || '';
   if (!t && el.getAttribute('aria-labelledby')) t = el.getAttribute('aria-labelledby').split(' ')
     .map(i => (rt.getElementById(i) || {}).innerText || '').join(' ');
   if (!t) t = el.placeholder || '';
   let p = el.parentElement || rt.host || null;
   for (let i = 0; i < 3 && p && !t; i++) { t = (p.innerText || '').slice(0, 200); p = p.parentElement || p.getRootNode().host || null; }
   return tx(t).slice(0, 200); };
 const pola = [];
 wszystkie('input,textarea,select').forEach(el => {
   const tag = el.tagName.toLowerCase();
   const typ = tag === 'input' ? (el.type || 'text').toLowerCase() : tag;
   if (['hidden','submit','button','image','reset','search'].includes(typ)) return;
   const e = lab(el);
   const d = {sel: zn(el), typ: typ, nazwa: el.name || el.id || '', etykieta: e, widoczne: vis(el),
     wymagane: el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(e),
     readOnly: !!el.readOnly || !!el.disabled};
   if (typ === 'file') { d.pliki = [...(el.files || [])].map(f => ({nazwa: f.name, rozmiar: f.size}));
     d.dropzone = el.classList.contains('dz-hidden-input');
     if (d.dropzone) { const f = el.form || document.querySelector('form'); d.dropzone_url = '';
       if (f) for (const [k, v] of new FormData(f)) if (/remote_url/.test(k) && String(v)) d.dropzone_url = String(v); } }
   else if (typ === 'checkbox' || typ === 'radio') d.zaznaczone = el.checked;
   else if (tag === 'select') { d.wartosc = el.selectedIndex >= 0 ? tx(el.options[el.selectedIndex].text) : '';
     d.opcje = [...el.options].slice(0, 60).map(o => tx(o.text)); }
   else { d.wartosc = (el.value || '').slice(0, 2000); d.maxlength = el.maxLength; }
   pola.push(d); });
 const przyciski = [];
 wszystkie('button,input[type=submit],[role=button],a[href]').forEach(el => {
   if (!vis(el)) return; const t = tx(el.innerText || el.value || el.getAttribute('aria-label') || '');
   if (!t || t.length > 80) return;
   przyciski.push({sel: zn(el), tekst: t, typ: (el.getAttribute('type') || (el.tagName === 'A' ? 'link' : '')).toLowerCase()}); });
 const captcha = [];
 wszystkie('iframe').forEach(f => { const s = f.src || '';
   if (/recaptcha\/api2\/anchor|hcaptcha\.com|challenges\.cloudflare/.test(s) && vis(f) && !/size=invisible/.test(s)) captcha.push(s.slice(0, 80)); });
 wszystkie('.h-captcha,.cf-turnstile').forEach(e => { if (vis(e)) captcha.push(e.className); });
 const bledy = [];
 wszystkie('[role=alert],.error,.errors,.invalid-feedback,.field-error,[aria-invalid=true]').forEach(e => {
   const t = tx(e.innerText || (e.getAttribute('aria-invalid') === 'true' ? 'pole niepoprawne: ' + lab(e) : ''));
   if (t && vis(e) && bledy.length < 10) bledy.push(t.slice(0, 200)); });
 const wybrane = wszystkie('input[type=radio]:checked')
   .map(r => tx((r.closest('li,div') || r).innerText)).filter(t => /\.pdf/i.test(t));
 const haslo = wszystkie('input[type=password]').some(vis);
 return JSON.stringify({adres: location.href, tytul: document.title, pola, przyciski, captcha, bledy,
   wybrane_pliki: wybrane, haslo});
})()"""

TEKST = "(function(){return JSON.stringify({adres: location.href, tekst: (document.body ? document.body.innerText : '')});})()"
HTML = "(function(){return JSON.stringify({html: document.documentElement.outerHTML});})()"
PRZEWIN = "(function(){window.scrollTo(0, document.body.scrollHeight); return JSON.stringify({wysokosc: document.body.scrollHeight});})()"

_USTAW = r"""(function(sel, val){ %ZNAJDZ% const el = znajdz(sel);
 if (!el) return JSON.stringify({ok: false, blad: 'brak elementu ' + sel});
 el.scrollIntoView({block: 'center'}); el.focus();
 const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
 Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, val);
 el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true}));
 el.blur(); el.dispatchEvent(new Event('blur', {bubbles: true}));
 return JSON.stringify({ok: el.value === val, wartosc: el.value.slice(0, 2000), dlugosc: el.value.length, maxlength: el.maxLength}); })"""

_WYBIERZ = r"""(function(sel, tekst){ %ZNAJDZ% const el = znajdz(sel);
 if (!el || el.tagName !== 'SELECT') return JSON.stringify({ok: false, blad: 'to nie jest lista wyboru'});
 const n = t => (t || '').replace(/\s+/g, ' ').trim().toLowerCase();
 const o = [...el.options].find(o => n(o.text) === n(tekst));
 if (!o) return JSON.stringify({ok: false, blad: 'brak opcji', opcje: [...el.options].map(o => o.text).slice(0, 60)});
 Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, o.value);
 el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true}));
 return JSON.stringify({ok: el.value === o.value, wartosc: el.options[el.selectedIndex].text}); })"""

_ZAZNACZ = r"""(function(sel, chce){ %ZNAJDZ% const el = znajdz(sel);
 if (!el) return JSON.stringify({ok: false, blad: 'brak elementu ' + sel});
 el.scrollIntoView({block: 'center'});
 if (el.checked !== chce) el.click();
 if (el.checked !== chce) { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'checked').set.call(el, chce);
   el.dispatchEvent(new Event('click', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }
 return JSON.stringify({ok: el.checked === chce, zaznaczone: el.checked}); })"""

_KLIK = r"""(function(sel){ %ZNAJDZ% const el = znajdz(sel);
 if (!el) return JSON.stringify({ok: false, blad: 'brak elementu ' + sel});
 el.scrollIntoView({block: 'center'}); el.click();
 return JSON.stringify({ok: true, tekst: (el.innerText || el.value || '').trim().slice(0, 80)}); })"""

_PLIK = r"""(function(sel, b64, nazwa, typ){ %ZNAJDZ% const el = znajdz(sel);
 if (!el || el.type !== 'file') return JSON.stringify({ok: false, blad: 'to nie jest pole pliku'});
 const bin = atob(b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
 const dt = new DataTransfer(); dt.items.add(new File([u], nazwa, {type: typ})); el.files = dt.files;
 el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true}));
 return JSON.stringify({ok: true, pliki: [...el.files].map(f => ({nazwa: f.name, rozmiar: f.size}))}); })"""

_PODMIANA = r"""(function(b64, nazwa, typ){ const stary = HTMLInputElement.prototype.click;
 HTMLInputElement.prototype.click = function(){ if (this.type !== 'file') return stary.call(this);
   const bin = atob(b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
   const dt = new DataTransfer(); dt.items.add(new File([u], nazwa, {type: typ})); this.files = dt.files;
   this.dispatchEvent(new Event('input', {bubbles: true})); this.dispatchEvent(new Event('change', {bubbles: true}));
   HTMLInputElement.prototype.click = stary; window.__cvmPlik = {nazwa: nazwa, rozmiar: u.length}; };
 return JSON.stringify({ok: true}); })"""


SPIS = SPIS.replace("%WSZYSTKIE%", _WSZYSTKIE)
_USTAW, _WYBIERZ, _ZAZNACZ, _KLIK, _PLIK = (
    k.replace("%ZNAJDZ%", _ZNAJDZ) for k in (_USTAW, _WYBIERZ, _ZAZNACZ, _KLIK, _PLIK)
)


def _wywolaj(funkcja: str, *argumenty) -> str:
    return (
        f"{funkcja}({', '.join(json.dumps(a, ensure_ascii=False) for a in argumenty)})"
    )


def ustaw(sel: str, wartosc: str) -> str:
    """Pole tekstowe, obszar tekstu albo liczba: natywny setter i zdarzenia input/change/blur."""
    return _wywolaj(_USTAW, sel, wartosc)


def wybierz(sel: str, tekst: str) -> str:
    """Natywna lista `<select>`: opcja o podanym tekście (bez rozróżniania wielkości liter)."""
    return _wywolaj(_WYBIERZ, sel, tekst)


def zaznacz(sel: str, chce: bool) -> str:
    """Pole wyboru albo radio: kliknięcie, a gdy stan się nie zmieni, setter `checked` ze zdarzeniami."""
    return _wywolaj(_ZAZNACZ, sel, bool(chce))


def klik(sel: str) -> str:
    """Kliknięcie elementu (przycisk, link, opcja listy własnej strony)."""
    return _wywolaj(_KLIK, sel)


def plik(sel: str, b64: str, nazwa: str, typ: str = "application/pdf") -> str:
    """Wstawienie pliku do `input[type=file]` przez DataTransfer."""
    return _wywolaj(_PLIK, sel, b64, nazwa, typ)


def podmiana_click(b64: str, nazwa: str, typ: str = "application/pdf") -> str:
    """LinkedIn: następne `click()` na polu pliku wstawi plik zamiast otwierać okno systemu."""
    return _wywolaj(_PODMIANA, b64, nazwa, typ)
