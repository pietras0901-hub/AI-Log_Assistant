# AI Log Assistant — Backend (FastAPI)

Backend dla aplikacji mobilnej **AI Log Assistant** (CyberTech Solutions).
Udostępnia logi systemowe wraz z diagnozą AI dla klienta Flutter.

## Wymagania

- Python 3.11+ (testowane na 3.13)

## Konfiguracja

Backend nie uruchomi się bez pliku `backend/.env`. Wzór znajduje się
w `backend/.env.example`:

```
API_KEY=<losowy ciąg, klucz usługi dla n8n>
UZYTKOWNIK=technik
HASLO_HASH='<skrót bcrypt hasła>'
JWT_SECRET=<losowy ciąg, sekret do podpisywania tokenów>
OKNO_DEDUPLIKACJI_MIN=15
```

Losowe wartości `API_KEY` i `JWT_SECRET` wygenerujesz poleceniem:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Skrót hasła wygenerujesz skryptem pomocniczym (nie zapisuje niczego, tylko
wypisuje gotową linię do wklejenia):

```powershell
python haslo.py
```

Apostrofy wokół `HASLO_HASH` są konieczne — skrót bcrypt zawiera znaki `$`.
`OKNO_DEDUPLIKACJI_MIN` (okno deduplikacji zgłoszeń w minutach) jest opcjonalna —
gdy jej brak, obowiązuje 15 minut. Brak którejkolwiek z pozostałych zmiennych przerywa start aplikacji czytelnym komunikatem.
Plik `.env` jest wyłączony z repozytorium wpisem w `.gitignore`.

Położenie pliku bazy można zmienić zmienną środowiskową `BAZA_PLIK`
(nie trafia ona do `.env`). Jej brak oznacza `backend/dane.db`. Z tej
możliwości korzystają testy, które pracują na bazie w katalogu tymczasowym.

## Uruchomienie

```powershell
cd backend

# 1. Środowisko wirtualne
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/bin/activate         # Linux / macOS

# 2. Zależności
pip install -r requirements.txt

# 3. Plik .env (patrz sekcja Konfiguracja)

# 4. Start serwera
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

- Dokumentacja interaktywna (Swagger): http://localhost:8000/docs
- `--host 0.0.0.0` jest istotne, aby serwer był dostępny dla emulatora/urządzenia.
- Przy pierwszym uruchomieniu powstaje plik `dane.db` z danymi przykładowymi.

## Składowanie danych

Wpisy logów przechowywane są w bazie **SQLite** (`backend/dane.db`). Całą
obsługę bazy zamyka moduł `baza.py` — `main.py` nie zawiera ani jednego
zapytania SQL. Baza nie wymaga osobnego serwera ani kontenera; biblioteka
`sqlite3` jest częścią standardowej biblioteki Pythona.

Identyfikatory nadaje baza (kolumna `INTEGER PRIMARY KEY`), co usuwa ryzyko
kolizji przy równoczesnych zapisach. Znaczniki czasu zapisywane są jako tekst
ISO 8601 w UTC, zawsze z mikrosekundami — dzięki stałej długości zapisu
porównanie tekstowe pokrywa się z porządkiem chronologicznym, więc sortowanie
i filtrowanie wykonuje baza.

Dane przykładowe z `sample_data.py` trafiają do bazy wyłącznie wtedy, gdy jest
pusta, czyli przy pierwszym uruchomieniu. Kolejne restarty ich nie powielają
i nie naruszają zgromadzonych zdarzeń.

Plik bazy jest wyłączony z repozytorium (`*.db` w `.gitignore`). To dane
środowiska, nie kod.

**Rejestr zgłoszeń deduplikacji pozostaje w pamięci procesu.** Dotyczy on
wyłącznie okna `OKNO_DEDUPLIKACJI_MIN`, więc jego zawartość traci znaczenie
po kilkunastu minutach i trwałe składowanie danych o takim czasie życia byłoby
kosztem bez korzyści. Po restarcie serwera pierwsze zdarzenie jest traktowane
jak nowe, nawet jeśli wystąpiło wcześniej.

## Uwierzytelnianie

Interfejs rozróżnia dwa rodzaje klientów i dla każdego stosuje inny mechanizm.

**Klucz usługi** — nagłówek `X-API-Key` o wartości `API_KEY`. Używa go n8n,
czyli klient maszynowy działający bez udziału człowieka. Klucz przechowywany
jest w magazynie poświadczeń n8n (typ *Header Auth*), nie w definicji przepływu,
więc wyeksportowany `workflow.json` zawiera wyłącznie odwołanie do poświadczenia.

**Token użytkownika** — `POST /login` zwraca token JWT (HS256) ważny 8 godzin.
Token dołączany jest do kolejnych żądań w nagłówku `Authorization: Bearer <token>`.
Używa go aplikacja mobilna. Hasło nie jest nigdzie przechowywane jawnie —
w konfiguracji znajduje się wyłącznie jego skrót bcrypt.

Żądanie bez poprawnego poświadczenia kończy się odpowiedzią `401 Unauthorized`.

### Przykłady

```powershell
# logowanie — zwraca token
Invoke-RestMethod -Uri "http://localhost:8000/login" -Method POST `
  -ContentType "application/json" `
  -Body '{"uzytkownik":"technik","haslo":"<haslo>"}'

