/* Wspólny silnik pływających podpowiedzi po najechaniu i z klawiatury (wzór: ustawienia.html).
 * Działa dla każdego elementu z atrybutem `data-tooltip` (także wstawionego dynamicznie przez fragmenty),
 * opcjonalnie `data-tooltip-pos="top|bottom|right"` oraz `data-tooltip-anchor="<selektor>"`.
 */
(function () {
  "use strict";

  var aktywny = null;
  var poprzedniDescribedBy = null;
  var timerUkryj = null;

  function elementy() {
    var dymek = document.getElementById("floatingTooltip");
    var tekst = document.getElementById("floatingTooltipText");
    var strzalka = document.getElementById("floatingTooltipArrow");
    if (!dymek || !tekst || !strzalka) {
      return null;
    }
    return { dymek: dymek, tekst: tekst, strzalka: strzalka };
  }

  function ustawPozycje(cel) {
    var el = elementy();
    if (!el || !cel || !cel.isConnected) {
      return;
    }
    var kotwicaSel = cel.getAttribute("data-tooltip-anchor");
    var kotwica = kotwicaSel ? cel.querySelector(kotwicaSel) || cel : cel;
    var rect = kotwica.getBoundingClientRect();
    var tipRect = el.dymek.getBoundingClientRect();
    var pos = cel.getAttribute("data-tooltip-pos") || "";
    var odstep = 10;
    var margines = 12;

    el.dymek.classList.remove("below", "right");
    el.strzalka.style.left = "";
    el.strzalka.style.top = "";

    if (pos === "right" && rect.right + odstep + tipRect.width + margines <= window.innerWidth) {
      var leftR = rect.right + odstep;
      var topR = rect.top + rect.height / 2 - tipRect.height / 2;
      topR = Math.max(margines, Math.min(window.innerHeight - tipRect.height - margines, topR));
      el.dymek.classList.add("right");
      el.dymek.style.left = Math.round(leftR) + "px";
      el.dymek.style.top = Math.round(topR) + "px";
      var arrowTop = Math.max(12, Math.min(tipRect.height - 16, rect.top + rect.height / 2 - topR));
      el.strzalka.style.top = Math.round(arrowTop) + "px";
      return;
    }

    var doLewej = Boolean(kotwicaSel) || (cel.matches && cel.matches(".page-h1, .section-h2, .card-title-row"));
    var left = doLewej ? rect.left : rect.left + rect.width / 2 - tipRect.width / 2;
    left = Math.max(margines, Math.min(window.innerWidth - tipRect.width - margines, left));

    var top = rect.top - tipRect.height - odstep;
    var naDole = pos === "bottom" || top < margines;
    if (naDole) {
      top = rect.bottom + odstep;
      if (top + tipRect.height + margines > window.innerHeight && rect.top - tipRect.height - odstep >= margines) {
        top = rect.top - tipRect.height - odstep;
        naDole = false;
      }
    }

    el.dymek.classList.toggle("below", naDole);
    el.dymek.style.left = Math.round(left) + "px";
    el.dymek.style.top = Math.round(top) + "px";

    var ikona = kotwica.querySelector ? kotwica.querySelector(".tip-indicator, .tip-icon") : null;
    var celStrzalki = doLewej && ikona ? ikona.getBoundingClientRect() : rect;
    var srodekX = celStrzalki.left + celStrzalki.width / 2;
    var arrowLeft = Math.max(14, Math.min(tipRect.width - 24, srodekX - left - 5));
    el.strzalka.style.left = Math.round(arrowLeft) + "px";
  }

  function wyczyscDescribedBy() {
    if (!aktywny) {
      return;
    }
    if (poprzedniDescribedBy === null) {
      aktywny.removeAttribute("aria-describedby");
    } else {
      aktywny.setAttribute("aria-describedby", poprzedniDescribedBy);
    }
    poprzedniDescribedBy = null;
  }

  function pokaz(cel) {
    if (!cel) {
      return;
    }
    var tresc = cel.getAttribute("data-tooltip");
    if (!tresc) {
      return;
    }
    var el = elementy();
    if (!el) {
      return;
    }
    var kontener = (cel.closest && cel.closest("dialog[open]")) || document.body;
    if (el.dymek.parentNode !== kontener) {
      kontener.appendChild(el.dymek);
    }
    if (timerUkryj) {
      clearTimeout(timerUkryj);
      timerUkryj = null;
    }
    if (aktywny && aktywny !== cel) {
      wyczyscDescribedBy();
    }
    if (aktywny !== cel) {
      poprzedniDescribedBy = cel.getAttribute("aria-describedby");
      cel.setAttribute("aria-describedby", "floatingTooltip");
    }
    aktywny = cel;
    el.tekst.textContent = tresc;
    el.dymek.setAttribute("aria-hidden", "false");
    ustawPozycje(cel);
    el.dymek.classList.add("visible");
  }

  function ukryj(natychmiast) {
    var el = elementy();
    if (!el) {
      return;
    }
    if (timerUkryj) {
      clearTimeout(timerUkryj);
      timerUkryj = null;
    }
    function wykonaj() {
      wyczyscDescribedBy();
      aktywny = null;
      el.dymek.classList.remove("visible");
      el.dymek.setAttribute("aria-hidden", "true");
      if (el.dymek.parentNode !== document.body) {
        document.body.appendChild(el.dymek);
      }
    }
    if (natychmiast) {
      wykonaj();
    } else {
      timerUkryj = setTimeout(wykonaj, 60);
    }
  }

  window.__cvUkryjPodpowiedz = ukryj;

  document.addEventListener("mouseover", function (e) {
    var cel = e.target && e.target.closest ? e.target.closest("[data-tooltip]") : null;
    if (!cel) {
      if (aktywny) {
        ukryj(false);
      }
      return;
    }
    if (cel.getAttribute("data-tooltip-hide-on-focus") === "true" && document.activeElement === cel) {
      return;
    }
    if (cel !== aktywny) {
      pokaz(cel);
    }
  });

  document.addEventListener("mouseout", function (e) {
    if (!aktywny) {
      return;
    }
    var rel = e.relatedTarget;
    if (rel && aktywny.contains(rel)) {
      return;
    }
    var nastepny = rel && rel.closest ? rel.closest("[data-tooltip]") : null;
    if (nastepny) {
      pokaz(nastepny);
    } else {
      ukryj(false);
    }
  });

  document.addEventListener("focusin", function (e) {
    var cel = e.target && e.target.closest ? e.target.closest("[data-tooltip]") : null;
    if (cel) {
      if (cel.getAttribute("data-tooltip-hide-on-focus") === "true") {
        ukryj(true);
        return;
      }
      pokaz(cel);
    }
  });

  document.addEventListener("focusout", function () {
    if (aktywny) {
      ukryj(true);
    }
  });

  document.addEventListener("mousedown", function () {
    if (aktywny) {
      ukryj(true);
    }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && aktywny) {
      ukryj(true);
    }
  });

  document.addEventListener("click", function () {
    if (aktywny) {
      ukryj(true);
    }
  });

  document.addEventListener(
    "scroll",
    function () {
      if (aktywny) {
        ukryj(true);
      }
    },
    true
  );

  window.addEventListener(
    "resize",
    function () {
      if (aktywny) {
        ustawPozycje(aktywny);
      }
    },
    { passive: true }
  );
})();
