# -*- coding: utf-8 -*-
"""总工作台 MCP 接口（给 AI 用）：标准 MCP 工具集，只读先行，口令保护。

- 协议：MCP Streamable HTTP（无状态 + JSON 响应），挂在主服务 /mcp 路径下。
- 鉴权：请求头 Authorization: Bearer <口令> 或 X-MCP-Token: <口令>；
  口令取环境变量 MCP_TOKEN，未设时回退用 REPORT_TOKEN。站点外层另有 Caddy Basic Auth。
- 工具全部只读，直接复用 REST 接口背后的同一批查询函数，保证网页与 AI 看到的数字一致。
"""
import os

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

MCP_TOKEN = os.environ.get("MCP_TOKEN", "")

_INSTRUCTIONS = (
    "总工作台平台的只读数据接口：可查报警统计汇总、每日趋势、设备排行、高频报警代码、"
    "某日报警明细、报警 Excel 入库状态与工作流节点状态。数据来自服务器本地每日报警 Excel"
    "（2026-10-05 起）与群内统计；[3] 为系统连锁反应、不计入报警总数；601/605 按日志来源归属。"
)


def build_mcp(handlers):
    """handlers: main.py 注入的现有查询函数，避免循环导入、保证口径一致。"""
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["workbench.yichen-mark85.xyz", "127.0.0.1:*", "localhost:*"],
        allowed_origins=["https://workbench.yichen-mark85.xyz", "http://127.0.0.1:*",
                         "http://localhost:*"],
    )
    mcp = FastMCP(
        "workbench-platform",
        instructions=_INSTRUCTIONS,
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
        transport_security=security,
    )

    @mcp.tool()
    def platform_overview() -> dict:
        """平台总览：节点/改动/用户/任务计数与待拍板事项、看板快照关键数。"""
        return handlers["overview"]()

    @mcp.tool()
    def alarm_stats_summary(days: int = 0, device: str = "", shift: str = "") -> dict:
        """报警统计汇总（KPI）。days=0 表示全部；device 如 整形605；shift 白班/夜班。"""
        return handlers["stats_summary"](days=days, device=device, shift=shift)

    @mcp.tool()
    def alarm_daily_trend(days: int = 30, device: str = "", shift: str = "") -> dict:
        """每日报警趋势：按日期给出总量与分设备条数。"""
        return handlers["stats_daily"](days=days, device=device, shift=shift)

    @mcp.tool()
    def device_ranking(days: int = 30, shift: str = "") -> dict:
        """设备报警排行（含占比）。"""
        return handlers["stats_devices"](days=days, shift=shift)

    @mcp.tool()
    def top_alarm_codes(days: int = 30, device: str = "", limit: int = 10) -> dict:
        """高频报警代码 Top N（含分设备拆分）。"""
        return handlers["stats_codes"](days=days, device=device, shift="", limit=limit)

    @mcp.tool()
    def alarm_days() -> dict:
        """有报警明细的日期列表（逐日条数与待跟进数，来自每日 Excel）。"""
        return handlers["alarms_days"]()

    @mcp.tool()
    def alarms_on_date(date: str, device: str = "") -> dict:
        """某一天的报警明细（时间/设备/代码/描述/班次/处理状态）。date 格式 YYYY-MM-DD。"""
        return handlers["alarms_events"](date=date, device=device)

    @mcp.tool()
    def ingest_status() -> dict:
        """每日报警 Excel 的入库状态：文件数、明细总条数、最近入库时间。"""
        return handlers["alarms_status"]()

    @mcp.tool()
    def workflow_nodes() -> dict:
        """工作流六层节点状态（名称/层级/状态/最近活动）。"""
        return handlers["workflow"]()

    return mcp


class TokenAuthMiddleware:
    """ASGI 中间件：/mcp 专用口令校验（Bearer 或 X-MCP-Token）。"""

    def __init__(self, app, token):
        self.app = app
        self.token = token

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and self.token:
            headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                       for k, v in scope.get("headers", [])}
            auth = headers.get("authorization", "")
            bearer = auth[7:] if auth.lower().startswith("bearer ") else ""
            if bearer != self.token and headers.get("x-mcp-token", "") != self.token:
                body = b'{"error":"unauthorized: MCP token required"}'
                await send({"type": "http.response.start", "status": 401, "headers": [
                    [b"content-type", b"application/json"],
                    [b"content-length", str(len(body)).encode()],
                ]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)
