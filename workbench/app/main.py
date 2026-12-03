# -*- coding: utf-8 -*-
"""总工作台平台 · 后端（FastAPI + SQLite），同进程托管前端静态页。

启动： uvicorn app.main:app --host 127.0.0.1 --port 8710
环境变量：
  REPORT_TOKEN  上报口令（POST /api/report 的 X-Report-Token），缺省 dev-token
  WORKBENCH_DB  SQLite 文件路径，缺省 <项目>/data/platform.db
"""
import base64
import hashlib
import json
import os
import secrets
import shutil
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, seed, xlsx_ingest
from .mcp_server import MCP_TOKEN, TokenAuthMiddleware, build_mcp

REPORT_TOKEN = os.environ.get("REPORT_TOKEN", "dev-token")
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")

_mcp = None  # 在文件后部构建（需要注入已定义的查询函数），lifespan 运行时读取


def _ingest_once():
    conn = db.get_conn()
    try:
        return xlsx_ingest.ingest(conn)
    finally:
        conn.close()


def _ingest_loop():
    # 服务器本地直读：启动先入一次，之后每 10 分钟扫一次目录（新日报落盘即入库）
    while True:
        try:
            _ingest_once()
        except Exception:
            pass
        time.sleep(600)


@asynccontextmanager
async def _lifespan(_app):
    db.init_db()
    threading.Thread(target=_ingest_loop, daemon=True).start()
    if _mcp is not None:
        async with _mcp.session_manager.run():
            yield
    else:
        yield


app = FastAPI(title="总工作台平台", version="0.1.0", lifespan=_lifespan)


def _rows(sql, params=()):
    conn = db.get_conn()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


# ---------------- 审计 / 新鲜度 / 健康检查 ----------------

def _actor(req: Request) -> str:
    """从 Caddy 透传的 Basic Auth 头取用户名（只取用户名，绝不存密码）。"""
    auth = req.headers.get("authorization", "")
    if auth.lower().startswith("basic "):
        try:
            decoded = base64.b64decode(auth[6:]).decode("utf-8", "replace")
            return decoded.split(":", 1)[0] or "ui"
        except Exception:
            return "ui"
    return "ui"


def _audit(conn, req, source, action, entity="", entity_id="", changes=None):
    """写一条审计日志（best-effort，失败不影响主流程）。"""
    try:
        conn.execute(
            "INSERT INTO audit_log (ts, actor, source, action, entity, entity_id,"
            " changes, ip, ua) VALUES (?,?,?,?,?,?,?,?,?)",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             _actor(req) if req is not None else "",
             source, action, entity, str(entity_id),
             json.dumps(changes or {}, ensure_ascii=False),
             (req.client.host if req is not None and req.client else ""),
             (req.headers.get("user-agent", "")[:120] if req is not None else "")))
    except Exception:
        pass


def _diff(old: dict, new: dict, fields) -> dict:
    return {f: {"old": old.get(f), "new": new.get(f)}
            for f in fields if old.get(f) != new.get(f)}


STALE_AFTER_MIN = 75  # 上报通道预期 30 分钟一报，静默超过 75 分钟判掉线
# 由 Jarves 上报器喂数据的节点（reporter/jarves_report.py 的四个 key）。
# 掉线判定看「上报通道是否静默」，不看单节点内容新旧——档案一下午没新报警
# 是没内容、不是掉线；通道静默时这四个节点的数据才整体不可信。
REPORTER_KEYS = {"jarvis-analysis", "alarm-archive", "twin-plant", "notion"}


def _parse_ts(raw):
    try:
        return datetime.fromisoformat(
            (raw or "").strip().replace("T", " ").replace("Z", "")[:19])
    except ValueError:
        return None


