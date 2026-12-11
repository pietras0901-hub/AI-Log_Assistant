"""Testy jednostkowe backendu AI Log Assistant.

Wykorzystują klasę TestClient z FastAPI, która wykonuje żądania HTTP
do aplikacji bez uruchamiania serwera Uvicorn.

Poświadczenia testowe oraz ścieżka do bazy generowane są w locie przez
conftest.py (fixture `poswiadczenia` i `klucz`) — testy nie korzystają
z backend/.env ani z backend/dane.db.

Uruchomienie (z katalogu backend/):
    pytest -v
"""

import sqlite3
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import baza
import main
from sample_data import PRZYKLADOWE_LOGI

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def czysty_rejestr():
    """Przywraca bazę i rejestr zgłoszeń do stanu początkowego.

    Baza jest wspólna dla całej aplikacji, więc test dodający wpis
    wpływałby na kolejne testy.
    """
    baza.odtworz(PRZYKLADOWE_LOGI)
    main.ZGLOSZENIA.clear()
    yield
    baza.odtworz(PRZYKLADOWE_LOGI)
    main.ZGLOSZENIA.clear()


def test_health_check_zwraca_status_ok():
    odpowiedz = client.get("/")

    assert odpowiedz.status_code == 200
    assert odpowiedz.json()["status"] == "ok"


def test_lista_zwraca_wszystkie_wpisy(klucz):
    odpowiedz = client.get("/logs", headers=klucz)

    assert odpowiedz.status_code == 200
    assert len(odpowiedz.json()) == len(PRZYKLADOWE_LOGI)


def test_lista_jest_posortowana_malejaco_po_dacie(klucz):
    daty = [wpis["data_wpisu"] for wpis in client.get("/logs", headers=klucz).json()]

    assert daty == sorted(daty, reverse=True)


def test_filtr_zwraca_wylacznie_wskazany_poziom(klucz):
    odpowiedz = client.get("/logs", headers=klucz, params={"poziom_waznosci": "CRITICAL"})

    assert odpowiedz.status_code == 200
    wpisy = odpowiedz.json()
    assert wpisy, "Dane przykładowe powinny zawierać wpisy CRITICAL."
    assert all(wpis["poziom_waznosci"] == "CRITICAL" for wpis in wpisy)


def test_filtr_odrzuca_nieznany_poziom_waznosci(klucz):
    odpowiedz = client.get("/logs", headers=klucz, params={"poziom_waznosci": "FATAL"})

    assert odpowiedz.status_code == 422


def test_szczegoly_istniejacego_wpisu(klucz):
    odpowiedz = client.get("/logs/1", headers=klucz)

    assert odpowiedz.status_code == 200
    assert odpowiedz.json()["id"] == 1


def test_szczegoly_nieistniejacego_wpisu_zwracaja_404(klucz):
    odpowiedz = client.get("/logs/9999", headers=klucz)

    assert odpowiedz.status_code == 404
    assert "9999" in odpowiedz.json()["detail"]


def test_dodanie_wpisu_przez_workflow_n8n(klucz):
    zdarzenie = {
        "maszyna_nazwa": "srv-test-01",
        "opis_bledu": "Przekroczono czas oczekiwania na połączenie z bazą danych.",
        "rekomendacja_ai": "Sprawdź pulę połączeń i obciążenie serwera bazy danych.",
        "poziom_waznosci": "ERROR",
    }

    odpowiedz = client.post("/logs", headers=klucz, json=zdarzenie)

    assert odpowiedz.status_code == 201
    wpis = odpowiedz.json()
    assert wpis["id"] == max(log.id for log in PRZYKLADOWE_LOGI) + 1
    assert wpis["maszyna_nazwa"] == "srv-test-01"
    # Znacznik czasu nadawany jest po stronie backendu, gdy nie przyszedł w żądaniu.
    assert wpis["data_wpisu"] is not None


