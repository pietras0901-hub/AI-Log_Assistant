"""Konfiguracja i uwierzytelnianie backendu AI Log Assistant.

Dwa mechanizmy:
    * klucz usługi — nagłówek ``X-API-Key`` (klient maszynowy, czyli n8n),
    * token użytkownika — JWT z ``POST /login`` w nagłówku
      ``Authorization: Bearer <token>`` (człowiek, np. aplikacja Flutter).

Zmienne wczytywane są z pliku ``backend/.env`` (python-dotenv). Zmienne
ustawione już w środowisku procesu mają pierwszeństwo przed plikiem.
Wartości tych zmiennych nigdy nie są wypisywane.
"""

import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import jwt
from dotenv import load_dotenv
from fastapi import HTTPException, Security, status
from fastapi.security import (
    APIKeyHeader,
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

# --- Konfiguracja ----------------------------------------------------------

WYMAGANE_ZMIENNE = ("API_KEY", "UZYTKOWNIK", "HASLO_HASH", "JWT_SECRET")

JWT_ALGORYTM = "HS256"
WAZNOSC_TOKENU = timedelta(hours=8)


def _wczytaj_konfiguracje() -> dict[str, str]:
    """Wczytuje zmienne z .env i kończy start, gdy którejś brakuje.

    POMIN_PLIK_ENV=1 wyłącza czytanie pliku .env — konfiguracja pochodzi
    wtedy wyłącznie ze środowiska procesu (używane przez testy).
    """
    if os.getenv("POMIN_PLIK_ENV") != "1":
        load_dotenv(Path(__file__).resolve().parent / ".env")

    konfiguracja = {nazwa: os.getenv(nazwa, "").strip() for nazwa in WYMAGANE_ZMIENNE}
    brakujace = [nazwa for nazwa, wartosc in konfiguracja.items() if not wartosc]
    if brakujace:
        sys.exit(
            "BŁĄD KONFIGURACJI: brak lub pusta wartość zmiennych: "
            + ", ".join(brakujace)
            + ".\nUzupełnij plik backend/.env (wzór: backend/.env.example). "
            "Skrót hasła wygenerujesz poleceniem: python haslo.py"
        )

    # Uszkodzony skrót wykryj od razu, a nie dopiero przy pierwszym logowaniu.
    try:
        bcrypt.checkpw(b"test", konfiguracja["HASLO_HASH"].encode())
    except ValueError:
        sys.exit(
            "BŁĄD KONFIGURACJI: HASLO_HASH nie jest poprawnym skrótem bcrypt.\n"
            "Wygeneruj go poleceniem: python haslo.py"
        )

    return konfiguracja


_KONFIG = _wczytaj_konfiguracje()


OKNO_DEDUPLIKACJI_DOMYSLNE_MIN = 15


def _wczytaj_okno_deduplikacji() -> timedelta:
    """Okno deduplikacji zgłoszeń (OKNO_DEDUPLIKACJI_MIN, w minutach).

    Zmienna jest opcjonalna — gdy jej brak, obowiązuje 15 minut.
    Wartość niebędąca dodatnią liczbą całkowitą przerywa start.
    """
    surowa = os.getenv("OKNO_DEDUPLIKACJI_MIN", "").strip()
    if not surowa:
        return timedelta(minutes=OKNO_DEDUPLIKACJI_DOMYSLNE_MIN)
    try:
        minuty = int(surowa)
    except ValueError:
        minuty = 0
    if minuty <= 0:
        sys.exit(
            "BŁĄD KONFIGURACJI: OKNO_DEDUPLIKACJI_MIN musi być dodatnią liczbą "
            "całkowitą (minuty) albo zostać pominięta (domyślnie 15)."
        )
    return timedelta(minutes=minuty)


OKNO_DEDUPLIKACJI = _wczytaj_okno_deduplikacji()


# --- Schematy bezpieczeństwa (przycisk Authorize w Swagger UI) -------------

# auto_error=False — brak nagłówka obsługujemy sami, żeby zwrócić 401
# z komunikatem po polsku (a nie domyślne 403 z FastAPI).
schemat_klucza = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    scheme_name="KluczUslugi",
    description="Klucz usługi (n8n).",
)
schemat_tokenu = HTTPBearer(
    auto_error=False,
    scheme_name="TokenUzytkownika",
    description="Token JWT uzyskany z POST /login.",
)


def blad_401(komunikat: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=komunikat,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _rowne(a: str, b: str) -> bool:
    """Porównanie w stałym czasie (bajty — compare_digest nie przyjmuje
    napisów ze znakami spoza ASCII)."""
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


# --- Klucz usługi ----------------------------------------------------------

def klucz_poprawny(klucz: str | None) -> bool:
    return bool(klucz) and _rowne(klucz, _KONFIG["API_KEY"])


# --- Logowanie i tokeny ----------------------------------------------------

def sprawdz_dane_logowania(uzytkownik: str, haslo: str) -> bool:
    """Weryfikuje nazwę użytkownika i hasło (bcrypt)."""
    try:
        haslo_ok = bcrypt.checkpw(haslo.encode("utf-8"), _KONFIG["HASLO_HASH"].encode())
    except ValueError:
        # bcrypt >= 5 odrzuca hasła dłuższe niż 72 bajty.
        haslo_ok = False
    # Hasło sprawdzane zawsze, żeby czas odpowiedzi nie zdradzał,
    # czy nazwa użytkownika była poprawna.
    return _rowne(uzytkownik, _KONFIG["UZYTKOWNIK"]) and haslo_ok


def wystaw_token(uzytkownik: str) -> str:
    teraz = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": uzytkownik, "iat": teraz, "exp": teraz + WAZNOSC_TOKENU},
        _KONFIG["JWT_SECRET"],
        algorithm=JWT_ALGORYTM,
    )


def token_poprawny(token: str) -> bool:
    try:
        jwt.decode(
            token,
            _KONFIG["JWT_SECRET"],
            algorithms=[JWT_ALGORYTM],
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError:
        return False
    return True


# --- Zależności FastAPI ----------------------------------------------------

def wymagaj_klucza(klucz: str | None = Security(schemat_klucza)) -> None:
    """Dostęp wyłącznie dla klienta maszynowego (n8n)."""
    if not klucz:
        raise blad_401("Brak klucza usługi w nagłówku X-API-Key.")
    if not klucz_poprawny(klucz):
        raise blad_401("Nieprawidłowy klucz usługi.")


def wymagaj_tokenu_lub_klucza(
    klucz: str | None = Security(schemat_klucza),
    token: HTTPAuthorizationCredentials | None = Security(schemat_tokenu),
) -> None:
    """Dostęp dla zalogowanego użytkownika (JWT) albo klienta maszynowego."""
    if klucz_poprawny(klucz):
        return
    if token is not None and token_poprawny(token.credentials):
        return
    if not klucz and token is None:
        raise blad_401(
            "Wymagane uwierzytelnienie: token (Authorization: Bearer) "
            "lub klucz usługi (X-API-Key)."
        )
    raise blad_401("Nieprawidłowy lub wygasły token albo nieprawidłowy klucz usługi.")
