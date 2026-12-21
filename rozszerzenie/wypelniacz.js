// Wypełnia formularz aplikacyjny danymi z paczki. Nie klika wysyłki.
(() => {
  "use strict";
  let panelEl = null;

  const norm = (s) => (s || "").toLowerCase().replace(/\s+/g, " ").trim();

  function ustawWartosc(el, val) {
    const proto = el.tagName === "TEXTAREA"
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, val);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // Klauzule prawne mają etykiety po kilka tysięcy znaków — do modelu idzie sam początek.
  function skroc(t, n) {
    t = (t || "").replace(/\s+/g, " ").trim();
    return t.length > n ? t.slice(0, n) + "…" : t;
  }

  function etykieta(el) {
    let t = "";
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l) t = l.innerText;
    }
    if (!t && el.closest("label")) t = el.closest("label").innerText;
    if (!t) t = el.getAttribute("aria-label") || el.placeholder || el.name || "";
    return t.replace(/\*+\s*$/, "").trim();
  }

  function b64doPliku(b64, nazwa, typ) {
    const bin = atob(b64);
    const buf = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
    return new File([buf], nazwa, { type: typ || "application/pdf" });
  }

  function wgrajPlik(input, plik) {
    const dt = new DataTransfer();
    dt.items.add(plik);
    input.files = dt.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  const spij = (ms) => new Promise((r) => setTimeout(r, ms));

  function klik(el) {
    for (const t of ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]) {
      el.dispatchEvent(new MouseEvent(t, { bubbles: true, cancelable: true, view: window, button: 0 }));
    }
  }

  // Listy wyboru Reacta: rozwiń, przefiltruj, kliknij opcję z menu.
  async function ustawListe(box, wartosc) {
    const inp = box.querySelector('input[role="combobox"], input[id^="react-select"], input[aria-autocomplete]');
    const kontrolka = box.querySelector('[class*="control"]') || (inp && inp.closest("div")) || box;
    const chce = norm(wartosc);

    klik(kontrolka);
    await spij(150);
    if (inp) {
      inp.focus();
      ustawWartosc(inp, wartosc);
      inp.dispatchEvent(new KeyboardEvent("keydown", { key: wartosc.slice(-1), bubbles: true }));
      await spij(300);
    }

    const szukajOpcji = () => {
      const kandydaci = [
        ...document.querySelectorAll('[role="option"], [class*="option"], [id*="-option-"]'),
      ].filter((o) => o.offsetParent !== null);
      let dokladna = kandydaci.find((o) => norm(o.innerText) === chce);
      if (dokladna) return dokladna;
      return kandydaci.find((o) => norm(o.innerText).includes(chce) || chce.includes(norm(o.innerText)));
    };

    let opcja = szukajOpcji();
    if (!opcja) { await spij(400); opcja = szukajOpcji(); }

    if (opcja) {
      klik(opcja);
      await spij(200);
    } else if (inp) {
      for (const zd of ["keydown", "keyup"]) {
        inp.dispatchEvent(new KeyboardEvent(zd, { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }));
      }
      await spij(200);
    }

    // Zamknij menu, żeby nie zasłaniało kolejnych pól.
    document.body.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
    await spij(80);

    return potwierdzone(box, chce);
  }

  function potwierdzone(box, chce) {
    if (norm(box.innerText).includes(chce)) return true;
    for (const i of box.querySelectorAll("input")) {
      if (norm(i.value) === chce || norm(i.value).includes(chce)) return true;
    }
    return false;
  }

  // Drugie podejście: niektóre listy (zwłaszcza adresowe) filtrują dopiero
  // po zdarzeniach klawiatury dla każdego znaku.
  async function ustawListeZnakPoZnaku(box, wartosc) {
    const inp = box.querySelector('input[role="combobox"], input[id^="react-select"], input[aria-autocomplete]');
    if (!inp) return false;
    const chce = norm(wartosc);
    const kontrolka = box.querySelector("[class*='control']") || inp.closest("div") || box;
    klik(kontrolka);
    inp.focus();
    ustawWartosc(inp, "");
    await spij(120);
    for (const zn of String(wartosc)) {
      ustawWartosc(inp, inp.value + zn);
      for (const zd of ["keydown", "keypress", "keyup"]) {
        inp.dispatchEvent(new KeyboardEvent(zd, { key: zn, bubbles: true }));
      }
      await spij(70);
    }
    await spij(450);
    const opcje = [...document.querySelectorAll('[role="option"], [class*="option"], [id*="-option-"]')]
      .filter((o) => o.offsetParent !== null);
    const traf = opcje.find((o) => norm(o.innerText) === chce) ||
                 opcje.find((o) => norm(o.innerText).includes(chce));
    if (traf) { klik(traf); await spij(250); }
    if (potwierdzone(box, chce)) return true;

    // Trzecie podejście: podświetl pierwszą opcję po filtrze i zatwierdź.
    inp.focus();
    for (const klawisz of [["ArrowDown", 40], ["Enter", 13]]) {
      for (const zd of ["keydown", "keyup"]) {
        inp.dispatchEvent(new KeyboardEvent(zd, {
          key: klawisz[0], code: klawisz[0], keyCode: klawisz[1], which: klawisz[1], bubbles: true,
        }));
      }
      await spij(200);
    }
    return potwierdzone(box, chce);
  }

  // ── Spisanie pól ──────────────────────────────────────────────────────────
  // Rozszerzenie niczego nie zgaduje. Spisuje, co widzi, i oddaje decyzję modelowi.

  function widoczne(el) {
    if (!el.offsetParent && el.type !== "file") return false;
    const s = getComputedStyle(el);
    return s.visibility !== "hidden" && s.display !== "none";
  }

  function kontenerListy(el) {
    return el.closest(".select__container, .select, [class*='select-shell'], [class*='-container']");
  }

  function opcjeNatywne(el) {
    return [...el.options].map((o) => o.text.trim()).filter(Boolean).slice(0, 60);
  }

  function spiszPola() {
    const pola = [], elementy = [];
    const zajete = new Set();

    // natywne listy
    for (const el of document.querySelectorAll("select")) {
      if (!widoczne(el)) continue;
      elementy.push({ el, rodzaj: "select" });
      pola.push({ i: pola.length, rodzaj: "lista", wymagane: el.required,
                  etykieta: skroc(etykieta(el), 180), opcje: opcjeNatywne(el) });
    }
    // listy Reacta
    for (const box of document.querySelectorAll(".select__container, .select, [class*='select-shell']")) {
      const lab = etykieta(box.querySelector("label") ? box.querySelector("label") : box) ||
                  (box.querySelector("label") || {}).innerText || "";
      if (!lab.trim()) continue;
      if ([...zajete].some((z) => z.contains(box) || box.contains(z))) continue;
      zajete.add(box);
      elementy.push({ el: box, rodzaj: "lista-react" });
      pola.push({ i: pola.length, rodzaj: "lista", wymagane: /\*\s*$/.test(lab.trim()),
                  etykieta: skroc(lab.replace(/\*+\s*$/, ""), 180), opcje: null });
    }
    // pola tekstowe
    for (const el of document.querySelectorAll('input[type="text"],input[type="email"],input[type="tel"],input[type="url"],input:not([type]),textarea')) {
      if (!widoczne(el) || el.disabled || el.readOnly) continue;
      if (el.getAttribute("role") === "combobox" || /^react-select/.test(el.id || "")) continue;
      if (kontenerListy(el) && [...zajete].some((z) => z.contains(el))) continue;
      elementy.push({ el, rodzaj: el.tagName === "TEXTAREA" ? "tekst-dlugi" : "tekst" });
      pola.push({ i: pola.length, rodzaj: el.tagName === "TEXTAREA" ? "tekst-dlugi" : "tekst",
                  wymagane: el.required || el.getAttribute("aria-required") === "true",
                  etykieta: skroc(etykieta(el), 180), opcje: null });
    }
    // przełączniki
    for (const el of document.querySelectorAll('input[type="checkbox"],input[type="radio"]')) {
      if (!widoczne(el) || el.disabled) continue;
      elementy.push({ el, rodzaj: el.type });
      pola.push({ i: pola.length, rodzaj: el.type === "radio" ? "wybor" : "zgoda",
                  wymagane: el.required, etykieta: skroc(etykieta(el), 180), opcje: null });
    }
    return { pola, elementy };
  }

  // ── Wykonanie planu ───────────────────────────────────────────────────────

  async function wykonaj(wpis, wartosc) {
    const { el, rodzaj } = wpis;
    if (rodzaj === "tekst" || rodzaj === "tekst-dlugi") {
      ustawWartosc(el, String(wartosc));
      return el.value === String(wartosc);
    }
    if (rodzaj === "select") {
      const chce = norm(wartosc);
      const opt = [...el.options].find((o) => norm(o.text) === chce) ||
                  [...el.options].find((o) => norm(o.text).includes(chce));
      if (!opt) return false;
      el.value = opt.value;
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return true;
    }
    if (rodzaj === "lista-react") {
      if (await ustawListe(el, String(wartosc))) return true;
      return await ustawListeZnakPoZnaku(el, String(wartosc));
    }
    if (rodzaj === "checkbox" || rodzaj === "radio") {
      const chce = String(wartosc).toLowerCase();
      const wlacz = !["false", "nie", "no", "0", ""].includes(chce);
      if (el.checked !== wlacz) klik(el);
      return el.checked === wlacz;
    }
    return false;
  }

  async function wypelnij(paczka) {
    const zrobione = [], reczne = [];
    const D = paczka.dane;

    const { pola, elementy } = spiszPola();
    if (!pola.length) { blad("nie widzę żadnych pól formularza na tej stronie"); return; }

    const plan = await new Promise((resolve) => {
      let oddane = false;
      const t = setTimeout(() => { if (!oddane) { oddane = true; resolve({ ok: false, blad: "model nie odpowiedział w 180 s" }); } }, 180000);
      chrome.runtime.sendMessage({ typ: "mapuj", pola, dane: D }, (o) => {
        if (oddane) return;
        oddane = true; clearTimeout(t);
        resolve(chrome.runtime.lastError ? { ok: false, blad: chrome.runtime.lastError.message } : o);
      });
    });
    if (!plan || !plan.ok) {
      blad("model nie oddał planu wypełnienia: " + ((plan && plan.blad) || "brak odpowiedzi"));
      return;
    }

    for (const { i, wartosc } of plan.pola || []) {
      const wpis = elementy[i];
      if (!wpis || wartosc === null || wartosc === undefined || wartosc === "") continue;
      const opis = ((pola[i] && pola[i].etykieta) || "pole " + i).slice(0, 45);
      try {
        const ok = await wykonaj(wpis, wartosc);
        (ok ? zrobione : reczne).push(`${opis} → ${String(wartosc).slice(0, 40)}`);
      } catch (e) {
        reczne.push(`${opis} → ${String(wartosc).slice(0, 30)} (${e.message})`);
      }
    }

    for (const wej of document.querySelectorAll('input[type="file"]')) {
      const lab = norm(etykieta(wej) + " " + (wej.id || "") + " " + (wej.name || ""));
      let pk = null;
      if (/resume|cv|curriculum/.test(lab)) pk = paczka.pliki && paczka.pliki.cv;
      else if (/cover|letter|list/.test(lab)) pk = paczka.pliki && paczka.pliki.list;
      if (!pk) continue;
      try {
        wgrajPlik(wej, b64doPliku(pk.tresc, pk.nazwa, pk.typ));
        zrobione.push(`plik: ${pk.nazwa}`);
      } catch (e) {
        reczne.push(`plik ${pk.nazwa} — wgraj ręcznie (${e.message})`);
      }
    }

    panel(paczka, zrobione, reczne);
  }

  function panel(paczka, zrobione, reczne) {
    if (panelEl) panelEl.remove();
    panelEl = document.createElement("div");
    panelEl.style.cssText =
      "position:fixed;right:12px;top:12px;z-index:2147483647;max-width:380px;max-height:82vh;overflow:auto;" +
      "background:#111;color:#eee;font:13px/1.45 system-ui,sans-serif;padding:14px 16px;border-radius:10px;" +
      "box-shadow:0 6px 30px rgba(0,0,0,.45)";
    const li = (a) => a.map((x) => "• " + x).join("<br>") || "—";
    panelEl.innerHTML =
      `<b>${paczka.nazwa || "Paczka"}</b><br><br>` +
      `<b>Wypełnione (${zrobione.length}):</b><br>${li(zrobione)}<br><br>` +
      `<b style="color:#ffb454">Do zrobienia ręcznie (${reczne.length}):</b><br>${li(reczne)}<br><br>` +
      `<b style="color:#ffb454">Zawsze Ty:</b><br>• przycisk wysyłki<br>` +
      `• sekcja demograficzna po kliknięciu wyślij: pytania puste, zgoda „I don't wish to answer", checkbox zaznaczony` +
      `<br><br><span style="opacity:.6;cursor:pointer" id="__zamknij">zamknij</span>`;
    document.body.appendChild(panelEl);
    panelEl.querySelector("#__zamknij").onclick = () => panelEl.remove();
  }

  function blad(tekst) {
    panel({ nazwa: "Wypełniacz — nic nie wypełniono" }, [], [tekst]);
  }

  // Formularz Greenhouse doczytuje się po chwili — czekamy na pola, max 20 s.
  function poczekajNaFormularz() {
    return new Promise((resolve) => {
      const jest = () => document.querySelector('input[name="first_name"], input[type="file"], form input[type="text"], form textarea');
      if (jest()) return resolve(true);
      const obs = new MutationObserver(() => { if (jest()) { obs.disconnect(); resolve(true); } });
      obs.observe(document.documentElement, { childList: true, subtree: true });
      setTimeout(() => { obs.disconnect(); resolve(!!jest()); }, 20000);
    });
  }

  let trwa = false;
  async function start(reczne) {
    if (trwa) return;
    trwa = true;
    try {
      const pytaj = (limitMs) => new Promise((resolve) => {
        let oddane = false;
        const t = setTimeout(() => {
          if (!oddane) { oddane = true; resolve({ ok: false, blad: `program czytający paczki nie odpowiedział w ${limitMs / 1000} s` }); }
        }, limitMs);
        try {
          chrome.runtime.sendMessage({ typ: "paczka", url: location.href }, (o) => {
            if (oddane) return;
            oddane = true; clearTimeout(t);
            resolve(chrome.runtime.lastError ? { ok: false, blad: chrome.runtime.lastError.message } : o);
          });
        } catch (e) {
          oddane = true; clearTimeout(t); resolve({ ok: false, blad: String(e) });
        }
      });

      // Pierwsze pytanie budzi uśpione rozszerzenie i uruchamia program — bywa wolne.
      let odp = await pytaj(45000);
      if (!odp || (!odp.ok && !/brak paczki/i.test(odp.blad || ""))) {
        await new Promise((r) => setTimeout(r, 800));
        odp = await pytaj(45000);
      }

      if (!odp) { if (reczne) blad("brak odpowiedzi od rozszerzenia"); return; }
      if (!odp.ok) {
        const b = odp.blad || "nieznany błąd";
        // Cisza tylko wtedy, gdy dla tej strony po prostu nie ma paczki.
        if (!reczne && /brak paczki/i.test(b)) return;
        blad(b + (/host|native|nie odpowiedział/i.test(b)
          ? " — sprawdź: python3 bin/zainstaluj-rozszerzenie.py <ID>, potem przeładuj rozszerzenie"
          : ""));
        return;
      }

      const gotowy = await poczekajNaFormularz();
      if (!gotowy) { blad("znalazłem paczkę „" + odp.nazwa + "”, ale nie widzę pól formularza na tej stronie"); return; }
      await wypelnij(odp);
    } finally {
      trwa = false;
    }
  }

  chrome.runtime.onMessage.addListener((w) => { if (w.typ === "wypelnij") start(true); });
  start(false);
})();