def _reporter_silent_min(conn):
    """距最近一次成功上报的分钟数（无记录返回 None）。"""
    row = conn.execute("SELECT MAX(ts) FROM reports").fetchone()
    t = _parse_ts(row[0]) if row else None
    if t is None:
        return None
    return int((datetime.now() - t).total_seconds() // 60)


def _freshness(nodes, silent_min=None):
    """给节点列表补 age_min（内容年龄，仅展示）/ stale（掉线判定）。
    stale 只给上报器喂的 live 节点、且上报通道静默超阈值时才置真。"""
    now = datetime.now()
    reporter_down = silent_min is not None and silent_min > STALE_AFTER_MIN
    for n in nodes:
        n["age_min"] = None
        n["stale"] = False
        t = _parse_ts(n.get("last_active"))
        if t is not None:
            n["age_min"] = int((now - t).total_seconds() // 60)
        if (reporter_down and n.get("status_kind") == "live"
                and n.get("key") in REPORTER_KEYS):
            n["stale"] = True
    return nodes


def _token_name(conn, token: str):
    """校验上报口令：主口令（env）或 api_tokens 表中未吊销的分发口令。
    返回口令名（主口令返回 'master'），不匹配返回 None。"""
    if not token:
        return None
    if token == REPORT_TOKEN:
        return "master"
    h = hashlib.sha256(token.encode()).hexdigest()
    row = conn.execute(
        "SELECT name FROM api_tokens WHERE token_hash=? AND revoked=0", (h,)).fetchone()
    return row["name"] if row else None


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    out = {"status": "ok", "db": "ok"}
    conn = db.get_conn()
    try:
        conn.execute("SELECT 1").fetchone()
        out["last_report_at"] = conn.execute(
            "SELECT MAX(ts) FROM reports").fetchone()[0]
        silent = _reporter_silent_min(conn)
        out["reporter_silent_min"] = silent
        nodes = [dict(r) for r in conn.execute("SELECT * FROM nodes").fetchall()]
        out["stale_nodes"] = [n["name"] for n in _freshness(nodes, silent) if n["stale"]]
        try:
            out["last_ingest_at"] = xlsx_ingest.get_status(conn).get("at")
        except Exception:
            out["last_ingest_at"] = None
    except Exception as e:
        out["status"] = "error"
        out["db"] = f"error: {e}"
    finally:
        conn.close()
    try:
        usage = shutil.disk_usage(os.path.dirname(db._DB_PATH))
        out["disk_free_gb"] = round(usage.free / 1e9, 2)
        out["db_size_mb"] = round(os.path.getsize(db._DB_PATH) / 1e6, 2)
    except Exception:
        pass
    if out.get("stale_nodes"):
        out["status"] = "degraded"
    code = 503 if out["status"] == "error" else 200
    return JSONResponse(out, status_code=code)


@app.get("/api/audit")
def audit_list(limit: int = 50):
    return {"audit": _rows(
        "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (int(limit),))}


BACKUP_DIR = os.environ.get(
    "WORKBENCH_BACKUP_DIR", os.path.join(BASE_DIR, "backups"))


@app.get("/api/backup/status")
def backup_status():
    items = []
    if os.path.isdir(BACKUP_DIR):
        for name in sorted(os.listdir(BACKUP_DIR), reverse=True):
            p = os.path.join(BACKUP_DIR, name)
            if os.path.isfile(p):
                st = os.stat(p)
                items.append({
                    "name": name, "size_kb": round(st.st_size / 1024, 1),
                    "mtime": datetime.fromtimestamp(st.st_mtime).strftime(
                        "%Y-%m-%d %H:%M:%S")})
    return {"dir": BACKUP_DIR, "count": len(items),
            "latest": items[0] if items else None, "items": items[:14]}


# ---------------- 开发者后台（平台自身运维面，第一批） ----------------
# 分区：运行状态 / 日志中心 / 数据与备份 / 接口与集成。原则：现算现读、不落新库、
# 令牌与环境变量值永不回显；写动作（备份/刷新入库）二次确认在前端、落审计在后端。

DEV_UNITS = {"workbench-platform": "总工作台平台", "n8n": "n8n 工作流", "caddy": "Caddy 网关"}
DEV_HOSTS = ["yichen-mark85.xyz", "workbench.yichen-mark85.xyz", "flow.yichen-mark85.xyz"]
ORIGIN_IP = "yichen-mark85.xyz"  # 公开版以域名替代源站 IP
MCP_TOOL_NAMES = ["overview", "stats_summary", "stats_daily", "stats_devices",
                  "stats_codes", "alarms_days", "alarms_events", "alarms_status",
                  "workflow"]  # 与文件后部 build_mcp({...}) 的注入键保持一致


def _run_cmd(cmd, timeout=6):
    import subprocess
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except Exception as e:
        return -1, "", str(e)


@app.get("/api/dev/overview")
def dev_overview():
    """运行状态：服务器生命体征（/proc 直读）+ 三个 systemd 服务状态灯。"""
    vitals = {}
    try:
        mem = {}
        for line in open("/proc/meminfo"):
            k, _, rest = line.partition(":")
            try:
                mem[k.strip()] = int(rest.split()[0])
            except (ValueError, IndexError):
                pass
        total = mem.get("MemTotal", 0)
        vitals["mem_total_mb"] = round(total / 1024)
        vitals["mem_used_mb"] = round((total - mem.get("MemAvailable", 0)) / 1024)
        vitals["swap_total_mb"] = round(mem.get("SwapTotal", 0) / 1024)
        vitals["swap_used_mb"] = round(
            (mem.get("SwapTotal", 0) - mem.get("SwapFree", 0)) / 1024)
        vitals["load1"] = float(open("/proc/loadavg").read().split()[0])
        vitals["uptime_h"] = round(
            int(float(open("/proc/uptime").read().split()[0])) / 3600, 1)
    except Exception as e:
        vitals["error"] = str(e)
    services = []
    for unit, label in DEV_UNITS.items():
        _, state, _ = _run_cmd(["systemctl", "is-active", unit], 4)
        since = ""
        if state == "active":
            _, since, _ = _run_cmd(
                ["systemctl", "show", unit, "-p", "ActiveEnterTimestamp",
                 "--value"], 4)
        services.append({"unit": unit, "label": label,
                         "active": state or "unknown", "since": since})
    return {"vitals": vitals, "services": services}


@app.get("/api/dev/logs")
def dev_logs(unit: str = "workbench-platform", lines: int = 200,
             since: str = "", until: str = ""):
    """日志中心：journalctl 按时间段读取（白名单 unit，行数上限 500）。

    since/until 格式 "YYYY-MM-DD HH:MM[:SS]"；都不传时默认最近 48 小时
    （服务器 journal 只保留 48 小时，见 journald MaxRetentionSec=48h）。
    """
    if unit not in DEV_UNITS:
        raise HTTPException(400, "unknown unit")
    import re
    ts_re = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?$")
    for label, val in (("since", since), ("until", until)):
        if val and not ts_re.match(val):
            raise HTTPException(400, f"bad {label} format")
    since = since.replace("T", " ") if since else "48 hours ago"
    until = until.replace("T", " ") if until else ""
    n = max(10, min(int(lines), 500))
    cmd = ["journalctl", "-u", unit, "-n", str(n), "--no-pager",
           "-o", "short-iso", "-q", "--since", since]
    if until:
        cmd += ["--until", until]
    rc, out, err = _run_cmd(cmd, 8)
    if rc != 0:
        return {"unit": unit, "lines": [], "error": err or f"journalctl rc={rc}"}
    return {"unit": unit, "lines": out.splitlines() if out else [],
            "error": None, "since": since, "until": until or None}


@app.get("/api/dev/domains")
def dev_domains():
    """域名与证书健康：解析走向（是否经 Cloudflare）+ 源站证书到期天数。

    证书经源站 IP + SNI 直读（拿到的是源站 LE 证书，不受代理状态影响）；
    解析走向看公网 DNS 返回的 IP 是否为源站 IP 本身。
    """
    import socket
    import ssl
    from datetime import timezone

    hosts = []
    for host in DEV_HOSTS:
        row = {"host": host, "ips": [], "via_cloudflare": None,
               "cert_not_after": None, "cert_days_left": None, "error": None}
        try:
            infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
            row["ips"] = sorted({i[4][0] for i in infos})
            row["via_cloudflare"] = ORIGIN_IP not in row["ips"]
        except Exception as e:
            row["error"] = f"DNS 解析失败：{e}"
        try:
            # 默认上下文（系统 CA + 主机名校验）：CERT_NONE 下 getpeercert() 只回空 dict，
            # 拿不到 notAfter；用完整校验连源站 IP + SNI=域名，顺带验证证书链有效。
            ctx = ssl.create_default_context()
            with socket.create_connection((ORIGIN_IP, 443), timeout=6) as sock:
                with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                    cert = ssock.getpeercert()
            dt = datetime.strptime(
                cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(
                tzinfo=timezone.utc)
            row["cert_not_after"] = dt.strftime("%Y-%m-%d")
            row["cert_days_left"] = (dt - datetime.now(timezone.utc)).days
        except Exception as e:
            msg = f"源站证书读取失败：{e}"
            row["error"] = f"{row['error']}；{msg}" if row["error"] else msg
        hosts.append(row)
    return {"domains": hosts,
            "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


@app.get("/api/dev/mcp")
def dev_mcp():
    """接口区 · MCP 状态卡（只读工具，令牌鉴权；令牌值永不回显）。"""
    return {"endpoint": "https://workbench.yichen-mark85.xyz/mcp",
            "auth": "X-MCP-Token 头（独立令牌，未在此回显）",
            "tools": MCP_TOOL_NAMES, "readonly": True}


@app.post("/api/dev/backup/run")
async def dev_backup_run(req: Request):
    """手动立即备份：与每日自动备份同一逻辑（在线备份 API + gzip，保留 14 份）。"""
    import gzip
    import sqlite3

    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    tmp_path = os.path.join(BACKUP_DIR, f".tmp-{stamp}.db")
    out_path = os.path.join(BACKUP_DIR, f"platform-{stamp}.db.gz")
    src = sqlite3.connect(f"file:{db._DB_PATH}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(tmp_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    with open(tmp_path, "rb") as f_in, gzip.open(out_path, "wb") as f_out:
        shutil.copyfileobj(f_in, f_out)
    os.remove(tmp_path)
    files = sorted(f for f in os.listdir(BACKUP_DIR)
                   if f.startswith("platform-") and f.endswith(".db.gz"))
    for old in files[:-14]:
        os.remove(os.path.join(BACKUP_DIR, old))
    name = os.path.basename(out_path)
    conn = db.get_conn()
    try:
        _audit(conn, req, "web", "backup.run", "backup", name)
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "file": name,
            "size_kb": round(os.path.getsize(out_path) / 1024, 1)}


@app.get("/api/dev/backup/download")
def dev_backup_download(name: str):
    """下载一份备份（文件名严格校验，只允许备份目录内的 platform-*.db.gz）。"""
    base = os.path.basename(name or "")
    if base != name or not base.startswith("platform-") \
            or not base.endswith(".db.gz"):
        raise HTTPException(400, "bad file name")
    p = os.path.join(BACKUP_DIR, base)
    if not os.path.isfile(p):
        raise HTTPException(404, "not found")
    return FileResponse(p, filename=base, media_type="application/gzip")


@app.post("/api/alarms/refresh")
async def alarms_refresh(req: Request):
    """手动触发一次日报入库扫描（与每 10 分钟自动入库同一入口）。"""
    st = _ingest_once()
    conn = db.get_conn()
    try:
        _audit(conn, req, "web", "alarms.refresh", "alarms", "",
               {"changed": st.get("changed"), "files": st.get("files")})
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "status": st}


@app.get("/api/tokens")
def list_tokens():
    return {"tokens": _rows(
        "SELECT id, name, created_at, revoked FROM api_tokens ORDER BY id")}


@app.post("/api/tokens", status_code=201)
async def create_token(req: Request):
    body = await req.json()
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "name 不能为空")
    token = "wbk_" + secrets.token_urlsafe(24)
    conn = db.get_conn()
    try:
        try:
            cur = conn.execute(
                "INSERT INTO api_tokens (name, token_hash, created_at) VALUES (?,?,?)",
                (name, hashlib.sha256(token.encode()).hexdigest(),
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
        except Exception:
            raise HTTPException(400, f"令牌名 {name} 已存在")
        _audit(conn, req, "ui", "token.create", "api_tokens", cur.lastrowid,
               {"name": name})
        conn.commit()
        return {"id": cur.lastrowid, "name": name, "token": token,
                "note": "口令只显示这一次，请立即保存"}
    finally:
        conn.close()


@app.delete("/api/tokens/{token_id}")
def revoke_token(token_id: int, req: Request):
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM api_tokens WHERE id=?", (token_id,)).fetchone()
        if not row:
            raise HTTPException(404, "令牌不存在")
        conn.execute("UPDATE api_tokens SET revoked=1 WHERE id=?", (token_id,))
        _audit(conn, req, "ui", "token.revoke", "api_tokens", token_id,
               {"name": row["name"]})
        conn.commit()
        return {"revoked": token_id}
    finally:
        conn.close()


# ---------------- 汇总 / 工作流 / 改动 ----------------

@app.get("/api/overview")
def overview():
    conn = db.get_conn()
    try:
        counts = {r["status_kind"]: r["n"] for r in conn.execute(
            "SELECT status_kind, COUNT(*) AS n FROM nodes GROUP BY status_kind")}
        total_nodes = conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
        total_changes = conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0]
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_tasks = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        all_nodes = [dict(r) for r in conn.execute("SELECT * FROM nodes").fetchall()]
        stale_nodes = [n["name"] for n in
                       _freshness(all_nodes, _reporter_silent_min(conn)) if n["stale"]]
        latest_change = conn.execute(
            "SELECT ts, actor, title FROM changes ORDER BY id DESC LIMIT 1").fetchone()
        pending_row = conn.execute(
            "SELECT value FROM kv WHERE key='pending_items'").fetchone()
        snapshot_at_row = conn.execute(
            "SELECT value FROM settings WHERE key='snapshot_at'").fetchone()
    finally:
        conn.close()
    return {
        # 底稿实查数字（2026-10-26 07:45 快照）
        "alarm_total": 381,
        "alarm_pending": 272,
        "device_605_share": "84.8%",
        "excel_days": 20,
        "board_version": "v5.1.18-cursor",
        "board_data_until": "2026-10-24",
        "nodes_total": total_nodes,
        "nodes_by_kind": counts,
        "stale_nodes": stale_nodes,
        "changes_total": total_changes,
        "users_total": total_users,
        "tasks_total": total_tasks,
        "latest_change": dict(latest_change) if latest_change else None,
        "pending": json.loads(pending_row["value"]) if pending_row else [],
        "snapshot_at": "2026-10-26 07:45",
    }


@app.get("/api/workflow")
def workflow():
    layers = [{"layer": n, "name": name} for n, name in
              [(1, "① 数据来源 · 半人工"), (2, "② 加工与档案（Jarves 侧）"),
               (3, "③ 数据库 · 分三股（TRAE 侧）"), (4, "④ 统一检索网关（只读）"),
               (5, "⑤ 调用方"), (6, "⑥ 知识沉淀")]]
    conn = db.get_conn()
    try:
        silent = _reporter_silent_min(conn)
        custom_rows = [dict(r) for r in conn.execute(
            "SELECT * FROM custom_nodes ORDER BY layer, id").fetchall()]
        sub_rows = [dict(r) for r in conn.execute(
            "SELECT * FROM sub_nodes ORDER BY sort, id").fetchall()]
    finally:
        conn.close()
    nodes = _rows("SELECT * FROM nodes ORDER BY layer, id")
    # 合并用户在画布上手动添加的节点（custom_nodes 表）：字段对齐系统节点，
    # last_active 取最近编辑时间，新鲜度/高亮按同一套 _freshness 判定。
    custom_edges = []
    for r in custom_rows:
        nodes.append({
            "id": r["id"], "key": r["key"], "name": r["name"], "layer": r["layer"],
            "status_kind": "manual", "status_text": "手动添加",
            "last_active": r["updated_at"] or r["created_at"] or "",
            "detail": r["detail"] or "",
            "custom": True, "upstream_key": r["upstream_key"] or "",
            "created_at": r["created_at"], "updated_at": r["updated_at"],
        })
        if r["upstream_key"]:
            custom_edges.append([r["upstream_key"], r["key"]])
    nodes = _freshness(nodes, silent)
    # 下钻子节点（sub_nodes 表）：按父节点分组，供画布双击展开内部图。
    # conn_state 是登记的接入状态（live/registered/planned），不做新鲜度加工。
    children = {}
    for r in sub_rows:
        children.setdefault(r["parent_key"], []).append({
            "key": r["key"], "parent_key": r["parent_key"], "name": r["name"],
            "detail": r["detail"] or "", "conn_state": r["conn_state"],
            "upstream_key": r["upstream_key"] or "", "sort": r["sort"],
        })
    return {"layers": layers, "nodes": nodes, "custom_edges": custom_edges,
            "children": children, "portals": seed.EXIT_PORTALS,
            "entry_portals": seed.ENTRY_PORTALS, "views": seed.DRILL_VIEWS}


@app.get("/api/changes")
def changes(limit: int = 50):
    return {"changes": _rows("SELECT * FROM changes ORDER BY id DESC LIMIT ?", (limit,))}


# ---------------- 画布自定义节点 CRUD ----------------
# 只操作 custom_nodes 表；系统上报节点（nodes 表）不可经此改删。
# 写操作与 users CRUD 同一套路：_audit 记审计（含字段 diff）。

def _validate_canvas_node(conn, body, exclude_key=""):
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "name 不能为空")
    try:
        layer = int(body.get("layer"))
    except (TypeError, ValueError):
        raise HTTPException(400, "layer 必须是 1-6 的整数")
    if not 1 <= layer <= 6:
        raise HTTPException(400, "layer 必须是 1-6 的整数")
    upstream = (body.get("upstream_key") or "").strip()
    if upstream:
        if upstream == exclude_key:
            raise HTTPException(400, "上游节点不能是自己")
        known = {r["key"] for r in conn.execute("SELECT key FROM nodes")}
        known |= {r["key"] for r in conn.execute("SELECT key FROM custom_nodes")}
        if upstream not in known:
            raise HTTPException(400, "上游节点不存在")
    return name, layer, upstream


@app.post("/api/canvas/nodes", status_code=201)
async def create_canvas_node(req: Request):
    body = await req.json()
    conn = db.get_conn()
    try:
        name, layer, upstream = _validate_canvas_node(conn, body)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            "INSERT INTO custom_nodes (key, name, layer, detail, upstream_key,"
            " created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            ("custom-new-" + secrets.token_hex(4), name, layer,
             (body.get("detail") or "").strip(), upstream, now, now))
        nid = cur.lastrowid
        conn.execute("UPDATE custom_nodes SET key=? WHERE id=?", (f"custom-{nid}", nid))
        _audit(conn, req, "ui", "canvas_node.create", "custom_nodes", nid,
               {"name": name, "layer": layer, "upstream_key": upstream})
        conn.commit()
        row = conn.execute("SELECT * FROM custom_nodes WHERE id=?", (nid,)).fetchone()
        return dict(row)
    finally:
        conn.close()


@app.put("/api/canvas/nodes/{node_id}")
async def update_canvas_node(node_id: int, req: Request):
    body = await req.json()
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM custom_nodes WHERE id=?",
                           (node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "自定义节点不存在")
        merged = {"name": body.get("name", row["name"]),
                  "layer": body.get("layer", row["layer"]),
                  "upstream_key": body.get("upstream_key", row["upstream_key"])}
        name, layer, upstream = _validate_canvas_node(
            conn, merged, exclude_key=row["key"])
        new_vals = {"name": name, "layer": layer,
                    "detail": (body.get("detail", row["detail"]) or "").strip(),
                    "upstream_key": upstream}
        diff = _diff(dict(row), new_vals, ("name", "layer", "detail", "upstream_key"))
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE custom_nodes SET name=?, layer=?, detail=?, upstream_key=?,"
            " updated_at=? WHERE id=?",
            (name, layer, new_vals["detail"], upstream, now, node_id))
        if diff:
            _audit(conn, req, "ui", "canvas_node.update", "custom_nodes",
                   node_id, diff)
        conn.commit()
        return dict(conn.execute("SELECT * FROM custom_nodes WHERE id=?",
                                 (node_id,)).fetchone())
    finally:
        conn.close()


@app.delete("/api/canvas/nodes/{node_id}")
def delete_canvas_node(node_id: int, req: Request):
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM custom_nodes WHERE id=?",
                           (node_id,)).fetchone()
        cur = conn.execute("DELETE FROM custom_nodes WHERE id=?", (node_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "自定义节点不存在")
        # 指向被删节点的上游引用一并清掉，避免留下悬空连线
        conn.execute("UPDATE custom_nodes SET upstream_key='' WHERE upstream_key=?",
                     (row["key"],))
        _audit(conn, req, "ui", "canvas_node.delete", "custom_nodes", node_id,
               {"name": row["name"], "key": row["key"]})
        conn.commit()
        return {"deleted": node_id}
    finally:
        conn.close()


@app.get("/api/tasks")
def tasks():
    return {"tasks": _rows("SELECT * FROM tasks ORDER BY id")}


# ---------------- 用户 CRUD ----------------

@app.get("/api/users")
def list_users():
    return {"users": _rows("SELECT * FROM users ORDER BY id")}


@app.post("/api/users", status_code=201)
async def create_user(req: Request):
    body = await req.json()
    name = (body.get("name") or "").strip()
    kind = body.get("kind") or "human"
    if not name:
        raise HTTPException(400, "name 不能为空")
    if kind not in ("human", "bot"):
        raise HTTPException(400, "kind 只能是 human 或 bot")
    conn = db.get_conn()
    try:
        cur = conn.execute(
            "INSERT INTO users (name, role, kind, note) VALUES (?,?,?,?)",
            (name, body.get("role", ""), kind, body.get("note", "")))
        _audit(conn, req, "ui", "user.create", "users", cur.lastrowid,
               {"name": name, "kind": kind})
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
        return dict(row)
    finally:
        conn.close()


@app.put("/api/users/{user_id}")
async def update_user(user_id: int, req: Request):
    body = await req.json()
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(404, "用户不存在")
        kind = body.get("kind", row["kind"])
        if kind not in ("human", "bot"):
            raise HTTPException(400, "kind 只能是 human 或 bot")
        new_vals = {"name": body.get("name", row["name"]),
                    "role": body.get("role", row["role"]), "kind": kind,
                    "note": body.get("note", row["note"])}
        diff = _diff(dict(row), new_vals, ("name", "role", "kind", "note"))
        conn.execute(
            "UPDATE users SET name=?, role=?, kind=?, note=? WHERE id=?",
            (new_vals["name"], new_vals["role"], kind, new_vals["note"], user_id))
        if diff:
            _audit(conn, req, "ui", "user.update", "users", user_id, diff)
        conn.commit()
        return dict(conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())
    finally:
        conn.close()


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, req: Request):
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        cur = conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "用户不存在")
        _audit(conn, req, "ui", "user.delete", "users", user_id,
               {"name": row["name"] if row else ""})
        conn.commit()
        return {"deleted": user_id}
    finally:
        conn.close()


