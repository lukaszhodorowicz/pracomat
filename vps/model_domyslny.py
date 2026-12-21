"""Model domyślny połączenia i metadane modelu zwracane przez katalog."""

from dataclasses import dataclass

DOMYSLNY = "default"
DOMYSLNY_CHATGPT = "domyślny model konta ChatGPT"


@dataclass(frozen=True)
class ModelKatalogu:
    id: str
    nazwa: str
    # None oznacza brak metadanych. Pusta krotka oznacza brak obsługiwanych poziomów.
    poziomy: tuple[str, ...] | None = None
    domyslny_poziom: str = ""
    polecany: bool = False

    def wysilek(self, zapisany):
        if self.poziomy is None:
            return zapisany
        # Starsze ustawienia mogły używać max również dla Codexa (xhigh).
        if zapisany == "max" and "max" not in self.poziomy and "xhigh" in self.poziomy:
            return "xhigh"
        for poziom in (zapisany, "medium", self.domyslny_poziom):
            if poziom in self.poziomy:
                return poziom
        return next(iter(self.poziomy), "")
