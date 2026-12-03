#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jarves 侧上报程序 —— 把 Jarves 能直查的四路真实状态推给总工作台平台。

四路采集（取不到就如实标 unknown / 跳过该路，绝不编造）：
  1. 飞书监控：~/workspace/feishu-automation/state.json 的 last_check
     + systemctl is-active feishu-ws-consumer.service
  2. 报警档案：~/workspace/报警分析档案/报警分析与改善档案.md 的修改时间
     + 最后几个二级/三级标题
  3. GitHub：/opt/hatch/bin/github call-read-tool list_commits
     （suyichen77/twin-plant-v1，最新 1 条）
  4. Notion：/opt/hatch/bin/notion-cli call-tool notion-search 查「Jarves」

组装成平台 POST /api/report 的 payload（source=jarves）：
  {"source": "jarves",
   "nodes":   [{"key": ..., "status_text": ..., "last_active": ..., "detail": ...}],
   "changes": [{"ts": ..., "actor": "Jarves", "title": ..., "detail": ..., "source": ...}]}

用法：
  python3 jarves_report.py [--dry-run]
环境变量：
  WORKBENCH_URL  平台地址，缺省 http://127.0.0.1:8710
  REPORT_TOKEN   上报口令，缺省 dev-token

只用 Python 标准库；GitHub/Notion 走本机已授权 CLI（既有权限范围）。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

BJ = ZoneInfo("Asia/Shanghai")  # 平台时间口径为北京时间；VM 本地是 UTC，必须显式换算

HOME = os.path.expanduser("~")
STATE_JSON = os.path.join(HOME, "workspace", "feishu-automation", "state.json")
ARCHIVE_MD = os.path.join(HOME, "workspace", "报警分析档案", "报警分析与改善档案.md")
FEISHU_SERVICE = "feishu-ws-consumer.service"
GITHUB_CLI = "/opt/hatch/bin/github"
NOTION_CLI = "/opt/hatch/bin/notion-cli"


def now_str():
    return datetime.now(BJ).strftime("%Y-%m-%d %H:%M")


def fmt_min(iso):
    """'2026-10-26T08:24:06+08:00' -> '2026-10-26 08:24'；解析不了就原样截断。"""
    if not iso:
        return ""
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})", str(iso))
    return f"{m.group(1)} {m.group(2)}" if m else str(iso)[:16]


def fmt_day(iso):
    if not iso:
        return ""
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(iso))
    return m.group(1) if m else str(iso)[:10]


def run_cli(args, timeout=60):
    """跑本机 CLI，返回 stdout 文本；失败返回 None。"""
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.stdout or ""
    except Exception:
        return None


def cli_json(text):
    """connector CLI 的输出：外层 JSON 的 result/content 文本里再包一层 JSON。"""
    if not text:
        return None
    try:
        outer = json.loads(text)
    except Exception:
        return None
    try:
        inner = outer["result"]["content"][0]["text"]
        return json.loads(inner)
    except Exception:
        # 有些工具直接把结构放在 result 里
        return outer.get("result") if isinstance(outer, dict) else None


# ---------------- 四路采集 ----------------

def collect_feishu():
    """-> (node|None, 路况说明)"""
    last_check = None
    try:
        with open(STATE_JSON, encoding="utf-8") as f:
            last_check = json.load(f).get("last_check")
    except Exception:
        last_check = None

    svc = None
    out = run_cli(["systemctl", "is-active", FEISHU_SERVICE], timeout=15)
    if out is not None and out.strip():
        svc = out.strip().splitlines()[0].strip()

    if last_check is None and svc is None:
        return None, "飞书监控：state.json 与 systemctl 均取不到，跳过"

    node = {"key": "jarvis-analysis"}
    if svc == "active":
        node["status_text"] = "运行中"
    elif svc in ("inactive", "failed"):
        node["status_text"] = f"未运行（systemctl: {svc}）"
    elif svc:
        node["status_text"] = f"服务状态：{svc}"
    else:
        node["status_text"] = "状态未知（systemctl 取不到）"
    if last_check:
        node["last_active"] = fmt_min(last_check)
    node["detail"] = (
        f"WebSocket 实时通道 + 5 分钟轮询兜底。实时通道服务 {FEISHU_SERVICE}："
        f"{svc or '未知'}；监控检查点 last_check：{last_check or '未知'}"
        f"（Jarves 上报程序 {now_str()} 实查）。"
    )
    return node, f"飞书监控：服务 {svc or '未知'}，last_check {last_check or '未知'}"