# ---------------- 配置 ----------------

@app.get("/api/settings")
def list_settings():
    return {"settings": _rows("SELECT * FROM settings ORDER BY rowid")}


@app.put("/api/settings")
async def update_settings(req: Request):
    body = await req.json()
    items = body.get("settings", body if isinstance(body, list) else [])
    if isinstance(body, dict) and "settings" not in body:
        items = [{"key": k, "value": v} for k, v in body.items()]
    conn = db.get_conn()
    try:
        diff = {}
        for it in items:
            key = it.get("key", "")
            old = conn.execute("SELECT value FROM settings WHERE key=?",
                               (key,)).fetchone()
            new_v = str(it.get("value", ""))
            if old and old["value"] != new_v:
                diff[key] = {"old": old["value"], "new": new_v}
            conn.execute("UPDATE settings SET value=? WHERE key=?", (new_v, key))
        if diff:
            _audit(conn, req, "ui", "settings.update", "settings", "", diff)
        conn.commit()
        return {"settings": [dict(r) for r in conn.execute("SELECT * FROM settings ORDER BY rowid")]}
    finally:
        conn.close()


# ---------------- 上报 ----------------

@app.post("/api/report")
async def report(req: Request, x_report_token: str = Header(default="")):
    payload = await req.json()
    source = payload.get("source", "")
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = db.get_conn()
    try:
        token_name = _token_name(conn, x_report_token)
        if token_name is None:
            raise HTTPException(401, "X-Report-Token 不正确")
        conn.execute("INSERT INTO reports (ts, source, payload_json) VALUES (?,?,?)",
                     (ts, source, json.dumps(payload, ensure_ascii=False)))
        updated_nodes = 0
        for n in payload.get("nodes", []):
            key = n.get("key")
            if not key:
                continue
            exists = conn.execute("SELECT id FROM nodes WHERE key=?", (key,)).fetchone()
            if exists:
                fields = {k: n[k] for k in ("name", "layer", "status_kind", "status_text",
                                            "last_active", "detail") if k in n}
                if fields:
                    conn.execute(
                        "UPDATE nodes SET " + ", ".join(f"{k}=?" for k in fields) + " WHERE key=?",
                        (*fields.values(), key))
                    updated_nodes += 1
            else:
                conn.execute(
                    "INSERT INTO nodes (key,name,layer,status_kind,status_text,last_active,detail)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (key, n.get("name", key), n.get("layer", 1),
                     n.get("status_kind", "live"), n.get("status_text", ""),
                     n.get("last_active", ""), n.get("detail", "")))
                updated_nodes += 1
        added_changes = 0
        for c in payload.get("changes", []):
            if not c.get("title"):
                continue
            conn.execute(
                "INSERT INTO changes (ts,actor,title,detail,source) VALUES (?,?,?,?,?)",
                (c.get("ts", ts), c.get("actor", ""), c["title"],
                 c.get("detail", ""), c.get("source", source)))
            added_changes += 1
        _audit(conn, req, f"report:{token_name}", "report.accepted", "nodes", "",
               {"source": source, "nodes_updated": updated_nodes,
                "changes_added": added_changes})
        conn.commit()
        return {"ok": True, "nodes_updated": updated_nodes, "changes_added": added_changes}
    finally:
        conn.close()


