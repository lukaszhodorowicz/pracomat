"""Kanał „mail” agenta wysyłki (faza 3): wiadomość z teczki przez SMTP, bez Safari i bez modelu.

Adres z `kanal_url` (`mailto:adres`), treść z pliku teczki `mail-do-pracodawcy.md` (pierwsza linia
„Temat: …”, potem pusta linia i treść), załączniki z do-wysylki.json. Próba zapisuje gotową wiadomość
`mail-proba.eml` w katalogu dowodu i nic nie wysyła. Wysyłka: znacznik „klikam”, SMTP z ustawień
`[poczta]` w wysylka-mac.toml (hasło z Keychain), kopia `mail-wyslany.eml` w dowodzie.
"""

from __future__ import annotations

import smtplib
import subprocess
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from urllib.parse import unquote, urlparse

from automat import sekret
from automat import stan as st
from automat.agent_wysylki import Stop
from automat.konfiguracja import BladKonfiguracji

PLIK_TRESCI = "mail-do-pracodawcy.md"


def wiadomosc(kon, teczka: Path, kanal_url: str, pliki: dict) -> EmailMessage:
    """Wiadomość gotowa do wysyłki; brak adresu, treści albo nadawcy to Stop."""
    if not wlaczona(kon):
        raise Stop("mail: kanał poczty wyłączony (ustaw [poczta] wlaczona = true w wysylka-mac.toml)")
    adres = unquote(urlparse(kanal_url).path).strip()
    if "@" not in adres:
        raise Stop(f"mail: brak adresu odbiorcy w {kanal_url[:80]}")
    plik = teczka / PLIK_TRESCI
    if not plik.is_file():
        raise Stop(f"mail: brak pliku {PLIK_TRESCI} w teczce")
    linie = plik.read_text(encoding="utf-8").splitlines()
    if not linie or not linie[0].lower().startswith(("temat:", "subject:")):
        raise Stop(f"mail: pierwsza linia {PLIK_TRESCI} to nie „Temat: …”")
    nadawca = (kon.dane.get("poczta") or {}).get("nadawca", "")
    if "@" not in nadawca:
        raise Stop("mail: brak [poczta] nadawca w wysylka-mac.toml")
    m = EmailMessage()
    m["From"], m["To"] = nadawca, adres
    m["Subject"] = linie[0].split(":", 1)[1].strip()
    m["Date"], m["Message-ID"] = (
        formatdate(localtime=True),
        make_msgid(domain=nadawca.split("@")[1]),
    )
    m.set_content("\n".join(linie[1:]).strip() + "\n")
    for nazwa, p in pliki.items():
        m.add_attachment(
            Path(p["sciezka"]).read_bytes(),
            maintype="application",
            subtype="pdf",
            filename=nazwa,
        )
    return m


def wlaczona(kon) -> bool:
    """Kanał „mail” działa tylko przy `[poczta] wlaczona = true`; bez tego pola: włączony, gdy sekcja ma `host`."""
    ust = kon.dane.get("poczta") or {}
    if "wlaczona" in ust and not isinstance(ust["wlaczona"], bool):
        raise BladKonfiguracji("poczta.wlaczona musi być true albo false (bez cudzysłowu)")
    return bool(ust.get("wlaczona", bool(ust.get("host"))))


def haslo(kon, uruchom=subprocess.run) -> str:
    """Hasło SMTP: `[poczta] haslo` (keychain:/plik:/env:) albo Keychain z `haslo_keychain`."""
    wskazanie = (kon.dane.get("poczta") or {}).get("haslo", "")
    if wskazanie:
        try:
            return sekret.odczytaj(wskazanie)
        except sekret.BladSekretu as e:
            raise Stop(f"mail: {e}") from None
    nazwa = (kon.dane.get("poczta") or {}).get("haslo_keychain", "")
    w = uruchom(
        ["security", "find-generic-password", "-s", nazwa, "-w"],
        capture_output=True,
        text=True,
        check=False,
    )
    if not nazwa or w.returncode != 0 or not (w.stdout or "").strip():
        raise Stop("mail: brak hasła SMTP w Keychain")
    return w.stdout.strip()


def wyslij(p, d: dict, pliki: dict, kat: Path, smtp=smtplib.SMTP_SSL) -> tuple:
    """(stan, powód) dla kanału mail; `p` to Przebieg (tryb, klient, wynik)."""
    m = wiadomosc(p.kon, p.teczka, d.get("kanal_url", ""), pliki)
    p.wynik["adres_start"] = d.get("kanal_url", "")
    p.wynik["pola"] = [
        {
            "etykieta": k,
            "typ": "mail",
            "wymagane": True,
            "wartosc": str(m[k])[:160],
            "tylko_odczyt": False,
        }
        for k in ("From", "To", "Subject")
    ]
    p.wynik["pliki"] = [
        {
            "nazwa": n,
            "rozmiar_dysk": x["rozmiar"],
            "potwierdzony": True,
            "opis": "załącznik wiadomości",
        }
        for n, x in pliki.items()
    ]
    if p.z["tryb"] == "proba":
        (kat / "mail-proba.eml").write_bytes(bytes(m))
        p.wynik["pliki_dowodu"].append("mail-proba.eml")
        return (
            st.PROBA,
            f"próba maila do {m['To']}: wiadomość w dowodzie, nic nie wysłano",
        )
    ust = p.kon.dane.get("poczta") or {}
    tajne = haslo(p.kon)
    try:  # logowanie przed „klikam”: błąd tutaj znaczy, że nic nie wyszło
        polaczenie = smtp(ust.get("host", ""), int(ust.get("port", 465)), timeout=60)
        polaczenie.login(m["From"], tajne)
    except (smtplib.SMTPException, OSError) as e:
        raise Stop(f"mail: logowanie SMTP nieudane: {str(e)[:160]}") from e
    with polaczenie as s:
        p.klient.klikam(p.z["id"])
        p.wynik["kliknieto_wyslij"] = True
        try:
            odrzuceni = s.send_message(m)
        except (smtplib.SMTPException, OSError) as e:
            return (
                st.WYSLANA_NIEPOTW,
                f"mail: błąd SMTP w trakcie wysyłki: {str(e)[:160]}",
            )
    (kat / "mail-wyslany.eml").write_bytes(bytes(m))
    p.wynik["pliki_dowodu"].append("mail-wyslany.eml")
    if odrzuceni:
        return (
            st.WYSLANA_NIEPOTW,
            f"mail: serwer odrzucił odbiorców {list(odrzuceni)[:3]}",
        )
    p.wynik["potwierdzenie"] = {
        "znalezione": True,
        "cytat": f"SMTP przyjął wiadomość {m['Message-ID']}",
    }
    return st.WYSLANA, f"mail wysłany do {m['To']}"
