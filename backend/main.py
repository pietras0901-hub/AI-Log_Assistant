"""AI Log Assistant — backend FastAPI.

Udostępnia endpointy konsumowane przez aplikację Flutter:
    GET /logs               — lista logów (opcjonalny filtr poziomu)
    GET /logs/{id}          — szczegóły pojedynczego wpisu
    POST /logs              — dodanie wpisu (wyłącznie n8n, klucz X-API-Key)
    POST /zgloszenia        — deduplikacja zdarzeń (wyłącznie n8n, klucz X-API-Key)
    POST /login            — logowanie, zwraca token JWT (ważny 8 h)

Uwierzytelnianie: patrz auth.py. Konfiguracja w pliku backend/.env.
Składowanie wpisów: patrz baza.py (SQLite, plik backend/dane.db).

Uruchomienie (z katalogu backend/):
    uvicorn main:app --reload --host 0.0.0.0 --port 8000

Dokumentacja interaktywna: http://localhost:8000/docs
"""

import hashlib
import threading
from datetime import datetime, timezone
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

import baza
from auth import (
    blad_401,
    sprawdz_dane_logowania,
    wymagaj_klucza,
    wymagaj_tokenu_lub_klucza,
    wystaw_token,
    OKNO_DEDUPLIKACJI,
    WAZNOSC_TOKENU,
)
from models import (
    Logowanie,
    LogEntry,
    NoweZgloszenie,
    NowyLog,
    PoziomWaznosci,
    Token,
    WynikZgloszenia,
    Zgloszenie,
)
from sample_data import PRZYKLADOWE_LOGI

# Wpisy logów przechowywane są trwale w bazie SQLite. Dane przykładowe
# trafiają do niej tylko wtedy, gdy baza jest pusta, czyli przy pierwszym
# uruchomieniu — kolejne restarty nie naruszają zgromadzonych zdarzeń.
baza.przygotuj(PRZYKLADOWE_LOGI)

# Rejestr zgłoszeń do deduplikacji (POST /zgloszenia) pozostaje w pamięci
# procesu. Dotyczy on wyłącznie okna OKNO_DEDUPLIKACJI_MIN, więc jego
# zawartość traci znaczenie po kilkunastu minutach; trwałe składowanie
# danych o takim czasie życia byłoby kosztem bez korzyści.
ZGLOSZENIA: list[Zgloszenie] = []

# Endpointy synchroniczne działają w puli wątków, a operacje na zgłoszeniach
# są złożone (odczytaj, zwiększ licznik, zaktualizuj powiązany wpis).
# Blokada zapewnia niepodzielność takiej sekwencji jako całości.
_BLOKADA = threading.Lock()

app = FastAPI(
    title="AI Log Assistant API",
    description="Backend do monitorowania logów systemowych z analizą AI "
    "(CyberTech Solutions).",
    version="1.1.0",
)

# CORS — pozwala na połączenia z aplikacji mobilnej / webowej w czasie dev.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["meta"])
def root() -> dict:
    """Prosty health-check oraz spis dostępnych endpointów."""
    return {
        "service": "AI Log Assistant API",
        "status": "ok",
        "endpoints": ["/login", "/logs", "/logs/{id}", "/zgloszenia", "/docs"],
    }


@app.post("/login", response_model=Token, tags=["auth"])
def logowanie(dane: Logowanie) -> Token:
    """Weryfikuje użytkownika i hasło, zwraca token JWT ważny 8 godzin."""
    if not sprawdz_dane_logowania(dane.uzytkownik, dane.haslo):
        raise blad_401("Nieprawidłowa nazwa użytkownika lub hasło.")
    return Token(
        access_token=wystaw_token(dane.uzytkownik),
        token_type="bearer",
        wygasa_za=int(WAZNOSC_TOKENU.total_seconds()),
    )


@app.get(
    "/logs",
    response_model=list[LogEntry],
    tags=["logs"],
    dependencies=[Depends(wymagaj_tokenu_lub_klucza)],
)
def lista_logow(
    poziom_waznosci: PoziomWaznosci | None = Query(
        default=None,
        description="Opcjonalny filtr poziomu ważności.",
    ),
) -> list[LogEntry]:
    """Zwraca listę logów, opcjonalnie przefiltrowaną po poziomie ważności.

    Wyniki są posortowane malejąco po dacie wpisu (najnowsze na górze);
    sortowanie i filtrowanie wykonuje baza danych.
    """
    return baza.wszystkie(poziom_waznosci)


@app.get(
    "/logs/{log_id}",
    response_model=LogEntry,
    tags=["logs"],
    dependencies=[Depends(wymagaj_tokenu_lub_klucza)],
)
def szczegoly_logu(log_id: int) -> LogEntry:
    """Zwraca szczegóły pojedynczego wpisu lub 404, gdy nie istnieje."""
    wpis = baza.o_id(log_id)
    if wpis is None:
        raise HTTPException(
            status_code=404,
            detail=f"Log o id={log_id} nie został znaleziony.",
        )
    return wpis


