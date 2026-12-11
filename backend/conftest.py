"""Wspólna konfiguracja testów: poświadczenia i baza generowane w locie.

Kod na poziomie modułu wykonuje się, zanim pytest zaimportuje test_main.py
(a przez niego main, auth i baza), więc aplikacja startuje wyłącznie z tymi
wartościami. Plik backend/.env nie jest czytany ani modyfikowany
(POMIN_PLIK_ENV=1), a zmiany dotyczą tylko środowiska bieżącego procesu.

Testy pracują na własnej bazie w katalogu tymczasowym (zmienna BAZA_PLIK),
dzięki czemu nie naruszają danych roboczych w backend/dane.db.
"""

import os
import secrets
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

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

# Katalog tymczasowy na bazę testową; usuwany po zakończeniu sesji testowej.
_KATALOG_BAZY = tempfile.mkdtemp(prefix="ai-log-assistant-testy-")

os.environ.update(
    {
        "POMIN_PLIK_ENV": "1",
        "API_KEY": _POSWIADCZENIA.api_key,
        "UZYTKOWNIK": _POSWIADCZENIA.uzytkownik,
        "HASLO_HASH": _POSWIADCZENIA.haslo_hash,
        "JWT_SECRET": _POSWIADCZENIA.jwt_secret,
        "BAZA_PLIK": str(Path(_KATALOG_BAZY) / "testy.db"),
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


@pytest.fixture(scope="session", autouse=True)
def _sprzatanie_bazy():
    """Usuwa katalog z bazą testową po zakończeniu wszystkich testów."""
    yield
    shutil.rmtree(_KATALOG_BAZY, ignore_errors=True)
