"""PostgreSQL access, plus an optional private server that lives inside the project folder.

The private server avoids needing the password of any database already on the machine:
it has its own data folder (.pgdata), port and generated password, and is easy to delete.
"""
from __future__ import annotations

import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

import pandas as pd
import psycopg
from dotenv import dotenv_values

from src.common.config import DATABASE, LOGS, ROOT, TABLES, extract_date, get_logger, last_week

log = get_logger("database")
ENV_FILE, PGDATA = ROOT / ".env", ROOT / ".pgdata"


def env() -> dict:
    """Values from the project's .env, overridden by real environment variables."""
    values = dict(dotenv_values(ENV_FILE)) if ENV_FILE.exists() else {}
    keys = ["DB_MANAGED", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "PG_BIN"]
    values.update({k: os.environ[k] for k in keys if k in os.environ})
    return values


def pg_bin() -> Path:
    configured = env().get("PG_BIN")
    candidates = [Path(configured)] if configured else []
    if found := shutil.which("pg_ctl"):
        candidates.append(Path(found).parent)
    program_files = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "PostgreSQL"
    candidates += sorted(program_files.glob("*/bin"), reverse=True) + sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True)
    for folder in candidates:
        if (folder / "pg_ctl.exe").exists() or (folder / "pg_ctl").exists():
            return folder
    raise RuntimeError("PostgreSQL programs not found. Set PG_BIN in .env, or use DB_MANAGED=external.")


def _free_port(start: int = 5433) -> int:
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("No free port between 5433 and 5482")


def init_local() -> None:
    """Create .env (if absent) and the private PostgreSQL data folder."""
    if not ENV_FILE.exists():
        ENV_FILE.write_text(f"DB_MANAGED=local\nDB_HOST=localhost\nDB_PORT={_free_port()}\nDB_NAME=ecommerce_ops\n"
                            f"DB_USER=ops_analyst\nDB_PASSWORD={secrets.token_urlsafe(18)}\n", encoding="utf-8")
        log.info("created .env with a generated password")
    if env().get("DB_MANAGED") != "local" or (PGDATA / "PG_VERSION").exists():
        return
    fd, password_file = tempfile.mkstemp()
    try:
        with os.fdopen(fd, "w") as f:
            f.write(env()["DB_PASSWORD"])
        subprocess.run([str(pg_bin() / "initdb"), "-D", str(PGDATA), "-U", env()["DB_USER"], "-A", "scram-sha-256",
                        f"--pwfile={password_file}", "-E", "UTF8", "--locale=C"], check=True, stdout=subprocess.DEVNULL)
    finally:
        os.unlink(password_file)
    log.info("initialised private PostgreSQL data folder")


def is_running() -> bool:
    return subprocess.run([str(pg_bin() / "pg_ctl"), "status", "-D", str(PGDATA)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def start() -> None:
    init_local()
    if env().get("DB_MANAGED") != "local" or is_running():
        return
    LOGS.mkdir(exist_ok=True)
    # listen on this machine only
    subprocess.run([str(pg_bin() / "pg_ctl"), "start", "-w", "-D", str(PGDATA), "-l", str(LOGS / "postgres.log"),
                    "-o", f"-p {env()['DB_PORT']} -c listen_addresses=localhost"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log.info("private PostgreSQL started on port %s", env()["DB_PORT"])


def stop() -> None:
    if (PGDATA / "PG_VERSION").exists() and is_running():
        subprocess.run([str(pg_bin() / "pg_ctl"), "stop", "-w", "-m", "fast", "-D", str(PGDATA)], check=True, stdout=subprocess.DEVNULL)
        log.info("private PostgreSQL stopped")


def connect(dbname: str | None = None, **kwargs) -> psycopg.Connection:
    e = env()
    if not e.get("DB_PASSWORD"):
        raise RuntimeError("Database is not configured. Run `python main.py db-init` first.")
    return psycopg.connect(host=e["DB_HOST"], port=e["DB_PORT"], user=e["DB_USER"], password=e["DB_PASSWORD"],
                           dbname=dbname or e["DB_NAME"], connect_timeout=5, **kwargs)


def ensure_database() -> None:
    start()
    if env()["DB_MANAGED"] != "local":
        return
    with connect("postgres", autocommit=True) as con:
        name = env()["DB_NAME"]
        if not con.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            con.execute(psycopg.sql.SQL("CREATE DATABASE {}").format(psycopg.sql.Identifier(name)))


def load_tables(data: dict[str, pd.DataFrame]) -> None:
    """Rebuild the `ops` schema and bulk-load the cleaned tables, all in one transaction."""
    ensure_database()
    with connect() as con:
        con.execute((DATABASE / "schema.sql").read_text(encoding="utf-8"))
        for table in TABLES:
            frame = data[table]
            columns = psycopg.sql.SQL(", ").join(map(psycopg.sql.Identifier, frame.columns))
            statement = psycopg.sql.SQL("COPY ops.{} ({}) FROM STDIN").format(psycopg.sql.Identifier(table), columns)
            with con.cursor() as cur, cur.copy(statement) as copy:
                for row in frame.astype(object).where(frame.notna(), None).itertuples(index=False, name=None):
                    copy.write_row(row)
        con.execute("INSERT INTO ops.reporting_params VALUES (%s, %s)", (last_week().date(), extract_date().date()))
        con.execute((DATABASE / "indexes.sql").read_text(encoding="utf-8"))
        con.execute("ANALYZE")
        counts = {t: con.execute(f"SELECT count(*) FROM ops.{t}").fetchone()[0] for t in TABLES}
    wrong = {t: (n, len(data[t])) for t, n in counts.items() if n != len(data[t])}
    if wrong:
        raise RuntimeError(f"Row counts differ after load: {wrong}")
    log.info("loaded %s rows; all row counts match the CSV files", f"{sum(counts.values()):,}")


def query(sql: str) -> pd.DataFrame:
    with connect() as con:
        con.execute("SET search_path TO ops")
        cur = con.execute(sql)
        return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
