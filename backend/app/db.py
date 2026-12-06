from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS devices (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          site TEXT NOT NULL,
          active TEXT NOT NULL DEFAULT '是'
        );
        CREATE TABLE IF NOT EXISTS sessions (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          client_id TEXT NOT NULL,
          state TEXT NOT NULL DEFAULT '在线',
          attached_will_id INTEGER,
          opened_at TEXT NOT NULL,
          closed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS wills (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          session_id INTEGER,
          topic TEXT NOT NULL,
          payload TEXT NOT NULL,
          qos INTEGER NOT NULL DEFAULT 1,
          retain TEXT NOT NULL DEFAULT '否',
          state TEXT NOT NULL DEFAULT '已附着',
          ttl_snap INTEGER NOT NULL DEFAULT 0,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deliveries (
          id INTEGER PRIMARY KEY,
          will_id INTEGER NOT NULL,
          session_id INTEGER NOT NULL,
          device_id INTEGER NOT NULL,
          topic TEXT NOT NULL,
          payload TEXT NOT NULL,
          state TEXT NOT NULL DEFAULT '待投',
          reason TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS receipts (
          id INTEGER PRIMARY KEY,
          delivery_id INTEGER NOT NULL,
          code TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS policy (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          ttl_sec INTEGER NOT NULL,
          auto_fire TEXT NOT NULL DEFAULT '是',
          void_on_reconnect TEXT NOT NULL DEFAULT '否',
          shorten_scope TEXT NOT NULL DEFAULT '回溯',
          freeze TEXT NOT NULL DEFAULT '否'
        );
        -- 每端一份存活秒/改短推进作用域；甲改短不得动乙的宽秒。
        CREATE TABLE IF NOT EXISTS device_policy (
          device_id INTEGER PRIMARY KEY,
          ttl_sec INTEGER NOT NULL,
          shorten_scope TEXT NOT NULL DEFAULT '回溯',
          ttl_changed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inflight (
          id INTEGER PRIMARY KEY,
          session_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          target TEXT NOT NULL,
          state TEXT NOT NULL,
          policy_snap TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS verify_proj (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          projection TEXT NOT NULL,
          at TEXT NOT NULL
        );
        """
    )
    migrate(conn)


def migrate(conn: sqlite3.Connection) -> None:
    """给旧库补列/补表。改短推进作用域与存活秒按端落库，旧遗言记附着时秒快照。"""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(wills)").fetchall()}
    if "ttl_snap" not in cols:
        conn.execute("ALTER TABLE wills ADD COLUMN ttl_snap INTEGER NOT NULL DEFAULT 0")
    pcols = {r["name"] for r in conn.execute("PRAGMA table_info(policy)").fetchall()}
    if "shorten_scope" not in pcols:
        conn.execute("ALTER TABLE policy ADD COLUMN shorten_scope TEXT NOT NULL DEFAULT '回溯'")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS device_policy (
          device_id INTEGER PRIMARY KEY,
          ttl_sec INTEGER NOT NULL,
          shorten_scope TEXT NOT NULL DEFAULT '回溯',
          ttl_changed_at TEXT NOT NULL
        )
        """
    )
    # 旧库没有按端存活秒时，用全局 TTL 兜底一次
    pol = conn.execute("SELECT * FROM policy WHERE id=1").fetchone()
    if pol is not None:
        ttl = pol["ttl_sec"]
        scope = pol["shorten_scope"] if "shorten_scope" in pol.keys() else "回溯"
        # 旧遗言无快照：把改库当刻在用的秒记为附着时秒，只管此后档才不会误吃新秒
        conn.execute("UPDATE wills SET ttl_snap=? WHERE ttl_snap=0", (ttl,))
        for d in conn.execute("SELECT id FROM devices").fetchall():
            conn.execute(
                "INSERT OR IGNORE INTO device_policy(device_id, ttl_sec, shorten_scope, ttl_changed_at) "
                "VALUES (?,?,?,?)",
                (d["id"], ttl, scope, "1970-01-01T00:00:00Z"),
            )

