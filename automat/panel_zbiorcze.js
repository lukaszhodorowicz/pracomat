document.addEventListener("input", (event) => {
  const pole = event.target.closest("textarea[data-zb-odpowiedz]");
  if (!pole) return;

  const podglad = pole.form.querySelector(".save-preview-box");
  const tekst = pole.value.trim();
  const szkic = podglad.querySelector("[data-zb-szkic]");
  szkic.textContent = tekst;
  szkic.hidden = !tekst;
  podglad.querySelector("[data-zb-pusty]").hidden = Boolean(tekst);
  podglad.querySelector("[data-zb-stopka]").hidden = !tekst;
  podglad.classList.toggle("is-empty", !tekst);
});
