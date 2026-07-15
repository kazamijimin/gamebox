import os
import re

import psycopg
from psycopg.rows import dict_row


class Error(Exception):
    pass


def _translate_query(query):
    translated = query.replace("`", '"')
    translated = re.sub(r"\bRAND\(\)", "RANDOM()", translated, flags=re.IGNORECASE)
    translated = re.sub(r"\bIFNULL\s*\(", "COALESCE(", translated, flags=re.IGNORECASE)
    translated = re.sub(r"\bLIKE\b", "ILIKE", translated, flags=re.IGNORECASE)
    return translated


def connect(**_kwargs):
    database_url = os.getenv("SUPABASE_DB_URL") or os.getenv("DATABASE_URL")
    if not database_url:
        raise Error("SUPABASE_DB_URL or DATABASE_URL is required.")
    try:
        return Connection(psycopg.connect(database_url, sslmode="require"))
    except Exception as exc:
        raise Error(str(exc)) from exc


class Connection:
    def __init__(self, connection):
        self._connection = connection

    def cursor(self, dictionary=False):
        return Cursor(self._connection, dictionary=dictionary)

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()


class Cursor:
    def __init__(self, connection, dictionary=False):
        self._connection = connection
        self._dictionary = dictionary
        self._cursor = connection.cursor(row_factory=dict_row if dictionary else None)
        self.lastrowid = None

    def execute(self, query, params=None):
        query = _translate_query(query)
        params = params or ()

        if query.lstrip().lower().startswith("insert into") and " returning " not in query.lower():
            query = f"{query} RETURNING id"
            self._cursor.execute(query, params)
            row = self._cursor.fetchone()
            if row is not None:
                self.lastrowid = row["id"] if self._dictionary else row[0]
            return

        self._cursor.execute(query, params)

    def executemany(self, query, params_seq):
        query = _translate_query(query)
        self._cursor.executemany(query, params_seq)

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def close(self):
        self._cursor.close()
