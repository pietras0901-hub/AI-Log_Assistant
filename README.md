# AI Log Assistant

Aplikacja mobilna do monitorowania logów systemowych z analizą AI, stworzona dla
fikcyjnej firmy **CyberTech Solutions**. Projekt powstał jako praca inżynierska
i składa się z trzech komponentów:

- **`log_assistant/`** — aplikacja mobilna (Flutter, Material Design 3)
- **`backend/`** — serwer API (FastAPI) dostarczający logi wraz z diagnozą AI
- **`n8n/`** — orkiestracja: filtrowanie zdarzeń i wywołanie modelu Gemini

Administrator IT loguje się w aplikacji, przegląda logi z serwerów produkcyjnych,
filtruje je po poziomie ważności i dla każdego wpisu otrzymuje gotową
rekomendację wygenerowaną przez AI.

---

## Architektura

```
┌─────────────────────────┐         HTTP / JSON          ┌──────────────────────┐
│   Aplikacja Flutter     │  ───────────────────────────▶│   Backend FastAPI    │
│   (log_assistant/)      │   POST /login                │   (backend/)         │
│                         │   GET /logs                  │                      │
│   • Material Design 3   │   GET /logs/{id}             │   • Modele Pydantic  │
│   • Ekran logowania     │     Authorization: Bearer    │   • Uwierzytelnianie │
│   • Lista + filtrowanie │◀───────────────────────────  │   • Dane przykładowe │
│   • Szczegóły + AI      │         lista / wpis          │   • Filtrowanie      │
└─────────────────────────┘                              └──────────────────────┘
                                                                    ▲
                                              POST /logs            │
                                              X-API-Key             │
                                                         ┌──────────────────────┐
                                                         │   n8n (Docker)       │
                                                         │   webhook → IF →     │
                                                         │   Gemini → backend   │
                                                         └──────────────────────┘
```

Aplikacja jest klientem REST — całą logikę danych (sortowanie, filtrowanie) realizuje
backend, dzięki czemu warstwa mobilna pozostaje cienka i łatwa w utrzymaniu.

---

### Przepływ automatyzacji (n8n + Gemini AI)

1. **Webhook** przyjmuje zdarzenie na `POST /webhook/logs` i od razu odpowiada
   `Workflow was started` — dalsze przetwarzanie jest asynchroniczne.
2. **IF** przepuszcza tylko zdarzenia `ERROR` lub `CRITICAL`; `INFO` i `WARNING`
   kończą się na gałęzi `false`, bez wywołania modelu.
3. **Message a model** wysyła do Gemini 3 Flash prompt z rolą eksperta IT; odpowiedź
   po polsku w trzech punktach: przyczyna, możliwe konsekwencje, kroki naprawcze.
4. **HTTP Request** odsyła zdarzenie wraz z diagnozą na `POST /logs` backendu
   (`http://host.docker.internal:8000/logs` — n8n działa w kontenerze Docker),
   dołączając nagłówek `X-API-Key` z poświadczenia typu *Header Auth*.

Zdarzenia wysyłane są obecnie ręcznie (PowerShell, `Invoke-RestMethod`); w docelowym
wdrożeniu źródłem byłyby serwery lub agent zbierający logi.

Definicja przepływu znajduje się w `n8n/workflow.json`. Eksport zawiera wyłącznie
odwołania do poświadczeń — żadnych kluczy.

---
## Funkcje

- 🔐 **Logowanie** — dostęp do danych po uwierzytelnieniu, token ważny 8 godzin
- 📋 **Lista logów** z kolorowym oznaczeniem poziomu ważności
  (🔴 CRITICAL, 🟠 ERROR, 🟡 WARNING, 🔵 INFO)
- 🔍 **Filtrowanie** po poziomie ważności
- ↻ **Pull-to-refresh** — odświeżanie listy gestem
- 🤖 **Ekran szczegółów** z diagnozą AI w wyróżnionej, zielonej karcie
- 🌐 **Obsługa błędów sieciowych** — czytelne komunikaty i przycisk ponowienia
- 🌗 **Motyw jasny i ciemny** (Material 3, dynamiczny kolor bazowy)

---

## Struktura projektu

```
AI-Log-Assistant/
├── README.md                  # ten plik
├── log_assistant/             # aplikacja Flutter
│   └── lib/
│       ├── main.dart          # punkt wejścia, motyw, wstrzyknięcie ApiService
│       ├── models/            # LogEntry + enum PoziomWaznosci
│       ├── services/          # ApiService — komunikacja z backendem i logowanie
│       ├── screens/           # ekrany: logowanie, lista, szczegóły
│       └── widgets/           # LogCard — karta logu
├── backend/                   # serwer FastAPI
│   ├── main.py                # aplikacja i endpointy
│   ├── auth.py                # uwierzytelnianie: klucz usługi i token JWT
│   ├── models.py              # modele Pydantic
│   ├── sample_data.py         # przykładowe logi (w pamięci)
│   ├── haslo.py               # generator skrótu bcrypt do .env
│   ├── conftest.py            # poświadczenia testowe
│   ├── test_main.py           # testy (pytest)
│   ├── requirements.txt       # zależności Pythona
│   ├── .env.example           # wzór konfiguracji
│   └── README.md              # szczegóły backendu
├── n8n/
│   └── workflow.json          # eksport przepływu n8n
├── docs/                      # diagramy architektury i sekwencji
└── screenshot_*.png           # zrzuty ekranu z emulatora
```