# odczyt listy tokenem użytkownika
Invoke-RestMethod -Uri "http://localhost:8000/logs" `
  -Headers @{ Authorization = "Bearer <token>" }

# odczyt listy kluczem usługi
Invoke-RestMethod -Uri "http://localhost:8000/logs" `
  -Headers @{ "X-API-Key" = "<klucz>" }
```

W Swagger UI służy do tego przycisk **Authorize** — dostępne są oba schematy.

## Endpointy

| Metoda | Ścieżka | Opis | Wymagane poświadczenie |
|---|---|---|---|
| `GET` | `/` | Health-check | — |
| `POST` | `/login` | Logowanie, zwraca token JWT | — |
| `GET` | `/logs` | Lista logów. Filtr: `?poziom_waznosci=CRITICAL` | token lub klucz |
| `GET` | `/logs/{id}` | Szczegóły wpisu (404, gdy brak) | token lub klucz |
| `POST` | `/logs` | Dodanie wpisu z diagnozą AI (wywoływane przez n8n), zwraca `201 Created` | wyłącznie klucz |
| `POST` | `/zgloszenia` | Deduplikacja zdarzenia (wywoływane przez n8n), zwraca `nowe`, `odcisk`, `liczba_wystapien` | wyłącznie klucz |
| `GET` | `/docs` | Dokumentacja Swagger UI | — |

Wartości `poziom_waznosci`: `INFO`, `WARNING`, `ERROR`, `CRITICAL`.
Lista jest sortowana malejąco po `data_wpisu` (najnowsze na górze).

`POST /logs` przyjmuje wyłącznie klucz usługi — aplikacja mobilna nie ma
możliwości dopisania zdarzenia do rejestru nawet po zalogowaniu.

### Deduplikacja zdarzeń

`POST /zgloszenia` przyjmuje `maszyna_nazwa`, `opis_bledu` i `poziom_waznosci`
i oblicza odcisk zdarzenia: SHA-256 z nazwy maszyny i opisu błędu po
usunięciu białych znaków na brzegach i bez rozróżniania wielkości liter.
Jeśli zgłoszenie o tym odcisku wystąpiło ostatnio w ciągu
`OKNO_DEDUPLIKACJI_MIN` minut, licznik rośnie i odpowiedź ma `"nowe": false`.
W przeciwnym razie rejestrowane jest nowe zgłoszenie (`"nowe": true`, licznik 1).
Okno liczy się od ostatniego wystąpienia, więc każde powtórzenie je przedłuża.

Odcisk rejestrowany jest przed wywołaniem modelu, nie po nim. Dzięki temu
powtórzenie przychodzące w trakcie oczekiwania na odpowiedź modelu nie
wywołuje drugiego zapytania.

`POST /logs` przyjmuje opcjonalne pole `odcisk`. Wpis z odciskiem jest wiązany
ze zgłoszeniem i przejmuje jego licznik. Kolejne powtórzenia aktualizują
`liczba_wystapien` i `data_ostatniego_wystapienia` także w tym wpisie.
Nieznany odcisk nie blokuje zapisu, wpis powstaje wtedy z licznikiem 1.
Każdy wpis ma pola `liczba_wystapien` (domyślnie 1) oraz
`data_ostatniego_wystapienia` (domyślnie równa `data_wpisu`).

### Przykładowa odpowiedź

```json
[
  {
    "id": 1,
    "maszyna_nazwa": "srv-prod-db-01",
    "opis_bledu": "Połączenie z bazą danych PostgreSQL zostało zerwane.",
    "rekomendacja_ai": "Pula połączeń osiągnęła limit. Zwiększ max_connections...",
    "poziom_waznosci": "CRITICAL",
    "data_wpisu": "2026-05-30T08:12:00Z",
    "liczba_wystapien": 1,
    "data_ostatniego_wystapienia": "2026-05-30T08:12:00Z"
  }
]
```

## Testy

```powershell
cd backend
pytest -v
```

Zestaw obejmuje 23 przypadki: endpointy, filtrowanie, sortowanie, obsługę
błędów, uwierzytelnianie, deduplikację zdarzeń oraz trwałość danych. Test
trwałości otwiera plik bazy niezależnym połączeniem, z pominięciem aplikacji,
i sprawdza, że wiersz faktycznie się w nim znajduje.

Testy nie korzystają z pliku `.env` ani z roboczej bazy — moduł `conftest.py`
generuje przed uruchomieniem własny komplet poświadczeń oraz bazę w katalogu
tymczasowym, więc wynik nie zależy od konfiguracji lokalnej ani jej nie
modyfikuje.

## Połączenie z aplikacją Flutter

Domyślny adres w aplikacji: `http://10.0.2.2:8000` (localhost hosta w emulatorze Androida).