def test_dodany_wpis_jest_widoczny_na_liscie(klucz):
    zdarzenie = {
        "maszyna_nazwa": "srv-test-02",
        "opis_bledu": "Przepełnienie pamięci podręcznej.",
        "rekomendacja_ai": "Zwiększ limit pamięci lub skróć czas życia kluczy.",
        "poziom_waznosci": "CRITICAL",
    }
    nowy_id = client.post("/logs", headers=klucz, json=zdarzenie).json()["id"]

    identyfikatory = [wpis["id"] for wpis in client.get("/logs", headers=klucz).json()]

    assert nowy_id in identyfikatory


def test_dodanie_wpisu_bez_wymaganego_pola_zwraca_422(klucz):
    odpowiedz = client.post("/logs", headers=klucz, json={"maszyna_nazwa": "srv-test-03"})

    assert odpowiedz.status_code == 422


# --- Trwałość danych --------------------------------------------------------


def test_wpis_jest_zapisany_w_pliku_bazy(klucz):
    """Sprawdza, że wpis trafia na dysk, a nie wyłącznie do pamięci procesu.

    Odczyt wykonuje niezależne połączenie otwarte bezpośrednio na pliku
    bazy, z pominięciem aplikacji — gdyby wpisy żyły tylko w pamięci,
    zapytanie nie znalazłoby żadnego wiersza.
    """
    zdarzenie = {
        "maszyna_nazwa": "srv-test-04",
        "opis_bledu": "Usługa nie odpowiada na sprawdzenie dostępności.",
        "rekomendacja_ai": "Zweryfikuj stan procesu i dostępność portu.",
        "poziom_waznosci": "ERROR",
    }
    nowy_id = client.post("/logs", headers=klucz, json=zdarzenie).json()["id"]

    polaczenie = sqlite3.connect(baza.SCIEZKA_BAZY)
    try:
        wiersz = polaczenie.execute(
            "SELECT maszyna_nazwa FROM logi WHERE id = ?", (nowy_id,)
        ).fetchone()
    finally:
        polaczenie.close()

    assert wiersz is not None
    assert wiersz[0] == "srv-test-04"


# --- Uwierzytelnianie -------------------------------------------------------


def test_lista_bez_naglowka_zwraca_401():
    odpowiedz = client.get("/logs")

    assert odpowiedz.status_code == 401


def test_lista_z_blednym_kluczem_zwraca_401(poswiadczenia):
    odpowiedz = client.get("/logs", headers={"X-API-Key": poswiadczenia.api_key + "-bledny"})

    assert odpowiedz.status_code == 401


def test_logowanie_poprawnymi_danymi_zwraca_token(poswiadczenia):
    odpowiedz = client.post(
        "/login", json={"uzytkownik": poswiadczenia.uzytkownik, "haslo": poswiadczenia.haslo}
    )

    assert odpowiedz.status_code == 200
    assert odpowiedz.json()["access_token"]


def test_logowanie_blednym_haslem_zwraca_401(poswiadczenia):
    odpowiedz = client.post(
        "/login", json={"uzytkownik": poswiadczenia.uzytkownik, "haslo": poswiadczenia.haslo + "-bledne"}
    )

    assert odpowiedz.status_code == 401


def test_lista_z_tokenem_z_logowania_zwraca_200(poswiadczenia):
    token = client.post(
        "/login", json={"uzytkownik": poswiadczenia.uzytkownik, "haslo": poswiadczenia.haslo}
    ).json()["access_token"]

    odpowiedz = client.get("/logs", headers={"Authorization": f"Bearer {token}"})

    assert odpowiedz.status_code == 200


# --- Deduplikacja zdarzeń ---------------------------------------------------


ZGLOSZENIE = {
    "maszyna_nazwa": "srv-test-10",
    "opis_bledu": "Brak miejsca na dysku /var.",
    "poziom_waznosci": "ERROR",
}


