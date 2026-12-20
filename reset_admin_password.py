"""Reset password akun Admin SIPINANG secara lokal."""
import os
import sqlite3
from getpass import getpass
from pathlib import Path
from werkzeug.security import generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("SIPINANG_DATABASE", str(BASE_DIR / "instance" / "sipinang.db")))


def main():
    if not DB_PATH.exists():
        raise SystemExit(f"Database tidak ditemukan: {DB_PATH}")
    new_password = getpass("Masukkan kata sandi Admin baru (minimal 12 karakter): ")
    confirm = getpass("Ulangi kata sandi baru: ")
    if len(new_password) < 12:
        raise SystemExit("Kata sandi harus minimal 12 karakter.")
    if new_password != confirm:
        raise SystemExit("Konfirmasi kata sandi tidak sama.")
    with sqlite3.connect(DB_PATH) as db:
        exists = db.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
        if not exists:
            raise SystemExit("Akun Admin belum ada. Jalankan app.py terlebih dahulu untuk bootstrap akun Admin.")
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_password), exists[0]),
        )
    print("Password Admin berhasil direset. Silakan login kembali ke SIPINANG.")


if __name__ == "__main__":
    main()