@app.get("/api/reports")
def list_reports(limit: int = 20):
    return {"reports": _rows("SELECT id, ts, source FROM reports ORDER BY id DESC LIMIT ?", (limit,))}


# ---------------- 首页统计总台（聚合接口，全部从 alarms 表现算） ----------------
# 口径：[3] 连锁报警不入 alarms 表，天然不计入报警总数；601/605 按日志来源归属。
# 「今日」= 逐条数据中的最新日期（批次数据按批到达，以数据日为准，响应里带 today_date 标注）。

def _alarm_where(days=0, device="", shift="", date=""):
    clauses, params = [], []
    if date:
        clauses.append("date = ?")
        params.append(date)
    elif days and int(days) > 0:
        clauses.append("date >= date('now','localtime',?)")
        params.append(f"-{int(days)} days")
    if device:
        clauses.append("device = ?")
        params.append(device)
    if shift:
        clauses.append("shift = ?")
        params.append(shift)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


@app.get("/api/stats/summary")
def stats_summary(days: int = 30, device: str = "", shift: str = ""):
    where, params = _alarm_where(days, device, shift)
    conn = db.get_conn()
    try:
        total = conn.execute(
            f"SELECT COALESCE(SUM(count),0) FROM alarms{where}", params).fetchone()[0]
        latest = conn.execute("SELECT MAX(date) FROM alarms").fetchone()[0]
        earliest = conn.execute("SELECT MIN(date) FROM alarms").fetchone()[0]
        data_days = conn.execute("SELECT COUNT(DISTINCT date) FROM alarms").fetchone()[0]
        today_new = yesterday_new = None
        if latest:
            w2, p2 = _alarm_where(0, device, shift)
            sep = " AND " if w2 else " WHERE "
            today_new = conn.execute(
                f"SELECT COALESCE(SUM(count),0) FROM alarms{w2}{sep}date=?",
                (*p2, latest)).fetchone()[0]
            prev_day = conn.execute("SELECT date(?, '-1 day')", (latest,)).fetchone()[0]
            yesterday_new = conn.execute(
                f"SELECT COALESCE(SUM(count),0) FROM alarms{w2}{sep}date=?",
                (*p2, prev_day)).fetchone()[0]
        share_605 = None
        if total:
            w3, p3 = _alarm_where(days, "整形605", shift)
            t605 = conn.execute(
                f"SELECT COALESCE(SUM(count),0) FROM alarms{w3}", p3).fetchone()[0]
            share_605 = round(t605 * 100.0 / total, 1)
        snap_row = conn.execute(
            "SELECT value FROM kv WHERE key='board_snapshot'").fetchone()
        snapshot = json.loads(snap_row["value"]) if snap_row else None
    finally:
        conn.close()
    return {
        "kpi": {
            "range_total": total,                     # 逐条现算，不含 [3]
            "today_new": today_new,
            "today_date": latest,                     # 「今日」对应的数据日
            "yesterday_new": yesterday_new,
            # 待跟进无逐条数据源，取看板快照值并标注来源，前端单独打「快照」签
            "pending": snapshot["pending"] if snapshot else None,
            "pending_source": "snapshot" if snapshot else None,
            "closed_today": None,                     # 无闭环数据源 → 前端显示「待接入」
            "share_605": share_605,                   # 按当前筛选逐条现算（%）
            "night_share": None,                      # 逐条数据暂无班次拆分 → 「待接入」
        },
        "snapshot": snapshot,                         # 看板快照（截至10-24），与逐条统计分开呈现
        "data_days": data_days,
        "date_min": earliest,
        "date_max": latest,
    }


