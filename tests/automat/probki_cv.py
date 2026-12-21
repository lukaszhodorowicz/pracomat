"""Zmyślone próbki plików CV do testów: PDF i DOCX składane w pamięci, bez plików binarnych w repozytorium."""

import io
import zipfile

LINIE_CV = [
    "Jan Testowy",
    "Specjalista ds. automatyzacji marketingu",
    "Firma Zmyslona Sp. z o.o., 2021-2024",
    "Prowadzil kampanie e-mail dla 12 klientow",
    "Jezyki: angielski C1, niemiecki B1",
]
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def pdf(strony: list) -> bytes:
    """PDF z jedną czcionką Helvetica; `strony` to lista stron, każda to lista linii tekstu (znaki Latin-1)."""
    obiekty = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    numery_stron = []
    for linie in strony:
        tresc = ["BT /F1 12 Tf 72 760 Td"]
        for linia in linie:
            bezpieczna = linia.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            tresc.append(f"({bezpieczna}) Tj 0 -18 Td")
        strumien = "\n".join([*tresc, "ET"]).encode("latin-1")
        obiekty.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(strumien), strumien))
        nr_tresci = len(obiekty)
        obiekty.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % nr_tresci
        )
        numery_stron.append(len(obiekty))
    dzieci = " ".join(f"{n} 0 R" for n in numery_stron).encode()
    obiekty[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (dzieci, len(numery_stron))
    wynik, pozycje = io.BytesIO(), []
    wynik.write(b"%PDF-1.4\n")
    for i, obiekt in enumerate(obiekty, 1):
        pozycje.append(wynik.tell())
        wynik.write(b"%d 0 obj\n%s\nendobj\n" % (i, obiekt))
    xref = wynik.tell()
    wynik.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(obiekty) + 1))
    for p in pozycje:
        wynik.write(b"%010d 00000 n \n" % p)
    wynik.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(obiekty) + 1, xref))
    return wynik.getvalue()


def _akapit(tekst: str) -> str:
    return f"<w:p><w:r><w:t xml:space=\"preserve\">{tekst}</w:t></w:r></w:p>"


def docx(akapity: list, *, naglowek: str = "", tabela: list | None = None, zastepcza: str = "") -> bytes:
    """DOCX z akapitami; opcjonalnie nagłówek strony, tabela (lista wierszy komórek) i treść zastępcza `mc:Fallback`."""
    cialo = "".join(_akapit(a) for a in akapity)
    if tabela:
        cialo += "<w:tbl>" + "".join(
            "<w:tr>" + "".join(f"<w:tc>{_akapit(k)}</w:tc>" for k in wiersz) + "</w:tr>" for wiersz in tabela
        ) + "</w:tbl>"
    if zastepcza:
        cialo += (
            f"<w:p><w:r><mc:AlternateContent><mc:Choice Requires=\"wps\"><w:t>{zastepcza}</w:t></mc:Choice>"
            f"<mc:Fallback><w:t>{zastepcza}</w:t></mc:Fallback></mc:AlternateContent></w:r></w:p>"
        )
    dokument = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W}" xmlns:mc="{MC}"><w:body>{cialo}</w:body></w:document>'
    wynik = io.BytesIO()
    with zipfile.ZipFile(wynik, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", dokument)
        if naglowek:
            z.writestr("word/header1.xml", f'<?xml version="1.0"?><w:hdr xmlns:w="{W}">{_akapit(naglowek)}</w:hdr>')
    return wynik.getvalue()


def multipart(pola: dict, plik: tuple | None = None, granica: str = "----granicaTestowa7f3") -> tuple:
    """(nagłówek Content-Type, treść żądania) formularza z polami tekstowymi i jednym plikiem (pole, nazwa, bajty)."""
    czesci = []
    for nazwa, wartosc in pola.items():
        czesci.append(f'--{granica}\r\nContent-Disposition: form-data; name="{nazwa}"\r\n\r\n{wartosc}\r\n'.encode())
    if plik:
        pole, nazwa, dane = plik
        czesci.append(
            f'--{granica}\r\nContent-Disposition: form-data; name="{pole}"; filename="{nazwa}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n".encode() + dane + b"\r\n"
        )
    czesci.append(f"--{granica}--\r\n".encode())
    return f"multipart/form-data; boundary={granica}", b"".join(czesci)
