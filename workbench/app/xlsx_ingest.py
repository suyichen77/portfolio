# -*- coding: utf-8 -*-
"""服务器本地每日报警 Excel 直读入库（二期·报警明细）。

设计要点：
- 数据源就是本机目录（默认 /var/www/board/日报，可用 WORKBENCH_ALARM_DIR 覆盖），
  平台自己读、自己入库，不经任何外部 AI —— 呼应「不依赖单个 AI」。
- 文件是某一天的事实来源：按日期整体替换该日事件（幂等），展示主键仅作行标识。
- 明细进 alarm_events（全保真）；统计表 alarms 按 (设备短名, 归一代码, 班次) 聚合重建，
  source='xlsx' 与种子行（source='seed'，日期不重叠）分开，互不覆盖。
- 每个文件与自带「汇总」sheet 的当日总报警对账，结果记入 kv.xlsx_ingest 供状态接口展示。
"""
import json
import os
import re
from datetime import datetime

ALARM_DIR = os.environ.get("WORKBENCH_ALARM_DIR", "/var/www/board/日报")
FILE_RE = re.compile(r"^每日报警统计_(\d{4}-\d{2}-\d{2})\.xlsx$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

DETAIL_SHEET = "当日明细"
SUMMARY_SHEET = "汇总"
COLS = ["报警时间", "设备编号", "设备类别", "设备名称", "报警代码", "报警描述",
        "班次", "处理状态", "来源照片", "已合并", "合并对数码", "展示主键"]


def alarm_dir():
    return ALARM_DIR


def file_for_date(date):
    """由日期拼文件名（不接受外部路径，防目录穿越）。"""
    if not DATE_RE.match(date or ""):
        return None
    return os.path.join(ALARM_DIR, f"每日报警统计_{date}.xlsx")


def _device_short(device_name):
    # 整形605(视觉选别) → 整形605；沟槽龙门机械手(烧结炉自动收集) → 沟槽龙门机械手
    name = (device_name or "").strip()
    for sep in ("（", "("):
        if sep in name:
            name = name.split(sep)[0]
    return name.strip()


def _code_norm(code):
    # 290 → [290]；290/300 → [290]/[300]；540/542 → [540]/[542]；—/空 → —
    code = (code or "").strip()
    if not code or code == "—":
        return "—"
    parts = [p.strip() for p in code.split("/") if p.strip()]
    return "/".join(f"[{p}]" if p.isdigit() else p for p in parts)


def _note_base(desc):
    # 去掉描述尾部的括号注解（频次/来源说明），留基础描述作聚合说明
    desc = (desc or "").strip()
    head = desc.split("（")[0].strip()
    return head if head else desc


def parse_file(path):
    """解析一个日报 xlsx → (events, summary_total)。openpyxl 延迟导入，缺依赖时 ingest 整体跳过。"""
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        events = []
        if DETAIL_SHEET in wb.sheetnames:
            ws = wb[DETAIL_SHEET]
            rows = list(ws.iter_rows(values_only=True))
            if rows:
                header = [str(c).strip() if c is not None else "" for c in rows[0]]
                idx = {name: header.index(name) for name in COLS if name in header}
                for raw in rows[1:]:
                    if raw is None or all(c is None for c in raw):
                        continue

                    def g(name):
                        i = idx.get(name)
                        v = raw[i] if i is not None and i < len(raw) else None
                        return "" if v is None else str(v).strip()

                    ts = g("报警时间")
                    if not ts:
                        continue
                    date, _, time_ = ts.partition(" ")
                    key = g("展示主键") or f"{ts}|{g('设备编号')}|{g('报警代码')}"
                    desc = g("报警描述")
                    events.append({
                        "display_key": key,
                        "date": date,
                        "time": time_,
                        "device_no": g("设备编号"),
                        "category": g("设备类别"),
                        "device_name": g("设备名称"),
                        "device": _device_short(g("设备名称")) or g("设备编号"),
                        "code": g("报警代码"),
                        "code_norm": _code_norm(g("报警代码")),
                        "description": desc,
                        "note_base": _note_base(desc),
                        "shift": g("班次"),
                        "status": g("处理状态"),
                        "source_photo": g("来源照片"),
                        "merged": g("已合并"),
                        "pair_code": g("合并对数码"),
                    })
        summary_total = None
        if SUMMARY_SHEET in wb.sheetnames:
            ws = wb[SUMMARY_SHEET]
            for raw in ws.iter_rows(values_only=True):
                if raw and raw[0] and str(raw[0]).strip() == "当日总报警":
                    try:
                        summary_total = int(raw[1])
                    except (TypeError, ValueError, IndexError):
                        summary_total = None
        return events, summary_total
    finally:
        wb.close()


def _rebuild_aggregate(conn, date, events):
    """按 (设备短名, 归一代码, 班次) 聚合重建 alarms 中该日的 xlsx 行。"""
    conn.execute("DELETE FROM alarms WHERE date=? AND source='xlsx'", (date,))
    agg = {}
    for e in events:
        k = (e["device"], e["code_norm"], e["shift"] or None)
        if k not in agg:
            agg[k] = {"date": date, "device": e["device"], "code": e["code_norm"],
                      "count": 0, "shift": e["shift"] or None, "note": e["note_base"]}
        agg[k]["count"] += 1
    conn.executemany(
        "INSERT INTO alarms (date,device,code,count,shift,note,source)"
        " VALUES (:date,:device,:code,:count,:shift,:note,'xlsx')",
        list(agg.values()),
    )


def ingest(conn):
    """扫描目录并入库（幂等）。返回状态 dict，同时写入 kv.xlsx_ingest。"""
    status = {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
              "dir": ALARM_DIR, "available": os.path.isdir(ALARM_DIR),
              "files": 0, "changed": 0, "events_total": 0, "per_day": {}, "error": ""}
    if not status["available"]:
        status["error"] = f"目录不存在：{ALARM_DIR}"
        _save_status(conn, status)
        return status
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        status["error"] = "openpyxl 未安装，跳过入库"
        _save_status(conn, status)
        return status

    seen_row = conn.execute("SELECT value FROM kv WHERE key='xlsx_files'").fetchone()
    seen = json.loads(seen_row["value"]) if seen_row else {}
    now_seen = {}
    for fname in sorted(os.listdir(ALARM_DIR)):
        m = FILE_RE.match(fname)
        if not m:
            continue
        date = m.group(1)
        path = os.path.join(ALARM_DIR, fname)
        try:
            st = os.stat(path)
        except OSError:
            continue
        sig = [int(st.st_mtime), st.st_size]
        now_seen[fname] = sig
        status["files"] += 1
        if seen.get(fname) == sig:
            n = conn.execute("SELECT COUNT(*) FROM alarm_events WHERE date=?",
                             (date,)).fetchone()[0]
            status["per_day"][date] = {"rows": n, "changed": False}
            continue
        events, summary_total = parse_file(path)
        conn.execute("DELETE FROM alarm_events WHERE date=?", (date,))
        now = status["at"]
        conn.executemany(
            "INSERT OR REPLACE INTO alarm_events"
            " (display_key,date,time,device_no,category,device_name,device,code,code_norm,"
            "  description,note_base,shift,status,source_photo,merged,pair_code,source_file,ingested_at)"
            " VALUES (:display_key,:date,:time,:device_no,:category,:device_name,:device,:code,"
            "  :code_norm,:description,:note_base,:shift,:status,:source_photo,:merged,:pair_code,"
            "  :source_file,:ingested_at)",
            [{**e, "source_file": fname, "ingested_at": now} for e in events],
        )
        _rebuild_aggregate(conn, date, events)
        status["changed"] += 1
        status["per_day"][date] = {
            "rows": len(events), "changed": True,
            "summary_total": summary_total,
            "match": (summary_total is None or summary_total == len(events)),
        }
    # 文件被删 → 清掉对应日期的事件与聚合
    for fname in seen:
        if fname not in now_seen:
            m = FILE_RE.match(fname)
            if m:
                date = m.group(1)
                conn.execute("DELETE FROM alarm_events WHERE date=?", (date,))
                conn.execute("DELETE FROM alarms WHERE date=? AND source='xlsx'", (date,))
    conn.execute("INSERT OR REPLACE INTO kv (key,value) VALUES ('xlsx_files', ?)",
                 (json.dumps(now_seen, ensure_ascii=False),))
    status["events_total"] = conn.execute("SELECT COUNT(*) FROM alarm_events").fetchone()[0]
    conn.commit()
    _save_status(conn, status)
    return status


def _save_status(conn, status):
    conn.execute("INSERT OR REPLACE INTO kv (key,value) VALUES ('xlsx_ingest', ?)",
                 (json.dumps(status, ensure_ascii=False),))
    conn.commit()


def get_status(conn):
    row = conn.execute("SELECT value FROM kv WHERE key='xlsx_ingest'").fetchone()
    if row:
        return json.loads(row["value"])
    return {"at": "", "dir": ALARM_DIR, "available": os.path.isdir(ALARM_DIR),
            "files": 0, "changed": 0, "events_total": 0, "per_day": {}, "error": "尚未入库"}