@app.get("/api/stats/daily")
def stats_daily(days: int = 30, device: str = "", shift: str = ""):
    where, params = _alarm_where(days, device, shift)
    rows = _rows(
        f"SELECT date, device, SUM(count) AS n FROM alarms{where}"
        " GROUP BY date, device ORDER BY date", params)
    by_date, devices = {}, []
    for r in rows:
        by_date.setdefault(r["date"], {"date": r["date"], "total": 0, "by_device": {}})
        by_date[r["date"]]["by_device"][r["device"]] = r["n"]
        by_date[r["date"]]["total"] += r["n"]
        if r["device"] not in devices:
            devices.append(r["device"])
    return {"days": [by_date[d] for d in sorted(by_date)], "devices": devices}


@app.get("/api/stats/devices")
def stats_devices(days: int = 30, shift: str = ""):
    where, params = _alarm_where(days, "", shift)
    rows = _rows(
        f"SELECT device, SUM(count) AS total FROM alarms{where}"
        " GROUP BY device ORDER BY total DESC", params)
    grand = sum(r["total"] for r in rows)
    for r in rows:
        r["share"] = round(r["total"] * 100.0 / grand, 1) if grand else None
    return {"devices": rows, "total": grand}


@app.get("/api/stats/codes")
def stats_codes(days: int = 30, device: str = "", shift: str = "", limit: int = 10,
                date: str = ""):
    where, params = _alarm_where(days, device, shift, date)
    rows = _rows(
        f"SELECT code, MAX(note) AS note, SUM(count) AS total FROM alarms{where}"
        " GROUP BY code ORDER BY total DESC, code DESC LIMIT ?", (*params, limit))
    conn = db.get_conn()
    try:
        sep = " AND " if where else " WHERE "
        for r in rows:
            bd = conn.execute(
                f"SELECT device, SUM(count) AS n FROM alarms{where}{sep}code=?"
                " GROUP BY device", (*params, r["code"])).fetchall()
            r["by_device"] = {x["device"]: x["n"] for x in bd}
    finally:
        conn.close()
    return {"codes": rows}


