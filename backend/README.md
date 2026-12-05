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

Zestaw obejmuje 22 przypadki: endpointy, filtrowanie, sortowanie, obsługę
błędów, uwierzytelnianie oraz deduplikację zdarzeń. Testy nie korzystają z pliku `.env` — moduł
`conftest.py` generuje przed uruchomieniem własny komplet poświadczeń, więc
wynik nie zależy od konfiguracji lokalnej ani jej nie modyfikuje.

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
├── auth.py            # Konfiguracja i uwierzytelnianie (klucz usługi, JWT)
├── models.py          # Modele Pydantic (LogEntry, NowyLog, PoziomWaznosci, Logowanie, Token)
├── sample_data.py     # Przykładowe dane (8 wpisów, w pamięci)
├── haslo.py           # Generator skrótu bcrypt do .env
├── conftest.py        # Poświadczenia testowe generowane na czas testów
├── test_main.py       # Testy (pytest)
├── requirements.txt   # Zależności
├── .env.example       # Wzór konfiguracji (bez wartości)
└── README.md
```

> Dane przechowywane są w pamięci: lista startuje z przykładowych wpisów
> (`sample_data.py`), a wpisy dodane przez `POST /logs` giną po restarcie serwera.
> W docelowym wdrożeniu należałoby podpiąć bazę danych (np. SQLite lub PostgreSQL + SQLAlchemy).

> Komunikacja odbywa się protokołem HTTP bez szyfrowania. We wdrożeniu
> produkcyjnym hasło i token wymagałyby połączenia zabezpieczonego TLS.
