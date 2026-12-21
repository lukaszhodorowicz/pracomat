"""Wspólny limit wywołań dostawcy oraz kontekst roboczy oferty w cyklu."""

import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import ContextVar, copy_context
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from math import isfinite
from tempfile import TemporaryDirectory
from threading import Condition

katalog_oferty = ContextVar("katalog_oferty", default=None)
pula_oferty = ContextVar("pula_oferty", default=None)
KOMUNIKAT = "Dostawca ograniczył konto, więc Automat odczeka i będzie liczył po jednej ofercie."


class LimitDostawcy(RuntimeError):
    """Przejściowa odmowa dostawcy wraz z odstępem do kolejnej próby."""

    def __init__(self, sekundy):
        super().__init__(KOMUNIKAT)
        self.sekundy = sekundy


MIESIACE = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_RX_TERMIN = re.compile(
    r"(?:try again at|resets? at)\s+([A-Za-z]{3})[A-Za-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(?:(\d{4}),?\s+)?"
    r"(\d{1,2}):(\d{2})\s*([AP])\.?M\b",
    re.I,
)


def _termin_z_data(dopasowanie, teraz):
    """Termin „Dec 23rd, 2026 8:25 PM” jako czas lokalny komputera, bez zależności od języka systemu (LC_TIME)."""
    miesiac, dzien, rok, godz, minuty, pora = dopasowanie.groups()
    miesiac = MIESIACE.get(miesiac.lower())
    godz = int(godz)
    if miesiac is None or not 1 <= godz <= 12:
        return None
    godz = godz % 12 + (12 if pora.lower() == "p" else 0)
    dzis = datetime.fromtimestamp(teraz)
    try:
        data = datetime(int(rok) if rok else dzis.year, miesiac, int(dzien), godz, int(minuty))
        if not rok and dzis - data > timedelta(days=180):
            data = data.replace(year=dzis.year + 1)
    except ValueError:
        return None
    return data.timestamp()


def opoznienie(naglowek=None, tekst="", *, teraz=None):
    """Czyta liczbę sekund, datę HTTP lub termin wznowienia z komunikatu CLI; nieczytelny termin to 60 s."""
    teraz = time.time() if teraz is None else teraz
    if naglowek:
        try:
            sekundy = float(naglowek)
            if isfinite(sekundy):
                return max(0, sekundy)
        except ValueError:
            try:
                return max(0, parsedate_to_datetime(naglowek).timestamp() - teraz)
            except (TypeError, ValueError, OverflowError):
                pass
    if termin := re.search(r'\b\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)', tekst):
        return max(0, datetime.fromisoformat(termin[0]).timestamp() - teraz)
    if okres := re.search(r'(?:try again in|retry after|resets? in)\s+(\d+(?:\.\d+)?)\s*(hours?|minutes?|seconds?|[hms])\b', tekst, re.I):
        return float(okres[1]) * {"h": 3600, "m": 60, "s": 1}[okres[2][0].lower()]
    if (termin := _RX_TERMIN.search(tekst)) and (chwila := _termin_z_data(termin, teraz)) is not None:
        return max(0, chwila - teraz)
    return 60


def wywolaj(fn, *args, **kwargs):
    """Brama dostawcy korzysta z puli tylko w kontekście równoległego cyklu."""
    pula = pula_oferty.get()
    if pula is None:
        return fn(*args, **kwargs)
    return pula.wywolaj(lambda: fn(*args, **kwargs))