@app.get("/api/stats/matrix")
def stats_matrix(days: int = 14, shift: str = ""):
    where, params = _alarm_where(days, "", shift)
    rows = _rows(
        f"SELECT date, device, SUM(count) AS n FROM alarms{where}"
        " GROUP BY date, device ORDER BY date DESC", params)
    devices = sorted({r["device"] for r in rows})
    cells, dates = {}, []
    for r in rows:
        if r["date"] not in cells:
            cells[r["date"]] = {}
            dates.append(r["date"])
        cells[r["date"]][r["device"]] = r["n"]
    out = [{"date": d, "total": sum(cells[d].values()), "values": cells[d]} for d in dates]
    return {"devices": devices, "rows": out}


# ---------------- 逐条明细口径统计（alarm_events：含报警时间与设备类别） ----------------
# 时间段与区域构成只有逐条明细里有（聚合表 alarms 无 time/category 字段）；
# 种子日（2026-10-25）只有聚合行、无逐条时间，这两项不含该日，前端有标注。

def _event_where(days=0, device="", shift="", date=""):
    clauses, params = [], []
    if date:
        clauses.append("date = ?")
        params.append(date)
    elif days and int(days) > 0:
        clauses.append("date >= date('now','localtime',?)")
        params.append(f"-{int(days)} days")
    if device:
        clauses.append("device = ?")
        params.append(device)
    if shift:
        clauses.append("shift = ?")
        params.append(shift)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