def test_pierwsze_zgloszenie_jest_nowe(klucz):
    odpowiedz = client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE)

    assert odpowiedz.status_code == 200
    wynik = odpowiedz.json()
    assert wynik["nowe"] is True
    assert wynik["liczba_wystapien"] == 1
    assert len(wynik["odcisk"]) == 64


def test_powtorzone_zgloszenie_zwieksza_licznik(klucz):
    pierwsze = client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE).json()
    drugie = client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE).json()

    assert drugie["nowe"] is False
    assert drugie["liczba_wystapien"] == 2
    assert drugie["odcisk"] == pierwsze["odcisk"]


def test_inna_tresc_bledu_tworzy_nowe_zgloszenie(klucz):
    pierwsze = client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE).json()
    inne = client.post(
        "/zgloszenia", headers=klucz, json={**ZGLOSZENIE, "opis_bledu": "Brak miejsca na dysku /home."}
    ).json()

    assert inne["nowe"] is True
    assert inne["liczba_wystapien"] == 1
    assert inne["odcisk"] != pierwsze["odcisk"]


def test_wielkosc_liter_i_spacje_na_brzegach_nie_zmieniaja_odcisku(klucz):
    pierwsze = client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE).json()
    wariant = {
        **ZGLOSZENIE,
        "maszyna_nazwa": "  SRV-Test-10\t",
        "opis_bledu": " brak MIEJSCA na dysku /VAR.  ",
    }
    drugie = client.post("/zgloszenia", headers=klucz, json=wariant).json()

    assert drugie["nowe"] is False
    assert drugie["odcisk"] == pierwsze["odcisk"]
    assert drugie["liczba_wystapien"] == 2


def test_wpis_z_odciskiem_pokazuje_licznik_zgloszenia(klucz):
    client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE)
    odcisk = client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE).json()["odcisk"]

    wpis = client.post(
        "/logs",
        headers=klucz,
        json={**ZGLOSZENIE, "rekomendacja_ai": "Wyczyść stare logi.", "odcisk": odcisk},
    )

    assert wpis.status_code == 201
    assert wpis.json()["liczba_wystapien"] == 2

    # Kolejne powtórzenie aktualizuje także powiązany wpis.
    client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE)
    szczegoly = client.get(f"/logs/{wpis.json()['id']}", headers=klucz).json()
    assert szczegoly["liczba_wystapien"] == 3
    assert szczegoly["data_ostatniego_wystapienia"] >= szczegoly["data_wpisu"]


def test_data_wpisu_nie_jest_pozniejsza_niz_ostatnie_wystapienie(klucz):
    """Wpis powiązany ze zgłoszeniem datowany jest pierwszym wystąpieniem.

    Między zgłoszeniem zdarzenia a zapisem wpisu mija czas odpowiedzi modelu.
    Gdyby datą wpisu była chwila zapisu, zdarzenie miałoby ostatnie
    wystąpienie wcześniejsze niż własna data — co dla użytkownika jest
    sprzecznością.
    """
    client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE)
    odcisk = client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE).json()["odcisk"]

    wpis = client.post(
        "/logs",
        headers=klucz,
        json={**ZGLOSZENIE, "rekomendacja_ai": "Wyczyść stare logi.", "odcisk": odcisk},
    ).json()

    assert wpis["data_wpisu"] <= wpis["data_ostatniego_wystapienia"]


def test_zgloszenie_bez_klucza_uslugi_zwraca_401():
    odpowiedz = client.post("/zgloszenia", json=ZGLOSZENIE)

    assert odpowiedz.status_code == 401


def test_zgloszenie_po_uplywie_okna_jest_nowe(klucz):
    client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE)
    # Cofnięcie ostatniego wystąpienia poza okno deduplikacji.
    main.ZGLOSZENIA[-1].data_ostatniego_wystapienia -= main.OKNO_DEDUPLIKACJI + timedelta(seconds=1)

    wynik = client.post("/zgloszenia", headers=klucz, json=ZGLOSZENIE).json()

    assert wynik["nowe"] is True
    assert wynik["liczba_wystapien"] == 1
