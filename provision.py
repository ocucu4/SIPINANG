"""Initialize a new PostgreSQL schema using only SIPINANG knowledge tables."""
from __future__ import annotations

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from werkzeug.security import generate_password_hash

from postgres_store import connect

ROOT = Path(__file__).resolve().parent
# Explicit allowlist. Never copy accounts, audit logs, sessions or diagnosis history.
COLUMNS = {
    "diseases": "id,name,description,handling,created_at,local_name,scientific_name,prevention,source_reference,is_active",
    "symptoms": "id,code,name,description,created_at,is_active",
    "rules": "id,disease_id,symptom_id,cf_expert,expert_note,source_reference,is_active",
}


def read_knowledge(path: Path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        source.execute("BEGIN")
        if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or source.execute(
            "PRAGMA foreign_key_check"
        ).fetchone():
            raise ValueError("Database sumber tidak konsisten.")
        result = {}
        for table, columns in COLUMNS.items():
            rows = source.execute(f"SELECT {columns} FROM {table} ORDER BY id").fetchall()
            if not rows:
                raise ValueError(f"Tabel sumber {table} masih kosong.")
            result[table] = rows
        return result


def provision(url: str, source: Path, admin_password: str | None, *, verify_only=False):
    data = read_knowledge(source)
    if not verify_only and (not admin_password or len(admin_password) < 12):
        raise ValueError("Tentukan SIPINANG_ADMIN_PASSWORD baru minimal 12 karakter.")
    with connect(url) as db:
        if verify_only:
            db.execute("SET TRANSACTION READ ONLY")
        else:
            # No DROP, truncation, upserts or replacement of a previous deployment.
            if db.execute("SELECT to_regnamespace('sipinang') AS existing").fetchone()["existing"]:
                raise ValueError("Skema sipinang sudah ada. Gunakan --verify untuk memeriksa isinya.")
            db.execute((ROOT / "schema_postgres.sql").read_text(encoding="utf-8"))
            db.execute("INSERT INTO sipinang.users (username, password_hash, role) VALUES ('admin', %s, 'admin')",
                       (generate_password_hash(admin_password),))
        for table, columns in COLUMNS.items():
            rows = data[table]
            if not verify_only:
                with db.cursor() as cursor:
                    marks = ",".join(["%s"] * len(rows[0]))
                    cursor.executemany(f"INSERT INTO sipinang.{table} ({columns}) VALUES ({marks})", rows)
                db.execute(f"SELECT setval(pg_get_serial_sequence('sipinang.{table}', 'id'), max(id)) FROM sipinang.{table}")
            stored = db.execute(f"SELECT {columns} FROM sipinang.{table} ORDER BY id").fetchall()
            if [tuple(record.values()) for record in stored] != rows:
                raise ValueError(f"Isi {table} tidak identik dengan sumber.")
    return {table: len(rows) for table, rows in data.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "instance" / "sipinang.db")
    parser.add_argument("--verify", action="store_true", help="Read-only comparison against the source.")
    args = parser.parse_args()
    print(provision(os.environ["SIPINANG_POSTGRES_URL"], args.source,
                    os.environ.get("SIPINANG_ADMIN_PASSWORD"), verify_only=args.verify))
