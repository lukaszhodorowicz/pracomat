"""Zapis raportu porównania modelu w formacie Markdown i JSON."""

import json
from collections import Counter


def _tabela(linie, naglowki, wiersze):
    linie.extend(["", "| " + " | ".join(naglowki) + " |", "| " + " | ".join(["---"] * len(naglowki)) + " |"])
    for w in wiersze:
        pola = (json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else str(x or "—") for x in w)
        linie.append("| " + " | ".join(x.replace("|", r"\|").replace("\n", " ") for x in pola) + " |")


def _tabela_klas(linie, wiersze):
    _tabela(linie, ("Oferta", "Prototyp", "Produkcja", "Wartości prototypu", "Wartości produkcji"), (
        [r[k] for k in ("oferta", "prototyp", "produkcja", "wartosci_prototypu", "wartosci_produkcji")] for r in wiersze
    ))


def zapisz_raport(katalog, poziom, raport):
    """Zapisuje oba formaty w katalogu docelowym."""
    linie = [f"# Porównanie kroku 8 ({poziom})", "", "## Kroki 1–7", "", *[f"- {s.strip()}" for s in raport["skrypt"]],
             "", "## Krok 8", "", f"- Do modelu — {raport['do_modelu']}", f"- W grze — {raport['w_grze']}"]
    for klucz in ("decyzje", "wynik_kroku", "zmiany_dowodu", "triaz", "roznice_w_kryteriach", "czasy_prototypu"):
        linie.append(f"- {klucz.replace('_', ' ').capitalize()} — {json.dumps(raport[klucz], ensure_ascii=False)}")
    if poziom == "B":
        z = raport["zgodnosc_klas"]
        linie.extend([
            f"- Zgodność klas — {z['zgodne']} z {z['porownane']} po wyłączeniu dwóch przykładów",
            f"- Czasy produkcji — {json.dumps(raport['czasy'], ensure_ascii=False)}",
            f"- Zgodne zapytania według źródła — {dict(Counter(o['zrodlo'] for o in raport['zapytania'] if o['zgodne']))}",
            f"- Sprzeczności z ręczną oceną trybu — {len(raport['sprzecznosci_trybu'])}",
            f"- Nieczytelne odpowiedzi — {len(raport['bledy_json'])}",
        ])
        if raport["blad_langfuse"]:
            linie.append(f"- Odczyt Langfuse — {raport['blad_langfuse']}")
        linie.extend(["", "## Różnice klas"])
        _tabela_klas(linie, raport["roznice_klas"])
        linie.extend(["", "## Oferty będące przykładami"])
        _tabela_klas(linie, raport["przyklady"])
        linie.extend(["", "## Sprzeczności trybu"])
        _tabela(linie, ("Oferta", "Ocena ręczna", "Produkcja", "Fragment", "Powód"), (
            [r[k] for k in ("oferta", "ocena_reczna", "produkcja", "fragment", "powod")]
            for r in raport["sprzecznosci_trybu"]
        ))
    linie.extend(["", "## Różnice decyzji"])
    _tabela(linie, ("Oferta", "Kryterium", "Prototyp", "Produkcja", "Wartości prototypu", "Wartości produkcji",
                   "Powód prototypu", "Powód produkcji"), (
        [r[k] for k in ("oferta", "kryterium", "prototyp", "produkcja", "wartosci_prototypu", "wartosci_produkcji",
                         "powod_prototypu", "powod")] for r in raport["roznice"]
    ))
    (katalog / f"raport-{poziom}.md").write_text("\n".join(linie) + "\n", encoding="utf-8")
    (katalog / f"raport-{poziom}.json").write_text(json.dumps(raport, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
