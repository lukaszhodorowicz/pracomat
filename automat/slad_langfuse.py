"""Eksport obserwacji do Langfuse z maskowaniem danych uwierzytelniających."""
import os
import re

from automat import sekret

_POLE_SEKRETU = re.compile(
    r"(?:^|[_-])(?:token|secret|password|haslo|klucz|api_key|authorization|cookie|credentials)(?:$|[_-])", re.I
)
_WARTOSC_SEKRETU = re.compile(
    r"(?i)(\bauthorization[\"']?\s*[:=]\s*[\"']?(?:bearer|basic) +)[a-z0-9._+/=-]+|"
    r"\b(?:sk-[a-z0-9_-]{16,}|gh[pousr]_[a-z0-9]{20,}|eyJ[a-z0-9_-]+\.[a-z0-9_-]+\.[a-z0-9_-]+)\b"
)


def maskuj(data, wartosci=()):
    if isinstance(data, dict):
        return {k: "[UKRYTO]" if _POLE_SEKRETU.search(k) and v and k not in ("klucz_publiczny", "tokeny")
                else maskuj(v, wartosci) for k, v in data.items()}
    if isinstance(data, list):
        return [maskuj(v, wartosci) for v in data]
    if isinstance(data, str):
        for wartosc in wartosci:
            data = data.replace(wartosc, "[UKRYTO]")
        return _WARTOSC_SEKRETU.sub(lambda m: (m[1] or "") + "[UKRYTO]", data)
    return data


class Eksporter:
    def __init__(self, ustawienia):
        import langfuse

        tajny = sekret.odczytaj(ustawienia["klucz_tajny"])
        sekrety = {tajny, *(wartosc for k, wartosc in os.environ.items()
                            if _POLE_SEKRETU.search(k) and len(wartosc) >= 8)}
        self.propaguj = langfuse.propagate_attributes
        self.klient = langfuse.Langfuse(
            base_url=ustawienia["adres"],
            public_key=ustawienia["klucz_publiczny"],
            secret_key=tajny,
            mask=lambda data: maskuj(data, sekrety),
        )

    def __call__(self, sesja, nazwa, etap, wezly):
        with self.propaguj(session_id=sesja, tags=[etap], trace_name=nazwa):
            with self.klient.start_as_current_observation(name=nazwa) as korzen:
                for w in wezly:
                    self._wyslij(korzen, w)

    def _wyslij(self, rodzic, w):
        pola = {}
        if w.typ == "generation":
            pola = {"model": w.model, "usage_details": w.tokeny or None}
        metadane = {"początek_ns": w.start, "koniec_ns": w.koniec}
        if w.koszt_usd:
            metadane["koszt_usd"] = round(w.koszt_usd, 8)
        span = rodzic.start_observation(
            name=w.nazwa, as_type=w.typ, input=w.wejscie, output=w.wyjscie,
            metadata=metadane,
            level="ERROR" if w.blad else (w.poziom or "DEFAULT"), **pola,
        )
        try:
            for dziecko in w.dzieci:
                self._wyslij(span, dziecko)
        finally:
            span.end()

    def flush(self):
        self.klient.flush()
