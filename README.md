# AI Log Assistant

Aplikacja mobilna do monitorowania logów systemowych z analizą AI, stworzona dla
fikcyjnej firmy **CyberTech Solutions**. Projekt powstał jako praca inżynierska
i składa się z czterech komponentów:

- **`log_assistant/`** — aplikacja mobilna (Flutter, Material Design 3)
- **`backend/`** — serwer API (FastAPI) dostarczający logi wraz z diagnozą AI
- **`n8n/`** — orkiestracja: normalizacja, deduplikacja i wywołanie modelu Gemini
- **`wazuh/`** — konfiguracja integracji z platformą Wazuh, czyli źródłem zdarzeń

Technik IT loguje się w aplikacji, przegląda zdarzenia zebrane z monitorowanych
maszyn, filtruje je po poziomie ważności i dla każdego wpisu otrzymuje gotową
rekomendację wygenerowaną przez model językowy.

---

## Architektura

```
┌──────────────────────┐
│  Monitorowana maszyna│   Dziennik zdarzeń Windows
│  agent Wazuha        │
└──────────┬───────────┘
           │  port 1514
           ▼
┌──────────────────────┐   Silnik reguł nadaje zdarzeniu poziom 0–16.
│  Wazuh manager       │   Integracja wysyła dalej wyłącznie alerty
│  (Docker)            │   o poziomie 10 i wyższym.
└──────────┬───────────┘
           │  POST /webhook/wazuh
           ▼
┌──────────────────────┐   Normalizacja → filtr poziomu → deduplikacja
│  n8n (Docker)        │   → model językowy → zapis wpisu
└──────────┬───────────┘
           │  POST /zgloszenia, POST /logs   (X-API-Key)
           ▼
┌──────────────────────┐         HTTP / JSON         ┌─────────────────────────┐
│  Backend FastAPI     │ ◀─────────────────────────▶ │  Aplikacja Flutter      │
│  (backend/)          │   POST /login               │  (log_assistant/)       │
│                      │   GET  /logs                │                         │
│  • Modele Pydantic   │   GET  /logs/{id}           │  • Material Design 3    │
│  • Uwierzytelnianie  │     Authorization: Bearer   │  • Ekran logowania      │
│  • Deduplikacja      │                             │  • Lista + filtrowanie  │
│  • Baza SQLite       │                             │  • Szczegóły + diagnoza │
└──────────────────────┘                             └─────────────────────────┘
```

Aplikacja jest klientem REST — całą logikę danych (sortowanie, filtrowanie)
realizuje backend, dzięki czemu warstwa mobilna pozostaje cienka i łatwa
w utrzymaniu.

---

## Źródło zdarzeń (Wazuh)

Zdarzenia pochodzą z agenta Wazuha zainstalowanego na monitorowanej maszynie
z systemem Windows. Agent czyta Dziennik zdarzeń i przesyła wpisy do managera,
który dopasowuje je do reguł i nadaje poziom ważności w skali 0–16.

Przekazywanie do n8n realizuje moduł `integrator`, skonfigurowany blokiem
`<integration>` doklejanym do `ossec.conf` (plik `wazuh/integracja-n8n.xml`).
Użyta jest wbudowana integracja `shuffle` — mimo nazwy jest to generyczny
nadajnik, który wysyła alert w formacie JSON pod dowolny adres HTTP podany
w `hook_url`.

Próg ustawiono na **poziom 10**. Poziomy 7–9 obejmują w Wazuhu przede wszystkim
wyniki oceny konfiguracji bezpieczeństwa (SCA) i rutynowe zmiany w systemie —
informacje przydatne dla audytora, ale nie dla technika reagującego na awarie.
Pojedyncze nieudane logowanie (reguła 60122, poziom 5) nie przechodzi progu;
dopiero seria uruchamia regułę 60204 o poziomie 10.

Wgranie konfiguracji do działającego kontenera:

```powershell
docker cp wazuh\integracja-n8n.xml wazuh-manager:/tmp/integracja-n8n.xml
docker exec wazuh-manager bash -c "cat /tmp/integracja-n8n.xml >> /var/ossec/etc/ossec.conf"
docker restart wazuh-manager
```

