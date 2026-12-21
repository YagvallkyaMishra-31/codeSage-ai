"""Each row in projects is one immutable Git revision. Publish file sets atomically."""

import sqlite3
import os
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(
    os.getenv("SAGE_HOME", Path(__file__).resolve().parents[2] / "data" / "studio")
)


@contextmanager
def db():
    ROOT.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(ROOT / "workspace.db", timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with db() as c:
        c.executescript("""
        pragma journal_mode=WAL;
        create table if not exists projects(
         id integer primary key, name text, sha text, branch text, state text default 'Queued',
         done integer default 0, total integer default 0, detail text default '', attempt integer default 0,
         heartbeat integer default 0, ready integer default 0, unique(name,sha));
        create table if not exists files(project integer references projects on delete cascade,
         path text, info text, source text, primary key(project,path));
        create table if not exists history(id integer primary key, project integer references projects on delete cascade,
         created text default current_timestamp, answer text);
        create table if not exists vectors(
         project integer references projects on delete cascade,
         model text, digest text, vector blob, primary key(project,model,digest));
        create table if not exists feedback(project integer references projects on delete cascade,
         issue text, status text,primary key(project,issue));
        """)
        c.execute(
            "update projects set state='Queued' where state in ('Downloading','Indexing','Checking')"
        )


def project(pid):
    with db() as c:
        row = c.execute("select * from projects where id=?", (pid,)).fetchone()
        return dict(row) if row else None


def update(pid, **values):
    with db() as c:
        c.execute(
            "update projects set heartbeat=strftime('%s','now'),"
            + ",".join(k + "=?" for k in values)
            + " where id=?",
            (*values.values(), pid),
        )