| Środowisko | Adres API |
|---|---|
| Emulator Android | `http://10.0.2.2:8000` (domyślny) |
| Symulator iOS | `http://localhost:8000` |
| Fizyczne urządzenie | `http://<IP-komputera>:8000` (ta sama sieć Wi-Fi) |

Nadpisanie adresu bez zmiany kodu:

```powershell
flutter run --dart-define=API_BASE_URL=http://192.168.0.10:8000
```

Aplikacja startuje od ekranu logowania. Token przechowywany jest wyłącznie
w pamięci, więc po jej ponownym uruchomieniu wymagane jest zalogowanie od nowa.

## Struktura

```
backend/
├── main.py            # Aplikacja FastAPI i endpointy
├── baza.py            # Składowanie wpisów w SQLite
├── auth.py            # Konfiguracja i uwierzytelnianie (klucz usługi, JWT)
├── models.py          # Modele Pydantic (LogEntry, NowyLog, PoziomWaznosci, Logowanie, Token)
├── sample_data.py     # Dane przykładowe (8 wpisów) dla pustej bazy
├── haslo.py           # Generator skrótu bcrypt do .env
├── conftest.py        # Poświadczenia i baza testowa generowane na czas testów
├── test_main.py       # Testy (pytest)
├── requirements.txt   # Zależności
├── .env.example       # Wzór konfiguracji (bez wartości)
├── dane.db            # Baza SQLite (poza repozytorium)
└── README.md
```

> Komunikacja odbywa się protokołem HTTP bez szyfrowania. We wdrożeniu
> produkcyjnym hasło i token wymagałyby połączenia zabezpieczonego TLS.

> Baza SQLite odpowiada skali prototypu — jeden proces, jeden plik, brak
> osobnego serwera. Wdrożenie obsługujące wiele instancji backendu wymagałoby
> bazy klient-serwer, na przykład PostgreSQL.
