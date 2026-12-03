# -*- coding: utf-8 -*-
"""SQLite 存储层：建表 + 种子导入（仅当表为空时）。"""
import json
import os
import sqlite3
import threading

from . import seed

_DB_PATH = os.environ.get(
    "WORKBENCH_DB",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "platform.db"),
)
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    layer INTEGER NOT NULL,
    status_kind TEXT NOT NULL CHECK (status_kind IN ('live','snapshot','external')),
    status_text TEXT DEFAULT '',
    last_active TEXT DEFAULT '',
    detail TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT DEFAULT '',
    title TEXT NOT NULL,
    detail TEXT DEFAULT '',
    source TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    role TEXT DEFAULT '',
    kind TEXT NOT NULL CHECK (kind IN ('human','bot')),
    note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    value TEXT DEFAULT '',
    type TEXT NOT NULL DEFAULT 'text'
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    schedule TEXT DEFAULT '',
    status TEXT DEFAULT '',
    last_run TEXT DEFAULT '',
    detail TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    source TEXT DEFAULT '',
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alarms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    device TEXT NOT NULL,
    code TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    shift TEXT,
    note TEXT DEFAULT '',
    source TEXT NOT NULL DEFAULT 'seed'
);
CREATE TABLE IF NOT EXISTS alarm_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    display_key TEXT UNIQUE NOT NULL,
    date TEXT NOT NULL,
    time TEXT DEFAULT '',
    device_no TEXT DEFAULT '',
    category TEXT DEFAULT '',
    device_name TEXT DEFAULT '',
    device TEXT NOT NULL,
    code TEXT NOT NULL,
    code_norm TEXT NOT NULL,
    description TEXT DEFAULT '',
    note_base TEXT DEFAULT '',
    shift TEXT DEFAULT '',
    status TEXT DEFAULT '',
    source_photo TEXT DEFAULT '',
    merged TEXT DEFAULT '',
    pair_code TEXT DEFAULT '',
    source_file TEXT DEFAULT '',
    ingested_at TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_alarm_events_date ON alarm_events (date);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT DEFAULT '',
    source TEXT DEFAULT '',
    action TEXT NOT NULL,
    entity TEXT DEFAULT '',
    entity_id TEXT DEFAULT '',
    changes TEXT DEFAULT '',
    ip TEXT DEFAULT '',
    ua TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS api_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    token_hash TEXT NOT NULL,
    created_at TEXT DEFAULT '',
    revoked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS custom_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    layer INTEGER NOT NULL,
    detail TEXT DEFAULT '',
    upstream_key TEXT DEFAULT '',
    created_at TEXT DEFAULT '',
    updated_at TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sub_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    parent_key TEXT NOT NULL,
    name TEXT NOT NULL,
    detail TEXT DEFAULT '',
    conn_state TEXT NOT NULL DEFAULT 'registered'
        CHECK (conn_state IN ('live','registered','planned')),
    upstream_key TEXT DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT '',
    updated_at TEXT DEFAULT ''
);
"""


def get_conn():
    os.makedirs(os.path.dirname(_DB_PATH), exist_ok=True)
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    # 并发调优（上报 API + Excel 入库 + UI 写同库）：WAL 避免读写互锁，
    # busy_timeout 让偶发锁等待而不是直接报 database is locked
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db():
    with _lock:
        conn = get_conn()
        try:
            conn.executescript(SCHEMA)
            # 旧库迁移：alarms 补 source 列（种子行记 'seed'，Excel 聚合行记 'xlsx'）
            cols = [r[1] for r in conn.execute("PRAGMA table_info(alarms)")]
            if cols and "source" not in cols:
                conn.execute(
                    "ALTER TABLE alarms ADD COLUMN source TEXT NOT NULL DEFAULT 'seed'")
            if conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT INTO nodes (key,name,layer,status_kind,status_text,last_active,detail)"
                    " VALUES (:key,:name,:layer,:status_kind,:status_text,:last_active,:detail)",
                    seed.NODES,
                )
            if conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0] == 0:
                # seed.CHANGES 按「新→旧」书写；入库时反转为旧→新插入，
                # 使 id 越大越新，ORDER BY id DESC 即时间倒序（含后续上报追加）。
                conn.executemany(
                    "INSERT INTO changes (ts,actor,title,detail,source) VALUES (:ts,:actor,:title,:detail,:source)",
                    list(reversed(seed.CHANGES)),
                )
            if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT INTO users (name,role,kind,note) VALUES (:name,:role,:kind,:note)",
                    seed.USERS,
                )
            if conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT INTO settings (key,label,value,type) VALUES (:key,:label,:value,:type)",
                    seed.SETTINGS,
                )
            if conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT INTO tasks (key,name,schedule,status,last_run,detail)"
                    " VALUES (:key,:name,:schedule,:status,:last_run,:detail)",
                    seed.TASKS,
                )
            conn.execute(
                "INSERT OR IGNORE INTO kv (key,value) VALUES ('pending_items', ?)",
                (json.dumps(seed.PENDING, ensure_ascii=False),),
            )
            if conn.execute("SELECT COUNT(*) FROM alarms").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT INTO alarms (date,device,code,count,shift,note)"
                    " VALUES (:date,:device,:code,:count,:shift,:note)",
                    seed.ALARMS,
                )
            conn.execute(
                "INSERT OR IGNORE INTO kv (key,value) VALUES ('board_snapshot', ?)",
                (json.dumps(seed.BOARD_SNAPSHOT, ensure_ascii=False),),
            )
            # sub_nodes 以 seed 为准按 key upsert：新增父节点的内部图（如第③层
            # 三引擎）自动入库，已有行的文案/状态随 seed 修订同步（子节点无 UI
            # 编辑入口，种子即事实来源）。
            conn.executemany(
                "INSERT INTO sub_nodes (key,parent_key,name,detail,conn_state,"
                "upstream_key,sort,created_at,updated_at)"
                " VALUES (:key,:parent_key,:name,:detail,:conn_state,"
                ":upstream_key,:sort,'2026-10-28 20:50','2026-10-28 20:50')"
                " ON CONFLICT(key) DO UPDATE SET parent_key=excluded.parent_key,"
                " name=excluded.name, detail=excluded.detail,"
                " conn_state=excluded.conn_state, upstream_key=excluded.upstream_key,"
                " sort=excluded.sort",
                seed.SUB_NODES,
            )
            conn.commit()
        finally:
            conn.close()
