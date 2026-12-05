"""Modele danych (Pydantic) dla AI Log Assistant.

Kontrakt JSON jest zgodny z oczekiwaniami aplikacji Flutter:
pola w konwencji snake_case oraz pole `poziom_waznosci` o wartościach
INFO / WARNING / ERROR / CRITICAL.
"""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class PoziomWaznosci(str, Enum):
    """Poziom ważności wpisu w logu."""

    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogEntry(BaseModel):
    """Pojedynczy wpis logu systemowego wraz z diagnozą AI."""

    id: int = Field(..., description="Unikalny identyfikator wpisu")
    maszyna_nazwa: str = Field(..., description="Nazwa maszyny/serwera")
    opis_bledu: str = Field(..., description="Opis zdarzenia / błędu")
    rekomendacja_ai: str = Field(..., description="Diagnoza i rekomendacja AI")
    poziom_waznosci: PoziomWaznosci = Field(..., description="Poziom ważności")
    data_wpisu: datetime = Field(..., description="Data i czas wpisu (UTC)")
    liczba_wystapien: int = Field(
        default=1, ge=1, description="Liczba wystąpień zdarzenia (deduplikacja)"
    )
    # Brak wartości uzupełnia walidator poniżej (= data_wpisu), więc
    # w odpowiedziach pole zawsze zawiera datę.
    data_ostatniego_wystapienia: datetime = Field(
        default=None,
        description="Data ostatniego wystąpienia (UTC); domyślnie data_wpisu",
    )

    @model_validator(mode="before")
    @classmethod
    def _domyslna_data_ostatniego_wystapienia(cls, dane: Any) -> Any:
        if isinstance(dane, dict) and dane.get("data_ostatniego_wystapienia") is None:
            dane = {**dane, "data_ostatniego_wystapienia": dane.get("data_wpisu")}
        return dane


class NowyLog(BaseModel):
    """Zdarzenie wraz z diagnozą AI przesyłane przez workflow n8n.

    W odróżnieniu od LogEntry nie zawiera identyfikatora ani znacznika czasu —
    oba są nadawane po stronie backendu w momencie przyjęcia wpisu.
    """

    maszyna_nazwa: str = Field(..., description="Nazwa maszyny/serwera")
    opis_bledu: str = Field(..., description="Opis zdarzenia / błędu")
    rekomendacja_ai: str = Field(..., description="Diagnoza wygenerowana przez model")
    poziom_waznosci: PoziomWaznosci = Field(..., description="Poziom ważności")
    data_wpisu: datetime | None = Field(
        default=None,
        description="Znacznik czasu (UTC); domyślnie czas odebrania wpisu",
    )
    odcisk: str | None = Field(
        default=None,
        description="Odcisk zdarzenia z POST /zgloszenia; wiąże wpis ze "
        "zgłoszeniem i przejmuje jego licznik wystąpień",
    )


class NoweZgloszenie(BaseModel):
    """Zgłoszenie zdarzenia do deduplikacji (POST /zgloszenia)."""

    maszyna_nazwa: str = Field(..., description="Nazwa maszyny/serwera")
    opis_bledu: str = Field(..., description="Opis zdarzenia / błędu")
    poziom_waznosci: PoziomWaznosci = Field(..., description="Poziom ważności")


class WynikZgloszenia(BaseModel):
    """Odpowiedź POST /zgloszenia."""

    nowe: bool = Field(..., description="Czy zdarzenie wystąpiło po raz pierwszy w oknie")
    odcisk: str = Field(..., description="Odcisk zdarzenia (SHA-256, hex)")
    liczba_wystapien: int = Field(..., description="Liczba wystąpień w zgłoszeniu")


class Zgloszenie(BaseModel):
    """Zgłoszenie w rejestrze deduplikacji (stan wewnętrzny backendu)."""

    odcisk: str
    maszyna_nazwa: str
    opis_bledu: str
    poziom_waznosci: PoziomWaznosci
    liczba_wystapien: int = 1
    data_pierwszego_wystapienia: datetime
    data_ostatniego_wystapienia: datetime
    log_id: int | None = None


class Logowanie(BaseModel):
    """Dane logowania przesyłane do POST /login."""

    uzytkownik: str = Field(..., description="Nazwa użytkownika")
    haslo: str = Field(..., description="Hasło")


class Token(BaseModel):
    """Odpowiedź POST /login."""

    access_token: str = Field(..., description="Token JWT")
    token_type: str = Field(default="bearer", description="Typ tokenu")
    wygasa_za: int = Field(..., description="Ważność tokenu w sekundach")