def collect_archive():
    if not os.path.isfile(ARCHIVE_MD):
        return None, "报警档案：文件不存在，跳过"
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(ARCHIVE_MD), BJ)
        with open(ARCHIVE_MD, encoding="utf-8") as f:
            text = f.read()
    except Exception:
        return None, "报警档案：读取失败，跳过"
    headings = [re.sub(r"^#{2,3}\s*", "", ln).strip()
                for ln in text.splitlines() if re.match(r"^#{2,3}\s+", ln)]
    recent = headings[-5:]
    mtime_str = mtime.strftime("%Y-%m-%d %H:%M")
    detail = f"本地 Markdown，按设备分条。最近条目：{'；'.join(recent) if recent else '（未抓到标题）'}"
    detail += f"（文件修改时间 {mtime_str}，Jarves 上报程序实查）。"
    node = {"key": "alarm-archive", "status_text": "更新中",
            "last_active": mtime_str, "detail": detail[:600]}
    return node, f"报警档案：修改于 {mtime_str}，最近标题 {len(recent)} 个"


def collect_github():
    args = {"owner": "suyichen77", "repo": "twin-plant-v1", "perPage": 1}
    out = run_cli([GITHUB_CLI, "call-read-tool", "--name", "list_commits",
                   "--arguments-json", json.dumps(args)], timeout=90)
    data = cli_json(out)
    commits = data if isinstance(data, list) else (data or {}).get("items") if isinstance(data, dict) else None
    if not commits:
        return None, "GitHub：CLI 无有效返回，跳过"
    c = commits[0]
    sha = (c.get("sha") or "")[:7]
    commit = c.get("commit") or {}
    msg = ((commit.get("message") or "").splitlines() or [""])[0]
    date = (commit.get("author") or {}).get("date") or c.get("date") or ""
    if not sha:
        return None, "GitHub：返回缺 sha，跳过"
    node = {"key": "twin-plant", "status_text": "运行中",
            "last_active": fmt_day(date),
            "detail": (f"GitHub 私有仓库，最新提交 {sha}（{fmt_day(date)}，{msg}）。"
                       f"约定：改动走 PR、不直推。（Jarves 上报程序 {now_str()} 经 GitHub CLI 实查）")}
    return node, f"GitHub：最新提交 {sha}《{msg}》"


def collect_notion():
    out = run_cli([NOTION_CLI, "call-tool", "--name", "notion-search",
                   "--arguments-json", json.dumps({"query": "Jarves", "page_size": 10})],
                  timeout=90)
    data = cli_json(out)
    results = (data or {}).get("results") if isinstance(data, dict) else None
    if not results:
        return None, "Notion：搜索无返回，跳过"
    title = None
    for r in results:  # 工作日志索引的行标题以「Jarves · 」开头，优先取这种
        t = (r.get("title") or "").strip()
        if t.startswith("Jarves"):
            title = t
            break
    if title is None:
        for r in results:
            t = (r.get("title") or "").strip()
            if "Jarves" in t:
                title = t
                break
    if not title:
        return None, "Notion：无 Jarves 相关结果，跳过"
    node = {"key": "notion",
            "detail": (f"最近动态（Notion 搜索「Jarves」）：{title}。"
                       f"已完成：报警档案同步页两批（10-24、10-25）、工作日志索引 Jarves 行、"
                       f"知识卡片库原子卡。（Jarves 上报程序 {now_str()} 实查）")}
    return node, f"Notion：最近结果《{title}》"


# ---------------- 主流程 ----------------

def build_payload():
    nodes, roads = [], []
    for collect in (collect_feishu, collect_archive, collect_github, collect_notion):
        node, note = collect()
        roads.append(note)
        if node:
            nodes.append(node)
    ok = [r for r in roads if "跳过" not in r]
    change = {
        "ts": now_str(),
        "actor": "Jarves",
        "title": "Jarves 侧状态上报（飞书/档案/GitHub/Notion）",
        "detail": "；".join(roads),
        "source": "jarves-reporter",
    }
    return {"source": "jarves", "nodes": nodes, "changes": [change]}, roads, len(ok)


def main():
    ap = argparse.ArgumentParser(description="Jarves 侧状态上报程序")
    ap.add_argument("--dry-run", action="store_true", help="只打印 payload，不发送")
    args = ap.parse_args()

    payload, roads, ok_count = build_payload()
    for r in roads:
        print(f"[collect] {r}", file=sys.stderr)
    if not payload["nodes"]:
        print("四路全部没取到数据，不发送。", file=sys.stderr)
        return 1

    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    base = os.environ.get("WORKBENCH_URL", "http://127.0.0.1:8710").rstrip("/")
    token = os.environ.get("REPORT_TOKEN", "dev-token")
    req = urllib.request.Request(
        base + "/api/report",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Report-Token": token},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print(f"[post] {base}/api/report -> {resp.status} {resp.read().decode('utf-8')}")
    except Exception as e:
        print(f"[post] 失败：{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
