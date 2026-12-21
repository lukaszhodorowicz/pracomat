(function () {
  "use strict";

  var OCENY = {
    "\u2705": { klasa: "ok", znak: "\u2713", opis: "Pe\u0142ne" },
    "\u26a0\ufe0f": { klasa: "warn", znak: "!", opis: "Cz\u0119\u015bciowe" },
    "\u274c": { klasa: "fail", znak: "\u2715", opis: "Brak" },
  };
  var FOKUSOWALNE = 'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

  var panel = {
    oferta: "",
    nr: null,
    dane: null,
    tryb: "zamkniety",
    wybrane: new Set(),
    tekst: "",
    podgladTekst: "",
    sesjaId: 0,
    wTokuAkcja: "",
    kontroler: null,
  };
  var ocenyWToku = new Map();
  var notki = new Map();
  var wersjaDanych = 0;
  var toastTimer = null;

  function esc(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function kluczWiersza(oferta, nr) {
    return String(oferta || "") + "#" + String(nr);
  }

  function znajdzKarte(oferta) {
    var karta = document.getElementById("wymogi-ogloszenia");
    if (!karta) return null;
    if (oferta && karta.getAttribute("data-uzup-oferta") !== oferta) return null;
    return karta;
  }

  function znajdzWiersz(karta, nr) {
    if (!karta || nr === null || nr === undefined) return null;
    return karta.querySelector('tr.wymog[data-wymog-nr="' + String(nr) + '"]');
  }

  function aktywnyPanel() {
    var karta = znajdzKarte(panel.oferta);
    return karta ? karta.querySelector("tr.uzup-aktywny-panel .uzup-panel") : null;
  }

  function oznaczZmianeDanych() {
    wersjaDanych += 1;
    document.dispatchEvent(new Event("cv-wymogi-zmiana"));
  }

  function klasaIkonyWiersza(wiersz) {
    var ik = wiersz && wiersz.querySelector(".status-icon-circle");
    if (!ik) return "";
    if (ik.classList.contains("ok")) return "ok";
    if (ik.classList.contains("warn")) return "warn";
    if (ik.classList.contains("fail")) return "fail";
    if (ik.classList.contains("neutral")) return "neutral";
    if (ik.classList.contains("pending")) return "pending";
    return "";
  }

  function pokazToast(tekst) {
    if (!tekst) return;
    var el = document.getElementById("cvUzupToast");
    if (!el) {
      el = document.createElement("div");
      el.id = "cvUzupToast";
      el.className = "uzup-toast";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    el.textContent = tekst;
    el.classList.add("visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.classList.remove("visible");
    }, 5200);
  }

  function ustawTlo(pokaz, karta) {
    if (document.body) {
      document.body.classList.toggle("uzup-skupienie", Boolean(pokaz));
    }
    if (pokaz) {
      var cel = karta || znajdzKarte(panel.oferta);
      if (!cel) return;
      var tlo = cel.querySelector(":scope > .uzup-tlo");
      document.querySelectorAll(".uzup-tlo").forEach(function (ist) {
        if (ist !== tlo) ist.remove();
      });
      if (!tlo) {
        tlo = document.createElement("div");
        tlo.className = "uzup-tlo";
        tlo.setAttribute("aria-hidden", "true");
        tlo.addEventListener("click", function () {
          if (panel.tryb === "otwarty" && !panel.tekst.trim()) {
            zamknij({ przywrocFokus: true });
          }
        });
        cel.appendChild(tlo);
      }
    } else {
      document.querySelectorAll(".uzup-tlo").forEach(function (ist) {
        ist.remove();
      });
    }
  }

  function przewinDoPanelu(wiersz) {
    if (!wiersz) return;
    var p = aktywnyPanel();
    if (!p) return;
    var wr = wiersz.getBoundingClientRect();
    var pr = p.getBoundingClientRect();
    var pad = 16;
    var delta = 0;
    if (pr.bottom > window.innerHeight - pad) {
      delta = pr.bottom - (window.innerHeight - pad);
      if (wr.top - delta < pad) {
        delta = wr.top - pad;
      }
    } else if (wr.top < pad) {
      delta = wr.top - pad;
    }
    if (Math.abs(delta) > 1) {
      window.scrollBy({ top: Math.round(delta), behavior: "instant" });
    }
  }

  function fokusujPanel(preferowanySelektor) {
    var p = aktywnyPanel();
    if (!p) return;
    var cel = (preferowanySelektor && p.querySelector(preferowanySelektor)) || p.querySelector(FOKUSOWALNE);
    if (cel && typeof cel.focus === "function") {
      cel.focus({ preventScroll: true });
    }
  }

  function tekstPodstawowyKomorki(td) {
    if (!td) return "";
    var wynik = "";
    for (var i = 0; i < td.childNodes.length; i++) {
      var n = td.childNodes[i];
      if (n.nodeType === 1 && n.tagName === "BR") break;
      wynik += n.textContent || "";
    }
    return wynik;
  }

  function ustawDodatekWiersza(wiersz, htmlDodatku) {
    var td = wiersz && wiersz.querySelector("td");
    if (!td) return;
    var br = td.querySelector("br");
    while (br && br.nextSibling) {
      br.nextSibling.remove();
    }
    if (br) br.remove();
    if (htmlDodatku) {
      td.insertAdjacentHTML("beforeend", "<br>" + htmlDodatku);
    }
  }

  function aktualizujStanPrzyciskow() {
    var p = aktywnyPanel();
    if (!p) return;
    var dalejBtn = p.querySelector('[data-uzup-akcja="dalej"]');
    var niemamBtn = p.querySelector('[data-uzup-akcja="niemam"]');
    var zajety = Boolean(panel.wTokuAkcja);
    if (dalejBtn) {
      dalejBtn.disabled = zajety || (panel.wybrane.size === 0 && !panel.tekst.trim());
      if (panel.wTokuAkcja === "podglad") {
        dalejBtn.textContent = "Przygotowuj\u0119 podgl\u0105d\u2026";
      } else {
        dalejBtn.textContent = "Zapisz i oce\u0144 ponownie";
      }
    }
    if (niemamBtn) {
      niemamBtn.disabled = zajety;
    }
  }

  function powodHtml(d) {
    var jestCzesc = d.znak === "\u26a0\ufe0f";
    if (d.koszyk) {
      return jestCzesc
        ? "Automat szuka\u0142 tylko w koszyku \u201e" + esc(d.koszyk) + "\u201d i znalaz\u0142 tam cz\u0119\u015b\u0107 tego wymogu."
        : "Automat szuka\u0142 tylko w koszyku \u201e" + esc(d.koszyk) + "\u201d i nie znalaz\u0142 tam tego wymogu.";
    }
    return jestCzesc
      ? "Automat znalaz\u0142 w bazie tylko cz\u0119\u015b\u0107 tego wymogu."
      : "Automat nie znalaz\u0142 tego wymogu w bazie.";
  }

  function zbudujPanelHtml() {
    if (panel.tryb === "podglad") {
      return (
        '<div class="uzup-panel" role="dialog" aria-modal="true" aria-label="Podgl\u0105d zdania do bazy">' +
        '<div><p class="uzup-tytul">Tak to zapisz\u0119 w Twojej bazie</p>' +
        '<p class="uzup-cytat">' + esc(panel.podgladTekst) + "</p></div>" +
        '<div class="uzup-akcje">' +
        '<button type="button" class="cv-btn-outline" data-uzup-akcja="popraw">Popraw</button>' +
        '<span class="odstep"></span>' +
        '<button type="button" class="cv-btn-primary" data-uzup-akcja="potwierdz">Zgadza si\u0119, zapisz</button>' +
        "</div></div>"
      );
    }
    var d = panel.dane;
    var podpHtml = "";
    if (d.podpowiedzi && d.podpowiedzi.length) {
      var karty = d.podpowiedzi.slice(0, 3).map(function (p) {
        var zazn = panel.wybrane.has(p.klucz) ? " checked" : "";
        var tip = p.koszyk ? ' data-tooltip="Koszyk \u201e' + esc(p.koszyk) + '\u201d"' : "";
        var opis = p.opis ? "<span>" + esc(p.opis) + "</span>" : "";
        return (
          '<label class="uzup-fakt"' + tip + ">" +
          '<input type="checkbox" value="' + esc(p.klucz) + '"' + zazn + ">" +
          "<span><strong>" + esc(p.tytul) + "</strong>" + opis + "</span></label>"
        );
      }).join("");
      podpHtml = '<div><p class="uzup-tytul">Mo\u017ce chodzi o to? Masz to w bazie</p><div class="uzup-fakty">' + karty + "</div></div>";
    }
    var wyl = panel.wTokuAkcja || (panel.wybrane.size === 0 && !panel.tekst.trim()) ? " disabled" : "";
    var wylNiemam = panel.wTokuAkcja ? " disabled" : "";
    var etDalej = panel.wTokuAkcja === "podglad" ? "Przygotowuj\u0119 podgl\u0105d\u2026" : "Zapisz i oce\u0144 ponownie";
    return (
      '<div class="uzup-panel" role="dialog" aria-modal="true" aria-label="Uzupe\u0142nij kompetencj\u0119">' +
      '<p class="uzup-powod">' + powodHtml(d) + "</p>" +
      podpHtml +
      '<div><p class="uzup-tytul">Albo dopisz w\u0142asnymi s\u0142owami</p>' +
      '<textarea class="modal-textarea" aria-label="Dopisz w\u0142asnymi s\u0142owami" placeholder="Co robi\u0142e\u015b i gdzie? Wystarczy jedno zdanie.">' + esc(panel.tekst) + "</textarea></div>" +
      '<div class="uzup-akcje">' +
      '<button type="button" class="cv-btn-subtle" data-uzup-akcja="niemam" data-tooltip="Automat zapami\u0119ta to i nie zapyta przy innych ofertach"' + wylNiemam + ">Nie mam tego</button>" +
      '<span class="odstep"></span>' +
      '<button type="button" class="cv-btn-outline" data-uzup-akcja="anuluj">Anuluj</button>' +
      '<button type="button" class="cv-btn-primary" data-uzup-akcja="dalej"' + wyl + ">" + etDalej + "</button>" +
      "</div></div>"
    );
  }

  function usunAktywnyPanel(karta) {
    var cel = karta || document;
    cel.querySelectorAll("tr.uzup-aktywny-panel").forEach(function (tr) { tr.remove(); });
    cel.querySelectorAll("tr.wymog.uzup-aktywny").forEach(function (tr) { tr.classList.remove("uzup-aktywny"); });
  }

  function renderujAktywnyPanel(prefFokus) {
    var karta = znajdzKarte(panel.oferta);
    var wiersz = znajdzWiersz(karta, panel.nr);
    if (!karta || !wiersz) return;
    usunAktywnyPanel(karta);
    wiersz.classList.add("uzup-aktywny");
    var tr = document.createElement("tr");
    tr.className = "uzup-wiersz-panelu uzup-aktywny-panel";
    tr.setAttribute("data-uzup-panel-nr", String(panel.nr));
    tr.innerHTML = '<td colspan="3" class="uzup-komorka">' + zbudujPanelHtml() + "</td>";
    wiersz.insertAdjacentElement("afterend", tr);
    ustawTlo(true, karta);
    przewinDoPanelu(wiersz);
    fokusujPanel(prefFokus);
  }

  function pokazWskaznikOceny(karta, wiersz, nr) {
    if (!karta || !wiersz) return;
    karta.querySelectorAll('tr.uzup-wiersz-oceny[data-uzup-ocena-nr="' + String(nr) + '"]').forEach(function (el) { el.remove(); });
    wiersz.classList.add("uzup-ocena");
    var tr = document.createElement("tr");
    tr.className = "uzup-wiersz-panelu uzup-wiersz-oceny";
    tr.setAttribute("data-uzup-ocena-nr", String(nr));
    tr.innerHTML = '<td colspan="3" class="uzup-komorka"><div class="uzup-panel"><span class="uzup-trwa"><i></i>Oceniam ponownie ten jeden wym\u00f3g</span></div></td>';
    wiersz.insertAdjacentElement("afterend", tr);
  }

  function usunWskaznikOceny(karta, nr) {
    if (!karta) return;
    karta.querySelectorAll('tr.uzup-wiersz-oceny[data-uzup-ocena-nr="' + String(nr) + '"]').forEach(function (el) { el.remove(); });
    var wiersz = znajdzWiersz(karta, nr);
    if (wiersz) wiersz.classList.remove("uzup-ocena");
  }

  function zamknij(opcje) {
    var oferta = panel.oferta;
    var nr = panel.nr;
    panel.sesjaId += 1;
    if (panel.kontroler) {
      try { panel.kontroler.abort(); } catch (_) {}
      panel.kontroler = null;
    }
    ustawTlo(false);
    usunAktywnyPanel(znajdzKarte(oferta));
    panel.oferta = "";
    panel.nr = null;
    panel.dane = null;
    panel.tryb = "zamkniety";
    panel.wybrane.clear();
    panel.tekst = "";
    panel.podgladTekst = "";
    panel.wTokuAkcja = "";
    if (opcje && opcje.przywrocFokus) {
      var w = znajdzWiersz(znajdzKarte(oferta), nr);
      if (w) {
        var btn = w.querySelector(".uzup-otworz, [data-uzup-cofnij]") || w;
        if (btn && typeof btn.focus === "function") {
          btn.focus({ preventScroll: true });
        }
      }
    }
  }

  function otworz(karta, wiersz) {
    var oferta = karta.getAttribute("data-uzup-oferta") || "";
    var raw = wiersz.getAttribute("data-uzup-wiersz");
    if (!raw) return;
    var dane;
    try {
      dane = JSON.parse(raw);
    } catch (_) {
      return;
    }
    if (ocenyWToku.has(kluczWiersza(oferta, dane.nr))) {
      return;
    }
    if (panel.tryb !== "zamkniety") {
      zamknij({ przywrocFokus: false });
    }
    panel.sesjaId += 1;
    panel.oferta = oferta;
    panel.nr = dane.nr;
    panel.dane = dane;
    panel.tryb = "otwarty";
    panel.wybrane = new Set();
    panel.tekst = "";
    panel.podgladTekst = "";
    panel.wTokuAkcja = "";
    panel.kontroler = null;
    renderujAktywnyPanel(dane.podpowiedzi && dane.podpowiedzi.length ? 'input[type="checkbox"]' : "textarea");
  }

  function wyslij(karta, pola, signal) {
    var para = (karta.getAttribute("data-uzup-oferta") || "").split("/");
    var body = new URLSearchParams();
    body.set("znacznik", karta.getAttribute("data-uzup-zn") || "");
    if (para.length === 2) {
      body.set("tab", para[0]);
      body.set("wiersz", para[1]);
    }
    Object.keys(pola).forEach(function (k) {
      var v = pola[k];
      if (Array.isArray(v)) {
        v.forEach(function (elem) { body.append(k, elem); });
      } else if (v !== undefined && v !== null) {
        body.set(k, String(v));
      }
    });
    var opcje = {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8" },
      body: body,
    };
    if (signal) opcje.signal = signal;
    return fetch("oferta-wymog", opcje).then(function (r) {
      return r.json().catch(function () { return { blad: "Nieoczekiwana odpowied\u017a serwera." }; }).then(function (d) {
        if (!r.ok) {
          throw new Error(d.blad || "B\u0142\u0105d zapisu (" + r.status + ").");
        }
        return d;
      });
    });
  }

  function pokazBladWPanelu(tekst) {
    var p = aktywnyPanel();
    if (!p) return;
    var el = p.querySelector(".uzup-blad");
    if (!el) {
      el = document.createElement("p");
      el.className = "uzup-blad";
      el.setAttribute("role", "alert");
      p.insertBefore(el, p.querySelector(".uzup-akcje"));
    }
    el.textContent = tekst;
  }

  function zastosujWynikOceny(karta, wiersz, oferta, nr, odp) {
    var info = OCENY[odp.nowy_znak];
    if (info) {
      var ik = wiersz.querySelector(".status-icon-circle");
      if (ik) {
        ik.className = "status-icon-circle " + info.klasa;
        ik.textContent = info.znak;
        ik.setAttribute("aria-label", info.opis);
      }
      wiersz.setAttribute("data-tooltip-title", info.opis);
    }
    if (typeof odp.procent_tekst === "string" && odp.procent_tekst) {
      var procEl = karta.querySelector(".wymogi-procent");
      if (procEl) procEl.textContent = odp.procent_tekst;
    }
    if (typeof odp.podsumowanie_wymogow === "string" && odp.podsumowanie_wymogow) {
      var podsEl = karta.querySelector(".wymogi-podsumowanie");
      if (podsEl) podsEl.textContent = odp.podsumowanie_wymogow;
    }
    if (typeof odp.karta_oceny_html === "string" && odp.karta_oceny_html) {
      var nag = document.querySelector("[data-uzup-ocena-karta]");
      if (nag) nag.innerHTML = odp.karta_oceny_html;
    }
    if (typeof odp.pasek_krokow_html === "string" && odp.pasek_krokow_html) {
      var kroki = document.querySelector('[data-stan-rodzaj="oferta-kroki"]');
      if (kroki) kroki.innerHTML = odp.pasek_krokow_html;
    }
    if (typeof odp.roz_karta_html === "string" && odp.roz_karta_html) {
      var rozIstn = document.getElementById("cv-rozstrzygniecia");
      if (rozIstn) {
        rozIstn.outerHTML = odp.roz_karta_html;
      } else {
        var nagKarta = document.querySelector(".offer-header-card");
        if (nagKarta) nagKarta.insertAdjacentHTML("afterend", odp.roz_karta_html);
      }
    }
    var dodatekHtml;
    var typNotki;
    if (odp.stan === "ok") {
      dodatekHtml = '<span class="uzup-nota">' + esc(odp.notka || "Uzupe\u0142nione przed chwil\u0105.") + "</span>";
      typNotki = "ok";
      wiersz.removeAttribute("data-uzup-wiersz");
    } else if (odp.stan === "blad_modelu") {
      var et = odp.zapisano_w_bazie ? "+ Dopisz wi\u0119cej" : "+ Uzupe\u0142nij";
      dodatekHtml =
        '<span class="uzup-nota">' + esc(odp.notka) + '</span><button type="button" class="uzup-otworz" data-uzup-otworz="' + nr + '">' + et + "</button>";
      typNotki = "blad_modelu";
    } else {
      dodatekHtml =
        '<span class="uzup-nota">' + esc(odp.notka) + '</span><button type="button" class="uzup-otworz" data-uzup-otworz="' + nr + '">+ Dopisz wi\u0119cej</button>';
      typNotki = "nadal";
    }
    ustawDodatekWiersza(wiersz, dodatekHtml);
    notki.set(kluczWiersza(oferta, nr), {
      typ: typNotki,
      klasaIkony: klasaIkonyWiersza(wiersz),
      wersjaKoszykow: karta.getAttribute("data-wymogi-wersja") || "",
      dodatekHtml: dodatekHtml,
    });
    if (odp.toast) {
      pokazToast(odp.toast);
    }
  }

  function wykonajOcene(trescDoZapisu) {
    if (panel.tryb === "zamkniety" || !panel.dane) return;
    var oferta = panel.oferta;
    var nr = panel.dane.nr;
    var kl = kluczWiersza(oferta, nr);
    if (ocenyWToku.has(kl)) return;
    var karta = znajdzKarte(oferta);
    var wiersz = znajdzWiersz(karta, nr);
    if (!karta || !wiersz) return;
    var klucze = Array.from(panel.wybrane);
    var probaId = "u-" + Date.now() + "-" + Math.random().toString(36).slice(2, 10);

    zamknij({ przywrocFokus: false });
    ocenyWToku.set(kl, { oferta: oferta, nr: nr, probaId: probaId });
    pokazWskaznikOceny(karta, wiersz, nr);

    wyslij(karta, {
      akcja: "ocen",
      nr: nr,
      klucz: klucze,
      tresc: trescDoZapisu || "",
      proba_id: probaId,
    })
      .then(function (odp) {
        ocenyWToku.delete(kl);
        var kartaAkt = znajdzKarte(oferta);
        usunWskaznikOceny(kartaAkt, nr);
        var wierszAkt = znajdzWiersz(kartaAkt, nr);
        if (kartaAkt && wierszAkt) {
          zastosujWynikOceny(kartaAkt, wierszAkt, oferta, nr, odp);
        }
        oznaczZmianeDanych();
      })
      .catch(function (err) {
        ocenyWToku.delete(kl);
        var kartaAkt = znajdzKarte(oferta);
        usunWskaznikOceny(kartaAkt, nr);
        var wierszAkt = znajdzWiersz(kartaAkt, nr);
        if (kartaAkt && wierszAkt) {
          var dodatek =
            '<span class="uzup-nota">' + esc((err && err.message) || "Nie uda\u0142o si\u0119 oceni\u0107 wymogu.") +
            '</span><button type="button" class="uzup-otworz" data-uzup-otworz="' + nr + '">+ Uzupe\u0142nij</button>';
          ustawDodatekWiersza(wierszAkt, dodatek);
          notki.set(kl, {
            typ: "blad_sieci",
            klasaIkony: klasaIkonyWiersza(wierszAkt),
            wersjaKoszykow: kartaAkt.getAttribute("data-wymogi-wersja") || "",
            dodatekHtml: dodatek,
          });
        }
        oznaczZmianeDanych();
      });
  }

  function wykonajPodglad() {
    if (panel.wTokuAkcja || panel.tryb !== "otwarty" || !panel.dane) return;
    var tekst = panel.tekst.trim();
    if (!tekst) {
      wykonajOcene("");
      return;
    }
    var karta = znajdzKarte(panel.oferta);
    if (!karta) return;
    var sesjaId = panel.sesjaId;
    var oferta = panel.oferta;
    var nr = panel.dane.nr;
    panel.wTokuAkcja = "podglad";
    panel.kontroler = typeof AbortController === "function" ? new AbortController() : null;
    aktualizujStanPrzyciskow();
    wyslij(karta, { akcja: "podglad", nr: nr, tekst: tekst }, panel.kontroler ? panel.kontroler.signal : undefined)
      .then(function (odp) {
        if (panel.sesjaId !== sesjaId || panel.tryb !== "otwarty" || panel.oferta !== oferta || panel.nr !== nr) {
          return;
        }
        panel.wTokuAkcja = "";
        panel.kontroler = null;
        panel.podgladTekst = (odp && odp.tresc) || tekst;
        panel.tryb = "podglad";
        renderujAktywnyPanel('[data-uzup-akcja="potwierdz"]');
      })
      .catch(function () {
        if (panel.sesjaId !== sesjaId || panel.tryb !== "otwarty" || panel.oferta !== oferta || panel.nr !== nr) {
          return;
        }
        panel.wTokuAkcja = "";
        panel.kontroler = null;
        panel.podgladTekst = tekst;
        panel.tryb = "podglad";
        renderujAktywnyPanel('[data-uzup-akcja="potwierdz"]');
      });
  }

  function wykonajNieMam() {
    if (panel.wTokuAkcja || panel.tryb !== "otwarty" || !panel.dane) return;
    var karta = znajdzKarte(panel.oferta);
    if (!karta) return;
    var sesjaId = panel.sesjaId;
    var oferta = panel.oferta;
    var nr = panel.dane.nr;
    panel.wTokuAkcja = "niemam";
    aktualizujStanPrzyciskow();
    wyslij(karta, { akcja: "niemam", nr: nr })
      .then(function (odp) {
        var taSamaSesja = panel.sesjaId === sesjaId && panel.tryb !== "zamkniety" && panel.oferta === oferta && panel.nr === nr;
        if (taSamaSesja) {
          zamknij({ przywrocFokus: false });
        }
        var kartaAkt = znajdzKarte(oferta);
        var wierszAkt = znajdzWiersz(kartaAkt, nr);
        if (kartaAkt && wierszAkt) {
          var cid = esc(odp.zmiana_id || "");
          var cofnijBtn = cid ? '<button type="button" data-uzup-cofnij="' + cid + '">Cofnij</button>' : "";
          ustawDodatekWiersza(wierszAkt, '<span class="uzup-nota">Zapisane: nie masz tego.' + cofnijBtn + "</span>");
          notki.delete(kluczWiersza(oferta, nr));
          if (taSamaSesja) {
            var cel = wierszAkt.querySelector("[data-uzup-cofnij]") || wierszAkt;
            if (cel && typeof cel.focus === "function") cel.focus({ preventScroll: true });
          }
        }
        oznaczZmianeDanych();
      })
      .catch(function (err) {
        if (panel.sesjaId !== sesjaId || panel.tryb !== "otwarty" || panel.oferta !== oferta || panel.nr !== nr) {
          return;
        }
        panel.wTokuAkcja = "";
        aktualizujStanPrzyciskow();
        pokazBladWPanelu((err && err.message) || "Nie uda\u0142o si\u0119 zapisa\u0107 decyzji.");
      });
  }

  function wykonajCofnij(karta, wiersz, przycisk) {
    var zmianaId = przycisk.getAttribute("data-uzup-cofnij") || "";
    var oferta = karta.getAttribute("data-uzup-oferta") || "";
    var nr = wiersz.getAttribute("data-wymog-nr") || "";
    if (!zmianaId) return;
    przycisk.disabled = true;
    wyslij(karta, { akcja: "cofnij", zmiana_id: zmianaId })
      .then(function () {
        var kartaAkt = znajdzKarte(oferta);
        var wierszAkt = znajdzWiersz(kartaAkt, nr);
        notki.delete(kluczWiersza(oferta, nr));
        if (kartaAkt && wierszAkt) {
          ustawDodatekWiersza(
            wierszAkt,
            '<button type="button" class="uzup-otworz" data-uzup-otworz="' + esc(nr) + '">+ Uzupe\u0142nij</button>'
          );
          if (panel.tryb === "zamkniety") {
            var btn = wierszAkt.querySelector(".uzup-otworz");
            if (btn && typeof btn.focus === "function") btn.focus({ preventScroll: true });
          }
        }
        oznaczZmianeDanych();
      })
      .catch(function () {
        if (document.contains(przycisk)) {
          przycisk.disabled = false;
        }
      });
  }

  function synchronizujAtrybuty(cel, zrodlo, zachowajKlasy) {
    Array.from(cel.attributes).forEach(function (a) {
      if (!zrodlo.hasAttribute(a.name)) {
        cel.removeAttribute(a.name);
      }
    });
    Array.from(zrodlo.attributes).forEach(function (a) {
      if (cel.getAttribute(a.name) !== a.value) {
        cel.setAttribute(a.name, a.value);
      }
    });
    if (zachowajKlasy) {
      zachowajKlasy.forEach(function (kl) {
        cel.classList.add(kl);
      });
    }
  }

  function czyNotkaAktualna(notka, nowyWiersz, nowaWersja) {
    var nowaKlasa = klasaIkonyWiersza(nowyWiersz);
    if (notka.typ === "ok") {
      return nowaKlasa === "ok";
    }
    var nowyMaOtworz = Boolean(nowyWiersz.querySelector("[data-uzup-otworz]"));
    if (!nowyMaOtworz || nowaKlasa !== notka.klasaIkony) {
      return false;
    }
    if (
      (notka.typ === "blad_modelu" || notka.typ === "blad_sieci") &&
      nowaWersja &&
      notka.wersjaKoszykow &&
      nowaWersja !== notka.wersjaKoszykow
    ) {
      return false;
    }
    return true;
  }

  function scalWiersz(staryWiersz, nowyWiersz, oferta, nr, nowaWersja) {
    var kl = kluczWiersza(oferta, nr);
    var jestOtwarty = panel.tryb !== "zamkniety" && panel.oferta === oferta && String(panel.nr) === String(nr);
    var jestOcena = ocenyWToku.has(kl);
    var notka = notki.get(kl);

    var klasyExtra = [];
    if (jestOtwarty) klasyExtra.push("uzup-aktywny");
    if (jestOcena) klasyExtra.push("uzup-ocena");
    synchronizujAtrybuty(staryWiersz, nowyWiersz, klasyExtra);

    var stareTd = staryWiersz.querySelectorAll(":scope > td");
    var noweTd = nowyWiersz.querySelectorAll(":scope > td");
    if (stareTd.length < 3 || noweTd.length < 3) return;

    if (stareTd[1].innerHTML !== noweTd[1].innerHTML) {
      stareTd[1].innerHTML = noweTd[1].innerHTML;
    }
    if (!jestOcena && stareTd[2].innerHTML !== noweTd[2].innerHTML) {
      stareTd[2].innerHTML = noweTd[2].innerHTML;
    }

    if (jestOtwarty || jestOcena) {
      return;
    }

    if (notka) {
      if (czyNotkaAktualna(notka, nowyWiersz, nowaWersja)) {
        var nowyTekst = tekstPodstawowyKomorki(noweTd[0]);
        var staryTekst = tekstPodstawowyKomorki(stareTd[0]);
        if (staryTekst !== nowyTekst || !stareTd[0].querySelector(".uzup-nota")) {
          stareTd[0].textContent = nowyTekst;
          ustawDodatekWiersza(staryWiersz, notka.dodatekHtml);
        }
        return;
      }
      notki.delete(kl);
    }

    if (stareTd[0].innerHTML !== noweTd[0].innerHTML) {
      stareTd[0].innerHTML = noweTd[0].innerHTML;
    }
  }

  function idWiersza(tr, indeks) {
    return tr.getAttribute("data-wymog-nr") || "idx-" + String(indeks);
  }

  function scalKarte(staraKarta, nowaKarta) {
    if (!staraKarta || !nowaKarta) return false;
    var ofertaStara = staraKarta.getAttribute("data-uzup-oferta") || "";
    var ofertaNowa = nowaKarta.getAttribute("data-uzup-oferta") || "";
    if (!ofertaStara || ofertaStara !== ofertaNowa) return false;

    var stanStary = staraKarta.getAttribute("data-wymogi-stan") || "";
    var stanNowy = nowaKarta.getAttribute("data-wymogi-stan") || "";
    var nowaWersja = nowaKarta.getAttribute("data-wymogi-wersja") || "";
    synchronizujAtrybuty(staraKarta, nowaKarta, null);

    var staryTbody = staraKarta.querySelector("table.wymogi-tabela > tbody");
    var nowyTbody = nowaKarta.querySelector("table.wymogi-tabela > tbody");
    if (stanStary !== stanNowy || !staryTbody || !nowyTbody) {
      if (panel.tryb !== "zamkniety" && panel.oferta === ofertaStara) {
        zamknij({ przywrocFokus: false });
      }
      Array.from(ocenyWToku.keys()).forEach(function (k) {
        if (k.indexOf(ofertaStara + "#") === 0) ocenyWToku.delete(k);
      });
      Array.from(notki.keys()).forEach(function (k) {
        if (k.indexOf(ofertaStara + "#") === 0) notki.delete(k);
      });
      staraKarta.innerHTML = nowaKarta.innerHTML;
      return true;
    }

    var staryProc = staraKarta.querySelector(".wymogi-procent");
    var nowyProc = nowaKarta.querySelector(".wymogi-procent");
    if (staryProc && nowyProc && staryProc.textContent !== nowyProc.textContent) {
      staryProc.textContent = nowyProc.textContent;
    }
    var starePods = staraKarta.querySelector(".wymogi-podsumowanie");
    var nowePods = nowaKarta.querySelector(".wymogi-podsumowanie");
    if (starePods && nowePods && starePods.textContent !== nowePods.textContent) {
      starePods.textContent = nowePods.textContent;
    }

    var stareWiersze = Array.from(staryTbody.querySelectorAll(":scope > tr.wymog"));
    var noweWiersze = Array.from(nowyTbody.querySelectorAll(":scope > tr.wymog"));
    var stareKlucze = stareWiersze.map(idWiersza);
    var noweKlucze = noweWiersze.map(idWiersza);
    var tenSamUklad =
      stareKlucze.length === noweKlucze.length &&
      stareKlucze.every(function (k, idx) { return k === noweKlucze[idx]; });

    if (tenSamUklad) {
      for (var i = 0; i < stareWiersze.length; i++) {
        scalWiersz(stareWiersze[i], noweWiersze[i], ofertaStara, noweKlucze[i], nowaWersja);
      }
    } else {
      var mapaStarych = new Map();
      stareWiersze.forEach(function (tr, idx) {
        mapaStarych.set(stareKlucze[idx], tr);
      });
      var aktywnyWierszPanelu = staryTbody.querySelector(":scope > tr.uzup-aktywny-panel");
      var aktywnyNr = aktywnyWierszPanelu ? aktywnyWierszPanelu.getAttribute("data-uzup-panel-nr") : null;
      var paneleOcen = new Map();
      staryTbody.querySelectorAll(":scope > tr.uzup-wiersz-oceny").forEach(function (tr) {
        paneleOcen.set(tr.getAttribute("data-uzup-ocena-nr"), tr);
      });

      var fragment = document.createDocumentFragment();
      var zachowanoPanel = false;
      noweWiersze.forEach(function (nowyTr, idx) {
        var nrK = noweKlucze[idx];
        var cel = mapaStarych.get(nrK);
        if (cel) {
          scalWiersz(cel, nowyTr, ofertaStara, nrK, nowaWersja);
        } else {
          cel = nowyTr.cloneNode(true);
        }
        fragment.appendChild(cel);
        if (aktywnyWierszPanelu && String(aktywnyNr) === String(nrK)) {
          fragment.appendChild(aktywnyWierszPanelu);
          zachowanoPanel = true;
        }
        if (paneleOcen.has(String(nrK))) {
          fragment.appendChild(paneleOcen.get(String(nrK)));
        }
      });
      staryTbody.replaceChildren(fragment);
      if (panel.tryb !== "zamkniety" && panel.oferta === ofertaStara && !zachowanoPanel) {
        zamknij({ przywrocFokus: false });
      }
    }

    if (panel.tryb !== "zamkniety" && panel.oferta === ofertaStara) {
      ustawTlo(true, staraKarta);
    }
    return true;
  }

  function podmienBlok(kontener, nowyHtml) {
    if (!kontener || typeof kontener.querySelector !== "function") return false;
    var staraKarta = kontener.querySelector("#wymogi-ogloszenia");
    if (!staraKarta) return false;
    var tpl = document.createElement("template");
    tpl.innerHTML = nowyHtml || "";
    var nowaKarta = tpl.content.querySelector("#wymogi-ogloszenia");
    if (!nowaKarta) return false;
    return scalKarte(staraKarta, nowaKarta);
  }

  function przygotujPodmiane(stary, nowy) {
    if (!stary || !nowy) return null;
    var staraKarta = stary.id === "wymogi-ogloszenia" ? stary : stary.querySelector && stary.querySelector("#wymogi-ogloszenia");
    var nowaKarta = nowy.id === "wymogi-ogloszenia" ? nowy : nowy.querySelector && nowy.querySelector("#wymogi-ogloszenia");
    if (!staraKarta || !nowaKarta) return null;
    var ofertaStara = staraKarta.getAttribute("data-uzup-oferta") || "";
    var ofertaNowa = nowaKarta.getAttribute("data-uzup-oferta") || "";
    if (!ofertaStara || ofertaStara !== ofertaNowa) return null;

    var aktywny = document.activeElement && staraKarta.contains(document.activeElement) ? document.activeElement : null;
    var selStart = aktywny && typeof aktywny.selectionStart === "number" ? aktywny.selectionStart : null;
    var selEnd = aktywny && typeof aktywny.selectionEnd === "number" ? aktywny.selectionEnd : null;

    if (!scalKarte(staraKarta, nowaKarta)) return null;
    if (stary === staraKarta) {
      return { pominZamiane: true, przywrocFokus: null };
    }
    nowaKarta.parentNode.replaceChild(staraKarta, nowaKarta);
    return {
      pominZamiane: false,
      przywrocFokus: function () {
        if (aktywny && document.contains(aktywny) && typeof aktywny.focus === "function") {
          aktywny.focus({ preventScroll: true });
          if (selStart !== null && typeof aktywny.setSelectionRange === "function") {
            try { aktywny.setSelectionRange(selStart, selEnd); } catch (_) {}
          }
        }
      },
    };
  }

  function sprzatnijJesliBrak() {
    if (panel.tryb !== "zamkniety" && !znajdzKarte(panel.oferta)) {
      zamknij({ przywrocFokus: false });
      return;
    }
    if (
      panel.tryb === "zamkniety" &&
      ((document.body && document.body.classList.contains("uzup-skupienie")) || document.querySelector(".uzup-tlo"))
    ) {
      ustawTlo(false);
    }
  }

  window.__cvWymogiUzup = {
    scalKarte: scalKarte,
    podmienBlok: podmienBlok,
    przygotujPodmiane: przygotujPodmiane,
    sprzatnijJesliBrak: sprzatnijJesliBrak,
    wersja: function () { return wersjaDanych; },
  };

  document.addEventListener("click", function (e) {
    var otwBtn = e.target.closest("[data-uzup-otworz]");
    if (otwBtn) {
      var karta = otwBtn.closest("#wymogi-ogloszenia");
      var wiersz = otwBtn.closest("tr.wymog");
      if (karta && wiersz && karta.getAttribute("data-uzup-aktywna") === "1") {
        e.preventDefault();
        otworz(karta, wiersz);
      }
      return;
    }
    var cofBtn = e.target.closest("[data-uzup-cofnij]");
    if (cofBtn) {
      var kartaC = cofBtn.closest("#wymogi-ogloszenia");
      var wierszC = cofBtn.closest("tr.wymog");
      if (kartaC && wierszC && kartaC.getAttribute("data-uzup-aktywna") === "1") {
        e.preventDefault();
        wykonajCofnij(kartaC, wierszC, cofBtn);
      }
      return;
    }
    var akcjaBtn = e.target.closest("[data-uzup-akcja]");
    var akt = aktywnyPanel();
    if (akcjaBtn && akt && akt.contains(akcjaBtn)) {
      e.preventDefault();
      var ak = akcjaBtn.getAttribute("data-uzup-akcja");
      if (ak === "anuluj") zamknij({ przywrocFokus: true });
      else if (ak === "dalej") wykonajPodglad();
      else if (ak === "popraw") {
        panel.sesjaId += 1;
        panel.wTokuAkcja = "";
        panel.tryb = "otwarty";
        renderujAktywnyPanel("textarea");
      } else if (ak === "potwierdz") {
        wykonajOcene(panel.podgladTekst || panel.tekst.trim());
      } else if (ak === "niemam") {
        wykonajNieMam();
      }
    }
  });

  document.addEventListener("change", function (e) {
    var p = aktywnyPanel();
    if (!p || !p.contains(e.target)) return;
    if (e.target.matches('input[type="checkbox"]')) {
      if (e.target.checked) panel.wybrane.add(e.target.value);
      else panel.wybrane.delete(e.target.value);
      aktualizujStanPrzyciskow();
    }
  });

  document.addEventListener("input", function (e) {
    var p = aktywnyPanel();
    if (!p || !p.contains(e.target)) return;
    if (e.target.matches("textarea")) {
      panel.tekst = e.target.value;
      aktualizujStanPrzyciskow();
    }
  });

  document.addEventListener("keydown", function (e) {
    if (panel.tryb !== "otwarty" && panel.tryb !== "podglad") return;
    var p = aktywnyPanel();
    if (!p) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      zamknij({ przywrocFokus: true });
      return;
    }
    if (e.key === "Tab") {
      var lista = Array.from(p.querySelectorAll(FOKUSOWALNE)).filter(function (el) {
        return el.offsetParent !== null;
      });
      if (!lista.length) return;
      var pierwszy = lista[0];
      var ostatni = lista[lista.length - 1];
      if (!p.contains(document.activeElement)) {
        e.preventDefault();
        (e.shiftKey ? ostatni : pierwszy).focus();
      } else if (e.shiftKey && document.activeElement === pierwszy) {
        e.preventDefault();
        ostatni.focus();
      } else if (!e.shiftKey && document.activeElement === ostatni) {
        e.preventDefault();
        pierwszy.focus();
      }
    }
  });

  document.addEventListener("focusin", function (e) {
    if (panel.tryb !== "otwarty" && panel.tryb !== "podglad") return;
    var p = aktywnyPanel();
    if (p && !p.contains(e.target)) {
      fokusujPanel();
    }
  });
})();