class PulaModelu:
    """Wspólna przepustowość etapów i przerwa po odmowie konta."""

    @classmethod
    def dla_biegu(cls, ustawienia, *, rownolegle=True, **opcje):
        limit = ustawienia["pula_ofert"] if rownolegle and ustawienia["dostawca"] != "ollama" else 1
        return cls(limit, **opcje)

    def __init__(self, limit, *, zegar=time.monotonic, log=None, przerwany=lambda: False, horyzont=float("inf")):
        self.limit = limit
        self.horyzont = horyzont  # dłuższej odmowy pula nie odczekuje: krok kończy się stanem „czeka na limit”
        self.zegar = zegar
        self.log = log
        self.przerwany = przerwany
        self._cond = Condition()
        self._aktywnych = 0
        self._wznowienie = 0
        self.ograniczona = False

    def odczekaj(self, sekundy):
        self._cond.wait(min(sekundy, 1))

    def oferta(self, fn, *args):
        with TemporaryDirectory(prefix="cv-match-oferta-") as katalog:
            kat = katalog_oferty.set(katalog)
            pula = pula_oferty.set(self)
            try:
                return fn(*args)
            finally:
                pula_oferty.reset(pula)
                katalog_oferty.reset(kat)

    def wywolaj(self, fn):
        while True:
            with self._cond:
                while True:
                    if self.przerwany():
                        raise InterruptedError("cykl przerwany")
                    czekaj = self._wznowienie - self.zegar()
                    if self._aktywnych < self.limit and czekaj <= 0:
                        self._aktywnych += 1
                        break
                    self.odczekaj(czekaj if czekaj > 0 else 1)
            token = pula_oferty.set(None)  # wywołanie dostawcy może zawierać więcej niż jedną turę
            try:
                return fn()
            except LimitDostawcy as e:
                daleki = e.sekundy > self.horyzont  # takiego terminu pilnuje brama dostawcy, nie wspólna pula kroków
                with self._cond:
                    self.limit = 1
                    if not daleki:
                        self._wznowienie = max(self._wznowienie, self.zegar() + e.sekundy)
                    if not self.ograniczona:
                        self.ograniczona = True
                        if self.log:
                            self.log(KOMUNIKAT)
                if daleki:
                    from automat import limit_konta  # noqa: PLC0415 — limit_konta wymaga bramy modelu

                    raise limit_konta.odmowa(limit_konta.termin() or limit_konta.zegar() + e.sekundy) from None
            finally:
                pula_oferty.reset(token)
                with self._cond:
                    self._aktywnych -= 1
                    self._cond.notify_all()


class PraceOfert:
    """Ograniczona kolejka jednego etapu, z kontekstem śladu i wspólną bramą dostawcy.

    Wyjątek, który wyjdzie z pracy oferty (np. błąd dostawcy modelu), zatrzymuje branie nowych ofert:
    trwające się kończą, a potem wyjątek trafia do kroku tak jak przy liczeniu po kolei.
    """

    def __init__(self, pula, *, po_pracy=None):
        self.pula = pula
        self.limit = pula.limit
        self.po_pracy = po_pracy
        self.w_toku = {}
        self.blad = None
        self.executor = ThreadPoolExecutor(self.limit) if self.limit > 1 else None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.executor:
            self.executor.shutdown(cancel_futures=True)

    def _po_pracy(self, f):
        if not f.cancelled() and f.exception() is not None and self.blad is None:
            self.blad = f.exception()
        if self.po_pracy:
            self.po_pracy()

    def zbierz(self, *, czekaj=False):
        if czekaj and self.w_toku:
            wait(self.w_toku, return_when=FIRST_COMPLETED)
        for f in tuple(self.w_toku):
            if f.done():
                del self.w_toku[f]
                if f.exception() is None:
                    yield f.result()
                elif self.blad is None:
                    self.blad = f.exception()
        if self.blad is not None and not self.w_toku:
            raise self.blad

    def dokoncz(self):
        """Podaje wyniki trwających ofert; po błędzie którejś z nich podnosi go na końcu."""
        while self.w_toku:
            yield from self.zbierz(czekaj=True)
        if self.blad is not None:
            raise self.blad

    def dodaj(self, fn, *args, klucz=""):
        if self.executor is None:
            return self.pula.oferta(fn, *args)
        if self.blad is not None:
            return None  # po błędzie dostawcy krok nie bierze nowych ofert
        f = self.executor.submit(copy_context().run, self.pula.oferta, fn, *args)
        self.w_toku[f] = klucz
        f.add_done_callback(self._po_pracy)
        return None

    def wykonaj(self, fn, cele):
        """Podaje wyniki ofert z listy wraz z ich ukończeniem."""
        cele = iter(cele)
        while self.blad is None:
            while len(self.w_toku) >= self.limit and self.blad is None:
                yield from self.zbierz(czekaj=True)
            if self.blad is not None:
                break
            try:
                cel = next(cele)
            except StopIteration:
                break
            wynik = self.dodaj(fn, cel)
            if self.executor is None:
                yield wynik
        yield from self.dokoncz()


def sprawdz_odmowe(tekst="", naglowki=None, *, http_429=False, dostawca=None):
    """Zapisuje termin odmowy konta (`automat/limit_konta.py`) i w cyklu przekazuje ją puli; poza cyklem zostają stare ponowienia."""
    if http_429 or re.search(
        r"usage[ _-]limit|rate[ _-]limit|too many requests|hit your limit|(?:^|\D)429(?:\D|$)|you.ve hit your session limit",
        tekst, re.I,
    ):
        from automat import limit_konta  # noqa: PLC0415 — limit_konta wymaga bramy modelu

        sekundy = opoznienie(naglowki.get("retry-after") if naglowki else None, tekst, teraz=limit_konta.zegar())
        limit_konta.zapisz(sekundy, dostawca)
        if katalog_oferty.get():
            raise LimitDostawcy(sekundy)
