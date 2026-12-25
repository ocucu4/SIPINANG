"""PostgreSQL storage for SIPINANG. Keep all session settings transaction-local."""
from __future__ import annotations

import sqlite3
from urllib.parse import parse_qsl, urlencode, urlsplit

import psycopg
from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row


def connect(url: str):
    parts = urlsplit(url)
    if parts.scheme not in ("postgres", "postgresql") or not parts.hostname:
        raise ValueError("Gunakan URL PostgreSQL untuk SIPINANG.")
    if parts.hostname.endswith(".pooler.supabase.com"):
        # Vercel's integration appends the tracking field "supa", unknown to libpq.
        params = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "supa"]
        url = parts._replace(query=urlencode(params)).geturl()
    # Supavisor transaction mode cannot retain named prepared statements.
    options = {} if parts.hostname in ("localhost", "127.0.0.1", "::1") else {"sslmode": "require"}
    return psycopg.connect(url, row_factory=dict_row, prepare_threshold=None,
                           connect_timeout=10, **options)


class PostgresStore:
    """One connection per Flask request. Close always rolls back unfinished work."""

    def __init__(self, url: str):
        self.conn = connect(url)

    def execute(self, query: str, params=()):
        if self.conn.info.transaction_status == TransactionStatus.IDLE:
            self.conn.execute("SET LOCAL search_path TO pg_catalog, sipinang")
        try:
            # All SIPINANG queries reserve '?' for parameters. Bind values separately.
            return self.conn.execute(query.replace("?", "%s"), params)
        except psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError("Data melanggar batasan database.") from exc

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        if kind is None:
            self.commit()
        else:
            self.rollback()