@app.post(
    "/logs",
    response_model=LogEntry,
    status_code=201,
    tags=["logs"],
    dependencies=[Depends(wymagaj_klucza)],
)
def dodaj_log(nowy: NowyLog) -> LogEntry:
    """Przyjmuje zdarzenie wraz z diagnozą AI przesłane przez workflow n8n.

    Identyfikator nadaje baza danych, a brak znacznika czasu oznacza
    chwilę przyjęcia wpisu przez backend.
    """
    with _BLOKADA:
        data_wpisu = nowy.data_wpisu or datetime.now(timezone.utc)
        liczba_wystapien = 1
        data_ostatniego = data_wpisu

        # Nieznany odcisk (np. rejestr zgłoszeń wyczyszczony restartem)
        # nie blokuje zapisu — wpis powstaje wtedy jak dotąd, z licznikiem 1.
        zgloszenie = _znajdz_zgloszenie(nowy.odcisk) if nowy.odcisk else None
        if zgloszenie is not None:
            liczba_wystapien = zgloszenie.liczba_wystapien
            data_ostatniego = zgloszenie.data_ostatniego_wystapienia
            # Datą wpisu jest moment pierwszego wystąpienia zdarzenia, a nie
            # chwila zapisu. Między zgłoszeniem a zapisem mija czas odpowiedzi
            # modelu (kilkanaście sekund), więc bez tej korekty wpis miałby
            # datę późniejszą od ostatniego wystąpienia. Jawny znacznik czasu
            # przysłany w żądaniu ma pierwszeństwo.
            if nowy.data_wpisu is None:
                data_wpisu = zgloszenie.data_pierwszego_wystapienia

        wpis = baza.dodaj(
            maszyna_nazwa=nowy.maszyna_nazwa,
            opis_bledu=nowy.opis_bledu,
            rekomendacja_ai=nowy.rekomendacja_ai,
            poziom_waznosci=nowy.poziom_waznosci,
            data_wpisu=data_wpisu,
            liczba_wystapien=liczba_wystapien,
            data_ostatniego_wystapienia=data_ostatniego,
        )

        if zgloszenie is not None:
            zgloszenie.log_id = wpis.id
    return wpis


# --- Deduplikacja zdarzeń ----------------------------------------------------


def oblicz_odcisk(maszyna_nazwa: str, opis_bledu: str) -> str:
    """SHA-256 z nazwy maszyny i opisu błędu po normalizacji.

    Normalizacja: białe znaki na brzegach usunięte, wielkość liter bez
    znaczenia (casefold). Separator \\x1f zapobiega kolizjom typu
    ("ab", "c") vs ("a", "bc").
    """
    tresc = "\x1f".join(
        wartosc.strip().casefold() for wartosc in (maszyna_nazwa, opis_bledu)
    )
    return hashlib.sha256(tresc.encode("utf-8")).hexdigest()


def _znajdz_zgloszenie(odcisk: str, od: datetime | None = None) -> Zgloszenie | None:
    """Najnowsze zgłoszenie o danym odcisku; z `od` — tylko ostatnio widziane
    nie wcześniej niż `od`. Wywoływać pod _BLOKADA."""
    for zgloszenie in reversed(ZGLOSZENIA):
        if zgloszenie.odcisk != odcisk:
            continue
        if od is None or zgloszenie.data_ostatniego_wystapienia >= od:
            return zgloszenie
        return None
    return None


@app.post(
    "/zgloszenia",
    response_model=WynikZgloszenia,
    tags=["zgloszenia"],
    dependencies=[Depends(wymagaj_klucza)],
)
def zglos_zdarzenie(zdarzenie: NoweZgloszenie) -> WynikZgloszenia:
    """Rejestruje zdarzenie i informuje, czy jest nowe, czy powtórzone.

    Powtórzenie to zgłoszenie o tym samym odcisku, którego ostatnie
    wystąpienie mieści się w oknie OKNO_DEDUPLIKACJI_MIN. Każde powtórzenie
    przesuwa okno (liczone od ostatniego wystąpienia).
    """
    odcisk = oblicz_odcisk(zdarzenie.maszyna_nazwa, zdarzenie.opis_bledu)
    teraz = datetime.now(timezone.utc)

    with _BLOKADA:
        zgloszenie = _znajdz_zgloszenie(odcisk, od=teraz - OKNO_DEDUPLIKACJI)
        if zgloszenie is None:
            ZGLOSZENIA.append(
                Zgloszenie(
                    odcisk=odcisk,
                    maszyna_nazwa=zdarzenie.maszyna_nazwa,
                    opis_bledu=zdarzenie.opis_bledu,
                    poziom_waznosci=zdarzenie.poziom_waznosci,
                    data_pierwszego_wystapienia=teraz,
                    data_ostatniego_wystapienia=teraz,
                )
            )
            return WynikZgloszenia(nowe=True, odcisk=odcisk, liczba_wystapien=1)

        zgloszenie.liczba_wystapien += 1
        zgloszenie.data_ostatniego_wystapienia = teraz
        # Jeżeli zgłoszenie doczekało się już wpisu w bazie, powtórzenie
        # aktualizuje jego licznik i datę ostatniego wystąpienia.
        if zgloszenie.log_id is not None:
            baza.zaktualizuj_licznik(
                zgloszenie.log_id, zgloszenie.liczba_wystapien, teraz
            )
        return WynikZgloszenia(
            nowe=False, odcisk=odcisk, liczba_wystapien=zgloszenie.liczba_wystapien
        )
