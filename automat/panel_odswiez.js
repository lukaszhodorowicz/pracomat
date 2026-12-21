/* Wspólny mechanizm panelu bez przeładowania strony: odświeżanie fragmentów, akcje POST/GET przez fetch,
 * natychmiastowy zapis przełączników i pól ustawień (z potwierdzeniem „zapisane” przy polu), kontrolki ustawień
 * (chipy, suwak, −/+, rytm, przełączniki powiadomień) oraz licznik zaznaczonych.
 *
 * Bez bibliotek zewnętrznych; bez skryptu wszystkie formularze i odnośniki działają klasycznie (POST -> 303 / GET).
 */
(function () {
  "use strict";

  var baseEl = document.querySelector("base");
  var bazaHref = baseEl ? baseEl.getAttribute("href") || "/" : "/";

  function biezacyAdres() {
    var sciezka = window.location.pathname || "/";
    if (bazaHref && sciezka.indexOf(bazaHref) === 0) {
      sciezka = sciezka.slice(bazaHref.length);
    } else if (sciezka.charAt(0) === "/") {
      sciezka = sciezka.slice(1);
    }
    return sciezka + (window.location.search || "");
  }

  function pelnyUrl(wzgledny) {
    if (!wzgledny) {
      return bazaHref;
    }
    if (wzgledny.indexOf("http://") === 0 || wzgledny.indexOf("https://") === 0 || wzgledny.charAt(0) === "/") {
      return wzgledny;
    }
    if (wzgledny.indexOf("./") === 0) {
      return bazaHref + wzgledny.slice(2);
    }
    return bazaHref + wzgledny;
  }

  function wywolajZmiane(el) {
    var ev;
    if (typeof Event === "function") {
      ev = new Event("change", { bubbles: true });
    } else {
      ev = document.createEvent("Event");
      ev.initEvent("change", true, true);
    }
    el.dispatchEvent(ev);
  }

  /* Znaczki stanu oferty poza odświeżanym blokiem (nagłówek oferty, plakietki na Dziś): odpowiedź fragmentu postępu
   * niesie `oferta` ("tab/wiersz") i `stan` {rodzaj: html}; podmieniamy wnętrze elementów z `data-stan-oferty`. */
  function podmienStan(oferta, stan) {
    var els = document.querySelectorAll("[data-stan-oferty]");
    for (var i = 0; i < els.length; i++) {
      var e = els[i];
      var rodzaj = e.getAttribute("data-stan-rodzaj");
      if (e.getAttribute("data-stan-oferty") === oferta && Object.prototype.hasOwnProperty.call(stan, rodzaj)) {
        if (
          rodzaj === "oferta-wymogi" &&
          typeof window !== "undefined" &&
          window.__cvWymogiUzup &&
          typeof e.querySelector === "function" &&
          window.__cvWymogiUzup.podmienBlok(e, stan[rodzaj])
        ) {
          continue;
        }
        e.innerHTML = stan[rodzaj];
      }
    }
  }

  function odswiezEkran(el) {
    if (trwaGet) {
      return;
    }
    var adres = biezacyAdres();
    var numer = numerGet;
    return fetch(new URL(pelnyUrl(adres), window.location.origin), {
      headers: { "X-Fragment": "1", "X-Adres": adres },
      cache: "no-store",
      credentials: "same-origin",
    })
      .then(function (r) {
        if (!r.ok) {
          throw new Error("HTTP " + r.status);
        }
        return r.text();
      })
      .then(function (html) {
        if (numer === numerGet && adres === biezacyAdres() && document.contains(el)) {
          zastosujFragment(html);
        }
      })
      .catch(function () {});
  }

  function pokazWynikPisania(el, oferta, naDzis) {
    if (trwaGet) {
      return;
    }
    var adres = biezacyAdres();
    var cel = new URL(pelnyUrl(adres), window.location.origin);
    if (naDzis) {
      // Wybrana oferta może zniknąć z filtrowanej listy po zmianie stanu.
      cel.searchParams.set("oferta", oferta.replace("/", "-"));
    }
    var numer = numerGet;
    return fetch(cel, {
      headers: { "X-Fragment": "1", "X-Adres": adres },
      cache: "no-store",
      credentials: "same-origin",
    })
      .then(function (r) {
        if (!r.ok) {
          throw new Error("HTTP " + r.status);
        }
        return r.text();
      })
      .then(function (html) {
        if (numer === numerGet && adres === biezacyAdres() && document.contains(el)) {
          zastosujFragment(html);
        }
      });
  }

  // Porównuj kolejne wersje serwera. Zachowuj węzły formularzy, fokus i otwarte sekcje przy zmianie tekstów stanu.
  function tenSamWezel(a, b) {
    if (a.nodeName !== b.nodeName || a.nodeType !== 1) {
      return a.nodeName === b.nodeName;
    }
    var klucze = ["id", "name", "href", "data-zadania", "data-roz-item", "data-roz-ocena-item", "data-stan-rodzaj"];
    if (!klucze.every(function (k) { return a.getAttribute(k) === b.getAttribute(k); })) {
      return false;
    }
    if (a.matches("tr.wiersz-oferty")) {
      return a.querySelector("a.tytul")?.getAttribute("href") === b.querySelector("a.tytul")?.getAttribute("href");
    }
    if (a.tagName === "FORM") {
      // Szkic odpowiedzi może zostać w polu tylko wtedy, gdy nadal dotyczy tego samego formularza.
      var pola = Array.from(a.querySelectorAll(':scope > input[type="hidden"]'));
      var nowe = Array.from(b.querySelectorAll(':scope > input[type="hidden"]'));
      return pola.length === nowe.length && pola.every(function (p, i) { return p.isEqualNode(nowe[i]); });
    }
    return true;
  }

  function aktualizujWezel(el, byl, nowy) {
    // Koszyki mają własny fragment, który pamięta rozwinięte listy między stanami.
    if (el.id === "cv-koszyki" && el.hasAttribute("data-odswiez")) {
      return;
    }
    if (el.id === "wymogi-ogloszenia" && nowy.id === "wymogi-ogloszenia" && window.__cvWymogiUzup) {
      window.__cvWymogiUzup.scalKarte(el, nowy);
      return;
    }
    if (el.id === "postep" && el.hasAttribute("data-odswiez")) {
      var praca = el.querySelector("[data-praca]");
      var nowaPraca = nowy.querySelector("[data-praca]");
      if (!nowy.hasAttribute("data-odswiez") || praca?.dataset.praca !== nowaPraca?.dataset.praca) {
        el.dispatchEvent(new Event("cv-stan-postepu"));
        return;
      }
      // Wynik krótkiego kroku może pojawić się między odczytami bez widocznego stanu „trwa”.
      // Osobne odpytywanie karty również zmienia jej DOM.
      byl = el.cloneNode(true);
    }
    if (byl.isEqualNode(nowy)) {
      return;
    }
    if (el.nodeType !== 1) {
      el.nodeValue = nowy.nodeValue;
      return;
    }
    if (el.id === "cv-oferty-postep" || el.hasAttribute("data-komunikat")) {
      return;
    }
    Array.from(byl.attributes).forEach(function (a) {
      if (!nowy.hasAttribute(a.name) && !a.name.endsWith("-init")) {
        el.removeAttribute(a.name);
      }
    });
    Array.from(nowy.attributes).forEach(function (a) {
      if (byl.getAttribute(a.name) !== a.value && a.name !== "open") {
        el.setAttribute(a.name, a.value);
      }
    });

    var stare = Array.from(byl.childNodes);
    var nowe = Array.from(nowy.childNodes);
    var rzeczywiste = Array.from(el.childNodes);
    if (stare.length !== rzeczywiste.length) {
      // Lokalna podmiana (np. z osobnej trasy odświeżania). Oprzyj różnicę na bieżącym DOM.
      stare = rzeczywiste.map(function (n) { return n.cloneNode(true); });
    }
    var j = 0;
    nowe.forEach(function (n, i) {
      var stary = stare[j], cel = rzeczywiste[j];
      if (!stary || !tenSamWezel(stary, n)) {
        var dalej = stare.findIndex(function (s, k) { return k > j && tenSamWezel(s, n); });
        if (dalej < 0 || (stary && nowe.slice(i + 1).some(function (s) { return tenSamWezel(stary, s); }))) {
          el.insertBefore(n.cloneNode(true), cel || null);
          return;
        }
        while (j < dalej) {
          rzeczywiste[j++].remove();
        }
      }
      if (tenSamWezel(rzeczywiste[j], n)) {
        aktualizujWezel(rzeczywiste[j], stare[j], n);
      } else {
        rzeczywiste[j].replaceWith(n.cloneNode(true));
      }
      j++;
    });
    rzeczywiste.slice(j).forEach(function (n) { n.remove(); });
  }

  var wersjaPanelu = 0;
  var obudzPanel = null;
  document.addEventListener("cv-wymogi-zmiana", function () {
    wersjaPanelu++;
  });
  document.addEventListener("cv-odswiez-panel", function () {
    if (obudzPanel) {
      var fn = obudzPanel;
      obudzPanel = null;
      fn();
    }
  });
  async function odpytywaniePanelu() {
    var poprzednie = new Map(), adresPoprzedni;
    while (true) {
      var adres = biezacyAdres(), wersja = wersjaPanelu;
      try {
        if (document.getElementById("cv-nav") && !trwaGet) {
          if (adres !== adresPoprzedni) {
            poprzednie.clear();
            ["cv-nav", "cv-topbar", "cv-main", "dzis-asystent-kontekst", "dzis-asystent-chipy"].forEach(function (id) {
              var el = document.getElementById(id);
              if (el) {
                poprzednie.set(id, el.cloneNode(true));
              }
            });
            adresPoprzedni = adres;
          }
          var odp = await fetch(pelnyUrl(adres), {
            cache: "no-store", credentials: "same-origin", redirect: "error",
            headers: { "X-Fragment": "1", "X-Odswiez-Panel": "1", "X-Szukanie-Ofert": "1" },
          });
          if (odp.ok) {
            var tpl = document.createElement("template");
            tpl.innerHTML = await odp.text();
            if (adres === biezacyAdres() && wersja === wersjaPanelu && !trwaGet) {
              Array.from(tpl.content.children).forEach(function (nowy) {
                nowy.removeAttribute("data-podmien");
                var el = document.getElementById(nowy.id);
                if (el) {
                  aktualizujWezel(el, poprzednie.get(nowy.id) || el.cloneNode(true), nowy);
                  poprzednie.set(nowy.id, nowy);
                  inicjuj(el);
                }
              });
              if (window.__cvWymogiUzup) {
                window.__cvWymogiUzup.sprzatnijJesliBrak();
              }
              // Karta po kliknięciu „Napisz CV” na liście Oferty jest wstawiana przez POST.
              // Bieżące wartości pobiera z tej samej trasy co karta na stronie oferty.
              var kartaOfert = document.querySelector("#cv-oferty-postep #postep[data-odswiez]");
              kartaOfert?.dispatchEvent(new Event("cv-stan-postepu"));
            }
          }
        }
      } catch (_) {
        // Następne odpytanie ponowi odczyt.
      }
      await new Promise(function (gotowe) {
        var timer = setTimeout(function () {
          obudzPanel = null;
          gotowe();
        }, 2000);
        obudzPanel = function () {
          clearTimeout(timer);
          gotowe();
        };
      });
    }
  }

  function uruchomOdswiezanie(el) {
    if (el.getAttribute("data-odswiez-init") === "1") {
      return;
    }
    el.setAttribute("data-odswiez-init", "1");
    var adres = el.getAttribute("data-odswiez");
    var co = (parseInt(el.getAttribute("data-co"), 10) || 60) * 1000;
    var trwa = false;
    var licznik = 0;
    // Karta na liście Oferty nie należy do odświeżanego ekranu, więc po zakończeniu próby nadal śledzi ofertę:
    // wznowienie pokazuje nowy krok, a niezmieniony wynik zostaje w DOM razem z otwartymi polami.
    var koszyki = el.id === "cv-koszyki";
    // Rozwinięte sekcje `<details id>` zostają rozwinięte po podmianie (koszyki, słownik portali w Ustawieniach).
    var zachowajOtwarte = koszyki || el.hasAttribute("data-zachowaj-otwarte");
    var sledzPoKoncu = koszyki || (el.id === "postep" && !!el.closest("#cv-oferty-postep"));
    var rozwinieteKoszyki = [];
    var ostatniHtml = null, poKoncu = false;

    var limitPolaczenia = Number(el.getAttribute("data-limit-polaczenia"));
    var formularz = limitPolaczenia ? el.closest("form") : null;
    function stanFormularza() {
      return formularz ? new URLSearchParams(new FormData(formularz)).toString() : "";
    }
    var poczatkowePola = stanFormularza();
    var koniec = false;
    var limit = limitPolaczenia && setTimeout(function () {
      var szablon = el.querySelector("template");
      if (document.contains(el) && szablon) {
        el.replaceChildren(szablon.content.cloneNode(true));
      }
      zakoncz();
    }, limitPolaczenia * 1000);

    function zakoncz() {
      koniec = true;
      clearInterval(licznik);
      clearTimeout(limit);
      el.removeAttribute("data-odswiez");
      el.removeEventListener("cv-stan-postepu", raz);
    }

    function raz() {
      if (!document.contains(el)) {
        zakoncz();
        return;
      }
      if (trwa) {
        return;
      }
      trwa = true;
      var wersjaWymogowPrzed = window.__cvWymogiUzup ? window.__cvWymogiUzup.wersja() : 0;
      fetch(adres, { cache: "no-store", credentials: "same-origin" })
        .then(function (r) {
          if (r.status === 404 && !limitPolaczenia) {
            clearInterval(licznik);
            return { dalej: false };
          }
          if (!r.ok) {
            throw new Error("HTTP " + r.status);
          }
          return r.json();
        })
        .then(function (d) {
          if (koniec || !document.contains(el)) {
            zakoncz();
            return;
          }
          if (d.podmiany && formularz && poczatkowePola === stanFormularza()) {
            zastosujFragment(d.podmiany, { form: formularz });
          }
          if (typeof d.html === "string") {
            var podmien = true;
            if (adres === "fragment/chatgpt-codex") {
              // Porównaj HTML znormalizowany przez przeglądarkę, aby zachować fokus i zaznaczenie kodu.
              var szablon = document.createElement("template");
              szablon.innerHTML = d.html;
              podmien = el.innerHTML !== szablon.innerHTML;
            } else if (sledzPoKoncu) {
              podmien = d.html !== ostatniHtml;
              ostatniHtml = d.html;
            }
            if (podmien) {
              if (typeof d.klasa === "string") {
                el.className = d.klasa;
              }
              if (typeof d.stan_poczty === "string") {
                if (d.stan_poczty) {
                  el.setAttribute("data-stan", d.stan_poczty);
                } else {
                  el.removeAttribute("data-stan");
                }
              }
              if (typeof d.podpowiedz === "string") {
                el.setAttribute("data-tooltip", d.podpowiedz);
              }
              if (zachowajOtwarte && el.querySelector("details")) {
                rozwinieteKoszyki = Array.from(el.querySelectorAll("details[open]"), function (szczegoly) {
                  return szczegoly.id;
                });
              }
              el.innerHTML = d.html;
              if (zachowajOtwarte) {
                el.querySelectorAll("details[id]").forEach(function (szczegoly) {
                  szczegoly.open = rozwinieteKoszyki.includes(szczegoly.id);
                });
              }
              inicjuj(el);
            }
          }
          if (typeof d.oferta === "string" && d.stan && typeof d.stan === "object") {
            var stanDoPodmiany = d.stan;
            if (
              window.__cvWymogiUzup &&
              window.__cvWymogiUzup.wersja() !== wersjaWymogowPrzed &&
              Object.prototype.hasOwnProperty.call(d.stan, "oferta-wymogi")
            ) {
              stanDoPodmiany = Object.assign({}, d.stan);
              delete stanDoPodmiany["oferta-wymogi"];
            }
            podmienStan(d.oferta, stanDoPodmiany);
          }
          if (d.gotowosc_codex) {
            var kafelek = document.querySelector('[data-dostawca="chatgpt"]');
            var znaczek = kafelek && kafelek.querySelector(".ust-model-stan");
            if (znaczek) {
              kafelek.setAttribute("data-gotowy", d.gotowosc_codex.gotowy ? "tak" : "nie");
              znaczek.outerHTML = d.gotowosc_codex.html;
            }
          }
          if (typeof d.liczba === "number" && adres === "fragment/w-pracy") {
            var cnt = document.getElementById("inProgressCount");
            if (cnt) {
              cnt.textContent = String(d.liczba);
            }
            var sec = document.getElementById("sectionInProgress");
            if (sec && d.liczba === 0) {
              sec.hidden = true;
            }
          }
          if (sledzPoKoncu) {
            if (!d.dalej && !poKoncu && d.odswiez_ekran) {
              odswiezEkran(el);
            }
            poKoncu = !d.dalej;
            return;
          }
          if (!d.dalej) {
            if (typeof d.oferta === "string") {
              var naDzis = el.closest("#cv-dzis-podglad");
              if (naDzis || el.closest("#cv-oferta")) {
                // Końcowy widok ma również sekcje spoza karty postępu (np. formularz decyzji i pliki).
                return pokazWynikPisania(el, d.oferta, naDzis);
              }
            }
            if (d.odswiez_ekran) {
              odswiezEkran(el);
            }
            zakoncz();
          }
        })
        .catch(function () {})
        .then(function () {
          trwa = false;
        });
    }

    el.addEventListener("cv-stan-postepu", raz);
    licznik = setInterval(raz, co);
  }

  function svgKrzyzyk() {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("width", "14");
    svg.setAttribute("height", "14");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.75");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("style", "width:14px;height:14px");
    svg.setAttribute("aria-hidden", "true");
    var p1 = document.createElementNS(ns, "path");
    p1.setAttribute("d", "M18 6l-12 12");
    var p2 = document.createElementNS(ns, "path");
    p2.setAttribute("d", "M6 6l12 12");
    svg.appendChild(p1);
    svg.appendChild(p2);
    return svg;
  }

  function podlaczChipy(wrap) {
    var lista = wrap.querySelector("[data-ust-lista]");
    var src = wrap.querySelector(".ust-chips-src");
    var dodajWrap = wrap.querySelector("[data-ust-dodaj-wrap]");
    var dodajBtn = wrap.querySelector("[data-ust-dodaj]");
    var input = wrap.querySelector("[data-ust-nowy]");
    if (!lista || !src || !dodajWrap || !dodajBtn || !input) {
      return;
    }

    var podpowiedzi = wrap.querySelectorAll("[data-ust-podpowiedz]");
    var stalePole = input.getAttribute("data-ust-stale-pole") === "1";

    function synchronizuj(zapisz) {
      var teksty = wrap.querySelectorAll("[data-ust-chip-txt]");
      var linie = [];
      var zbior = {};
      for (var j = 0; j < teksty.length; j++) {
        var t = (teksty[j].textContent || "").trim();
        if (t) {
          linie.push(t);
          zbior[t.toLowerCase()] = true;
        }
      }
      var nowaWart = linie.join("\n");
      var zmieniono = src.value !== nowaWart;
      src.value = nowaWart;
      for (var p = 0; p < podpowiedzi.length; p++) {
        var wart = (podpowiedzi[p].getAttribute("data-ust-podpowiedz") || "").trim().toLowerCase();
        podpowiedzi[p].setAttribute("aria-pressed", zbior[wart] ? "true" : "false");
      }
      if (zapisz && zmieniono) {
        wywolajZmiane(src);
      }
    }

    function znajdzChip(tekst) {
      var cel = tekst.trim().toLowerCase();
      var chipy = lista.querySelectorAll("[data-ust-chip]");
      for (var j = 0; j < chipy.length; j++) {
        var t = chipy[j].querySelector("[data-ust-chip-txt]");
        if (t && (t.textContent || "").trim().toLowerCase() === cel) {
          return chipy[j];
        }
      }
      return null;
    }

    wrap.addEventListener("click", function (e) {
      var pBtn = e.target.closest ? e.target.closest("[data-ust-podpowiedz]") : null;
      if (!pBtn) {
        return;
      }
      var tekst = (pBtn.getAttribute("data-ust-podpowiedz") || "").trim();
      if (!tekst) {
        return;
      }
      var juz = znajdzChip(tekst);
      if (juz) {
        lista.removeChild(juz);
      } else {
        utworzChip(tekst);
      }
      synchronizuj(true);
    });

    function utworzChip(tekst) {
      var chip = document.createElement("span");
      chip.className = "ust-chip tag-chip mint";
      chip.setAttribute("data-ust-chip", "");
      var span = document.createElement("span");
      span.className = "ust-chip-txt";
      span.setAttribute("data-ust-chip-txt", "");
      span.textContent = tekst;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ust-chip-del tag-chip-remove";
      btn.setAttribute("data-ust-usun", "");
      btn.setAttribute("aria-label", "Usuń " + tekst);
      btn.appendChild(svgKrzyzyk());
      chip.appendChild(span);
      chip.appendChild(btn);
      if (dodajWrap.parentNode === lista) {
        lista.insertBefore(chip, dodajWrap);
      } else {
        lista.appendChild(chip);
      }
    }

    function zatwierdz() {
      var v = (input.value || "").trim();
      if (v) {
        if (!znajdzChip(v)) {
          utworzChip(v);
        }
        input.value = "";
        synchronizuj(true);
      }
    }

    lista.addEventListener("click", function (e) {
      var del = e.target.closest ? e.target.closest("[data-ust-usun]") : null;
      if (del) {
        var chip = del.closest("[data-ust-chip]");
        if (chip && chip.parentNode === lista) {
          lista.removeChild(chip);
          synchronizuj(true);
        }
      }
    });

    dodajBtn.addEventListener("click", function () {
      if (input.hidden) {
        input.hidden = false;
        input.focus();
      } else if ((input.value || "").trim()) {
        zatwierdz();
        input.focus();
      } else {
        input.focus();
      }
    });

    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        zatwierdz();
      } else if (e.key === "Escape") {
        input.value = "";
        if (!stalePole) {
          input.hidden = true;
        }
      }
    });

    input.addEventListener("blur", function () {
      zatwierdz();
      if (!input.value && !stalePole) {
        input.hidden = true;
      }
    });
  }

  function formatStawki(v) {
    if (isNaN(v) || v <= 0) {
      return "bez progu";
    }
    if (v % 1000 === 0) {
      return v / 1000 + " tys. zł";
    }
    return String(v).replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " zł";
  }

  function podlaczSuwak(sekcja) {
    var suwak = sekcja.querySelector("[data-ust-suwak]");
    var ukryte = sekcja.querySelector("[data-ust-stawka-val]");
    var out = sekcja.querySelector("[data-ust-stawka-out]");
    if (!suwak || !ukryte || !out) {
      return;
    }
    function aktualizuj() {
      var v = parseInt(suwak.value, 10) || 0;
      ukryte.value = String(v);
      out.textContent = formatStawki(v);
    }
    suwak.addEventListener("input", aktualizuj);
    suwak.addEventListener("change", aktualizuj);
  }

  function podlaczStepper(box) {
    var pole = box.querySelector('input[type="number"]');
    if (!pole) {
      return;
    }
    var timer = 0;
    box.addEventListener("click", function (e) {
      var btn = e.target.closest ? e.target.closest("[data-ust-krok]") : null;
      if (!btn) {
        return;
      }
      var krok = parseInt(btn.getAttribute("data-ust-krok"), 10) || 0;
      var obecna = parseInt(pole.value, 10);
      if (isNaN(obecna)) {
        obecna = pole.min !== "" ? parseInt(pole.min, 10) || 0 : 0;
      }
      var nowa = obecna + krok;
      if (pole.min !== "" && nowa < parseInt(pole.min, 10)) {
        nowa = parseInt(pole.min, 10);
      }
      if (pole.max !== "" && nowa > parseInt(pole.max, 10)) {
        nowa = parseInt(pole.max, 10);
      }
      pole.value = String(nowa);
      clearTimeout(timer);
      timer = setTimeout(function () {
        wywolajZmiane(pole);
      }, 220);
    });
  }

  function podlaczRytm(box) {
    var pole = box.querySelector('input[name="harmonogram.co"]') || box.querySelector('input[type="number"]');
    var przyciski = box.querySelectorAll("[data-ust-rytm-co]");
    var jednostki = box.querySelectorAll('input[name="harmonogram.jednostka"]');
    if (!pole) {
      return;
    }
    function obecnaJednostka() {
      for (var i = 0; i < jednostki.length; i++) {
        if (jednostki[i].checked) {
          return jednostki[i].value;
        }
      }
      return "minut";
    }
    function ustawZakres(jedn) {
      pole.min = jedn === "godzin" ? "1" : "15";
      pole.max = jedn === "godzin" ? "24" : "1440";
    }
    function oznacz() {
      var v = parseInt(pole.value, 10);
      var jedn = obecnaJednostka();
      var efMin = isNaN(v) ? -1 : jedn === "godzin" ? v * 60 : v;
      for (var j = 0; j < przyciski.length; j++) {
        var pCo = parseInt(przyciski[j].getAttribute("data-ust-rytm-co"), 10);
        var pJedn = przyciski[j].getAttribute("data-ust-rytm-jedn") || "minut";
        var pMin = pJedn === "godzin" ? pCo * 60 : pCo;
        var aktywny = efMin === pMin;
        przyciski[j].classList.toggle("btn-primary", aktywny);
        przyciski[j].classList.toggle("active", aktywny);
        przyciski[j].setAttribute("aria-pressed", aktywny ? "true" : "false");
      }
    }
    box.addEventListener("click", function (e) {
      var btn = e.target.closest ? e.target.closest("[data-ust-rytm-co]") : null;
      if (!btn) {
        return;
      }
      var pCo = btn.getAttribute("data-ust-rytm-co");
      var pJedn = btn.getAttribute("data-ust-rytm-jedn") || "minut";
      ustawZakres(pJedn);
      pole.value = pCo;
      for (var i = 0; i < jednostki.length; i++) {
        jednostki[i].checked = jednostki[i].value === pJedn;
      }
      oznacz();
      wywolajZmiane(pole);
    });
    for (var i = 0; i < jednostki.length; i++) {
      jednostki[i].addEventListener("change", function () {
        var jedn = obecnaJednostka();
        var v = parseInt(pole.value, 10);
        ustawZakres(jedn);
        if (!isNaN(v)) {
          if (jedn === "godzin" && v > 24) {
            pole.value = String(Math.max(1, Math.min(24, Math.round(v / 60))));
          } else if (jedn === "minut" && v < 15) {
            pole.value = String(Math.max(15, Math.min(1440, v * 60)));
          }
        }
        oznacz();
      });
    }
    pole.addEventListener("input", oznacz);
    pole.addEventListener("change", oznacz);
  }

  function podlaczPowiadomSwitch(wrap) {
    var sw = wrap.querySelector("[data-ust-cel]");
    if (!sw) {
      return;
    }
    var cel = document.getElementById(sw.getAttribute("data-ust-cel"));
    if (!cel) {
      return;
    }
    sw.addEventListener("change", function () {
      if (!sw.checked) {
        if ((cel.value || "").trim()) {
          cel.setAttribute("data-ust-prev", cel.value);
        }
        cel.value = "";
        wywolajZmiane(cel);
      } else {
        var prev = cel.getAttribute("data-ust-prev") || "";
        if (prev && !(cel.value || "").trim()) {
          cel.value = prev;
        }
        if ((cel.value || "").trim()) {
          wywolajZmiane(cel);
        } else {
          // Pusty adres nie jest zapisany: przełącznik wraca do stanu wyłączonego, a kursor idzie do pola adresu.
          sw.checked = sw.getAttribute("data-ust-zapisane") === "1";
          var baner = banerUstawien(cel.form);
          if (baner) {
            baner.innerHTML = "";
          }
          wyczyscKomunikaty(cel.form);
          var det = cel.closest ? cel.closest("details") : null;
          if (det) {
            det.open = true;
          }
          cel.focus();
          var kontener = cel.closest("[data-pole]");
          if (kontener) {
            var blad = document.createElement("p");
            blad.className = "ust-blad";
            blad.setAttribute("role", "alert");
            blad.textContent = "Uzupełnij to pole, aby włączyć powiadomienie.";
            pokazKomunikat(blad, kontener, false);
          }
        }
      }
    });
  }

  function zapamietajPrzelaczniki(zakres) {
    var sws = (zakres || document).querySelectorAll('form[data-ust-auto="1"] input[type="checkbox"][role="switch"]');
    for (var i = 0; i < sws.length; i++) {
      if (!sws[i].hasAttribute("data-ust-zapisane")) {
        sws[i].setAttribute("data-ust-zapisane", sws[i].checked ? "1" : "0");
      }
    }
  }

  function synchronizujPrzelacznikiPoZapisie(form, poleAuto, zapisane) {
    if (!form) {
      return;
    }
    var sws = form.querySelectorAll('input[type="checkbox"][role="switch"]');
    for (var i = 0; i < sws.length; i++) {
      var sw = sws[i];
      var celId = sw.getAttribute("data-ust-cel");
      var cel = celId ? document.getElementById(celId) : null;
      var nazwa = sw.name || (cel ? cel.name : "");
      if (poleAuto && nazwa && nazwa !== poleAuto) {
        continue;
      }
      if (zapisane) {
        if (!zapisane.has(nazwa)) {
          continue;
        }
        var wyslana = zapisane.getAll(nazwa).pop();
        var wlaczony = cel ? Boolean(wyslana.trim()) : wyslana === "1";
        if (cel && cel.value === wyslana) {
          sw.checked = wlaczony;
        }
        sw.setAttribute("data-ust-zapisane", wlaczony ? "1" : "0");
      } else {
        sw.checked = sw.getAttribute("data-ust-zapisane") === "1";
      }
    }
  }

  function zapiszAdresWybranejSekcji(link) {
    var adres = new URL(link.href);
    var parametry = new URLSearchParams(window.location.search);
    if (adres.pathname === window.location.pathname && !parametry.has("widok") && window.history.replaceState) {
      adres.hash = window.location.hash;
      window.history.replaceState({ cv: 1 }, "", adres);
    }
  }

  function podlaczFiltryZrodla(sekcja) {
    var linki = sekcja.querySelectorAll("[data-ust-filtr-zrodlo]");
    var panele = sekcja.querySelectorAll("[data-ust-filtr-panel]");
    var ukryteZr = sekcja.querySelector("[data-ust-zrodlo-input]");
    if (!linki.length || !panele.length) {
      return;
    }

    function znajdzPanel(kod) {
      for (var i = 0; i < panele.length; i++) {
        if (panele[i].getAttribute("data-ust-filtr-panel") === kod) {
          return panele[i];
        }
      }
      return null;
    }

    function odswiezPodgladWspolny(panel) {
      var wspPanel = znajdzPanel("wspolne");
      if (!wspPanel) {
        return;
      }
      var podglady = panel.querySelectorAll("[data-ust-wsp-podglad]");
      for (var i = 0; i < podglady.length; i++) {
        var klucz = podglady[i].getAttribute("data-ust-wsp-podglad");
        var src = wspPanel.querySelector('[name="filtry.' + klucz + '"]');
        if (!src) {
          continue;
        }
        var linie = (src.value || "").split(/\r?\n/);
        podglady[i].innerHTML = "";
        var ile = 0;
        for (var j = 0; j < linie.length; j++) {
          var s = linie[j].trim();
          if (!s) {
            continue;
          }
          var sp = document.createElement("span");
          sp.className = "ust-chip ust-chip-wsp";
          sp.textContent = s;
          podglady[i].appendChild(sp);
          ile += 1;
        }
        if (ile === 0) {
          var pusty = document.createElement("span");
          pusty.className = "ust-filtr-pusto";
          pusty.textContent = "Brak słów (pusta lista)";
          podglady[i].appendChild(pusty);
        }
      }
      var liczby = panel.querySelectorAll("[data-ust-wsp-liczba]");
      for (var k = 0; k < liczby.length; k++) {
        var klL = liczby[k].getAttribute("data-ust-wsp-liczba");
        var srcL = wspPanel.querySelector('[name="filtry.' + klL + '"]');
        if (srcL) {
          liczby[k].textContent = (srcL.value || "").trim();
        }
      }
    }

    sekcja.addEventListener("click", function (e) {
      var link = e.target && e.target.closest ? e.target.closest("[data-ust-filtr-zrodlo]") : null;
      if (!link || !sekcja.contains(link)) {
        return;
      }
      var kod = link.getAttribute("data-ust-filtr-zrodlo") || "";
      var docelowy = znajdzPanel(kod);
      if (!docelowy) {
        return;
      }
      e.preventDefault();
      for (var i = 0; i < panele.length; i++) {
        panele[i].hidden = panele[i] !== docelowy;
      }
      for (var j = 0; j < linki.length; j++) {
        var akt = linki[j] === link;
        linki[j].classList.toggle("active", akt);
        linki[j].setAttribute("aria-pressed", akt ? "true" : "false");
      }
      if (ukryteZr) {
        ukryteZr.value = kod === "wspolne" ? "" : kod;
      }
      odswiezPodgladWspolny(docelowy);
      zapiszAdresWybranejSekcji(link);
    });
  }

  function podlaczOdsiewSekcje(sekcja) {
    var linki = sekcja.querySelectorAll("[data-ust-odsiew-sekcja]");
    var grupy = sekcja.querySelectorAll("[data-ust-odsiew-grupa]");
    var ukryte = sekcja.querySelector("[data-ust-sekcja-input]");
    if (!linki.length || !grupy.length) {
      return;
    }
    sekcja.addEventListener("click", function (e) {
      var link = e.target && e.target.closest ? e.target.closest("[data-ust-odsiew-sekcja]") : null;
      if (!link || !sekcja.contains(link)) {
        return;
      }
      e.preventDefault();
      var kod = link.getAttribute("data-ust-odsiew-sekcja") || "wszystkie";
      for (var i = 0; i < grupy.length; i++) {
        var gKod = grupy[i].getAttribute("data-ust-odsiew-grupa");
        grupy[i].hidden = kod !== "wszystkie" && gKod !== kod;
      }
      for (var j = 0; j < linki.length; j++) {
        var akt = linki[j] === link;
        linki[j].classList.toggle("active", akt);
        linki[j].setAttribute("aria-pressed", akt ? "true" : "false");
      }
      if (ukryte) {
        ukryte.value = kod === "wszystkie" ? "" : kod;
      }
      zapiszAdresWybranejSekcji(link);
    });
  }

  function podlaczSzukajMenu(nav) {
    var pole = nav.querySelector("[data-ust-szukaj-pole]");
    var wyczysc = nav.querySelector("[data-ust-szukaj-wyczysc]");
    var pusto = nav.querySelector("[data-ust-szukaj-pusto]");
    var grupy = nav.querySelectorAll("[data-ust-grupa-nav]");
    var lblMain = nav.querySelector("[data-ust-label-main]");
    var divTech = nav.querySelector("[data-ust-divider-tech]");
    var lblTech = nav.querySelector("[data-ust-label-tech]");

    function filtruj() {
      if (!pole) {
        return;
      }
      var q = (pole.value || "").trim().toLowerCase();
      if (wyczysc) {
        wyczysc.hidden = !q;
      }
      var widMain = 0;
      var widTech = 0;
      for (var i = 0; i < grupy.length; i++) {
        var g = grupy[i];
        var tekst = g.getAttribute("data-ust-szukaj-tekst") || "";
        var pasuje = !q || tekst.indexOf(q) !== -1;
        g.hidden = !pasuje;
        if (pasuje) {
          if (g.getAttribute("data-ust-strefa") === "readonly") {
            widTech += 1;
          } else {
            widMain += 1;
          }
        }
      }
      if (lblMain) {
        lblMain.hidden = widMain === 0;
      }
      if (divTech) {
        divTech.hidden = !(widMain > 0 && widTech > 0);
      }
      if (lblTech) {
        lblTech.hidden = widTech === 0;
      }
      if (pusto) {
        pusto.hidden = widMain + widTech > 0;
      }
    }

    if (pole) {
      pole.addEventListener("input", filtruj);
    }
    if (wyczysc) {
      wyczysc.addEventListener("click", function () {
        if (pole) {
          pole.value = "";
          filtruj();
          pole.focus();
        }
      });
    }
    nav.addEventListener("click", function (e) {
      var skok = e.target && e.target.closest ? e.target.closest("[data-ust-skok]") : null;
      if (!skok || !nav.contains(skok)) {
        return;
      }
      var cel = document.getElementById(skok.getAttribute("data-ust-skok"));
      if (cel) {
        e.preventDefault();
        cel.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  }

  function utrwalStanFormularza(form) {
    if (!form || !form.elements) {
      return;
    }
    for (var i = 0; i < form.elements.length; i++) {
      var el = form.elements[i];
      if (el.type === "checkbox" || el.type === "radio") {
        el.defaultChecked = el.checked;
      } else if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
        el.defaultValue = el.value;
      }
    }
  }

  function banerUstawien(form) {
    var blok = form && form.closest(".ust-blok-zakladki");
    return blok ? blok.querySelector("[data-ust-baner]") : document.getElementById("ust-baner");
  }

  function pasekFormularza(form) {
    var przycisk = form.elements.namedItem("zapisz");
    if (przycisk && !przycisk.tagName) {
      przycisk = Array.from(przycisk).find(function (el) {
        return el.classList.contains("ust-zapisz");
      });
    }
    return przycisk ? przycisk.closest("[data-ust-savebar]") : null;
  }

  function odswiezNazweDostawcy(form) {
    var nazwa = form.querySelector("[data-ust-ai-nazwa]");
    var tytul = form.querySelector(".choice-card:has([name='model.dostawca']:checked) .choice-title > span");
    if (nazwa && tytul) {
      nazwa.textContent = tytul.textContent;
    }
  }

  function podlaczKluczAI(akcje) {
    var pole = akcje.querySelector(".sekret input");
    var pokaz = akcje.querySelector("[data-ust-klucz-pokaz]");
    pokaz.addEventListener("click", function () {
      var jawny = pole.type === "password";
      pole.type = jawny ? "text" : "password";
      pokaz.textContent = jawny ? "Ukryj" : "Pokaż";
    });
    akcje.querySelector("[data-ust-klucz-wyczysc]").addEventListener("click", function () {
      pole.value = "";
      pole.dispatchEvent(new Event("input", { bubbles: true }));
      pole.focus();
    });
  }

  function ustawStanSavebara(form, stan, tekst) {
    if (!form) {
      return;
    }
    var bar = pasekFormularza(form);
    if (!bar) {
      return;
    }
    var dot = bar.querySelector("[data-ust-savebar-dot]");
    var tytul = bar.querySelector("[data-ust-savebar-title]");
    var odrzuc = bar.querySelector("[data-ust-odrzuc]");
    bar.querySelector(".ust-zapisz").disabled = stan === "ok";
    bar.classList.remove("has-errors");
    if (dot) {
      dot.className = "status-dot-sm";
    }
    if (stan === "error") {
      bar.classList.add("has-errors");
      if (dot) {
        dot.classList.add("red");
      }
      if (tytul) {
        tytul.textContent = tekst || "Popraw zaznaczone pola, zanim zapiszesz";
      }
      if (odrzuc) {
        odrzuc.disabled = false;
      }
    } else {
      if (tytul) {
        tytul.textContent = tekst || "Wszystkie ustawienia są zapisane";
      }
      if (odrzuc) {
        odrzuc.disabled = true;
      }
    }
  }

  function podlaczSavebar(form) {
    var bar = pasekFormularza(form);
    var odrzuc = bar ? bar.querySelector("[data-ust-odrzuc]") : null;
    if (bar && !bar.classList.contains("has-errors")) {
      ustawStanSavebara(form, "ok");
    }
    if (odrzuc) {
      odrzuc.addEventListener("mousedown", function (e) {
        if (!odrzuc.disabled) {
          // Zatrzymaj utratę fokusu z pola tekstowego przed resetem, żeby nie uruchomiła autozapisu na blur.
          e.preventDefault();
        }
      });
    }
    form.addEventListener("input", function (e) {
      var t = e.target;
      if (!t || (t.form && t.form !== form) || (t.hasAttribute && t.hasAttribute("data-ust-nowy"))) {
        return;
      }
      if (odrzuc) {
        odrzuc.disabled = false;
        bar.querySelector(".ust-zapisz").disabled = false;
        bar.querySelector("[data-ust-savebar-title]").textContent = "Masz niezapisane zmiany";
      }
    });
    form.addEventListener("reset", function () {
      wyczyscKomunikaty(form);
      ustawStanSavebara(form, "ok", "Przywrócono ostatni zapisany stan");
      setTimeout(function () { odswiezNazweDostawcy(form); }, 0);
    });
  }

  function forma(n, formy) {
    var r10 = n % 10;
    var r100 = n % 100;
    if (n === 1) {
      return formy[0];
    }
    if (r10 >= 2 && r10 <= 4 && (r100 < 12 || r100 > 14)) {
      return formy[1];
    }
    return formy[2];
  }

  function licz(f) {
    var n = f.querySelectorAll('input[type="checkbox"]:checked').length;
    var ile = f.querySelectorAll("[data-ile]");
    for (var j = 0; j < ile.length; j++) {
      ile[j].textContent = String(n);
    }
    var formy = f.querySelectorAll("[data-forma]");
    for (var k = 0; k < formy.length; k++) {
      formy[k].textContent = forma(n, formy[k].getAttribute("data-forma").split("|"));
    }
  }

  function inicjuj(korzen) {
    var zakres = korzen || document;
    var elementy = zakres.querySelectorAll("[data-odswiez]");
    for (var i = 0; i < elementy.length; i++) {
      uruchomOdswiezanie(elementy[i]);
    }
    if (zakres.hasAttribute && zakres.hasAttribute("data-odswiez")) {
      uruchomOdswiezanie(zakres);
    }

    var kontrolki = zakres.querySelectorAll("[data-ust-js]");
    if (kontrolki.length > 0 || (zakres.hasAttribute && zakres.hasAttribute("data-ust-js"))) {
      document.documentElement.classList.add("ust-js");
    }
    var listaKontrolek = [];
    if (zakres.hasAttribute && zakres.hasAttribute("data-ust-js")) {
      listaKontrolek.push(zakres);
    }
    for (var k = 0; k < kontrolki.length; k++) {
      listaKontrolek.push(kontrolki[k]);
    }
    for (var c = 0; c < listaKontrolek.length; c++) {
      var el = listaKontrolek[c];
      if (el.getAttribute("data-ust-init") === "1") {
        continue;
      }
      el.setAttribute("data-ust-init", "1");
      var typ = el.getAttribute("data-ust-js");
      if (typ === "chipy") {
        podlaczChipy(el);
      } else if (typ === "suwak") {
        podlaczSuwak(el);
      } else if (typ === "stepper") {
        podlaczStepper(el);
      } else if (typ === "rytm") {
        podlaczRytm(el);
      } else if (typ === "powiadom-sw") {
        podlaczPowiadomSwitch(el);
      } else if (typ === "filtry-zrodla") {
        podlaczFiltryZrodla(el);
      } else if (typ === "odsiew-sekcje") {
        podlaczOdsiewSekcje(el);
      } else if (typ === "szukaj-menu") {
        podlaczSzukajMenu(el);
      } else if (typ === "klucz-ai") {
        podlaczKluczAI(el);
      } else if (typ === "savebar") {
        podlaczSavebar(el);
      }
    }
    zapamietajPrzelaczniki(zakres);

    var liczniki = zakres.querySelectorAll("form[data-licznik]");
    for (var m = 0; m < liczniki.length; m++) {
      (function (f) {
        if (f.getAttribute("data-licznik-init") === "1") {
          return;
        }
        f.setAttribute("data-licznik-init", "1");
        f.addEventListener("change", function () {
          licz(f);
        });
        licz(f);
      })(liczniki[m]);
    }

    var rozFormy = zakres.querySelectorAll("form[data-roz-form]");
    for (var r = 0; r < rozFormy.length; r++) {
      podlaczRozstrzygniecia(rozFormy[r]);
    }

    var linkFormy = zakres.querySelectorAll("form[data-link-form]");
    for (var lf = 0; lf < linkFormy.length; lf++) {
      podlaczWyborLinku(linkFormy[lf]);
    }
    otworzModalZHasha();

    var ocenaPola = zakres.querySelectorAll("[data-roz-tak-pole]");
    for (var o = 0; o < ocenaPola.length; o++) {
      (function (pole) {
        if (pole.getAttribute("data-roz-tak-init") === "1") {
          return;
        }
        pole.setAttribute("data-roz-tak-init", "1");
        pole.addEventListener("input", function () {
          var f = pole.closest ? pole.closest("form") : null;
          var radio = f ? f.querySelector('input[type="radio"][value="tak"]') : null;
          if (radio && !radio.disabled && (pole.value || "").trim()) {
            radio.checked = true;
          }
        });
      })(ocenaPola[o]);
    }
  }

  function podlaczRozstrzygniecia(form) {
    if (form.getAttribute("data-roz-init") === "1") {
      return;
    }
    form.setAttribute("data-roz-init", "1");
    var przycisk = form.querySelector("[data-roz-zapisz]");
    var postep = form.querySelector("[data-roz-postep]");
    if (!przycisk) {
      return;
    }
    var wylaczonyNaSucho = !!form.querySelector('input[type="radio"][disabled]');
    var czesciowy = form.getAttribute("data-roz-czesciowy") === "1";

    function sprawdz() {
      var pozycje = form.querySelectorAll("[data-roz-item]");
      var gotowe = 0;
      for (var i = 0; i < pozycje.length; i++) {
        var poz = pozycje[i];
        var podobne = poz.querySelectorAll("[data-roz-podobny]");
        if (podobne.length) {
          if (Array.from(podobne).every(function (wpis) { return wpis.querySelector('input[type="radio"]:checked'); })) {
            gotowe += 1;
          }
          continue;
        }
        var wybrane = poz.querySelector('input[type="radio"]:checked');
        if (!wybrane) {
          continue;
        }
        if (wybrane.getAttribute("data-wymaga-wlasne") === "1" || wybrane.value === "wlasne") {
          var pole = poz.querySelector("[data-roz-wlasne]");
          if (pole && (pole.value || "").trim()) {
            gotowe += 1;
          }
        } else if (wybrane.getAttribute("data-wymaga-powodu") === "1") {
          var pow = poz.querySelector('input[type="radio"][data-roz-powod]:checked');
          if (pow) {
            gotowe += 1;
          }
        } else {
          gotowe += 1;
        }
      }
      var wszystkie = pozycje.length;
      przycisk.disabled = wylaczonyNaSucho || wszystkie === 0 || (czesciowy ? gotowe < 1 : gotowe < wszystkie);
      if (postep) {
        if (czesciowy) {
          postep.textContent =
            gotowe >= 1
              ? "Wybrano " + gotowe + " z " + wszystkie + " — możesz zapisać."
              : "Wybierz odpowiedź przynajmniej przy jednym pytaniu.";
        } else {
          postep.textContent =
            gotowe >= wszystkie
              ? "Wszystkie pozycje wybrane — możesz zapisać i dokończyć."
              : "Wybrano " + gotowe + " z " + wszystkie + ".";
        }
      }
    }

    form.addEventListener("input", function (e) {
      var t = e.target;
      if (t && t.hasAttribute && t.hasAttribute("data-roz-wlasne")) {
        var rid = t.getAttribute("data-roz-wlasne");
        var dz = t.getAttribute("data-roz-wlasne-dzialanie") || "wlasne";
        var juzWybraneWlasne = form.querySelector('input[type="radio"][name="odp_' + rid + '"][data-wymaga-wlasne="1"]:checked');
        var radio = form.querySelector('input[type="radio"][name="odp_' + rid + '"][value="' + dz + '"]');
        if (!juzWybraneWlasne && radio && !radio.disabled && (t.value || "").trim()) {
          radio.checked = true;
        }
      }
      if (t && t.hasAttribute && t.hasAttribute("data-roz-tak")) {
        var ridTak = t.getAttribute("data-roz-tak");
        var radioTak = form.querySelector('input[type="radio"][name="odp_' + ridTak + '"][value="tak"]');
        if (radioTak && !radioTak.disabled && (t.value || "").trim()) {
          radioTak.checked = true;
        }
      }
      sprawdz();
    });
    form.addEventListener("change", function (e) {
      var t = e.target;
      if (t && t.hasAttribute && t.hasAttribute("data-roz-powod")) {
        var rid = t.getAttribute("data-roz-powod");
        var radio = form.querySelector('input[type="radio"][name="odp_' + rid + '"][value="odrzuc"]');
        if (radio && !radio.disabled) {
          radio.checked = true;
        }
      }
      sprawdz();
    });
    sprawdz();
  }

  function wyczyscKomunikaty(kontener) {
    if (!kontener) {
      return;
    }
    var stare = kontener.querySelectorAll("[data-cv-js-msg]");
    for (var i = 0; i < stare.length; i++) {
      if (stare[i].parentNode) {
        stare[i].parentNode.removeChild(stare[i]);
      }
    }
  }

  function otworzSzczegoly(el) {
    var cur = el;
    while (cur && cur !== document.body) {
      if (cur.tagName === "DETAILS") {
        cur.open = true;
      }
      cur = cur.parentNode;
    }
  }

  function znajdzKontenerPola(zakres, nazwa) {
    if (!nazwa) {
      return null;
    }
    var wszystkie = (zakres || document).querySelectorAll("[data-pole]");
    for (var i = 0; i < wszystkie.length; i++) {
      if (wszystkie[i].getAttribute("data-pole") === nazwa) {
        return wszystkie[i];
      }
    }
    return null;
  }

  function pokazKomunikat(wezel, cel, znikaj) {
    if (!cel) {
      return;
    }
    wezel.setAttribute("data-cv-js-msg", "1");
    if (cel.tagName === "BUTTON" || cel.tagName === "INPUT" || cel.tagName === "A") {
      var rodzic = cel.parentNode;
      wyczyscKomunikaty(rodzic);
      rodzic.insertBefore(wezel, cel.nextSibling);
    } else {
      wyczyscKomunikaty(cel);
      cel.appendChild(wezel);
    }
    if (znikaj) {
      setTimeout(function () {
        if (wezel.parentNode) {
          wezel.parentNode.removeChild(wezel);
        }
      }, 2600);
    }
  }

  function podlaczWyborLinku(form) {
    if (form.getAttribute("data-link-init") === "1") {
      return;
    }
    form.setAttribute("data-link-init", "1");
    var inny = form.querySelector("[data-link-inny]");
    var pole = form.querySelector(".link-wlasny");
    if (!inny || !pole) {
      return;
    }
    function synchronizuj(fokus) {
      var jestInny = Boolean(inny.checked);
      pole.required = jestInny;
      if (fokus && jestInny && !pole.disabled) {
        pole.focus();
      }
    }
    form.addEventListener("change", function (e) {
      synchronizuj(e.target === inny);
    });
    synchronizuj(false);
  }

  function otworzModalZHasha() {
    if (window.location.hash !== "#wybierz-link") {
      return;
    }
    var modal = document.getElementById("wybierz-link");
    if (modal && !modal.classList.contains("show")) {
      otworzModal(modal);
    }
  }

  var otwartyModal = null;
  var modalWyzwalacz = null;

  function zamknijModal(modal, przywrocFokus) {
    var cel = modal || otwartyModal;
    if (cel) {
      cel.classList.remove("show");
      cel.hidden = true;
      if (cel === otwartyModal) {
        otwartyModal = null;
      }
      if (cel.id === "wybierz-link" && window.location.hash === "#wybierz-link" && window.history && window.history.replaceState) {
        window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
      }
    }
    if (!document.querySelector(".cv-modal.show")) {
      document.body.classList.remove("modal-open");
    }
    if (przywrocFokus && modalWyzwalacz && document.contains(modalWyzwalacz)) {
      modalWyzwalacz.focus();
    }
    modalWyzwalacz = null;
  }

  function otworzModal(modal, wyzwalacz) {
    if (!modal) {
      return;
    }
    if (otwartyModal && otwartyModal !== modal) {
      zamknijModal(otwartyModal, false);
    }
    wyczyscKomunikaty(modal);
    otwartyModal = modal;
    modalWyzwalacz = wyzwalacz || null;
    modal.hidden = false;
    modal.classList.add("show");
    document.body.classList.add("modal-open");
    var pierwszy = modal.querySelector('[data-link-inny]:checked')
      ? modal.querySelector(".link-wlasny:not([disabled])")
      : modal.querySelector('.cv-odrzuc-kafelek:not([disabled]), input[type="radio"]:checked:not([disabled]), input:not([disabled]), .btn-close');
    if (pierwszy) {
      pierwszy.focus();
    }
  }

  var HASH_PODGLADU_DZIS = "#cv-dzis-podglad";

  function pokazMobilnyPodgladDzis() {
    var podglad = document.getElementById("cv-dzis-podglad");
    if (podglad) {
      podglad.toggleAttribute("data-dzis-otwarty", location.hash === HASH_PODGLADU_DZIS);
    }
  }

  function zastosujFragment(html, opcje) {
    wersjaPanelu++;
    var tpl = document.createElement("template");
    tpl.innerHTML = html;
    var root = tpl.content;
    var form = opcje && opcje.form;
    var kotwica = opcje && opcje.kotwica;

    // 1. Podmiana fragmentów po id (`data-podmien`)
    var doPodmiany = root.querySelectorAll("[data-podmien]");
    var listaPodmiany = [];
    for (var i = 0; i < doPodmiany.length; i++) {
      listaPodmiany.push(doPodmiany[i]);
    }
    for (var p = 0; p < listaPodmiany.length; p++) {
      var nowy = listaPodmiany[p];
      var id = nowy.getAttribute("data-podmien");
      nowy.removeAttribute("data-podmien");
      if (id === "ust-mt") {
        var noweMt = nowy.querySelectorAll('input[name^="mt."]');
        var konteneryMt = document.querySelectorAll("[data-ust-mt], #ust-mt");
        for (var mi = 0; mi < noweMt.length; mi++) {
          var nazwaMt = noweMt[mi].name;
          var wartMt = noweMt[mi].value;
          for (var ki = 0; ki < konteneryMt.length; ki++) {
            var celMt = konteneryMt[ki].querySelector('input[name="' + nazwaMt + '"]');
            if (celMt) {
              celMt.value = wartMt;
            }
          }
        }
      }
      var stary =
        id === "ust-baner" ? banerUstawien(form) :
        id === "ust-filtry-sekcja" && form
          ? form.querySelector('#ust-filtry-sekcja, [data-ust-sekcja="ust-filtry-sekcja"]')
          : document.getElementById(id);
      if (stary && stary.parentNode) {
        if (stary.hasAttribute("data-ust-baner")) {
          nowy.setAttribute("data-ust-baner", "");
        }
        if (stary.id && stary.id !== id) {
          nowy.id = stary.id;
        }
        if (id === "cv-dzis-potwierdzenia" || id === "cv-dzis-pominiete" || id === "ust-modele-etapy") {
          var otwarte = stary.querySelector("details[open]");
          var szczegoly = nowy.querySelector("details");
          if (otwarte && szczegoly) {
            szczegoly.open = true;
          }
        }
        if (id === "cv-oferty-filters") {
          stary.querySelectorAll('button[aria-expanded="true"]').forEach(function (przycisk) {
            var idPanelu = przycisk.getAttribute("aria-controls");
            var nowyPrzycisk = nowy.querySelector('button[aria-controls="' + idPanelu + '"]');
            if (nowyPrzycisk) {
              pokazFiltrOfert(nowyPrzycisk, nowy.querySelector("#" + idPanelu), true);
            }
          });
        }
        var wymogiPodmiana = window.__cvWymogiUzup ? window.__cvWymogiUzup.przygotujPodmiane(stary, nowy) : null;
        if (!wymogiPodmiana || !wymogiPodmiana.pominZamiane) {
          stary.parentNode.replaceChild(nowy, stary);
          if (wymogiPodmiana && wymogiPodmiana.przywrocFokus) {
            wymogiPodmiana.przywrocFokus();
          }
          inicjuj(nowy);
        }
      }
    }

    // 2. Usuwanie elementów (`data-usun`)
    var doUsuniecia = root.querySelectorAll("[data-usun]");
    for (var u = 0; u < doUsuniecia.length; u++) {
      var celU = document.getElementById(doUsuniecia[u].getAttribute("data-usun"));
      if (celU && celU.parentNode) {
        celU.parentNode.removeChild(celU);
      }
    }

    // 3. Reset formularza, gdy serwer poprosił (np. po dodaniu nowego tematu)
    if (form && root.querySelector("[data-reset-form]")) {
      form.reset();
    }

    // 4. Błędy walidacji przy konkretnych polach (`data-blad-pole`)
    var bledyPol = root.querySelectorAll("[data-blad-pole]");
    var pokazanoPole = false;
    for (var b = 0; b < bledyPol.length; b++) {
      var bl = bledyPol[b];
      var nazwaPola = bl.getAttribute("data-blad-pole");
      var celPola = znajdzKontenerPola(form || document, nazwaPola) || kotwica;
      if (celPola) {
        otworzSzczegoly(celPola);
        pokazKomunikat(bl.cloneNode(true), celPola, false);
        pokazanoPole = true;
      }
    }

    // 5. Krótkie komunikaty inline (`data-komunikat="ok|blad"`)
    var komunikaty = root.querySelectorAll("[data-komunikat]");
    for (var k = 0; k < komunikaty.length; k++) {
      var kom = komunikaty[k];
      var rodzaj = kom.getAttribute("data-komunikat");
      if (rodzaj === "blad" && pokazanoPole && !kom.getAttribute("data-pole")) {
        continue;
      }
      var celK = znajdzKontenerPola(form || document, kom.getAttribute("data-pole")) || kotwica;
      if (celK) {
        pokazKomunikat(kom.cloneNode(true), celK, rodzaj === "ok");
      }
    }

    // 6. Aktualizacja adresu w pasku przeglądarki bez przeładowania
    var nowyAdres = opcje && opcje.nowyAdres;
    if (nowyAdres !== undefined && nowyAdres !== null && nowyAdres !== "" && window.history && window.history.pushState) {
      // Adres poprawiania albo usuwania faktu zawiera numer, który po zapisie już nie istnieje: zastępujemy go adresem tematu,
      // żeby odświeżenie strony (F5) i przycisk „wstecz” nie prowadziły do nieistniejącej strony.
      var zamien = /\/baza\/(popraw|usun)$/.test(window.location.pathname);
      var adresDocelowy = pelnyUrl(nowyAdres);
      if (zamien && window.history.replaceState) {
        window.history.replaceState({ cv: 1 }, "", adresDocelowy);
      } else if (adresDocelowy !== window.location.pathname + window.location.search + window.location.hash) {
        window.history.pushState({ cv: 1 }, "", adresDocelowy);
      }
    }

    pokazMobilnyPodgladDzis();
    if (nowyAdres && nowyAdres.endsWith(HASH_PODGLADU_DZIS)) {
      var podglad = document.getElementById("cv-dzis-podglad");
      if (podglad && window.matchMedia("(max-width:900px)").matches) {
        podglad.querySelector(".cv-dzis-wroc").focus({ preventScroll: true });
      } else if (podglad) {
        var pasek = document.querySelector(".cv-topbar");
        var gora = pasek ? Math.max(0, pasek.getBoundingClientRect().bottom) + 12 : 0;
        var roznica = podglad.getBoundingClientRect().top - gora;
        if (roznica < 0) window.scrollBy({ top: roznica, behavior: "instant" });
      }
    }

    // 7. Sprzątnięcie stanu modala po podmianie fragmentu (np. usunięta oferta na Dziś)
    if (otwartyModal && !document.contains(otwartyModal)) {
      otwartyModal = null;
      modalWyzwalacz = null;
    }
    if (!document.querySelector(".cv-modal.show")) {
      document.body.classList.remove("modal-open");
    }
    if (window.__cvWymogiUzup) {
      window.__cvWymogiUzup.sprzatnijJesliBrak();
    }
  }

  var AKCJE_ZACZYNAM = {
    napisz: true,
    mimo: true,
    aktualizuj: true,
    wznow: true,
    pisz_mimo_to: true,
    pisz_po_odrzuceniu: true,
    pisz_z_linkiem: true,
    popraw_cv_fakty: true,
  };

  function oznaczZaczynam(form, submitter) {
    var btn = submitter || form.querySelector('button[type="submit"], button:not([type])');
    if (!btn || (btn.tagName !== "BUTTON" && btn.tagName !== "A")) {
      return null;
    }
    var etykieta = btn.getAttribute("data-zaczynam") || btn.getAttribute("data-czekam");
    if (!etykieta) {
      var akcjaEl = form.querySelector('input[name="akcja"]');
      if (akcjaEl && AKCJE_ZACZYNAM[akcjaEl.value]) {
        etykieta = "Zaczynam…";
      }
    }
    if (!etykieta) {
      return null;
    }
    var stan = {
      btn: btn,
      html: btn.innerHTML,
      disabled: btn.disabled,
      ariaLabel: btn.getAttribute("aria-label"),
      title: btn.getAttribute("title"),
    };
    btn.disabled = true;
    btn.setAttribute("aria-busy", "true");
    var spin = '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>';
    if (btn.classList && btn.classList.contains("btn-icon")) {
      btn.innerHTML = spin;
      btn.setAttribute("aria-label", etykieta);
      btn.setAttribute("title", etykieta);
    } else {
      btn.innerHTML = spin + " " + etykieta;
    }
    return stan;
  }

  function przywrocPrzycisk(stan) {
    if (!stan || !stan.btn) {
      return;
    }
    stan.btn.innerHTML = stan.html;
    stan.btn.disabled = stan.disabled;
    stan.btn.removeAttribute("aria-busy");
    if (stan.ariaLabel === null) {
      stan.btn.removeAttribute("aria-label");
    } else {
      stan.btn.setAttribute("aria-label", stan.ariaLabel);
    }
    if (stan.title === null) {
      stan.btn.removeAttribute("title");
    } else {
      stan.btn.setAttribute("title", stan.title);
    }
  }

  function wyslijPost(form, submitter, poleAuto, kotwica) {
    var action = form.getAttribute("action") || biezacyAdres();
    var dane = new FormData(form);
    if (submitter && submitter.name) {
      dane.append(submitter.name, submitter.value || "");
    }
    var params = new URLSearchParams();
    dane.forEach(function (v, k) {
      params.append(k, String(v));
    });
    var nag = {
      "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
      "X-Fragment": "1",
      "X-Adres": biezacyAdres(),
    };
    if (poleAuto) {
      nag["X-Pole"] = poleAuto;
    }
    var zaczynam = poleAuto ? null : oznaczZaczynam(form, submitter);
    var celZajety =
      submitter ||
      (kotwica && (!kotwica.hasAttribute || !kotwica.hasAttribute("data-modal-blad")) ? kotwica : null) ||
      form;
    if (celZajety && celZajety.classList) {
      celZajety.classList.add("cv-busy");
    }
    if (!poleAuto) {
      wyczyscKomunikaty(form);
    } else {
      form.querySelectorAll('[data-cv-js-msg][data-komunikat="ok"]').forEach(function (msg) {
        msg.remove();
      });
    }
    if (kotwica) {
      wyczyscKomunikaty(kotwica);
    }

    return fetch(action, {
      method: "POST",
      body: params.toString(),
      headers: nag,
      credentials: "same-origin",
      cache: "no-store",
    })
      .then(function (r) {
        var nowyAdres = r.headers.get("X-Adres-Nowy") || "";
        return r.text().then(function (txt) {
          if (celZajety && celZajety.classList) {
            celZajety.classList.remove("cv-busy");
          }
          if (form.getAttribute("data-ust-auto") === "1") {
            synchronizujPrzelacznikiPoZapisie(form, poleAuto, r.ok ? params : null);
            if (r.ok && (!submitter || submitter.name === "zapisz")) {
              utrwalStanFormularza(form);
            }
            if (!submitter || submitter.name === "zapisz") {
              ustawStanSavebara(form, r.ok ? "ok" : "error");
              if (zaczynam && zaczynam.btn.classList.contains("ust-zapisz")) {
                zaczynam.disabled = r.ok;
              }
            }
            var zapisano = new DOMParser().parseFromString(txt, "text/html").querySelector("[data-ust-zapisano]");
            var bar = pasekFormularza(form);
            if (r.ok && bar && zapisano) {
              bar.querySelector("[data-ust-czas]").textContent = zapisano.textContent;
            }
            if (!r.ok) {
              var ban = banerUstawien(form);
              if (ban) {
                ban.innerHTML = "";
              }
            }
          }
          if (r.ok && form.closest) {
            var modal = form.closest(".cv-modal");
            if (modal) {
              zamknijModal(modal, false);
            }
          }
          if (txt && txt.indexOf("<") !== -1) {
            if (!r.ok) {
              przywrocPrzycisk(zaczynam);
            }
            zastosujFragment(txt, {
              form: form,
              kotwica: kotwica || submitter || form,
              nowyAdres: nowyAdres,
            });
            if (zaczynam && document.contains(zaczynam.btn)) {
              przywrocPrzycisk(zaczynam);
            }
          } else if (!r.ok) {
            przywrocPrzycisk(zaczynam);
            var p = document.createElement("p");
            p.className = "cv-inline-blad ust-blad";
            p.setAttribute("role", "alert");
            p.textContent = txt || "Nie udało się zapisać (błąd " + r.status + ").";
            pokazKomunikat(p, kotwica || submitter || form, false);
          } else if (zaczynam && document.contains(zaczynam.btn)) {
            przywrocPrzycisk(zaczynam);
          }
        });
      })
      .catch(function () {
        if (celZajety && celZajety.classList) {
          celZajety.classList.remove("cv-busy");
        }
        if (form.getAttribute("data-ust-auto") === "1") {
          synchronizujPrzelacznikiPoZapisie(form, poleAuto, null);
          var banErr = banerUstawien(form);
          if (banErr) {
            banErr.innerHTML = "";
          }
        }
        przywrocPrzycisk(zaczynam);
        var p = document.createElement("p");
        p.className = "cv-inline-blad ust-blad";
        p.setAttribute("role", "alert");
        p.textContent = "Brak połączenia z serwerem. Spróbuj jeszcze raz.";
        pokazKomunikat(p, kotwica || submitter || form, false);
      });
  }

  // Kolejka autozapisu per formularz ustawień, żeby szybkie klikanie przełączników nigdy nie dawało konfliktu czasu (409).
  var kolejki = new WeakMap();
  function zakolejkujZapis(form, poleAuto, kotwica) {
    var poprzedni = kolejki.get(form) || Promise.resolve();
    var nastepny = poprzedni.then(function () {
      return wyslijPost(form, null, poleAuto, kotwica);
    });
    kolejki.set(form, nastepny);
    return nastepny;
  }

  var timerSzukaniaOfert;
  function adresFormularzaGet(form) {
    var q = new URLSearchParams(new FormData(form)).toString();
    return (form.getAttribute("action") || "") + (q ? "?" + q : "");
  }

  document.addEventListener("input", function (e) {
    if (e.target.id !== "o-szukaj" || e.isComposing) {
      return;
    }
    clearTimeout(timerSzukaniaOfert);
    var pole = e.target;
    timerSzukaniaOfert = setTimeout(function () {
      if (pole.isConnected) {
        pobierzFragmentGet(adresFormularzaGet(pole.form), true, pole);
      }
    }, 320);
  });

  document.addEventListener("keydown", function (e) {
    if (e.key !== "/" || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey ||
        e.target.closest("input, textarea, select, [contenteditable]")) {
      return;
    }
    var pole = document.getElementById("o-szukaj");
    if (pole) {
      e.preventDefault();
      pole.focus();
    }
  });

  function pokazFiltrOfert(przycisk, panel, otwarty) {
    przycisk.setAttribute("aria-expanded", String(otwarty));
    panel.hidden = !otwarty;
    if (przycisk.dataset.tekstRozwin) {
      przycisk.querySelector("span").textContent = otwarty ? przycisk.dataset.tekstZwin : przycisk.dataset.tekstRozwin;
    }
  }

  document.addEventListener("click", function (e) {
    var przycisk = e.target.closest("#cv-oferty-filters button[aria-controls]");
    if (przycisk) {
      var panel = document.getElementById(przycisk.getAttribute("aria-controls"));
      pokazFiltrOfert(przycisk, panel, panel.hidden);
    }
  });

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form || form.tagName !== "FORM" || form.getAttribute("data-bez-fragmentu") === "1") {
      return;
    }
    var metoda = (form.getAttribute("method") || "get").toLowerCase();
    if (metoda === "post") {
      e.preventDefault();
      var submitter = e.submitter || null;
      if (form.getAttribute("data-ust-auto") === "1" && !submitter) {
        zakolejkujZapis(form, "", form);
        return;
      }
      if (form.getAttribute("data-ust-auto") === "1") {
        var pop = kolejki.get(form) || Promise.resolve();
        var nas = pop.then(function () {
          return wyslijPost(form, submitter, "", submitter || form);
        });
        kolejki.set(form, nas);
        return;
      }
      var modal = form.closest ? form.closest(".cv-modal") : null;
      var modalBlad = modal ? modal.querySelector("[data-modal-blad]") : null;
      wyslijPost(form, submitter, "", modalBlad || submitter || form);
      return;
    }
    if (metoda === "get" && (form.classList.contains("cv-dzis-f-search") || form.classList.contains("cv-search-form"))) {
      e.preventDefault();
      clearTimeout(timerSzukaniaOfert);
      if (!trwaGet || form.classList.contains("cv-search-form")) {
        pobierzFragmentGet(adresFormularzaGet(form), true);
      }
    }
  });

  document.addEventListener("change", function (e) {
    var el = e.target;
    if (!el || !el.closest) {
      return;
    }
    var form = el.closest('form[data-ust-auto="1"]');
    if (!form || (el.form && el.form !== form)) {
      return;
    }
    if (el.hasAttribute("data-ust-nowy") || el.hasAttribute("data-ust-cel")) {
      return;
    }
    if (el.name === "model.dostawca") {
      odswiezNazweDostawcy(form);
    }
    var nazwa = el.name || "";
    if (!nazwa && el.hasAttribute("data-ust-suwak")) {
      var sek = el.closest("[data-pole]");
      nazwa = sek ? sek.getAttribute("data-pole") || "" : "";
    }
    if (!nazwa) {
      return;
    }
    // Nowa grupa LinkedIna wymaga jednocześnie nazwy i co najmniej jednej frazy — zapisujemy, gdy oba pola są gotowe.
    if (nazwa === "portale.linkedin.grupy._nowa_nazwa" || nazwa === "portale.linkedin.grupy._nowe_frazy") {
      var pNazwa = form.querySelector('[name="portale.linkedin.grupy._nowa_nazwa"]');
      var pFrazy = form.querySelector('[name="portale.linkedin.grupy._nowe_frazy"]');
      if (!pNazwa || !pFrazy || !pNazwa.value.trim() || !pFrazy.value.trim()) {
        return;
      }
    }
    var kotwica = el.closest("[data-pole]") || znajdzKontenerPola(form, nazwa) || el.parentNode;
    zakolejkujZapis(form, nazwa, kotwica);
  });

  var SELEKTOR_GET = [
    ".cv-dzis-item",
    ".cv-dzis-chip",
    "#cv-dzis-filters a",
    ".cv-dzis-pusto a",
    ".cv-dzis-wiecej a",
    "#cv-oferty-tabs a",
    "#cv-oferty-filters a",
    "#cv-oferty-head a",
    "#wszystkie .table-footer a",
    "#wszystkie .card-footer a",
    "#wszystkie thead a",
    ".wyslane-filtry a",
    ".wyslane-szybkie a",
    ".wyslane-search-clear",
    ".wyslane-pusto-reset",
    ".wyslane-glowa a",
    ".wyslane-strony a",
    ".cv-fakty-przyciski a",
    ".cv-fakty-edycja-bar a.cv-fakty-akcja",
  ].join(",");

  // Jedno odświeżenie listy naraz: adresy filtrów liczy serwer ze stanu widocznego na ekranie, więc klik w trakcie
  // odświeżania zgubiłby poprzednią zmianę. Do końca odpowiedzi kolejne kliknięcia są blokowane, a `body.cv-laduje`
  // pokazuje wskaźnik „Odświeżam listę…” i przygasza filtry.
  var trwaGet = false;
  var numerGet = 0;

  function oznaczLadowanie(trwa) {
    trwaGet = trwa;
    if (document.body) {
      document.body.classList[trwa ? "add" : "remove"]("cv-laduje");
    }
  }

  function pobierzFragmentGet(adres, zapiszHistorie, poleSzukania) {
    var wpisane = poleSzukania && poleSzukania.value;
    var naglowki = { "X-Fragment": "1", "X-Adres": biezacyAdres() };
    if (poleSzukania) {
      naglowki["X-Szukanie-Ofert"] = "1";
    }
    var numer = ++numerGet;
    oznaczLadowanie(true);
    fetch(adres, {
      method: "GET",
      headers: naglowki,
      credentials: "same-origin",
      cache: "no-store",
    })
      .then(function (r) {
        if (r.redirected && r.ok && numer === numerGet) {
          window.location.assign(r.url);
          return null;
        }
        if (!r.ok) {
          return null;
        }
        return r.text();
      })
      .then(function (txt) {
        if (numer !== numerGet) {
          return;
        }
        if (!txt) {
          throw new Error("Brak fragmentu strony");
        }
        if (poleSzukania && poleSzukania.value !== wpisane) {
          return;
        }
        var zachowajFokus = poleSzukania && document.activeElement === poleSzukania;
        var od = zachowajFokus ? poleSzukania.selectionStart : null;
        var doZnaku = zachowajFokus ? poleSzukania.selectionEnd : null;
        zastosujFragment(txt, {
          nowyAdres: zapiszHistorie ? adres : "",
        });
        if (zachowajFokus) {
          var nowePole = document.getElementById("o-szukaj");
          nowePole.value = wpisane;
          nowePole.focus({ preventScroll: true });
          nowePole.setSelectionRange(od, doZnaku);
        }
      })
      .catch(function () {
        if (numer === numerGet && zapiszHistorie && adres.endsWith(HASH_PODGLADU_DZIS)) {
          window.location.assign(adres);
        }
      })
      .then(function () {
        if (numer === numerGet) {
          oznaczLadowanie(false);
        }
      });
  }

  var oczekujacyLink = null;
  window.addEventListener("pageshow", function () {
    przywrocPrzycisk(oczekujacyLink);
    oczekujacyLink = null;
  });

  var menu = document.querySelector(".cv-menu-toggle");
  document.addEventListener("click", function (e) {
    var wMenu = e.target && e.target.closest ? e.target.closest("details[data-wyslane-menu]") : null;
    var otwarteMenu = document.querySelectorAll("details[data-wyslane-menu][open]");
    for (var wm = 0; wm < otwarteMenu.length; wm++) {
      if (otwarteMenu[wm] !== wMenu) {
        otwarteMenu[wm].open = false;
      }
    }
    if (menu && menu.contains(e.target)) {
      menu.setAttribute("aria-expanded", menu.getAttribute("aria-expanded") !== "true");
      return;
    }
    var kontenerMenu = menu && (menu.closest(".cv-rail") || menu.closest(".cv-topbar"));
    if (menu && ((!kontenerMenu || !kontenerMenu.contains(e.target)) || e.target.closest(".cv-nav a"))) {
      menu.setAttribute("aria-expanded", "false");
    }
  });

  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) {
      return;
    }
    var otworz = e.target && e.target.closest ? e.target.closest("[data-modal-otworz]") : null;
    if (otworz) {
      e.preventDefault();
      otworzModal(document.getElementById(otworz.getAttribute("data-modal-otworz")), otworz);
      return;
    }
    var inny = e.target && e.target.closest ? e.target.closest("[data-odrzuc-inny]") : null;
    if (inny) {
      // Kafelek „Inny powód” niczego nie wysyła: otwiera pole własnego powodu i przycisk „Odrzuć”.
      e.preventDefault();
      var okno = inny.closest(".cv-modal");
      if (okno) {
        var pole = okno.querySelector("[data-odrzuc-inny-pole]");
        var wyslij = okno.querySelector("[data-odrzuc-inny-wyslij]");
        if (pole) {
          pole.hidden = false;
        }
        if (wyslij) {
          wyslij.hidden = false;
        }
        var wpis = okno.querySelector('input[name="inny_powod"]');
        if (wpis && !wpis.disabled) {
          wpis.focus();
        }
      }
      return;
    }
    var zamknij = e.target && e.target.closest ? e.target.closest("[data-modal-zamknij]") : null;
    if (zamknij) {
      e.preventDefault();
      zamknijModal(zamknij.closest(".cv-modal"), true);
      return;
    }
    if (otwartyModal && e.target && otwartyModal.contains(e.target) && !(e.target.closest && e.target.closest(".modal-content"))) {
      zamknijModal(otwartyModal, true);
      return;
    }
    var dluzszePrzejscie = e.target && e.target.closest ? e.target.closest("a[data-czekam]") : null;
    if (dluzszePrzejscie && !dluzszePrzejscie.target) {
      if (oczekujacyLink) {
        e.preventDefault();
      } else {
        oczekujacyLink = oznaczZaczynam(null, dluzszePrzejscie);
      }
      return;
    }
    var kopiuj = e.target && e.target.closest ? e.target.closest("button[data-kopiuj-cel]") : null;
    if (kopiuj) {
      e.preventDefault();
      var celId = kopiuj.getAttribute("data-kopiuj-cel");
      var celEl = celId ? document.getElementById(celId) : null;
      var tekstKopiuj = celEl ? (celEl.textContent || "") : "";
      if (tekstKopiuj && navigator.clipboard && navigator.clipboard.writeText) {
        var stara = kopiuj.textContent;
        navigator.clipboard.writeText(tekstKopiuj).then(function () {
          kopiuj.textContent = "Skopiowano";
          window.setTimeout(function () {
            kopiuj.textContent = stara;
          }, 1800);
        });
      }
      return;
    }
    var filtrDzis = e.target && e.target.closest ? e.target.closest("[data-dzis-filtr]") : null;
    if (filtrDzis) {
      e.preventDefault();
      var celFiltr = filtrDzis.getAttribute("data-dzis-filtr") || "all";
      var pasek = document.getElementById("filterPills");
      if (pasek) {
        var przyciski = pasek.querySelectorAll("[data-dzis-filtr]");
        for (var fi = 0; fi < przyciski.length; fi++) {
          var aktywny = przyciski[fi].getAttribute("data-dzis-filtr") === celFiltr;
          przyciski[fi].classList.toggle("active", aktywny);
          if (aktywny) {
            przyciski[fi].setAttribute("aria-current", "true");
          } else {
            przyciski[fi].removeAttribute("aria-current");
          }
        }
      }
      var sekcje = document.querySelectorAll("#cv-dzis section[data-zadania]");
      for (var si = 0; si < sekcje.length; si++) {
        var kl = sekcje[si].getAttribute("data-zadania");
        sekcje[si].hidden = celFiltr !== "all" && kl !== celFiltr;
      }
      var hrefF = filtrDzis.getAttribute("href");
      if (hrefF && window.history && window.history.replaceState) {
        window.history.replaceState(window.history.state, "", pelnyUrl(hrefF));
      }
      return;
    }
    var zwinDzis = e.target && e.target.closest ? e.target.closest("[data-dzis-zwin]") : null;
    if (zwinDzis) {
      e.preventDefault();
      var box = document.getElementById(zwinDzis.getAttribute("data-dzis-zwin") || "");
      if (box) {
        var zwiniety = box.classList.toggle("collapsed");
        zwinDzis.setAttribute("aria-expanded", String(!zwiniety));
        var et = document.getElementById("inProgressToggleLabel");
        if (et) {
          et.textContent = zwiniety ? "Rozwiń ▾" : "Zwiń ▴";
        }
      }
      return;
    }
    var wroc = e.target && e.target.closest ? e.target.closest(".cv-dzis-wroc") : null;
    if (wroc && location.hash === HASH_PODGLADU_DZIS && history.state && history.state.cv) {
      e.preventDefault();
      window.history.back();
      return;
    }
    var link = e.target && e.target.closest ? e.target.closest(SELEKTOR_GET) : null;
    if (!link || link.target === "_blank") {
      return;
    }
    var href = link.getAttribute("href");
    if (!href || href.charAt(0) === "#" || href.indexOf("http://") === 0 || href.indexOf("https://") === 0) {
      return;
    }
    e.preventDefault();
    if (trwaGet) {
      return;
    }
    pobierzFragmentGet(href, true);
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && otwartyModal) {
      e.preventDefault();
      zamknijModal(otwartyModal, true);
    } else if (e.key === "Escape") {
      var otwarteWMenu = document.querySelector("details[data-wyslane-menu][open]");
      if (otwarteWMenu) {
        e.preventDefault();
        otwarteWMenu.open = false;
        var sum = otwarteWMenu.querySelector("summary");
        if (sum) {
          sum.focus();
        }
      } else if (menu && menu.getAttribute("aria-expanded") === "true") {
        menu.setAttribute("aria-expanded", "false");
        menu.focus();
      }
    }
  });

  window.addEventListener("popstate", function () {
    pokazMobilnyPodgladDzis();
    otworzModalZHasha();
    pobierzFragmentGet(biezacyAdres(), false);
  });

  window.addEventListener("hashchange", function () {
    otworzModalZHasha();
  });

  odpytywaniePanelu();
  inicjuj(document);
})();
