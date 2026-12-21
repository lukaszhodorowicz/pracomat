document.addEventListener("submit", async (event) => {
  const formularz = event.target.closest("form[data-ponow-triaz]");
  if (!formularz) return;
  event.preventDefault();

  const celId = formularz.getAttribute("data-ponow-wynik-cel");
  const wynik = (celId && document.getElementById(celId)) || formularz.nextElementSibling;
  const przycisk = formularz.querySelector("button");
  const pola = new URLSearchParams(new FormData(formularz));
  if (!pola.has("oferta")) {
    if (wynik) wynik.textContent = "Zaznacz co najmniej jedną ofertę.";
    return;
  }

  if (przycisk) przycisk.disabled = true;
  if (wynik) wynik.textContent = "Uruchamiam ponowną ocenę…";
  try {
    const odp = await fetch(formularz.action, {method: "POST", body: pola});
    const bieg = await odp.json();
    if (!odp.ok) throw new Error(bieg.blad);
    const adres = new URL("fragment/ponow-triaz/" + bieg.bieg_id, document.baseURI);
    let postep;
    do {
      const odczyt = await fetch(adres, {cache: "no-store"});
      if (!odczyt.ok) throw new Error("Nie udało się odczytać postępu oceny.");
      postep = await odczyt.json();
      if (wynik && postep.komunikat) {
        wynik.textContent = postep.komunikat;
      }
      if (postep.trwa) {
        await new Promise((dalej) => setTimeout(dalej, 1000));
      } else {
        document.dispatchEvent(new CustomEvent("cv-odswiez-panel"));
      }
    } while (postep.trwa);
  } catch (blad) {
    if (wynik) wynik.textContent = blad.message || "Nie udało się pobrać wyniku ponownej oceny.";
  } finally {
    if (przycisk && document.contains(przycisk)) przycisk.disabled = false;
  }
});
