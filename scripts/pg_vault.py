"""Logical PostgreSQL backup. Restore only into a newly created private schema.

Run with python -m scripts.pg_vault. The station index comes from Routes at
startup. Trips rebuilds LangGraph interrupts from the durable approval journal.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from uuid import uuid4

import psycopg
from psycopg import sql

from src.pg_store import initialize


ROOT = Path(__file__).resolve().parents[1] / ".local" / "pg-backups"
TABLES = {
    "trips": ("id", "owner", "body"),
    "approvals": ("trip_id", "revision", "thread", "fingerprint", "decision"),
    "trip_dialogue": ("trip_id", "driving_mode", "history"),
}


def backup(root, dsn):
    # One consistent, read-only snapshot, including decisions committed before graph resume.
    with psycopg.connect(dsn, connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        schema = db.execute("SELECT current_schema()").fetchone()[0]
        if not schema or schema == "public":
            raise ValueError("Chưa chọn schema nguồn riêng.")
        snapshot = {table: db.execute(sql.SQL("SELECT {} FROM {}").format(
            sql.SQL(",").join(map(sql.Identifier, columns)), sql.Identifier(schema, table)
        )).fetchall() for table, columns in TABLES.items()}
    payload = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode()
    tag = uuid4().hex
    folder = root / tag
    folder.mkdir(mode=0o700, parents=True)
    (folder / "trips.json").write_bytes(payload)
    manifest = {"version": 1, "sha256": hashlib.sha256(payload).hexdigest()}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tag


def restore(root, tag, dsn, schema):
    if not re.fullmatch("[a-f0-9]{32}", tag) or not re.fullmatch("[a-z][a-z0-9_]{0,62}", schema):
        raise ValueError("Tên bản sao hoặc schema không hợp lệ.")
    folder = root / tag
    payload = (folder / "trips.json").read_bytes()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest != {"version": 1, "sha256": hashlib.sha256(payload).hexdigest()}:
        raise ValueError("Bản sao không khớp manifest.")
    snapshot = json.loads(payload)
    if snapshot.keys() != TABLES.keys():
        raise ValueError("Bản sao thiếu bảng hoặc không đúng cấu trúc.")
    # CREATE SCHEMA and every row load share one transaction. No partial restore.
    with psycopg.connect(dsn, connect_timeout=5) as db, db.cursor() as cur:
        try:
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        except psycopg.errors.DuplicateSchema:
            raise ValueError("Schema đã tồn tại. Hãy chọn tên mới.") from None
        cur.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema)))
        initialize(db)
        for table, columns in TABLES.items():
            statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns)),
                sql.SQL(",").join(sql.Placeholder() for _ in columns))
            cur.executemany(statement, snapshot[table])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("backup")
    load = actions.add_parser("restore")
    load.add_argument("tag")
    load.add_argument("--schema", required=True)
    args = parser.parse_args()
    dsn = os.environ["DATABASE_URL"]
    if args.command == "backup":
        print(backup(ROOT, dsn))
    else:
        restore(ROOT, args.tag, dsn, args.schema)
        print(f"Đã khôi phục vào schema {args.schema}.")


if __name__ == "__main__":
    main()
