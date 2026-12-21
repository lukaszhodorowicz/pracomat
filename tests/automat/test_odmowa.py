"""Rozpoznawanie odmowy portalu (faza 2): dosłowna strona Cloudflare, 429, Access Denied, nietypowa aktywność; zwykłe strony nie."""

import unittest

import pomoc  # noqa: F401 — ścieżka repozytorium
from automat import kontrola_formularza as kf
from automat import odmowa_portalu as op
from automat import sesja_portalu as sp

# Dosłowny tekst zmierzony na serwerze (zwiad 0.4, 08.11): pracuj.pl w Chrome sterowanym przez CDP.
CLOUDFLARE_TYTUL = "Cierpliwości..."
CLOUDFLARE_TRESC = (
    "pracuj.pl\nPrzeprowadzanie weryfikacji zabezpieczeń\n"
    "Ta witryna jest chroniona przed złośliwymi botami. Trwa sprawdzanie, czy połączenie jest bezpieczne.\n"
    "Wydajność i bezpieczeństwo dzięki Cloudflare"
)
OGLOSZENIE = (
    "Marketing Automation Specialist. Zespół obsługuje zbyt wiele zapytań klientów (ponad 429 dziennie), więc szukamy wsparcia. "
    "Opis stanowiska: " + "kampanie e-mail, automatyzacje, analityka. " * 60
)


class TestOdmowa(unittest.TestCase):
    def test_dosłowna_strona_cloudflare_z_pracuj_pl(self):
        self.assertTrue(op.odmowa(CLOUDFLARE_TYTUL, ""))
        self.assertTrue(op.odmowa("", CLOUDFLARE_TRESC))
        self.assertTrue(
            op.powod(CLOUDFLARE_TYTUL, CLOUDFLARE_TRESC).startswith(op.PREFIKS + ": ")
        )

    def test_inne_odmowy(self):
        for tytul, tekst in (
            ("429 Too Many Requests", ""),
            ("", "Access Denied. You don't have permission to access this page."),
            ("Just a moment...", "Checking your browser before accessing"),
            (
                "",
                "Wykryliśmy nietypową aktywność z Twojego adresu. Potwierdź, że to Ty.",
            ),
            ("", "Zbyt wiele zapytań. Spróbuj ponownie później."),
            (
                "",
                "Request blocked. We can't connect to the server for this app or website at this time.",
            ),
            ("", "Verify you are human by completing the action below."),
        ):
            self.assertTrue(op.odmowa(tytul, tekst), (tytul, tekst))

    def test_zwykla_strona_to_nie_odmowa(self):
        for tytul, tekst in (
            (
                "Marketing Automation Specialist | pracuj.pl",
                "Aplikuj. Zakres obowiązków: kampanie e-mail.",
            ),
            ("Kanał informacji | LinkedIn", "Strona główna Moja sieć Praca Wiadomości"),
            ("", ""),
        ):
            self.assertEqual(op.odmowa(tytul, tekst), "", (tytul, tekst))

    def test_dlugi_opis_oferty_z_podobna_fraza_nie_zatrzymuje(self):
        """Tylko krótki tekst to komunikat odmowy: opis oferty z „zbyt wiele” nie może zatrzymać biegu."""
        self.assertGreater(len(OGLOSZENIE), op.MAKS_TEKST)
        self.assertEqual(op.odmowa("Marketing Automation Specialist", OGLOSZENIE), "")

    def test_krotka_zwykla_tresc_z_429_albo_cierpliwoscia_to_nie_odmowa(self):
        self.assertEqual(op.powod("", "Kontakt: tel. +48 22 429 10 10, ul. Prosta 5"), "")
        self.assertEqual(op.powod("", "Prosimy o chwilę cierpliwości, trwa wysyłanie"), "")
        self.assertTrue(op.powod("", "HTTP 429"))
        self.assertTrue(op.powod("429 Too Many Requests", ""))

    def test_wzorzec_odmowa_dostepny_w_kontroli_formularza(self):
        self.assertIs(kf.ODMOWA, op.ODMOWA)

    def test_zatrzymanie_strony_zna_odmowe_z_tytulu_i_tekstu(self):
        spis = {
            "adres": "https://www.pracuj.pl/",
            "tytul": CLOUDFLARE_TYTUL,
            "captcha": [],
            "bledy": [],
            "haslo": False,
        }
        self.assertTrue(kf.zatrzymanie_strony(spis).startswith(op.PREFIKS))
        spis["tytul"] = "pracuj.pl"
        self.assertTrue(
            kf.zatrzymanie_strony(spis, CLOUDFLARE_TRESC).startswith(op.PREFIKS)
        )
        self.assertEqual(kf.zatrzymanie_strony(spis, "Zwykła strona"), "")

    def test_odmowa_wygrywa_z_captcha_takze_w_trybie_recznym(self):
        spis = {
            "adres": "https://x.pl/",
            "tytul": "Just a moment...",
            "captcha": ["challenges.cloudflare.com"],
        }
        powod = kf.zatrzymanie_strony(spis)
        self.assertTrue(powod.startswith(op.PREFIKS))
        self.assertFalse(
            powod.startswith("captcha")
        )  # tryb ręczny pomija tylko powody zaczynające się od „captcha”

    def test_zwykle_zatrzymania_dzialaja_jak_przedtem(self):
        self.assertTrue(
            kf.zatrzymanie_strony(
                {"adres": "https://x.pl/", "captcha": ["recaptcha"]}
            ).startswith("captcha")
        )
        self.assertIn(
            "ekran logowania",
            kf.zatrzymanie_strony({"adres": "https://x.pl/logowanie"}),
        )
        self.assertEqual(kf.zatrzymanie_strony({"adres": "https://x.pl/oferta"}), "")


class TestSesjaPortalu(unittest.TestCase):
    def test_zalogowany_kanal_linkedin_z_alertem_to_zywa_sesja(self):
        spis = {
            "adres": "https://www.linkedin.com/feed/",
            "tytul": "Kanał informacji | LinkedIn",
            "haslo": False,
            "bledy": ["Dodaj zdjęcie"],
            "captcha": [],
        }
        self.assertEqual(sp.powod_sesji(spis, "Strona główna", "linkedin"), "")

    def test_ekran_logowania_to_wygasla_sesja_z_poleceniem(self):
        spis = {
            "adres": "https://www.linkedin.com/login",
            "tytul": "Zaloguj się",
            "haslo": True,
        }
        powod = sp.powod_sesji(spis, "", "linkedin")
        self.assertIn("sesja linkedin wygasła", powod)
        self.assertIn("python3 -m automat.chrome_logowanie --system linkedin", powod)

    def test_pole_hasla_bez_adresu_logowania_tez_to_brak_sesji(self):
        self.assertIn(
            "wygasła",
            sp.powod_sesji(
                {"adres": "https://www.pracuj.pl/", "haslo": True}, "", "pracuj"
            ),
        )

    def test_odmowa_ma_pierwszenstwo(self):
        spis = {
            "adres": "https://www.pracuj.pl/logowanie",
            "tytul": CLOUDFLARE_TYTUL,
            "haslo": True,
        }
        self.assertTrue(
            sp.powod_sesji(spis, CLOUDFLARE_TRESC, "pracuj").startswith(op.PREFIKS)
        )


if __name__ == "__main__":
    unittest.main()