@app.get("/api/stats/event-dates")
def stats_event_dates():
    """有逐条明细（alarm_events）的日期列表，供单日图表的日期下拉。

    种子日 2026-10-25 只有聚合数、无逐条数据，不在此列。
    """
    rows = _rows("SELECT DISTINCT date FROM alarm_events ORDER BY date DESC")
    dates = [r["date"] for r in rows]
    return {"dates": dates, "days": len(dates)}


@app.get("/api/stats/hourly")
def stats_hourly(days: int = 30, device: str = "", shift: str = "", date: str = ""):
    """每日时间段分布：按报警发生的小时（0-23）计数，逐条明细口径。

    传 date=YYYY-MM-DD 时只看那一天（单日口径，首页图用）。
    """
    where, params = _event_where(days, device, shift, date)
    sep = " AND " if where else " WHERE "
    rows = _rows(
        "SELECT CAST(substr(time,1,2) AS INTEGER) AS h, COUNT(*) AS n"
        f" FROM alarm_events{where}{sep}time <> '' GROUP BY h", params)
    by_h = {r["h"]: r["n"] for r in rows if r["h"] is not None}
    hours = [{"hour": h, "count": by_h.get(h, 0)} for h in range(24)]
    return {"hours": hours, "total": sum(by_h.values()), "scope": "events",
            "date": date or None}


@app.get("/api/stats/areas")
def stats_areas(days: int = 30, device: str = "", shift: str = ""):
    """各区域报警占比：区域 = 每日 Excel 的「设备类别」（整形/沟槽/压入…）。"""
    where, params = _event_where(days, device, shift)
    rows = _rows(
        "SELECT CASE WHEN category='' THEN '未分类' ELSE category END AS area,"
        f" COUNT(*) AS n FROM alarm_events{where} GROUP BY area ORDER BY n DESC", params)
    total = sum(r["n"] for r in rows)
    for r in rows:
        r["share"] = round(r["n"] * 100.0 / total, 1) if total else None
    return {"areas": rows, "total": total, "scope": "events"}


