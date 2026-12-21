"""Ustawienia czujki dla testów: kod nie ma już fraz domyślnych (frazy ustawia kreator albo panel).

`sprawdz` dokłada zmyślone frazy Pracuj.pl i agregatorów tylko wtedy, gdy test ich nie podał, i woła prawdziwe
`czujka.konfiguracja.sprawdz`. Test, który sprawdza brak fraz, podaje pustą listę wprost.
"""

from czujka import konfiguracja as ck

FRAZY_PRACUJ = ["księgowa", "specjalista ds. płac"]
FRAZY_AGREGATOROW = ["accountant", "payroll"]


def z_frazami(surowe: dict) -> dict:
    """Kopia surowych ustawień z frazami testowymi tam, gdzie test ich nie podał."""
    portale = {n: dict(v) for n, v in (surowe.get("portale") or {}).items()}
    portale.setdefault("pracuj", {}).setdefault("frazy", list(FRAZY_PRACUJ))
    return {**surowe, "portale": portale, "agregatory": {"frazy": list(FRAZY_AGREGATOROW), **(surowe.get("agregatory") or {})}}


def sprawdz(surowe: dict) -> ck.Ustawienia:
    return ck.sprawdz(z_frazami(surowe))
