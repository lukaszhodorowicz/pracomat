// Pośrednik między stroną a programem czytającym paczki z dysku.
// Program startuje na żądanie i gaśnie po odpowiedzi — nic nie chodzi w tle.
const HOST = "pl.lu" + "kaszho" + "dorowicz.paczki";

function zapytajHost(wiadomosc) {
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendNativeMessage(HOST, wiadomosc, (odp) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, blad: chrome.runtime.lastError.message });
        } else {
          resolve(odp || { ok: false, blad: "program nie odpowiedział" });
        }
      });
    } catch (e) {
      resolve({ ok: false, blad: String(e) });
    }
  });
}

chrome.runtime.onMessage.addListener((wiad, nadawca, odeslij) => {
  if (wiad.typ === "paczka") {
    zapytajHost({ akcja: "paczka", url: wiad.url }).then(odeslij);
    return true;
  }
  if (wiad.typ === "mapuj") {
    zapytajHost({ akcja: "mapuj", pola: wiad.pola, dane: wiad.dane }).then(odeslij);
    return true;
  }
});

// Kliknięcie ikony = wypełnij ręcznie, gdy automat nie zadziałał.
chrome.action.onClicked.addListener((karta) => {
  chrome.tabs.sendMessage(karta.id, { typ: "wypelnij" });
});
