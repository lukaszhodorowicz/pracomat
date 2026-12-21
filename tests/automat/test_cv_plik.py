"""Tekst z wgranego pliku CV (`automat/cv_plik.py`): PDF, profil LinkedIn w PDF i DOCX z próbek zmyślonych, bez programów systemowych."""

import io
import zipfile

import pytest
import probki_cv as probki

from automat import cv_plik


def test_pdf_oddaje_tekst_wszystkich_stron_w_kolejnosci():
    tekst = cv_plik.tekst_z_pliku("cv.pdf", probki.pdf([probki.LINIE_CV[:3], probki.LINIE_CV[3:]]))
    pozycje = [tekst.index(linia) for linia in probki.LINIE_CV]
    assert pozycje == sorted(pozycje)


def test_profil_linkedin_w_pdf_traci_numery_stron_a_zostawia_tresc():
    strony = [["Jan Testowy", "Podsumowanie", "Buduje automatyzacje od 2019 roku", "Page 1 of 2"],
              ["Doswiadczenie", "Firma Zmyslona - Marketing Manager", "Page 2 of 2"]]
    tekst = cv_plik.tekst_z_pliku("Profile.pdf", probki.pdf(strony))
    assert "Page 1 of 2" not in tekst and "Page 2 of 2" not in tekst
    assert "Buduje automatyzacje od 2019 roku" in tekst and "Firma Zmyslona - Marketing Manager" in tekst


def test_docx_oddaje_naglowek_akapity_i_tabele_bez_podwojonej_tresci():
    dane = probki.docx(
        ["Jan Testowy", "Zażółć gęślą jaźń: 7 lat w marketingu"],
        naglowek="jan.testowy@example.com",
        tabela=[["Narzędzie", "Poziom"], ["HubSpot", "zaawansowany"]],
        zastepcza="Pole tekstowe z certyfikatem",
    )
    tekst = cv_plik.tekst_z_pliku("cv.docx", dane)
    linie = tekst.splitlines()
    assert linie[0] == "jan.testowy@example.com"  # nagłówek strony przed treścią
    assert "Zażółć gęślą jaźń: 7 lat w marketingu" in linie
    assert linie.index("HubSpot") < linie.index("zaawansowany")
    assert tekst.count("Pole tekstowe z certyfikatem") == 1  # treść zastępcza mc:Fallback nie dubluje


def _zip(nazwa: str, tresc: str) -> bytes:
    bufor = io.BytesIO()
    with zipfile.ZipFile(bufor, "w") as z:
        z.writestr(nazwa, tresc)
    return bufor.getvalue()


def test_rodzaj_pliku_poznaje_po_zawartosci_a_nie_po_nazwie():
    assert "Jan Testowy" in cv_plik.tekst_z_pliku("cv.docx", probki.pdf([probki.LINIE_CV]))
    assert "Jan Testowy" in cv_plik.tekst_z_pliku("bez-rozszerzenia", probki.docx(probki.LINIE_CV))


@pytest.mark.parametrize(
    ("nazwa", "dane", "fragment"),
    [
        ("cv.pdf", b"", "Wybierz plik"),
        ("cv.txt", b"zwykly tekst " * 10, "PDF i DOCX"),
        ("cv.doc", b"\xd0\xcf\x11\xe0stary word" * 5, ".docx"),
        ("skan.pdf", None, "nie ma tekstu"),
        ("zepsuty.pdf", b"%PDF-1.4\nto nie jest pdf", "Nie mogę odczytać"),
        ("zepsuty.docx", b"PK\x03\x04to nie jest zip", "Nie mogę odczytać"),
        ("obcy.docx", None, "nie jest dokument Word"),
        ("za-duzy.pdf", b"%PDF-" + b"0" * cv_plik.MAKS_PLIK, "za duży"),
    ],
)
def test_klopot_z_plikiem_to_zdanie_dla_czlowieka(nazwa, dane, fragment):
    if nazwa == "skan.pdf":
        dane = probki.pdf([[]])  # strona bez tekstu, jak skan
    if nazwa == "obcy.docx":
        dane = _zip("arkusz.xml", "<a/>")
    with pytest.raises(cv_plik.BladPliku) as blad:
        cv_plik.tekst_z_pliku(nazwa, dane)
    assert fragment in str(blad.value)


def test_docx_z_deklaracja_encji_jest_odrzucany():
    zly = _zip("word/document.xml", '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaa">]><d>&a;</d>')
    with pytest.raises(cv_plik.BladPliku, match="nietypową budowę"):
        cv_plik.tekst_z_pliku("cv.docx", zly)


def test_multipart_oddaje_pola_i_bajty_pliku_bez_zmian():
    bajty = bytes(range(256)) + b"\r\n--nie-granica\r\n" + probki.pdf([probki.LINIE_CV])
    typ, cialo = probki.multipart({"znacznik": "abc", "uwaga": "zażółć"}, ("plik", "moje cv.pdf", bajty))
    pola = cv_plik.pola_formularza(typ, cialo)
    assert pola["znacznik"] == ["abc"] and pola["uwaga"] == ["zażółć"]
    assert pola["plik"] == [bajty] and pola["plik.nazwa"] == ["moje cv.pdf"]


def test_zwykly_formularz_dalej_czyta_sie_jak_dotad():
    pola = cv_plik.pola_formularza("application/x-www-form-urlencoded", "a=1&a=2&pusty=&b=za%C5%BC".encode())
    assert pola == {"a": ["1", "2"], "pusty": [""], "b": ["zaż"]}
