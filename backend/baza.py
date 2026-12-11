"""Trwałe składowanie wpisów logów w bazie SQLite.

Moduł zamyka w sobie całą obsługę bazy: utworzenie schematu, odczyt,
zapis i aktualizację licznika wystąpień. Reszta aplikacji nie zawiera
ani jednego zapytania SQL — korzysta wyłącznie z funkcji zdefiniowanych
poniżej.

Położenie pliku bazy określa zmienna środowiskowa BAZA_PLIK; jej brak
oznacza plik `dane.db` w katalogu backendu. Testy ustawiają tę zmienną
na plik tymczasowy, dzięki czemu nie naruszają danych roboczych.

SQLite nie ma typu daty, więc znaczniki czasu przechowywane są jako
tekst w formacie ISO 8601 w strefie UTC. Taki zapis sortuje się
leksykograficznie zgodnie z porządkiem chronologicznym, co pozwala
sortować wyniki po stronie bazy.
"""

import os
import sqlite3
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

from models import LogEntry, PoziomWaznosci

KATALOG_BACKENDU = Path(__file__).resolve().parent

SCIEZKA_BAZY = Path(os.getenv("BAZA_PLIK") or KATALOG_BACKENDU / "dane.db")

SCHEMAT = """
CREATE TABLE IF NOT EXISTS logi (
    id                          INTEGER PRIMARY KEY,
    maszyna_nazwa               TEXT    NOT NULL,
    opis_bledu                  TEXT    NOT NULL,
    rekomendacja_ai             TEXT    NOT NULL,
    poziom_waznosci             TEXT    NOT NULL,
    data_wpisu                  TEXT    NOT NULL,
    liczba_wystapien            INTEGER NOT NULL DEFAULT 1,
    data_ostatniego_wystapienia TEXT    NOT NULL
)
"""

# Indeks wspiera filtrowanie po poziomie ważności (GET /logs?poziom_waznosci=).
INDEKS_POZIOMU = "CREATE INDEX IF NOT EXISTS idx_logi_poziom ON logi (poziom_waznosci)"


# --- Konwersja znaczników czasu ---------------------------------------------


def _na_tekst(chwila: datetime) -> str:
    """Zamienia datę na tekst ISO 8601 w UTC.

    Data bez strefy jest traktowana jako UTC — backend nigdy nie tworzy
    znaczników w czasie lokalnym, więc taka interpretacja jest bezpieczna.

    Mikrosekundy zapisywane są zawsze, nawet zerowe. Dzięki temu wszystkie
    znaczniki mają jednakową długość, a porównanie tekstowe pokrywa się
    z porządkiem chronologicznym — na tym opiera się sortowanie w SQL.
    """
    if chwila.tzinfo is None:
        chwila = chwila.replace(tzinfo=timezone.utc)
    return chwila.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _na_date(tekst: str) -> datetime:
    """Odtwarza datę z zapisu ISO 8601; wynik zawsze w UTC."""
    chwila = datetime.fromisoformat(tekst)
    if chwila.tzinfo is None:
        chwila = chwila.replace(tzinfo=timezone.utc)
    return chwila.astimezone(timezone.utc)


# --- Połączenie i schemat ----------------------------------------------------


def _polaczenie() -> sqlite3.Connection:
    """Otwiera nowe połączenie z bazą.

    Połączenie zakładane jest na czas pojedynczej operacji i zamykane po
    jej zakończeniu. Endpointy synchroniczne FastAPI działają w puli
    wątków, a połączenie SQLite nie może być współdzielone między wątkami.
    """
    SCIEZKA_BAZY.parent.mkdir(parents=True, exist_ok=True)
    polaczenie = sqlite3.connect(SCIEZKA_BAZY)
    polaczenie.row_factory = sqlite3.Row
    return polaczenie


def utworz_schemat() -> None:
    """Tworzy tabelę i indeks, jeśli jeszcze nie istnieją."""
    polaczenie = _polaczenie()
    try:
        polaczenie.execute(SCHEMAT)
        polaczenie.execute(INDEKS_POZIOMU)
        polaczenie.commit()
    finally:
        polaczenie.close()


def liczba_wpisow() -> int:
    """Liczba wpisów w bazie."""
    polaczenie = _polaczenie()
    try:
        return int(polaczenie.execute("SELECT COUNT(*) FROM logi").fetchone()[0])
    finally:
        polaczenie.close()


def przygotuj(przykladowe: Iterable[LogEntry] = ()) -> None:
    """Tworzy schemat i — wyłącznie przy pustej bazie — wstawia dane przykładowe.

    Warunek pustej bazy jest tu istotny: bez niego każdy restart backendu
    dopisywałby kolejny komplet wpisów demonstracyjnych.
    """
    utworz_schemat()
    if liczba_wpisow() == 0:
        _wstaw_wiele(przykladowe)


def odtworz(przykladowe: Iterable[LogEntry] = ()) -> None:
    """Czyści bazę i wstawia dane przykładowe od nowa.

    Używane wyłącznie przez testy, aby każdy przypadek zaczynał od
    identycznego stanu początkowego.
    """
    utworz_schemat()
    polaczenie = _polaczenie()
    try:
        polaczenie.execute("DELETE FROM logi")
        polaczenie.commit()
    finally:
        polaczenie.close()
    _wstaw_wiele(przykladowe)


