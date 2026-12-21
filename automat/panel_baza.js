(() => {
  const rozmiarStrony = 10;
  let panel;
  let strona = 0;

  function odfiltruj({ kotwica = false } = {}) {
    const szukana = panel.querySelector("[data-fact-search]").value.trim().toLocaleLowerCase("pl");
    const aktywny = panel.querySelector("[data-fact-filter].active").dataset.factFilter;
    const wiersze = [...panel.querySelectorAll(".fact-row")];
    const pasujace = wiersze.filter((wiersz) => {
      if (!wiersz.hasAttribute("data-fact-types")) return true; // Formularz edycji lub usuwania.
      return wiersz.dataset.factTypes.split(" ").includes(aktywny)
        && wiersz.dataset.factText.toLocaleLowerCase("pl").includes(szukana);
    });
    const cel = kotwica ? pasujace.findIndex((wiersz) => "#" + wiersz.id === location.hash) : -1;
    if (cel >= 0) strona = Math.floor(cel / rozmiarStrony);
    const stron = Math.max(1, Math.ceil(pasujace.length / rozmiarStrony));
    strona = Math.max(0, Math.min(strona, stron - 1));
    const pasujaceWiersze = new Set(pasujace);
    const widoczneWiersze = new Set(pasujace.slice(strona * rozmiarStrony, (strona + 1) * rozmiarStrony));
    for (const wiersz of wiersze) wiersz.hidden = !widoczneWiersze.has(wiersz);

    const strony = panel.querySelector("[data-fact-pagination]");
    strony.hidden = stron === 1;
    strony.querySelector("[data-fact-page-number]").textContent = `Strona ${strona + 1} z ${stron}`;
    strony.querySelector('[data-fact-page="-1"]').disabled = strona === 0;
    strony.querySelector('[data-fact-page="1"]').disabled = strona === stron - 1;

    for (const grupa of panel.querySelectorAll(".role-group, .flat-facts-box")) {
      const widoczne = grupa.querySelectorAll(".fact-row:not([hidden])").length;
      grupa.hidden = !widoczne;
      const licznik = grupa.querySelector(".role-group-count");
      if (licznik) {
        const ile = [...grupa.querySelectorAll(".fact-row")].filter((wiersz) => pasujaceWiersze.has(wiersz)).length;
        const forma = ile === 1 ? "wpis"
          : [2, 3, 4].includes(ile % 10) && ![12, 13, 14].includes(ile % 100) ? "wpisy" : "wpisów";
        licznik.textContent = ile + " " + forma;
      }
    }
    panel.querySelector("[data-fact-count]").textContent = widoczneWiersze.size;
    const maFiltr = Boolean(szukana) || aktywny !== "all";
    panel.querySelector("[data-fact-empty]").hidden = pasujace.length > 0 || !maFiltr;
    const pustyDzial = panel.querySelector("[data-fact-section-empty]");
    if (pustyDzial) pustyDzial.hidden = maFiltr;
    panel.querySelector("[data-fact-clear-search]").hidden = !szukana;
    panel.querySelector("[data-fact-reset]").hidden = !maFiltr;
    if (cel >= 0) pasujace[cel].scrollIntoView();
  }

  document.addEventListener("input", (event) => {
    if (event.target.matches("[data-fact-search]")) {
      strona = 0;
      odfiltruj();
    }
  });

  function wybierzFiltr(panel, klucz) {
    for (const filtr of panel.querySelectorAll("[data-fact-filter]")) {
      const wybrany = filtr.dataset.factFilter === klucz;
      filtr.classList.toggle("active", wybrany);
      filtr.setAttribute("aria-pressed", String(wybrany));
    }
  }

  function inicjuj() {
    const nowyPanel = document.querySelector(".kb-content:has([data-fact-pagination])");
    if (nowyPanel === panel) return;
    panel = nowyPanel;
    if (!panel) return;
    strona = 0;
    if (new URLSearchParams(location.search).get("filtr") === "numeric") {
      wybierzFiltr(panel, "numeric");
    }
    odfiltruj({ kotwica: true });
  }

  inicjuj();
  new MutationObserver(inicjuj).observe(document.body, { childList: true, subtree: true });
  window.addEventListener("hashchange", () => {
    if (panel && location.hash.startsWith("#fakt-")) odfiltruj({ kotwica: true });
  });

  document.addEventListener("click", (event) => {
    const przycisk = event.target.closest("[data-fact-filter], [data-fact-reset], [data-fact-clear-search], [data-fact-page]");
    if (!przycisk || !panel?.contains(przycisk)) return;
    if (przycisk.hasAttribute("data-fact-page")) {
      strona += Number(przycisk.dataset.factPage);
      odfiltruj();
      const lista = panel.querySelector(".facts-list-wrap");
      lista.tabIndex = -1;
      lista.focus({ preventScroll: true });
      lista.scrollIntoView({ block: "start" });
      return;
    }
    strona = 0;
    if (przycisk.hasAttribute("data-fact-filter")) {
      wybierzFiltr(panel, przycisk.dataset.factFilter);
    } else {
      const pole = panel.querySelector("[data-fact-search]");
      pole.value = "";
      pole.focus();
      if (przycisk.hasAttribute("data-fact-reset")) wybierzFiltr(panel, "all");
    }
    odfiltruj();
  });
})();