Poprawne wczytanie potwierdza linia `wazuh-integratord is running` w wyniku
polecenia `docker exec wazuh-manager /var/ossec/bin/wazuh-control status`.

---

## Przepływ automatyzacji (n8n + Gemini)

Przepływ ma osiem węzłów i dwa niezależne wejścia.

1. **Webhook** (`POST /webhook/logs`) — wejście dla zdarzeń testowych wysyłanych
   ręcznie, np. z PowerShella.
2. **Webhook Wazuh** (`POST /webhook/wazuh`) — wejście dla alertów z managera.
3. **Normalizacja** — sprowadza oba formaty do wspólnych pól `service`,
   `message` i `level`. Dla zdarzeń z Wazuha bierze `agent.name` jako nazwę
   maszyny, `rule.description` jako opis błędu i przelicza poziom 0–16 na
   `ERROR` albo `CRITICAL`. Dzięki temu węzły poniżej nie wiedzą, skąd
   przyszło zdarzenie, a dołożenie trzeciego źródła wymaga zmiany wyłącznie
   w tym jednym miejscu.
4. **If** — przepuszcza tylko `ERROR` i `CRITICAL`.
5. **Zgłoszenie zdarzenia** (`POST /zgloszenia`) — pyta backend, czy zdarzenie
   jest nowe, czy powtórzone.
6. **Czy nowe** — przerywa przetwarzanie powtórzeń, zanim dojdzie do modelu.
7. **Message a model** — wysyła do Gemini (`models/gemini-3.5-flash`) prompt
   z rolą eksperta IT; odpowiedź po polsku w trzech punktach: przyczyna,
   możliwe konsekwencje, kroki naprawcze.
8. **HTTP Request** (`POST /logs`) — odsyła zdarzenie wraz z diagnozą
   do backendu, dołączając nagłówek `X-API-Key` z poświadczenia typu
   *Header Auth*.

Na opis błędu trafia `rule.description`, a nie surowa treść loga. Surowy log
zawiera zmienne znaczniki czasu i identyfikatory procesów, więc odcisk
zdarzenia byłby za każdym razem inny i deduplikacja przestałaby działać.

Adres backendu widziany z kontenera to `http://host.docker.internal:8000`.
Definicja przepływu znajduje się w `n8n/workflow.json`; eksport zawiera
wyłącznie odwołania do poświadczeń, bez kluczy.

---

## Funkcje

- 🔐 **Logowanie** — dostęp do danych po uwierzytelnieniu, token ważny 8 godzin
- 📋 **Lista logów** z kolorowym oznaczeniem poziomu ważności
  (🔴 CRITICAL, 🟠 ERROR, 🟡 WARNING, 🔵 INFO)
- 🔍 **Filtrowanie** po poziomie ważności
- ↻ **Pull-to-refresh** — odświeżanie listy gestem
- 🤖 **Ekran szczegółów** z diagnozą AI w wyróżnionej karcie
- ♻️ **Deduplikacja** — powtórzenia podbijają licznik wystąpień zamiast
  tworzyć kolejne wpisy i nie wywołują modelu po raz drugi
- 💾 **Trwałe składowanie** — wpisy przeżywają restart backendu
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
│   ├── baza.py                # składowanie wpisów w SQLite
│   ├── auth.py                # uwierzytelnianie: klucz usługi i token JWT
│   ├── models.py              # modele Pydantic
│   ├── sample_data.py         # dane przykładowe dla pustej bazy
│   ├── haslo.py               # generator skrótu bcrypt do .env
│   ├── conftest.py            # poświadczenia i baza testowa
│   ├── test_main.py           # testy (pytest)
│   ├── requirements.txt       # zależności Pythona
│   ├── .env.example           # wzór konfiguracji
│   ├── dane.db                # baza SQLite (poza repozytorium)
│   └── README.md              # szczegóły backendu
├── n8n/
│   └── workflow.json          # eksport przepływu n8n
├── wazuh/
│   └── integracja-n8n.xml     # blok <integration> doklejany do ossec.conf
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
| Wazuh manager | 4.14.10 (kontener) |
| Wazuh agent | 4.14.10 (Windows) |
| Android SDK / emulator | API 36 (Android 16) lub urządzenie fizyczne |

