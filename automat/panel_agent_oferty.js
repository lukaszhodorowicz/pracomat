/* Rozmowa z Asystentem (zakres „Ta oferta” i „Wszystkie oferty i automat”). Serwer zwraca escapowany HTML. */
(function () {
  "use strict";

  let rozmowa;

  function klonujWzor(nazwa) {
    const tpl = document.getElementById("cv-agent-szablon");
    const wzor = tpl?.content?.querySelector('[data-agent-wzor="' + nazwa + '"]');
    return wzor?.firstElementChild ? wzor.firstElementChild.cloneNode(true) : null;
  }

  function ukryjPodpowiedz() {
    if (typeof window.__cvUkryjPodpowiedz === "function") {
      window.__cvUkryjPodpowiedz(true);
    }
  }

  function ustawPrzyciskRamy(otwarte) {
    const btn = document.querySelector("[data-agent-katalog]");
    if (!btn) return;
    btn.classList.toggle("active", Boolean(otwarte));
    btn.setAttribute("aria-expanded", String(Boolean(otwarte)));
    btn.setAttribute(
      "data-tooltip",
      otwarte ? "Zamknij panel Asystenta (Esc)" : "Otwórz panel Asystenta (tryb tylko do odczytu)"
    );
  }

  function odczytajFormularzOferty(form) {
    if (!form) return null;
    const dane = new FormData(form);
    const tab = String(dane.get("tab") || "").trim();
    const wiersz = String(dane.get("wiersz") || "").trim();
    const znacznik = String(dane.get("znacznik") || "").trim();
    if (!tab || !wiersz) return null;
    return { tab, wiersz, znacznik };
  }

  function wykryjOferteStrony() {
    const form = document.querySelector("#cv-oferta form[data-agent-otworz]");
    return odczytajFormularzOferty(form);
  }

  function utworzAwatar(uzytkownik) {
    const klon = klonujWzor(uzytkownik ? "user" : "ai");
    if (klon) return klon;
    const div = document.createElement("div");
    div.className = "cv-agent-avatar " + (uzytkownik ? "is-user" : "is-assistant");
    div.setAttribute("aria-hidden", "true");
    div.setAttribute("data-tooltip", uzytkownik ? "Ty" : "Asystent AI");
    div.setAttribute("data-tooltip-pos", "top");
    return div;
  }

  function dymek(log, tekst, uzytkownik) {
    const wiersz = document.createElement("div");
    wiersz.className = "cv-agent-row " + (uzytkownik ? "is-user" : "is-assistant");
    const blok = document.createElement("div");
    blok.className = "cv-agent-dymek" + (uzytkownik ? " cv-agent-ty" : "");
    const sr = document.createElement("span");
    sr.className = "sr-only";
    sr.textContent = uzytkownik ? "Ty" : "Agent";
    const tresc = document.createElement("p");
    tresc.textContent = tekst;
    blok.append(sr, tresc);
    if (uzytkownik) {
      wiersz.append(blok, utworzAwatar(true));
    } else {
      wiersz.append(utworzAwatar(false), blok);
    }
    log.append(wiersz);
    log.scrollTop = log.scrollHeight;
    return wiersz;
  }

  function dymekPisania(log, etykieta) {
    const wiersz = document.createElement("div");
    wiersz.className = "cv-agent-row is-assistant";
    const bubble = document.createElement("div");
    bubble.className = "cv-agent-typing";
    bubble.setAttribute("role", "status");
    bubble.setAttribute("aria-label", etykieta);
    bubble.innerHTML =
      '<div class="cv-agent-typing-head">' +
      '<span class="cv-agent-typing-dots" aria-hidden="true">' +
      '<span class="cv-agent-typing-dot"></span><span class="cv-agent-typing-dot"></span><span class="cv-agent-typing-dot"></span>' +
      "</span><span></span></div>" +
      '<div class="cv-agent-skeleton" aria-hidden="true">' +
      '<div class="cv-agent-skeleton-line w-92"></div>' +
      '<div class="cv-agent-skeleton-line w-74"></div>' +
      '<div class="cv-agent-skeleton-line w-54"></div></div>';
    bubble.querySelector(".cv-agent-typing-head span:last-child").textContent = etykieta;
    wiersz.append(utworzAwatar(false), bubble);
    log.append(wiersz);
    log.scrollTop = log.scrollHeight;
    return wiersz;
  }

  function wstawSzkieletLadowania(okno) {
    const idTytulu = okno.getAttribute("aria-labelledby") || "cv-agent-tytul";
    const shell = document.createElement("div");
    shell.className = "cv-agent-shell";
    const head = document.createElement("header");
    head.className = "cv-agent-head";
    const identity = document.createElement("div");
    identity.className = "cv-agent-identity";
    const badge = document.createElement("div");
    badge.className = "cv-agent-icon-badge";
    badge.setAttribute("aria-hidden", "true");
    const ikDymek = klonujWzor("dymek");
    if (ikDymek) badge.append(ikDymek);
    const titleWrap = document.createElement("div");
    titleWrap.className = "cv-agent-title-wrap";
    const h2 = document.createElement("h2");
    h2.className = "cv-agent-title";
    h2.id = idTytulu;
    h2.textContent = "Asystent";
    const readonly = document.createElement("span");
    readonly.className = "cv-agent-readonly";
    readonly.tabIndex = 0;
    readonly.setAttribute("role", "note");
    readonly.setAttribute("data-tooltip", "Tryb tylko do odczytu. Asystent odpowiada na pytania, ale nie zmienia stanów ofert i nie wysyła zgłoszeń.");
    readonly.setAttribute("data-tooltip-pos", "bottom");
    const ikInfo = klonujWzor("info");
    if (ikInfo) readonly.append(ikInfo);
    const readonlyText = document.createElement("span");
    readonlyText.textContent = "Tylko do odczytu";
    readonly.append(readonlyText);
    titleWrap.append(h2, readonly);
    identity.append(badge, titleWrap);
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "cv-agent-close";
    closeBtn.setAttribute("data-agent-zamknij", "");
    closeBtn.setAttribute("data-tooltip", "Zamknij panel (Esc)");
    closeBtn.setAttribute("data-tooltip-pos", "bottom");
    const ikZamknij = klonujWzor("zamknij");
    if (ikZamknij) closeBtn.append(ikZamknij);
    const closeText = document.createElement("span");
    closeText.textContent = "Zamknij";
    closeBtn.append(closeText);
    head.append(identity, closeBtn);
    const log = document.createElement("div");
    log.className = "cv-agent-log";
    log.setAttribute("role", "log");
    log.setAttribute("aria-live", "polite");
    shell.append(head, log);
    okno.replaceChildren(shell);
  }

  function dopnijOkno(okno) {
    if (okno.dataset.agentPodpiete === "1") return;
    okno.dataset.agentPodpiete = "1";
    okno.addEventListener("click", obsluzKlikWOkno);
    okno.addEventListener("input", obsluzAutoWzrost);
    okno.addEventListener("keydown", obsluzKlawiszePola);
    okno.addEventListener("close", function () {
      ukryjPodpowiedz();
      ustawPrzyciskRamy(false);
      if (rozmowa?.okno === okno && rozmowa.wyzwalacz && document.contains(rozmowa.wyzwalacz)) {
        rozmowa.wyzwalacz.focus();
      }
    });
  }

  function dopasujWysokosc(el) {
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 112) + "px";
  }

  function obsluzAutoWzrost(e) {
    if (e.target && e.target.matches && e.target.matches(".cv-agent-textarea")) {
      dopasujWysokosc(e.target);
    }
  }

  function obsluzKlawiszePola(e) {
    if (!e.target || !e.target.matches || !e.target.matches(".cv-agent-textarea")) return;
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      const form = e.target.closest("form[data-agent-pytanie]");
      if (form) form.requestSubmit();
    }
  }

  async function wyslij(kontekst, akcja, pytanie = "", zakres = kontekst.zakres) {
    if (kontekst.czeka) return;
    const { okno } = kontekst;
    const log = okno.querySelector(".cv-agent-log");
    if (!log) return;
    ukryjPodpowiedz();
    log.querySelector("[data-agent-blad]")?.remove();
    log.querySelector("[data-agent-probne]")?.remove();
    const formularz = okno.querySelector("[data-agent-pytanie]");
    const blokowane = okno.querySelectorAll("input, textarea, button:not([data-agent-zamknij])");
    kontekst.czeka = true;
    blokowane.forEach(el => { el.disabled = true; });
    const pusty = log.querySelector(".cv-agent-empty");
    if (akcja === "pytanie") {
      if (pusty) pusty.setAttribute("hidden", "");
      const wierszUzytkownika = dymek(log, pytanie, true);
      wierszUzytkownika.dataset.agentProbne = "";
    }
    const etykieta = akcja === "pytanie"
      ? (zakres === "oferta" ? "Asystent analizuje ofertę…" : "Asystent przeszukuje katalog i automat…")
      : "Wczytywanie rozmowy…";
    const stan = dymekPisania(log, etykieta);
    try {
      const body = new URLSearchParams();
      body.set("znacznik", kontekst.znacznik);
      if (kontekst.ofertaPola) {
        body.set("tab", kontekst.ofertaPola.tab);
        body.set("wiersz", kontekst.ofertaPola.wiersz);
      }
      body.set("akcja", akcja);
      body.set("pytanie", pytanie);
      const adres = zakres === "katalog" ? "agent-katalogu" : "agent-oferty";
      const odpowiedz = await fetch(adres, { method: "POST", body });
      const tresc = await odpowiedz.text();
      if (rozmowa !== kontekst) return;
      if (!odpowiedz.ok) throw new Error(tresc);
      ukryjPodpowiedz();
      kontekst.zakres = zakres;
      okno.innerHTML = tresc;
      const naglowek = okno.querySelector(".cv-agent-title");
      if (naglowek && naglowek.id) okno.setAttribute("aria-labelledby", naglowek.id);
      const nowyLog = okno.querySelector(".cv-agent-log");
      if (nowyLog) nowyLog.scrollTop = nowyLog.scrollHeight;
      if (okno.open) okno.querySelector("[name=pytanie]")?.focus();
    } catch (blad) {
      if (rozmowa !== kontekst) return;
      stan.remove();
      if (pusty) pusty.removeAttribute("hidden");
      const komunikat = dymek(log, blad instanceof TypeError ? "Nie udało się połączyć z panelem." : blad.message, false);
      komunikat.dataset.agentBlad = "";
      const ponow = document.createElement("button");
      ponow.type = "button";
      ponow.className = "cv-agent-retry";
      ponow.textContent = "Spróbuj jeszcze raz";
      ponow.addEventListener("click", () => wyslij(kontekst, akcja, pytanie, zakres));
      komunikat.querySelector(".cv-agent-dymek")?.append(ponow);
      if (formularz && akcja === "pytanie") {
        formularz.elements.pytanie.value = pytanie;
        dopasujWysokosc(formularz.elements.pytanie);
      }
      log.scrollTop = log.scrollHeight;
    } finally {
      kontekst.czeka = false;
      if (rozmowa === kontekst) blokowane.forEach(el => { el.disabled = false; });
    }
  }

  function otworz(zakres, opcje) {
    const { okno, znacznik, ofertaPola, wyzwalacz } = opcje;
    if (!okno) return;
    dopnijOkno(okno);
    ukryjPodpowiedz();
    const taSamaOferta =
      (rozmowa?.ofertaPola?.tab || "") === (ofertaPola?.tab || "") &&
      (rozmowa?.ofertaPola?.wiersz || "") === (ofertaPola?.wiersz || "");
    if (rozmowa?.okno === okno && rozmowa.zakres === zakres && taSamaOferta) {
      rozmowa.wyzwalacz = wyzwalacz || rozmowa.wyzwalacz;
      if (!okno.open) okno.showModal();
      ustawPrzyciskRamy(true);
      if (!rozmowa.czeka && !okno.querySelector("[data-agent-blad]")) wyslij(rozmowa, "otworz");
      return;
    }
    if (!okno.querySelector(".cv-agent-log") || rozmowa?.okno === okno) {
      wstawSzkieletLadowania(okno);
    }
    rozmowa = { okno, zakres, znacznik, ofertaPola: ofertaPola || null, czeka: false, wyzwalacz: wyzwalacz || null };
    if (!okno.open) okno.showModal();
    ustawPrzyciskRamy(true);
    wyslij(rozmowa, "otworz");
  }

  function przelaczBocznyDzis(wymusOtwarty) {
    const shell = document.querySelector(".cv-shell.has-assistant");
    if (!shell) return false;
    const waski = window.matchMedia && window.matchMedia("(max-width: 1180px)").matches;
    let otwarty;
    if (waski) {
      otwarty = typeof wymusOtwarty === "boolean" ? wymusOtwarty : !shell.classList.contains("assistant-mobile-open");
      shell.classList.toggle("assistant-mobile-open", otwarty);
    } else {
      const zamkniety = typeof wymusOtwarty === "boolean" ? !wymusOtwarty : !shell.classList.contains("assistant-closed");
      shell.classList.toggle("assistant-closed", zamkniety);
      otwarty = !zamkniety;
    }
    ustawPrzyciskRamy(otwarty);
    return true;
  }

  async function wyslijDoBocznego(pytanie, ofertaPola) {
    const panel = document.getElementById("dzis-asystent");
    const chat = document.getElementById("assistantChat");
    const form = panel?.querySelector("[data-dzis-asystent-form]");
    if (!panel || !chat || !form || !pytanie) return;
    przelaczBocznyDzis(true);
    const u = document.createElement("div");
    u.className = "msg user";
    u.textContent = pytanie;
    chat.append(u);
    const czeka = document.createElement("div");
    czeka.className = "msg bot";
    czeka.textContent = "Asystent analizuje…";
    chat.append(czeka);
    chat.scrollTop = chat.scrollHeight;
    const zn = form.querySelector('[name="znacznik"]')?.value || "";
    const body = new URLSearchParams();
    body.set("znacznik", zn);
    body.set("akcja", "pytanie");
    body.set("pytanie", pytanie);
    let adres = "agent-katalogu";
    if (ofertaPola) {
      body.set("tab", ofertaPola.tab);
      body.set("wiersz", ofertaPola.wiersz);
      adres = "agent-oferty";
    }
    try {
      const odp = await fetch(adres, { method: "POST", body });
      const html = await odp.text();
      if (!odp.ok) throw new Error(html || "Błąd odpowiedzi Asystenta.");
      const tpl = document.createElement("template");
      tpl.innerHTML = html;
      const dymki = tpl.content.querySelectorAll(".cv-agent-row.is-assistant .cv-agent-dymek");
      const ostatni = dymki[dymki.length - 1];
      czeka.textContent = ostatni ? ostatni.textContent.replace(/^Agent\s*/i, "").trim() : "Gotowe.";
    } catch (err) {
      czeka.textContent = err instanceof TypeError ? "Nie udało się połączyć z panelem." : err.message;
    }
    chat.scrollTop = chat.scrollHeight;
  }

  document.querySelector("[data-agent-katalog]")?.addEventListener("click", function () {
    if (document.getElementById("dzis-asystent")) {
      przelaczBocznyDzis();
      return;
    }
    if (rozmowa?.okno?.open) {
      rozmowa.okno.close();
      return;
    }
    const znacznik = this.dataset.znacznik || "";
    const ofertaStrony = wykryjOferteStrony();
    if (ofertaStrony && document.getElementById("agent")) {
      otworz("oferta", {
        okno: document.getElementById("agent"),
        znacznik: ofertaStrony.znacznik || znacznik,
        ofertaPola: { tab: ofertaStrony.tab, wiersz: ofertaStrony.wiersz },
        wyzwalacz: this,
      });
      return;
    }
    otworz("katalog", {
      okno: document.getElementById("agent-katalog"),
      znacznik,
      ofertaPola: null,
      wyzwalacz: this,
    });
  });

  document.addEventListener("click", function (e) {
    const zwin = e.target?.closest?.("[data-dzis-asystent-zwin]");
    if (zwin) {
      e.preventDefault();
      przelaczBocznyDzis(false);
      return;
    }
    const chip = e.target?.closest?.("[data-dzis-asystent-chip]");
    if (chip && !chip.disabled) {
      e.preventDefault();
      const pyt = chip.getAttribute("data-dzis-asystent-chip") || "";
      if (pyt) wyslijDoBocznego(pyt, null);
    }
  });

  document.addEventListener("submit", function (e) {
    const form = e.target;
    if (form.matches("[data-dzis-asystent-form]")) {
      e.preventDefault();
      e.stopImmediatePropagation();
      const input = form.querySelector('[name="pytanie"]');
      const pyt = (input?.value || "").trim();
      if (!pyt) return;
      input.value = "";
      wyslijDoBocznego(pyt, null);
      return;
    }
    if (form.matches("[data-agent-otworz]")) {
      const okno = document.getElementById("agent");
      const boczny = document.getElementById("dzis-asystent");
      const oferta = odczytajFormularzOferty(form);
      if (boczny && form.hasAttribute("data-dzis-zapytaj") && oferta) {
        e.preventDefault();
        e.stopImmediatePropagation();
        const opis = form.getAttribute("data-dzis-zapytaj") || "tę ofertę";
        wyslijDoBocznego("Co warto wiedzieć o ofercie: " + opis + "?", oferta);
        return;
      }
      if (!okno) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (!oferta) return;
      otworz("oferta", {
        okno,
        znacznik: oferta.znacznik,
        ofertaPola: { tab: oferta.tab, wiersz: oferta.wiersz },
        wyzwalacz: e.submitter || form.querySelector("button"),
      });
    } else if (form.matches("[data-agent-pytanie]")) {
      e.preventDefault();
      e.stopImmediatePropagation();
      const pole = form.elements.pytanie;
      const pytanie = pole.value.trim();
      if (pytanie && rozmowa) {
        pole.value = "";
        dopasujWysokosc(pole);
        wyslij(rozmowa, "pytanie", pytanie);
      }
    }
  }, true);

  function obsluzKlikWOkno(e) {
    if (!rozmowa) return;
    if (e.target === rozmowa.okno) {
      rozmowa.okno.close();
      return;
    }
    const przycisk = e.target.closest("button");
    if (!przycisk || !rozmowa.okno.contains(przycisk)) return;
    if (przycisk.matches("[data-agent-zamknij]")) {
      rozmowa.okno.close();
      return;
    }
    if (przycisk.matches("[data-agent-zakres]")) {
      if (przycisk.getAttribute("aria-disabled") === "true" || przycisk.getAttribute("aria-selected") === "true") {
        return;
      }
      const cel = przycisk.getAttribute("data-agent-zakres");
      if (cel === "katalog" || (cel === "oferta" && rozmowa.ofertaPola)) {
        wyslij(rozmowa, "otworz", "", cel);
      }
      return;
    }
    if (przycisk.matches("[data-agent-reset]")) {
      if (przycisk.getAttribute("aria-disabled") === "true") {
        rozmowa.okno.querySelector("[name=pytanie]")?.focus();
        return;
      }
      wyslij(rozmowa, "reset");
      return;
    }
    if (przycisk.matches("[data-agent-propozycja]")) {
      const tekst = (przycisk.textContent || "").trim();
      if (tekst) wyslij(rozmowa, "pytanie", tekst);
    }
  }
})();
