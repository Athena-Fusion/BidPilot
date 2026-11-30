"""SQLite store and idempotent schema migration for private project data."""

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import stat

from backend.config import OUTPUT_DIR


@contextmanager
def connection():
    database = Path(OUTPUT_DIR) / "worksheets.sqlite3"
    fd = os.open(database, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if (
            os.name == "posix"
            and os.fstat(fd).st_uid == os.getuid()
            and stat.S_IMODE(os.fstat(fd).st_mode) & 0o077
        ):
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    db = sqlite3.connect(database, timeout=15)
    try:
        db.row_factory = sqlite3.Row
        if db.execute("PRAGMA user_version").fetchone()[0] < 4:
            db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS worksheets (
              id TEXT PRIMARY KEY, tender_id TEXT NOT NULL, title TEXT NOT NULL, filename TEXT NOT NULL,
              blocks TEXT NOT NULL, block_count INTEGER NOT NULL, original BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS reviews (
              sheet_id TEXT NOT NULL, block_id INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY (sheet_id, block_id));
            CREATE TABLE IF NOT EXISTS accounts (name TEXT PRIMARY KEY, digest TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS analysis_results (
              id TEXT PRIMARY KEY,tender_id TEXT NOT NULL,owner TEXT NOT NULL,created TEXT NOT NULL,data TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS analysis_by_owner ON analysis_results(owner,created);
            CREATE TABLE IF NOT EXISTS uploads (id TEXT PRIMARY KEY, owner TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS upload_names (id TEXT PRIMARY KEY, filename TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS members (
              sheet_id TEXT NOT NULL, name TEXT NOT NULL, role TEXT NOT NULL, PRIMARY KEY (sheet_id,name));
            CREATE TABLE IF NOT EXISTS bid_documents (
              sheet_id TEXT NOT NULL, revision INTEGER NOT NULL, filename TEXT NOT NULL, digest TEXT NOT NULL,
              blocks TEXT NOT NULL, block_count INTEGER NOT NULL, original BLOB NOT NULL,
              PRIMARY KEY(sheet_id,revision));
            CREATE TABLE IF NOT EXISTS supplements (
              sheet_id TEXT NOT NULL, revision INTEGER NOT NULL, filename TEXT NOT NULL, digest TEXT NOT NULL,
              start_block INTEGER NOT NULL, original BLOB NOT NULL, PRIMARY KEY(sheet_id,revision));
            CREATE TABLE IF NOT EXISTS audit (
              id INTEGER PRIMARY KEY, sheet_id TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
              block_id INTEGER, detail TEXT NOT NULL, created TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS audit_project ON audit(sheet_id,id);
            CREATE INDEX IF NOT EXISTS members_by_name ON members(name,sheet_id);
            CREATE TABLE IF NOT EXISTS parsed_documents (
              digest TEXT NOT NULL,kind TEXT NOT NULL,parser_version INTEGER NOT NULL,blocks TEXT NOT NULL,
              PRIMARY KEY(digest,kind,parser_version));
            CREATE TABLE IF NOT EXISTS imports (
              id TEXT PRIMARY KEY,sheet_id TEXT NOT NULL,actor TEXT NOT NULL,kind TEXT NOT NULL,base_revision INTEGER NOT NULL,
              digest TEXT NOT NULL,state TEXT NOT NULL,total INTEGER NOT NULL,progress INTEGER NOT NULL,message TEXT NOT NULL,created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS import_files (
              job_id TEXT NOT NULL,seq INTEGER NOT NULL,name TEXT NOT NULL,original BLOB NOT NULL,PRIMARY KEY(job_id,seq));
            CREATE INDEX IF NOT EXISTS imports_by_project ON imports(sheet_id,state);
            CREATE TABLE IF NOT EXISTS analysis_jobs (
              id TEXT PRIMARY KEY,owner TEXT NOT NULL,tender_id TEXT NOT NULL,state TEXT NOT NULL,result_id TEXT NOT NULL,
              message TEXT NOT NULL,created TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS analysis_jobs_owner ON analysis_jobs(owner,state);
            PRAGMA user_version=4;
            COMMIT;
        """)
        if db.execute("PRAGMA user_version").fetchone()[0] < 5:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("PRAGMA user_version").fetchone()[0] < 5:
                    if "local_only" not in {
                        r["name"]
                        for r in db.execute("PRAGMA table_info(analysis_jobs)")
                    }:
                        db.execute(
                            "ALTER TABLE analysis_jobs ADD COLUMN local_only INTEGER NOT NULL DEFAULT 0"
                        )
                    db.execute("PRAGMA user_version=5")
        with db:
            yield db
    finally:
        db.close()