Agent nie może być nowszy od managera.

---

## Uruchomienie

Aplikacja wymaga **działającego backendu**. Pełny przepływ wymaga dodatkowo
kontenerów n8n i Wazuha oraz uruchomionej usługi agenta.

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
- Przy pierwszym uruchomieniu powstaje baza `backend/dane.db` wypełniona
  danymi przykładowymi.

### 2. Kontenery (n8n i Wazuh)

```powershell
docker start n8n wazuh-manager
```

Panel n8n: http://localhost:5678 — przepływ musi być opublikowany.
Manager wstaje około minuty.

### 3. Agent Wazuha

```powershell
Start-Service -Name WazuhSvc      # PowerShell jako administrator
```

Agenta uruchamiaj jako ostatni, gdy manager już działa. Odcięty od managera
buforuje zdarzenia i wysyła je hurtem przy następnym połączeniu.

### 4. Aplikacja (Flutter)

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
| `POST` | `/zgloszenia` | Deduplikacja zdarzenia (wywoływane przez n8n) | wyłącznie klucz |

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
| `liczba_wystapien` | int | Liczba wystąpień zdarzenia (deduplikacja) |
| `data_ostatniego_wystapienia` | string | Data ostatniego wystąpienia (UTC) |

---

## Testy

```powershell
cd backend
pytest -v              # 23 przypadki: endpointy, filtry, błędy,
                       # uwierzytelnianie, deduplikacja, trwałość danych
```

```powershell
cd log_assistant
flutter analyze        # analiza statyczna
flutter test           # testy widgetów
```

Testy backendu pracują na własnej bazie w katalogu tymczasowym i generują
własne poświadczenia, więc nie naruszają danych roboczych ani pliku `.env`.

---

## Zrzuty ekranu

| Lista logów | Szczegóły + diagnoza AI |
|---|---|
| ![Lista](screenshot_lista.png) | ![Szczegóły](screenshot_szczegoly.png) |

---

## Uwagi

- Wpisy przechowywane są w bazie **SQLite** (`backend/dane.db`), więc przeżywają
  restart serwera. Baza jest wyłączona z repozytorium — powstaje przy pierwszym
  uruchomieniu i zostaje wypełniona danymi przykładowymi
  (`backend/sample_data.py`) wyłącznie wtedy, gdy jest pusta.
- **Rejestr zgłoszeń deduplikacji pozostaje w pamięci procesu.** Dotyczy on
  okna `OKNO_DEDUPLIKACJI_MIN` (domyślnie 15 minut), więc jego zawartość traci
  znaczenie po kilkunastu minutach. Po restarcie backendu pierwsze zdarzenie
  jest traktowane jak nowe, nawet jeśli wystąpiło wcześniej.
- Uwierzytelnianie obsługuje **jednego użytkownika** zdefiniowanego w konfiguracji;
  nie ma zarządzania kontami ani ról. Token przechowywany jest wyłącznie w pamięci
  aplikacji, więc po jej ponownym uruchomieniu wymagane jest zalogowanie od nowa.
- Webhooki n8n nie są uwierzytelniane. W tej konfiguracji nasłuchują wyłącznie
  na pętli zwrotnej, ale wystawienie ich poza maszynę wymagałoby dołożenia
  uwierzytelniania.
- Komunikacja odbywa się protokołem **HTTP bez szyfrowania**. We wdrożeniu
  produkcyjnym hasło i token wymagałyby połączenia zabezpieczonego TLS.
- Przepustowość modelu ogranicza przepustowość całego systemu. Przy zbyt niskim
  progu ważności po stronie Wazuha liczba zdarzeń przekracza limit zapytań API
  Gemini i wywołania kończą się odpowiedzią `429`. Deduplikacja sama tego nie
  rozwiązuje — próg trzeba dobrać do przepustowości modelu.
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
