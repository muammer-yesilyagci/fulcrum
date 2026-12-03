"""The panel's own small SQLite database: per-minute samples, settings history, speed tests, settings."""
import json
import sqlite3
import threading
import time

from .config import settings

_lock = threading.Lock()
_conn = None

SCHEMA = """
create table if not exists samples (
  ts integer primary key,          -- minute start (unix)
  busy_avg real, busy_max integer, queue_max integer,
  gpu_util real, gpu_mem real, gpu_temp real, gpu_power real,
  tok_s real, ollama_up integer
);
create table if not exists remote_samples (
  ts integer, model text, up integer, busy_avg real, busy_max integer, queue_max integer, tok_s real, primary key (ts, model)
);
create table if not exists config_history (
  id integer primary key autoincrement, ts integer, slots integer, ctx integer,
  result text, note text, used_gb real
);
create table if not exists bench (
  id integer primary key autoincrement, ts integer, cfg text, data text
);
create table if not exists kv (k text primary key, v text);
create table if not exists audit (
  id integer primary key autoincrement, ts integer, user text, action text, detail text
);
"""


def db():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(settings.panel_db, check_same_thread=False, timeout=10)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        if "tok_s" not in [r[1] for r in _conn.execute("pragma table_info(remote_samples)")]:  # 1.3.0 -> 1.4.0
            _conn.execute("alter table remote_samples add column tok_s real")
        _conn.commit()
    return _conn


def execute(sql, args=()):
    with _lock:
        c = db()
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid


def query(sql, args=()):
    with _lock:
        return [dict(r) for r in db().execute(sql, args).fetchall()]


def get(k, default=None):
    rows = query("select v from kv where k=?", (k,))
    return json.loads(rows[0]["v"]) if rows else default


def put(k, v):
    execute("insert into kv(k,v) values(?,?) on conflict(k) do update set v=excluded.v", (k, json.dumps(v)))


def audit(user, action, detail=""):
    execute("insert into audit(ts,user,action,detail) values(?,?,?,?)", (int(time.time()), user, action, detail[:500]))


def prune(days=400):
    for tbl in ("samples", "remote_samples"):
        execute("delete from %s where ts < ?" % tbl, (int(time.time()) - days * 86400,))
