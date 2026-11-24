"""Generuje skrót bcrypt hasła do wklejenia w backend/.env (HASLO_HASH).

Uruchomienie (z katalogu backend/):
    python haslo.py

Skrypt niczego nie zapisuje — tylko wypisuje skrót na ekran.
"""

import getpass
import sys

import bcrypt

MAKS_BAJTOW = 72  # ograniczenie algorytmu bcrypt


def main() -> None:
    haslo = getpass.getpass("Hasło: ")
    if not haslo:
        sys.exit("Hasło nie może być puste.")
    if len(haslo.encode("utf-8")) > MAKS_BAJTOW:
        sys.exit(f"Hasło jest za długie (bcrypt obsługuje maks. {MAKS_BAJTOW} bajty).")
    if getpass.getpass("Powtórz hasło: ") != haslo:
        sys.exit("Hasła nie są identyczne.")

    skrot = bcrypt.hashpw(haslo.encode("utf-8"), bcrypt.gensalt()).decode()
    print("\nWklej do backend/.env:")
    # Apostrofy wyłączają interpretację znaków $ w pliku .env.
    print(f"HASLO_HASH='{skrot}'")


if __name__ == "__main__":
    main()
