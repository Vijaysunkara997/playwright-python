"""Manually migrate the inspected LMS SQLite schema into an empty PostgreSQL database.

This script is never called by server.py. It requires --confirm-migration, creates
a SQLite backup, refuses a non-empty PostgreSQL target, copies all application
tables in one PostgreSQL transaction, and verifies row counts before commit.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import cast

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from server import CASA_ACCOUNT_NUMBER, initialize_db

BASE_DIR = Path(__file__).resolve().parent
SQLITE_PATH = BASE_DIR / "lms_loans.sqlite3"
TABLES = ("app_settings", "casa_accounts", "loans", "repayment_schedule", "loan_transactions")
SEED_CASA_BALANCE = 10_000_000
BATCH_SIZE = 1000


def sqlite_columns(connection: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]


def postgres_columns(connection: psycopg.Connection, table: str) -> list[str]:
    rows = connection.execute(
        """SELECT column_name FROM information_schema.columns
           WHERE table_schema = current_schema() AND table_name = %s
           ORDER BY ordinal_position""",
        (table,),
    ).fetchall()
    return [row["column_name"] for row in rows]


def create_source_backup() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = SQLITE_PATH.with_name(f"{SQLITE_PATH.stem}.pre-migration-{timestamp}.sqlite3.bak")
    with sqlite3.connect(SQLITE_PATH) as source, sqlite3.connect(backup_path) as backup:
        source.backup(backup)
    return backup_path


def source_table_counts(source: sqlite3.Connection) -> dict[str, int]:
    actual_tables = {
        row[0]
        for row in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if row[0] != "sqlite_sequence"
    }
    expected_tables = set(TABLES)
    if actual_tables != expected_tables:
        raise RuntimeError(
            "SQLite table list differs from the inspected schema; refusing to omit or guess tables. "
            f"Missing: {sorted(expected_tables - actual_tables)}; additional: {sorted(actual_tables - expected_tables)}"
        )
    schema_objects = {
        (row[0], row[1])
        for row in source.execute("SELECT type, name FROM sqlite_master WHERE sql IS NOT NULL")
    }
    expected_objects = {("table", table) for table in TABLES}
    if schema_objects != expected_objects:
        raise RuntimeError(
            "SQLite schema contains additional or changed indexes, views, or triggers; refusing to omit them. "
            f"Unexpected objects: {sorted(schema_objects ^ expected_objects)}"
        )
    return {
        table: source.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        for table in TABLES
    }


def assert_empty_target(connection: psycopg.Connection) -> None:
    for table in TABLES:
        count_row = connection.execute(
            sql.SQL("SELECT COUNT(*) AS count FROM {}").format(sql.Identifier(table))
        ).fetchone()
        if count_row is None:
            raise RuntimeError(f"Could not verify PostgreSQL table {table}.")
        count = cast(dict[str, int], count_row)["count"]
        if table != "casa_accounts" and count != 0:
            raise RuntimeError(f"PostgreSQL table {table} is not empty; no rows were migrated.")

    casa_rows = connection.execute("SELECT account_number, balance FROM casa_accounts").fetchall()
    if casa_rows and not (
        len(casa_rows) == 1
        and casa_rows[0]["account_number"] == CASA_ACCOUNT_NUMBER
        and float(casa_rows[0]["balance"]) == SEED_CASA_BALANCE
    ):
        raise RuntimeError("PostgreSQL CASA data is not the untouched demo seed; refusing to overwrite it.")


def migrate() -> None:
    if not os.environ.get("DATABASE_URL"):
        raise RuntimeError("Set DATABASE_URL to the Neon PostgreSQL connection string first.")
    if not SQLITE_PATH.is_file():
        raise FileNotFoundError(f"SQLite database not found: {SQLITE_PATH}")

    initialize_db()
    with psycopg.connect(os.environ["DATABASE_URL"], sslmode="require", row_factory=dict_row) as target:
        assert_empty_target(target)

    backup_path = create_source_backup()
    print(f"SQLite backup created: {backup_path.name}")

    with sqlite3.connect(SQLITE_PATH) as source:
        source.row_factory = sqlite3.Row
        counts = source_table_counts(source)

        with psycopg.connect(os.environ["DATABASE_URL"], sslmode="require", row_factory=dict_row) as target:
            target.execute(
                sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(
                    sql.SQL(", ").join(map(sql.Identifier, TABLES))
                )
            )
            assert_empty_target(target)
            with target.cursor() as cursor:
                # Remove only the known, untouched demo seed created by server startup.
                cursor.execute(
                    "DELETE FROM casa_accounts WHERE account_number = %s AND balance = %s",
                    (CASA_ACCOUNT_NUMBER, SEED_CASA_BALANCE),
                )

                for table in TABLES:
                    columns = sqlite_columns(source, table)
                    if set(columns) != set(postgres_columns(target, table)):
                        raise RuntimeError(f"Column list differs for {table}; refusing to omit or guess columns.")

                    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                        sql.Identifier(table),
                        sql.SQL(", ").join(map(sql.Identifier, columns)),
                        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
                    )
                    source_cursor = source.execute(f'SELECT * FROM "{table}"')
                    while batch := source_cursor.fetchmany(BATCH_SIZE):
                        cursor.executemany(statement, [tuple(row[column] for column in columns) for row in batch])

                actual_counts = {
                    table: target.execute(
                        sql.SQL("SELECT COUNT(*) AS count FROM {}").format(sql.Identifier(table))
                    ).fetchone()["count"]
                    for table in TABLES
                }
                if counts != actual_counts:
                    raise RuntimeError(f"Row-count verification failed; source counts {counts}, PostgreSQL counts {actual_counts}.")

                for table in ("loans", "loan_transactions"):
                    sequence = target.execute("SELECT pg_get_serial_sequence(%s, 'id') AS sequence", (table,)).fetchone()["sequence"]
                    maximum = target.execute(sql.SQL("SELECT MAX(id) AS maximum FROM {}").format(sql.Identifier(table))).fetchone()["maximum"]
                    if sequence and maximum is not None:
                        cursor.execute("SELECT setval(%s::regclass, %s, true)", (sequence, maximum))

    print("Migration committed. Verified row counts:")
    for table in TABLES:
        print(f"  {table}: {counts[table]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manually migrate LMS SQLite records to PostgreSQL.")
    parser.add_argument(
        "--confirm-migration",
        action="store_true",
        help="Confirm that copying customer records into the configured PostgreSQL database is approved.",
    )
    args = parser.parse_args()
    if not args.confirm_migration:
        parser.error("No data was copied. Re-run with --confirm-migration only after you approve migration.")
    migrate()


if __name__ == "__main__":
    main()
