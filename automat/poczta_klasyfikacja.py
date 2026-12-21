"""Rozpoznawanie maili potwierdzających wysyłkę oraz odpowiedzi firm (rozmowa / odmowa) z migawki poczty."""

from __future__ import annotations

import datetime
from email.utils import parseaddr, parsedate_to_datetime

from automat.kontrola_formularza import norm, rdzen_firmy

DOMENY_ATS_WSPOLNE = (
    "greenhouse.io", "workable.com", "lever.co", "teamtailor.com", "ashbyhq.com",
    "bamboohr.com", "zohorecruit.com", "erecruiter.pl", "traffit.com", "smartrecruiters.com",
    "recruitee.com", "peopleforce.io", "myworkday.com", "pracuj.pl",
)

IGNOROWANI_NADAWCY = (
    ("jobalerts-noreply", "linkedin.com"),
    ("jobs-listings", "linkedin.com"),
    ("messages-noreply", "linkedin.com"),
)

FRAZY_POTWIERDZENIA = (
    "thank you for applying", "thanks for applying", "application received",
    "we received your application", "we have received your application",
    "your application was sent", "application has been received",
    "dziekujemy za aplikacje", "dziekujemy za przeslanie", "otrzymalismy twoja aplikacje",
    "twoja aplikacja zostala wyslana", "aplikacja zostala wyslana", "potwierdzenie aplikacji",
)

FRAZY_ODMOWY = (
    "not moving forward", "not move forward", "will not be moving forward",
    "wont be moving forward", "cannot move forward", "decided not to proceed",
    "not to move forward", "not to proceed", "regret to inform",
    "move forward with other", "moving forward with other", "proceed with other",
    "selected another candidate", "position has been filled", "role has been filled",
    "not selected", "unfortunately we", "unfortunately your",
    "nie zdecydowalismy sie", "nie mozemy zaprosic", "nie bedziemy kontynuowac",
    "zdecydowalismy sie nie kontynuowac", "niestety nie", "niestety tym razem",
    "niestety musze", "niestety zdecydowalismy", "innymi kandydatami",
    "innych kandydatow", "innego kandydata", "nie przeszedl", "nie zakwalifikowal",
    "rekrutacja zostala zakonczona", "stanowisko zostalo obsadzone",
)

FRAZY_ROZMOWY = (
    "invite you to an interview", "invite you for an interview", "invitation to interview",
    "schedule an interview", "schedule a call", "schedule a meeting",
    "book a call", "book a time", "availability for a call",
    "next stage", "next step in the recruitment", "like to speak with you",
    "like to talk with you", "would love to chat", "phone screen",
    "technical assessment", "coding challenge", "recruitment task", "calendly.com",
    "zapraszamy na rozmowe", "zaprosic na rozmowe", "zaproszenie na rozmowe",
    "rozmowa rekrutacyjna", "rozmowe rekrutacyjna", "spotkanie rekrutacyjne",
    "umowic rozmowe", "umowic spotkanie", "kolejny etap", "kolejnego etapu",
    "zadanie rekrutacyjne", "krotka rozmowe", "porozmawiac o ofercie", "kiedy mozemy porozmawiac",
)


def data_maila(mail: dict) -> datetime.datetime | None:
    """Data wiadomości ze strefą czasową (RFC 2822 albo ISO) lub None."""
    surowa = str(mail.get("date") or "").strip()
    if not surowa:
        return None
    try:
        dt = parsedate_to_datetime(surowa)
        if dt is not None and dt.tzinfo is not None:
            return dt
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        iso = surowa[:-1] + "+00:00" if surowa.endswith("Z") else surowa
        dt = datetime.datetime.fromisoformat(iso)
        if dt.tzinfo is not None:
            return dt
    except (TypeError, ValueError):
        return None
    return None


def _nadawca_i_domena(mail: dict) -> tuple[str, str]:
    _, adres = parseaddr(str(mail.get("from") or ""))
    adres = adres.lower().strip()
    if "@" not in adres:
        return adres, ""
    lokal, domena = adres.rsplit("@", 1)
    return lokal, domena.strip(".")


def _pasuje_nadawca_i_czas(mail: dict, wpis: dict, domeny: tuple[str, ...]) -> tuple[bool, str]:
    data = data_maila(mail)
    if data is None:
        return False, ""
    od = str(wpis.get("zakonczono") or wpis.get("wyslano") or "").strip()
    if od:
        try:
            dt_od = datetime.datetime.fromisoformat(od)
            if dt_od.tzinfo is not None and data < dt_od - datetime.timedelta(minutes=5):
                return False, ""
        except ValueError:
            pass
    lokal, domena = _nadawca_i_domena(mail)
    if (lokal, domena) in IGNOROWANI_NADAWCY:
        return False, ""
    firma = rdzen_firmy(wpis.get("firma", ""))
    temat = norm(str(mail.get("subject") or ""))
    tresc = norm(f"{mail.get('subject', '')} {str(mail.get('body', ''))[:4000]}")
    wszystkie_domeny = tuple(dict.fromkeys((*domeny, *DOMENY_ATS_WSPOLNE)))
    od_systemu = any(domena == d or domena.endswith("." + d) for d in wszystkie_domeny)
    if od_systemu:
        if firma and not all(f" {s} " in f" {tresc} " for s in firma):
            return False, tresc
        return True, tresc
    if not firma:
        return False, tresc
    domena_norm = norm(domena).replace(" ", "")
    w_domenie = all(s in domena_norm for s in firma)
    w_temacie = all(f" {s} " in f" {temat} " for s in firma)
    return (w_domenie or w_temacie), tresc


def pasuje_potwierdzenie(mail: dict, wysylka: dict, domeny: tuple[str, ...]) -> bool:
    """Czy mail jest potwierdzeniem wysłania zgłoszenia (nie odmową)."""
    ok, tresc = _pasuje_nadawca_i_czas(mail, wysylka, domeny)
    if not ok or any(f in tresc for f in FRAZY_ODMOWY):
        return False
    return any(f in tresc for f in FRAZY_POTWIERDZENIA)


def klasyfikuj_odpowiedz(mail: dict, aplikacja: dict, domeny: tuple[str, ...]) -> str | None:
    """Klasyfikuje pasujący mail firmy jako `odmowa`, `rozmowa` albo None."""
    ok, tresc = _pasuje_nadawca_i_czas(mail, aplikacja, domeny)
    if not ok:
        return None
    if any(f in tresc for f in FRAZY_ODMOWY):
        return "odmowa"
    if any(f in tresc for f in FRAZY_ROZMOWY):
        return "rozmowa"
    return None