---

## Wymagania

| Narzędzie | Wersja (testowana) |
|---|---|
| Flutter SDK | 3.41.8 (Dart 3.11.5) |
| Python | 3.13 (3.11+) |
| Docker Desktop | 29.4.3 |
| n8n | 2.22.5 (kontener) |
| Android SDK / emulator | API 36 (Android 16) lub urządzenie fizyczne |

---

## Uruchomienie

Aplikacja wymaga **działającego backendu**. Przepływ automatyzacji wymaga
dodatkowo uruchomionego kontenera n8n.

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Windows PowerShell
pip install -r requirements.txt
# utwórz plik .env na podstawie .env.example — patrz backend/README.md
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

- Dokumentacja interaktywna (Swagger): http://localhost:8000/docs
- `--host 0.0.0.0` jest konieczne, aby emulator/urządzenie miało dostęp do serwera.
- Bez pliku `.env` serwer nie wystartuje — opis zmiennych w `backend/README.md`.

### 2. n8n (opcjonalnie, dla pełnego przepływu)

```powershell
docker start n8n
```

Panel: http://localhost:5678 — przepływ musi być opublikowany.

### 3. Aplikacja (Flutter)

```powershell
cd log_assistant
flutter pub get
flutter run
```

---

## Konfiguracja adresu API

Domyślny adres backendu to `http://10.0.2.2:8000` (localhost hosta widziany z emulatora
Androida). W zależności od środowiska:

| Środowisko | Adres API |
|---|---|
| Emulator Android | `http://10.0.2.2:8000` (domyślny) |
| Symulator iOS | `http://localhost:8000` |
| Urządzenie fizyczne | `http://<IP-komputera>:8000` (ta sama sieć Wi-Fi) |

Adres można nadpisać bez zmiany kodu:

```powershell
flutter run --dart-define=API_BASE_URL=http://192.168.0.10:8000
```

---

## API

| Metoda | Ścieżka | Opis | Poświadczenie |
|---|---|---|---|
| `GET` | `/` | Health-check | — |
| `POST` | `/login` | Logowanie, zwraca token JWT | — |
| `GET` | `/logs` | Lista logów. Filtr: `?poziom_waznosci=CRITICAL` | token lub klucz |
| `GET` | `/logs/{id}` | Szczegóły wpisu (404, gdy brak) | token lub klucz |
| `POST` | `/logs` | Dodanie wpisu z diagnozą AI (wywoływane przez n8n), zwraca `201 Created` | wyłącznie klucz |

Aplikacja mobilna uwierzytelnia się tokenem uzyskanym z `POST /login`,
n8n — kluczem usługi w nagłówku `X-API-Key`. Żądanie bez poświadczenia kończy się
kodem `401`. Pełny opis kontraktu znajduje się w [`backend/README.md`](backend/README.md).

### Model danych (`LogEntry`)

| Pole (JSON) | Typ | Opis |
|---|---|---|
| `id` | int | Identyfikator wpisu |
| `maszyna_nazwa` | string | Nazwa serwera/maszyny |
| `opis_bledu` | string | Opis zdarzenia / błędu |
| `rekomendacja_ai` | string | Diagnoza i rekomendacja AI |
| `poziom_waznosci` | string | `INFO` \| `WARNING` \| `ERROR` \| `CRITICAL` |
| `data_wpisu` | string | Data ISO 8601 (UTC) |

---

## Testy

```powershell
cd backend
pytest -v              # 15 przypadków: endpointy, filtry, błędy, uwierzytelnianie
```

```powershell
cd log_assistant
flutter analyze        # analiza statyczna
flutter test           # testy widgetów
```

---

## Zrzuty ekranu

| Lista logów | Szczegóły + diagnoza AI |
|---|---|
| ![Lista](screenshot_lista.png) | ![Szczegóły](screenshot_szczegoly.png) |

---

## Uwagi

- Dane logów są przechowywane **w pamięci** procesu: rejestr startuje od danych
  przykładowych (`backend/sample_data.py`), a wpisy przysłane przez n8n są do niego
  dopisywane i znikają po restarcie backendu. W docelowym wdrożeniu należałoby
  podpiąć bazę danych (np. SQLite lub PostgreSQL).
- Uwierzytelnianie obsługuje **jednego użytkownika** zdefiniowanego w konfiguracji;
  nie ma zarządzania kontami ani ról. Token przechowywany jest wyłącznie w pamięci
  aplikacji, więc po jej ponownym uruchomieniu wymagane jest zalogowanie od nowa.
- Komunikacja odbywa się protokołem **HTTP bez szyfrowania**. We wdrożeniu
  produkcyjnym hasło i token wymagałyby połączenia zabezpieczonego TLS.
- Diagnozy z Gemini zawierają formatowanie Markdown, które aplikacja wyświetla
  jako zwykły tekst.
- CORS w backendzie jest otwarty (`*`). Dotyczy to klientów działających
  w przeglądarce (np. Flutter Web) — aplikacja natywna nie podlega CORS. Przed
  produkcją należy zawęzić listę dozwolonych źródeł.
- Sekrety nie są przechowywane w repozytorium. Klucz API Google Gemini należy
  wygenerować w Google AI Studio i dodać w n8n jako Credentials
  (Google Gemini (PaLM) API), a klucz usługi backendu — jako poświadczenie
  typu *Header Auth*. Pozostałe wartości trafiają do `backend/.env`,
  wyłączonego z kontroli wersji.
