"""Wspólna konfiguracja testów: poświadczenia generowane w locie.

Kod na poziomie modułu wykonuje się, zanim pytest zaimportuje test_main.py
(a przez niego main i auth), więc aplikacja startuje wyłącznie z tymi
wartościami. Plik backend/.env nie jest czytany ani modyfikowany
(POMIN_PLIK_ENV=1), a zmiany dotyczą tylko środowiska bieżącego procesu.
"""

import os
import secrets
from dataclasses import dataclass

import bcrypt
import pytest


@dataclass(frozen=True)
class Poswiadczenia:
    api_key: str
    uzytkownik: str
    haslo: str
    haslo_hash: str
    jwt_secret: str


def _wygeneruj() -> Poswiadczenia:
    haslo = secrets.token_urlsafe(16)
    return Poswiadczenia(
        api_key=secrets.token_hex(32),
        uzytkownik=f"tester-{secrets.token_hex(4)}",
        haslo=haslo,
        # Niski koszt (4 rundy) wystarcza w testach i przyspiesza logowanie.
        haslo_hash=bcrypt.hashpw(haslo.encode(), bcrypt.gensalt(rounds=4)).decode(),
        jwt_secret=secrets.token_hex(32),
    )


_POSWIADCZENIA = _wygeneruj()

os.environ.update(
    {
        "POMIN_PLIK_ENV": "1",
        "API_KEY": _POSWIADCZENIA.api_key,
        "UZYTKOWNIK": _POSWIADCZENIA.uzytkownik,
        "HASLO_HASH": _POSWIADCZENIA.haslo_hash,
        "JWT_SECRET": _POSWIADCZENIA.jwt_secret,
    }
)


@pytest.fixture(scope="session")
def poswiadczenia() -> Poswiadczenia:
    """Komplet poświadczeń testowych, z którymi wystartowała aplikacja."""
    return _POSWIADCZENIA


@pytest.fixture
def klucz(poswiadczenia: Poswiadczenia) -> dict[str, str]:
    """Nagłówek z poprawnym kluczem usługi."""
    return {"X-API-Key": poswiadczenia.api_key}