@app.get("/api/export/alarms.xlsx")
def export_alarms_xlsx(days: int = 30, device: str = "", shift: str = ""):
    """按当前筛选导出 Excel（多 sheet）：每日汇总/时间段分布/区域构成/高频代码/逐条明细。"""
    import io
    from urllib.parse import quote

    import openpyxl
    from fastapi.responses import Response

    wb = openpyxl.Workbook()
    conn = db.get_conn()
    try:
        # 每日汇总（聚合口径，与主页趋势图一致）
        where, params = _alarm_where(days, device, shift)
        rows = conn.execute(
            f"SELECT date, device, SUM(count) AS n FROM alarms{where}"
            " GROUP BY date, device ORDER BY date", params).fetchall()
        devs = sorted({r["device"] for r in rows})
        by_date = {}
        for r in rows:
            by_date.setdefault(r["date"], {})[r["device"]] = r["n"]
        ws = wb.active
        ws.title = "每日汇总"
        ws.append(["日期"] + devs + ["合计"])
        for d in sorted(by_date):
            vals = [by_date[d].get(dev, 0) for dev in devs]
            ws.append([d] + vals + [sum(vals)])
        # 逐条明细口径三项
        ewhere, eparams = _event_where(days, device, shift)
        esep = " AND " if ewhere else " WHERE "
        ws = wb.create_sheet("时间段分布")
        ws.append(["时段", "报警次数"])
        hrows = conn.execute(
            "SELECT CAST(substr(time,1,2) AS INTEGER) AS h, COUNT(*) AS n"
            f" FROM alarm_events{ewhere}{esep}time <> '' GROUP BY h", eparams).fetchall()
        by_h = {r["h"]: r["n"] for r in hrows}
        for h in range(24):
            ws.append([f"{h:02d}:00-{h:02d}:59", by_h.get(h, 0)])
        ws = wb.create_sheet("区域构成")
        ws.append(["区域（设备类别）", "报警次数", "占比%"])
        arows = conn.execute(
            "SELECT CASE WHEN category='' THEN '未分类' ELSE category END AS area,"
            f" COUNT(*) AS n FROM alarm_events{ewhere} GROUP BY area ORDER BY n DESC",
            eparams).fetchall()
        atotal = sum(r["n"] for r in arows) or 1
        for r in arows:
            ws.append([r["area"], r["n"], round(r["n"] * 100.0 / atotal, 1)])
        # 高频代码（聚合口径）
        ws = wb.create_sheet("高频代码")
        ws.append(["代码", "含义", "总次数"])
        for r in conn.execute(
                f"SELECT code, MAX(note) AS note, SUM(count) AS total FROM alarms{where}"
                " GROUP BY code ORDER BY total DESC, code DESC LIMIT 50", params):
            ws.append([r["code"], r["note"], r["total"]])
        # 逐条明细（上限 5000 行）
        ws = wb.create_sheet("逐条明细")
        ws.append(["日期", "时间", "设备", "代码", "报警描述", "班次", "处理状态"])
        for r in conn.execute(
                "SELECT date, time, device, code, description, shift, status"
                f" FROM alarm_events{ewhere} ORDER BY date, time LIMIT 5000", eparams):
            ws.append([r["date"], r["time"], r["device"], r["code"],
                       r["description"], r["shift"], r["status"]])
    finally:
        conn.close()
    buf = io.BytesIO()
    wb.save(buf)
    fname = f"报警统计导出_{datetime.now():%Y%m%d-%H%M}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"})


@app.get("/api/stats/today")
def stats_today(date: str = ""):
    conn = db.get_conn()
    try:
        d = date or conn.execute("SELECT MAX(date) FROM alarms").fetchone()[0]
        rows = []
        if d:
            rows = [dict(r) for r in conn.execute(
                "SELECT date, device, code, count, shift, note FROM alarms"
                " WHERE date=? ORDER BY device, count DESC", (d,)).fetchall()]
    finally:
        conn.close()
    return {"date": d, "rows": rows, "total": sum(r["count"] for r in rows)}


# ---------------- 报警明细（服务器本地 Excel 直读） ----------------

@app.get("/api/alarms/status")
def alarms_status():
    conn = db.get_conn()
    try:
        st = xlsx_ingest.get_status(conn)
        st["events_total"] = conn.execute(
            "SELECT COUNT(*) FROM alarm_events").fetchone()[0]
        st["days"] = conn.execute(
            "SELECT COUNT(DISTINCT date) FROM alarm_events").fetchone()[0]
        return st
    finally:
        conn.close()


@app.get("/api/alarms/days")
def alarms_days():
    rows = _rows(
        "SELECT date, COUNT(*) AS events,"
        " SUM(CASE WHEN status='待跟进' THEN 1 ELSE 0 END) AS pending"
        " FROM alarm_events GROUP BY date ORDER BY date DESC")
    return {"days": rows}


@app.get("/api/alarms/events")
def alarms_events(date: str = "", device: str = "", limit: int = 500):
    conn = db.get_conn()
    try:
        d = date or conn.execute("SELECT MAX(date) FROM alarm_events").fetchone()[0]
        if not d:
            return {"date": None, "events": [], "total": 0}
        clauses, params = ["date=?"], [d]
        if device:
            clauses.append("device=?")
            params.append(device)
        rows = [dict(r) for r in conn.execute(
            "SELECT date,time,device,device_name,code,description,shift,status"
            " FROM alarm_events WHERE " + " AND ".join(clauses) +
            " ORDER BY time LIMIT ?", (*params, int(limit))).fetchall()]
        return {"date": d, "events": rows, "total": len(rows)}
    finally:
        conn.close()


@app.get("/api/alarms/download")
def alarms_download(date: str = ""):
    path = xlsx_ingest.file_for_date(date)
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "该日期的每日报警 Excel 不存在")
    return FileResponse(
        path, filename=os.path.basename(path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/alarms/refresh")
def alarms_refresh(x_report_token: str = Header(default="")):
    if x_report_token != REPORT_TOKEN:
        raise HTTPException(401, "X-Report-Token 不正确")
    return _ingest_once()


# ---------------- MCP 接口（给 AI 用，只读工具集） ----------------

_mcp = build_mcp({
    "overview": overview,
    "stats_summary": stats_summary,
    "stats_daily": stats_daily,
    "stats_devices": stats_devices,
    "stats_codes": stats_codes,
    "alarms_days": alarms_days,
    "alarms_events": alarms_events,
    "alarms_status": alarms_status,
    "workflow": workflow,
})
app.mount("/mcp", TokenAuthMiddleware(_mcp.streamable_http_app(),
                                      MCP_TOKEN or REPORT_TOKEN))


@app.middleware("http")
async def _mcp_bare_path(request: Request, call_next):
    # 裸 /mcp（无尾斜杠）在 Mount 下余路径为空、会落空；在路由前改写为 /mcp/
    if request.url.path == "/mcp":
        request.scope["path"] = "/mcp/"
        request.scope["raw_path"] = b"/mcp/"
    return await call_next(request)


# ---------------- 前端静态页 ----------------

app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