def _wstaw_wiele(wpisy: Iterable[LogEntry]) -> None:
    """Wstawia gotowe wpisy wraz z ich identyfikatorami."""
    dane = [
        (
            wpis.id,
            wpis.maszyna_nazwa,
            wpis.opis_bledu,
            wpis.rekomendacja_ai,
            wpis.poziom_waznosci.value,
            _na_tekst(wpis.data_wpisu),
            wpis.liczba_wystapien,
            _na_tekst(wpis.data_ostatniego_wystapienia or wpis.data_wpisu),
        )
        for wpis in wpisy
    ]
    if not dane:
        return
    polaczenie = _polaczenie()
    try:
        polaczenie.executemany(
            "INSERT INTO logi (id, maszyna_nazwa, opis_bledu, rekomendacja_ai, "
            "poziom_waznosci, data_wpisu, liczba_wystapien, "
            "data_ostatniego_wystapienia) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            dane,
        )
        polaczenie.commit()
    finally:
        polaczenie.close()


# --- Odczyt ------------------------------------------------------------------


def _na_wpis(wiersz: sqlite3.Row) -> LogEntry:
    """Buduje model LogEntry z wiersza tabeli."""
    return LogEntry(
        id=wiersz["id"],
        maszyna_nazwa=wiersz["maszyna_nazwa"],
        opis_bledu=wiersz["opis_bledu"],
        rekomendacja_ai=wiersz["rekomendacja_ai"],
        poziom_waznosci=PoziomWaznosci(wiersz["poziom_waznosci"]),
        data_wpisu=_na_date(wiersz["data_wpisu"]),
        liczba_wystapien=wiersz["liczba_wystapien"],
        data_ostatniego_wystapienia=_na_date(wiersz["data_ostatniego_wystapienia"]),
    )


def wszystkie(poziom_waznosci: PoziomWaznosci | None = None) -> list[LogEntry]:
    """Zwraca wpisy posortowane malejąco po dacie, opcjonalnie przefiltrowane."""
    zapytanie = "SELECT * FROM logi"
    parametry: tuple = ()
    if poziom_waznosci is not None:
        zapytanie += " WHERE poziom_waznosci = ?"
        parametry = (poziom_waznosci.value,)
    zapytanie += " ORDER BY data_wpisu DESC, id DESC"

    polaczenie = _polaczenie()
    try:
        return [_na_wpis(wiersz) for wiersz in polaczenie.execute(zapytanie, parametry)]
    finally:
        polaczenie.close()


def o_id(log_id: int) -> LogEntry | None:
    """Zwraca wpis o podanym identyfikatorze albo None."""
    polaczenie = _polaczenie()
    try:
        wiersz = polaczenie.execute(
            "SELECT * FROM logi WHERE id = ?", (log_id,)
        ).fetchone()
    finally:
        polaczenie.close()
    return _na_wpis(wiersz) if wiersz is not None else None


# --- Zapis -------------------------------------------------------------------


def dodaj(
    maszyna_nazwa: str,
    opis_bledu: str,
    rekomendacja_ai: str,
    poziom_waznosci: PoziomWaznosci,
    data_wpisu: datetime,
    liczba_wystapien: int = 1,
    data_ostatniego_wystapienia: datetime | None = None,
) -> LogEntry:
    """Dopisuje wpis i zwraca go wraz z nadanym identyfikatorem.

    Identyfikator nadaje baza (kolumna INTEGER PRIMARY KEY), co usuwa
    ryzyko kolizji przy równoczesnych zapisach.
    """
    data_ostatniego = data_ostatniego_wystapienia or data_wpisu
    polaczenie = _polaczenie()
    try:
        kursor = polaczenie.execute(
            "INSERT INTO logi (maszyna_nazwa, opis_bledu, rekomendacja_ai, "
            "poziom_waznosci, data_wpisu, liczba_wystapien, "
            "data_ostatniego_wystapienia) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                maszyna_nazwa,
                opis_bledu,
                rekomendacja_ai,
                poziom_waznosci.value,
                _na_tekst(data_wpisu),
                liczba_wystapien,
                _na_tekst(data_ostatniego),
            ),
        )
        polaczenie.commit()
        nowy_id = int(kursor.lastrowid)
    finally:
        polaczenie.close()

    return LogEntry(
        id=nowy_id,
        maszyna_nazwa=maszyna_nazwa,
        opis_bledu=opis_bledu,
        rekomendacja_ai=rekomendacja_ai,
        poziom_waznosci=poziom_waznosci,
        data_wpisu=data_wpisu,
        liczba_wystapien=liczba_wystapien,
        data_ostatniego_wystapienia=data_ostatniego,
    )


def zaktualizuj_licznik(
    log_id: int, liczba_wystapien: int, data_ostatniego_wystapienia: datetime
) -> None:
    """Aktualizuje licznik wystąpień i datę ostatniego wystąpienia wpisu.

    Wywoływane przy powtórzonym zgłoszeniu powiązanym z istniejącym wpisem.
    Nieistniejący identyfikator nie jest błędem — aktualizacja obejmuje
    wtedy zero wierszy.
    """
    polaczenie = _polaczenie()
    try:
        polaczenie.execute(
            "UPDATE logi SET liczba_wystapien = ?, data_ostatniego_wystapienia = ? "
            "WHERE id = ?",
            (liczba_wystapien, _na_tekst(data_ostatniego_wystapienia), log_id),
        )
        polaczenie.commit()
    finally:
        polaczenie.close()
