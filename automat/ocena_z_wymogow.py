"""Składa `ocena.md` i bramkę pisania CV z ocen wymogów w koszykach; model dopisuje tylko zdania o brakach i pytania o luki.

Procent i znaki pochodzą z kolumny „Dopasowanie wymogów” (`odsiew.dopasowanie_magazyn`). Oferta bez procentu
dostaje powód i czeka na decyzję właściciela („Pisz mimo to”). Układ `ocena.md` czytają `oferty_liczniki`,
`kontrole_pominiecia`, `strona_karty`, kroki pisania i `bin/zrob-raport.py`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from automat import obca_tresc as obca, slad, slad_etapy, teczka
from automat.brama import BladOdpowiedzi
from automat.dopasowanie_wymogow import BRAK, CZESCIOWE, MOCNE, znak
from automat.kroki_bramki import Zatrzymanie
from automat.ocena_wymogow_zadanie import slug
from odsiew import wymogi_magazyn
from odsiew.wymogi_wynik import TYP_KLUCZOWY, czy_gotowe

KROK = "ocena-dowody"
PROMPT = Path(__file__).resolve().parent / "prompty" / "ocena-dowody.md"
ZNAKI_MAPY = {MOCNE: "✓", CZESCIOWE: "~", BRAK: "✗"}
NAJWYZEJ_MOCNYCH = 7  # ile punktów mieści „Uzasadnienie” (tylko wygląd)
LIMIT_SZCZEGOLOW = 300
BEZ_WYMOGOW = "oferta bez wymogów"
NIE_DOTYCZA = "żaden wymóg nie dotyczy kandydata"
BLAD_OCENY = "ocena wymogów nie powiodła się"
BLAD_WYMOGOW = "wymogi ogłoszenia są nieczytelne"
NIEOCENIONE = "wymogi czekają na ocenę"
SPRZED_ZMIANY = "oferta sprzed nowej oceny"
_RX_MYSLNIK = re.compile(r"\s+[—–-]\s+")
_RX_PLIK_KOSZYKA = re.compile(r"\d+-(.+)\.json")


def _teksty_zdan(dane: Path) -> dict[int, str]:
    try:
        zapisane = json.loads((Path(dane) / "koszyki" / "zdania.json").read_text(encoding="utf-8"))
        return {int(z["nr"]): _linia(str(z.get("tekst") or "").replace("**", "")) for z in zapisane if isinstance(z, dict) and "nr" in z}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _zdania_pozycji(p: dict, mapa_zdan: dict[int, str]) -> list[str]:
    numery = p.get("zdania")
    if not isinstance(numery, list) or not numery:
        return []
    z_podp = {
        x["nr"]: _linia(x.get("tekst"))
        for x in (p.get("podpowiedzi") or [])
        if isinstance(x, dict) and isinstance(x.get("nr"), int)
    }
    wynik = []
    for nr in numery:
        if isinstance(nr, int) and not isinstance(nr, bool):
            tekst = mapa_zdan.get(nr) or z_podp.get(nr)
            if tekst:
                wynik.append(tekst)
    return wynik


def z_nazwami_koszykow(dopasowanie: dict | None, dane: Path) -> dict | None:
    """Zamienia plik koszyka z kolumny (`05-analityka.json`) na nazwę z koszyków konta; dopisuje teksty zdań dla podniesionych wymogów."""
    if not (dopasowanie or {}).get("pozycje"):
        return dopasowanie
    try:
        koszyki = json.loads((Path(dane) / "koszyki" / "koszyki.json").read_text(encoding="utf-8"))["koszyki"]
        nazwy = {f"{k['nr']:02d}-{slug(k['nazwa'])}.json": k["nazwa"] for k in koszyki}
    except (OSError, ValueError, KeyError, TypeError):
        nazwy = {}
    mapa_zdan = _teksty_zdan(dane) if any(p.get("zdania") for p in dopasowanie["pozycje"]) else {}

    def nazwa(koszyk):
        m = _RX_PLIK_KOSZYKA.fullmatch(str(koszyk or ""))
        return nazwy.get(koszyk) or (m.group(1).replace("-", " ") if m else koszyk)

    nowe_poz = []
    for p in dopasowanie["pozycje"]:
        poz = {**p, "koszyk": nazwa(p.get("koszyk"))}
        if teksty := _zdania_pozycji(p, mapa_zdan):
            poz["zdania_teksty"] = teksty
        nowe_poz.append(poz)
    return {**dopasowanie, "pozycje": nowe_poz}


def procent(oferta: dict, dopasowanie: dict | None) -> tuple[int | None, str]:
    """(procent, "") dla wyniku w stanie `ok`, inaczej (None, powód braku procentu)."""
    if dopasowanie:
        stan = dopasowanie.get("stan")
        if stan == "ok" and dopasowanie.get("procent") is not None:
            return int(dopasowanie["procent"]), ""
        if stan == "brak_procentu":
            return None, NIE_DOTYCZA if dopasowanie.get("pozycje") else BEZ_WYMOGOW
        return None, BLAD_OCENY
    wymogi = wymogi_magazyn.odczytaj(oferta)
    if wymogi is None:
        return None, SPRZED_ZMIANY
    return None, NIEOCENIONE if czy_gotowe(wymogi) else BLAD_WYMOGOW


def _linia(tekst) -> str:
    return " ".join(str(tekst or "").split())


def mapa(dopasowanie: dict | None, dowody: dict) -> list[dict]:
    """Wymogi w kolejności oferty ze znakiem z oceny (➖ pomijane); `dowody` to {"<nr>": zdanie modelu}."""
    wynik = []
    for p in sorted((dopasowanie or {}).get("pozycje") or [], key=lambda p: p["nr"]):
        ocena = znak(p["znak"])
        if ocena not in ZNAKI_MAPY:
            continue
        koszyk = _linia(p.get("koszyk"))
        teksty = [_linia(t) for t in (p.get("zdania_teksty") or []) if _linia(t)]
        zastepczy = f"brak potwierdzenia w koszyku: {koszyk}"
        if ocena == MOCNE:
            dowod = f"{koszyk}: {'; '.join(teksty)}" if (koszyk and teksty) else ("; ".join(teksty) or koszyk)
        else:
            zdanie_modelu = _linia(dowody.get(str(p["nr"])))
            if zdanie_modelu and teksty:
                dowod = f"{zdanie_modelu} (z bazy: {'; '.join(teksty)})"
            elif teksty:
                dowod = f"{koszyk}: {'; '.join(teksty)}" if koszyk else "; ".join(teksty)
            else:
                dowod = zdanie_modelu or zastepczy
        wynik.append({
            "znak": ZNAKI_MAPY[ocena],
            # Czytelnicy `ocena.md` dzielą linię na pierwszym myślniku, więc wymóg nie może mieć własnego.
            "wymaganie": _RX_MYSLNIK.sub(", ", _linia(p["wymog"])),
            "dowod": dowod,
            "kluczowy": p.get("typ") == TYP_KLUCZOWY,
        })
    return wynik


def zloz_ocene(k, dopasowanie: dict | None, dowody: dict) -> str:
    """Treść `ocena.md`: procent albo powód jego braku, próg, mocne strony i mapa wymagań."""
    prog = int(k.kon["potok"]["prog_oceny"])
    wynik, powod = procent(k.oferta, dopasowanie)
    if wynik is None:
        score = f"**Score: brak** ({powod})."
    else:
        n = dopasowanie["liczby"]
        score = (
            f"**Score: {wynik}%** (z ocen wymogów w koszykach: {n['mocne']} pełnych, "
            f"{n['czesciowe']} częściowych, {n['braki']} braków)."
        )
    wpisy = mapa(dopasowanie, dowody)
    mocne = sorted((w for w in wpisy if w["znak"] == "✓"), key=lambda w: not w["kluczowy"])
    return "\n".join([
        f"# Ocena dopasowania — {k.oferta.get('firma')}, {k.oferta.get('tytul')}",
        "",
        f"{score} Próg bramki: {prog}%.",
        "",
        "## Uzasadnienie",
        "",
        *(f"- {w['wymaganie']} — {w['dowod']}" for w in mocne[:NAJWYZEJ_MOCNYCH]),
        "",
        "## Wymagania — dopasowanie",
        "",
        *(f"{w['znak']} {w['wymaganie']} — {w['dowod']}" for w in wpisy),
    ])


def zapytaj_o_dowody(k, dopasowanie: dict, pytaj) -> tuple[dict, list]:
    """({"<nr>": zdanie} dla ⚠️ i ❌, pytania o luki); `pytaj` to `kroki_modelu.zapytaj_json`.

    Brakujące zdania dopytuje raz. Gdy nadal ich nie ma, `mapa` wstawia dowód zastępczy i oferta idzie dalej.
    """
    pozycje = [
        {"nr": p["nr"], "wymog": p["wymog"], "znak": znak(p["znak"]), "koszyk": p["koszyk"]}
        for p in dopasowanie.get("pozycje") or [] if znak(p["znak"]) in ZNAKI_MAPY
    ]
    brakuje = [p for p in pozycje if p["znak"] != MOCNE]
    system = f"{obca.REGULA}\n\n# Zadanie\n\n{PROMPT.read_text(encoding='utf-8').strip()}"
    dowody, luki = {}, []
    for wejscie in (pozycje, None):
        if not brakuje:
            break
        tresc = json.dumps(wejscie or brakuje, ensure_ascii=False)
        try:
            d = pytaj(k, KROK, system, obca.opakuj(tresc, "wymogi ogłoszenia z ocenami"), "research", (), z_baza=True)
        except BladOdpowiedzi:  # `pytaj` już ponowił nieczytelną odpowiedź
            break
        zdania = d.get("dowody") if isinstance(d.get("dowody"), dict) else {}
        for p in brakuje:
            zdanie = zdania.get(str(p["nr"]))
            if isinstance(zdanie, str) and zdanie.strip():
                dowody[str(p["nr"])] = zdanie
        luki = luki or (d["luki"] if isinstance(d.get("luki"), list) else [])
        brakuje = [p for p in brakuje if str(p["nr"]) not in dowody]
    teczka.zapisz(k.kat, "_surowe/ocena-dowody.json", {
        "dowody": dowody, "luki": luki, "bez_zdania": [p["nr"] for p in brakuje],
    })
    return dowody, luki


@slad.wezel("Ocena: bramka progu", pomin=("k",))
def bramka(k, wynik: int | None, powod: str, wpisy: list[dict]) -> None:
    """Zatrzymuje ofertę poniżej progu albo bez procentu; próg 0 i „Pisz mimo to” przepuszczają."""
    prog = int(k.kon["potok"]["prog_oceny"])
    pomin = k.dane.get("pomin_kontrole") or set()
    slad.wejscie({"wynik": wynik, "powód_braku": powod, "próg": prog, "pominięte_kontrole": pomin})
    if "ocena" in pomin:
        slad_etapy.decyzja("przechodzi", "Pominięto bramkę oceny decyzją użytkownika", próg=prog, procent=wynik)
        return
    if wynik is None:
        if prog > 0:
            raise Zatrzymanie("ocena brak procentu", powod)
        slad_etapy.decyzja("przechodzi", "Brak procentu, próg bramki wynosi 0%", próg=prog, procent=wynik)
        return
    if wynik < prog:
        braki = [w for w in wpisy if w["znak"] == "✗" and w["kluczowy"]] or [w for w in wpisy if w["znak"] != "✓"]
        szczegoly = "; ".join(f"{w['wymaganie']} — {w['dowod']}" for w in braki)
        raise Zatrzymanie(f"ocena {wynik}%", szczegoly[:LIMIT_SZCZEGOLOW])
    slad_etapy.decyzja("przechodzi", f"Ocena {wynik}% spełnia próg {prog}%", próg=prog, procent=wynik)
