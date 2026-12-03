# -*- coding: utf-8 -*-
"""种子数据 — 全部转录自 ~/workspace/research_notes/workflow-monitor/report.md
（截至 2026-10-26 07:45 北京时间的实查底稿）。数值与底稿一致，不新增数字。"""

LAYERS = [
    (1, "① 数据来源 · 半人工"),
    (2, "② 加工与档案（Jarves 侧）"),
    (3, "③ 数据库 · 分三股（TRAE 侧）"),
    (4, "④ 统一检索网关（只读）"),
    (5, "⑤ 调用方"),
    (6, "⑥ 知识沉淀"),
]

# status_kind: live=运行中(Jarves 可直查) / snapshot=已知快照 / external=外部节点
NODES = [
    # ---- 层 1 数据来源 ----
    dict(key="feishu-photo", name="人工拍照 → 发飞书群", layer=1,
         status_kind="snapshot", status_text="人工环节 · 快照", last_active="2026-10-26 07:42",
         detail="现场拍 HMI 报警屏/设备照片发「生产工艺①群」。今晨动态：07:37 联查清单已发群、07:42 补发 10-25 补充（均 Jarves 核实发送成功）。"),
    dict(key="jarvis-analysis", name="Jarves 识图分析（飞书群内）", layer=1,
         status_kind="live", status_text="运行中", last_active="2026-10-26 07:38",
         detail="WebSocket 实时通道 + 5 分钟轮询兜底，识图、计数、归档、群内答疑。实时通道服务 active（2026-10-26 07:38 实查），监控检查点已推进到 10-26 07:38；最近一次群分析：10-25 晚 605、601 两批日志（19:50、19:56 发群总结）。"),
    # ---- 层 2 加工与档案 ----
    dict(key="alarm-archive", name="报警分析与改善档案", layer=2,
         status_kind="live", status_text="更新中", last_active="2026-10-25 19:56",
         detail="本地 Markdown，按设备分条。已含 601 的 10-25 全天数据（[290]×17、[300]×20、新高频点产品定位气缸 [251]×13/[253]×9、[540] 两天 6 次）和 605 的 10-25 数据（[290]×10、[300]×7）。"),
    dict(key="data-cleaning", name="数据清洗口径", layer=2,
         status_kind="snapshot", status_text="口径已定稿", last_active="2026-10-24",
         detail="[3] 连锁报警不计数、601/605 按日志来源归属、成对码口径差异已对账（344=325+19 / 413=325+87+1）。"),
    # ---- 层 3 数据库 ----
    dict(key="alarms-sqlite", name="alarms.sqlite", layer=3,
         status_kind="external", status_text="外部 · 未接入监控", last_active="2026-10-25",
         detail="SQLite · 报警事件，FTS5 索引。最后已知：344 条基线（10-05~10-23），之后入库推进到看板 381 条口径（10-25 团队日志：344→359→381）。"),
    dict(key="tdengine", name="TDengine", layer=3,
         status_kind="external", status_text="外部 · 未接入监控", last_active="",
         detail="时序库 · 温度/速度/计数，按时间画曲线。框架规划节点，现状未知。"),
    dict(key="weknora", name="WeKnora", layer=3,
         status_kind="external", status_text="外部 · 未接入监控", last_active="",
         detail="向量库 · PDF 手册/图纸，语义检索。框架规划节点，现状未知。"),
    # ---- 层 4 网关 ----
    dict(key="unified-search", name="统一检索网关 unified_search", layer=4,
         status_kind="external", status_text="外部 · 未接入监控", last_active="",
         detail="路由判断器：只读、不写入，按问题类型分发到 SQLite / WeKnora。TRAE 侧，现状未知。"),
    # ---- 层 5 调用方 ----
    dict(key="trae-agent", name="TRAE / Agent", layer=5,
         status_kind="external", status_text="外部 · 未接入监控", last_active="",
         detail="建索引、跑 build、维护数据管道（TRAE 侧）。"),
    dict(key="report-script", name="报表脚本（日报 Excel）", layer=5,
         status_kind="snapshot", status_text="已知快照", last_active="2026-10-24",
         detail="日报 Excel 随入库 bake 生成，10-05~10-24 共 20 天，每天 xlsx 与 PDF 各一版，在网站服务器 /日报/ 目录，看板左侧「导出」可下载（Jarves 10-25 实测可下载）。"),
    dict(key="alarm-board", name="报警看板网站 yichen-mark85.xyz/pc", layer=5,
         status_kind="snapshot", status_text="已知快照（线上 v5.1.18-cursor）", last_active="2026-10-25",
         detail="线上 v5.1.18-cursor，数据截至 2026-10-24，共 381 条、待跟进 272，605 占 84.8%。团队日志显示 v5.1.19 已终验（有条件通过、待 Tony 拍板），尚未上线。安全：已设反爬（拦脚本），但无登录门禁；nginx Basic Auth 配置说明已备好待 TRAE 实施。"),
    dict(key="twin-plant", name="数字孪生 twin-plant-v1（GitHub）", layer=5,
         status_kind="live", status_text="运行中", last_active="2026-10-24",
         detail="GitHub 私有仓库，最后提交 6ee550d（10-24，Region board chips + single-device shell）；PR #1~#4 已有；601/605 在孪生图里是分开的灰色示意点位。约定：改动走 PR、不直推。"),
    # ---- 层 6 知识沉淀 ----
    dict(key="notion", name="Notion（Jarves 对接段）", layer=6,
         status_kind="live", status_text="运行中", last_active="2026-10-25",
         detail="已完成：报警档案同步页两批（10-24、10-25）、工作日志索引 Jarves 行（LOG-67、LOG-68）、知识卡片库 5 张原子卡（磁吸排查、磁力窗口、290/300 归属、[3] 口径、穿梭车处理）。"),
    dict(key="obsidian", name="Obsidian", layer=6,
         status_kind="external", status_text="外部 · 未接入监控", last_active="",
         detail="TRAE 侧从 Notion 接续更新，Jarves 不直写。"),
]

# 改动流（新到旧，与底稿 10 条一致）
CHANGES = [
    dict(ts="2026-10-26 07:42", actor="Jarves", title="601/605 联查清单补发 10-25 补充到群",
         detail="[251]/[253] 新高频点、[540] 更新为 6 次", source="飞书群"),
    dict(ts="2026-10-26 07:37", actor="Jarves", title="《601/605 真空回路周一联查清单》按定稿发群",
         detail="", source="飞书群"),
    dict(ts="2026-10-25 19:56", actor="Jarves", title="601 当天报警分析发群并归档",
         detail="[300]×20、[251]×13、[253]×9", source="飞书群 / 档案"),
    dict(ts="2026-10-25 19:50", actor="Jarves", title="605 报警批次（10-23~10-25）分析发群并归档",
         detail="", source="飞书群 / 档案"),
    dict(ts="2026-10-25", actor="团队", title="看板 v5.1.18 上线：导出单日跟窗",
         detail="Tony 拍板推 host", source="Notion 日志"),
    dict(ts="2026-10-25", actor="团队", title="看板 v5.1.17：恢复侧栏详细 Excel、日报 bake 到 10-24",
         detail="", source="Notion 日志"),
    dict(ts="2026-10-25", actor="团队", title="入库推进：344→359（v5.1.15）、359→381（v5.1.16）",
         detail="BatchB 绑 605", source="Notion 日志"),
    dict(ts="2026-10-25", actor="Jarves", title="Notion 第二批同步页建成并挂链；GitHub 连接完成",
         detail="suyichen77 / twin-plant-v1", source="Notion / GitHub"),
    dict(ts="2026-10-25", actor="Jarves", title="Notion RAG 融合：日志索引 2 行 + 知识卡片 5 张",
         detail="", source="Notion"),
    dict(ts="2026-10-24", actor="Jarves", title="Notion 第一批同步页；托盘鼓包故障闭环",
         detail="换平盘恢复", source="Notion / 飞书群"),
]

USERS = [
    dict(name="su", role="平台负责人 / 拍板人", kind="human",
         note="飞书身份「用户344936」；Notion/PRB/GitHub 语境称 Tony；GitHub 账号 suyichen77"),
    dict(name="杜浩勇", role="生产工艺①群成员", kind="human",
         note="发报警根因分析、设备任务视频与群周报"),
    dict(name="邵惜亚", role="生产工艺①群成员", kind="human",
         note="报 60T-1 AOI 故障、60-5 推料轴分析"),
    dict(name="小艺", role="每日报警统计（机器人）", kind="bot",
         note="每天早上发昨日「每日报警统计」；缺席时由 Jarves 补发"),
    dict(name="雷子", role="晚上消息总结（机器人）", kind="bot",
         note="每天晚上发消息总结与上报模板"),
    dict(name="TraeWork", role="群内机器人", kind="bot", note="分工未知"),
    dict(name="Codex", role="群内机器人", kind="bot", note="分工未知"),
    dict(name="TRAE", role="数据管道 / 看板 bake 与部署", kind="bot",
         note="用户电脑上的 WorkBuddy 侧：维护 PRB 数据管道、看板生成与部署、Obsidian 接续"),
    dict(name="Tony", role="看板版本拍板", kind="human",
         note="su 在 Notion/PRB/GitHub 语境的称呼（同一人）；如 v5.1.18 拍板推 host"),
    dict(name="Jarves", role="飞书群智能体小助手", kind="bot",
         note="实时报警分析、照片解读、档案维护、Notion 对接；本平台维护者"),
]

SETTINGS = [
    dict(key="ws_channel", label="WebSocket 实时通道", type="switch", value="on",
         ),
    dict(key="poll_5min", label="5 分钟轮询兜底", type="switch", value="on"),
    dict(key="rule_3_count", label="[3] 计数口径", type="text",
         value="不计数（[3] 只是系统连锁反应，非真实元器件报警）"),
    dict(key="ownership_601_605", label="601/605 归属口径", type="text",
         value="按日志来源归属（哪台面板的截图/日志归哪台），不按代码一刀切"),
    dict(key="board_auth", label="看板门禁（Basic Auth）", type="text",
         value="未实施：配置说明已交付，待 TRAE 在服务器实施"),
    dict(key="color_target", label="601/605 改颜色目标", type="text",
         value="未定：看板在 TRAE 侧 bake（不在 GitHub 仓库）；孪生图可走仓库 PR 改"),
    dict(key="daily_report", label="每日报警 Excel 生成", type="text",
         value="随入库 bake 生成；已生成 10-05~10-24 共 20 天（xlsx+PDF）"),
    dict(key="notion_sync", label="Notion 同步", type="switch", value="on"),
    dict(key="rag_growth", label="RAG 自生长", type="switch", value="on"),
]

TASKS = [
    dict(key="feishu-ws", name="飞书 WebSocket 实时通道", schedule="常驻服务",
         status="运行中", last_run="2026-10-26 07:38",
         detail="systemd feishu-ws-consumer 收 im.message.receive_v1（只收生产工艺①群），hook 处理后按群协议回复/分析"),
    dict(key="feishu-poll", name="飞书 5 分钟轮询兜底", schedule="每 5 分钟",
         status="运行中", last_run="2026-10-26 07:38",
         detail="cron feishu-group1-monitor；与实时通道共用 state.json，processed_ids 去重；兼做小艺日报缺席检查"),
    dict(key="xiaoyi-check", name="小艺日报缺席检查", schedule="每天 11:00 后检查一次",
         status="已执行", last_run="2026-10-25",
         detail="10-24 的日报缺席，已于 10-25 11:05 在群里补发；下一次检查 10-26 11:00 后（针对 10-25 日报）"),
    dict(key="monday-checklist", name="周一联查清单发送", schedule="一次性（2026-10-26 07:37）",
         status="已发送", last_run="2026-10-26 07:37",
         detail="《601/605 真空回路周一联查清单》已发群，消息 ID om_x100b62dd659050a4ce7c1d4a31f7aed；07:42 补发 10-25 补充"),
    dict(key="notion-sync", name="Notion 档案同步", schedule="有新定论时实时同步",
         status="运行中", last_run="2026-10-25",
         detail="同步页（带日期）+ 工作日志索引 Jarves 行 + 知识卡片拆卡；第二批已完成（10-25）"),
    dict(key="daily-excel", name="每日报警 Excel 生成", schedule="随报警数据入库 bake",
         status="已知快照", last_run="2026-10-24",
         detail="已生成到 2026-10-24，共 20 天，位于服务器 /日报/ 目录"),
]

# 待办/待拍板（底稿原文）
PENDING = [
    "601/605 改两个不同颜色：改哪边未定（看板页面在 TRAE 侧 bake，不在 GitHub 仓库；孪生图可走 PR 改）",
    "看板门禁：nginx Basic Auth 配置说明已交付，等 TRAE 实施",
    "磁吸排查说明 v2：缺 3 项现场答案（是否自动运行拍摄、有无报警、磁力实测值）",
    "看板数据截至 10-24，10-25 数据待下一批入库",
]


# ---------------- 报警逐条统计（首页「实时统计总台」数据层） ----------------
# 来源：2026-10-26 11:04 群内「每日报警统计（补发）·10-25」原文逐项转录，已核对原文。
# 补发中未给出次数的项（如 601 的侧面拍照缓存超限）不入种子，不猜数。
# 补发未按班次拆分，shift 一律留空（None）——班次口径暂由下方看板快照呈现，不混算。
# 杜浩勇周报（10-19～10-25）按日数字与总计有 93 条口径差、未核清，禁止入种子。
ALARMS = [
    # 2026-10-25 · 整形601（合计 68）
    dict(date="2026-10-25", device="整形601", code="[290]", count=17, shift=None,
         note="吸塑盒真空吸盘1前进超时"),
    dict(date="2026-10-25", device="整形601", code="[300]", count=20, shift=None,
         note="吸塑盒真空吸盘2前进超时"),
    dict(date="2026-10-25", device="整形601", code="[251]", count=13, shift=None,
         note="产品定位气缸后退超时"),
    dict(date="2026-10-25", device="整形601", code="[253]", count=9, shift=None,
         note="产品定位气缸状态不符"),
    dict(date="2026-10-25", device="整形601", code="[540]", count=3, shift=None,
         note="出料轴伺服报警"),
    dict(date="2026-10-25", device="整形601", code="[67]/[68]", count=3, shift=None,
         note="侧扫相机4检测超时（连发3轮）"),
    dict(date="2026-10-25", device="整形601", code="[55]/[56]", count=3, shift=None,
         note="侧扫相机1检测超时（连发3轮）"),
    # 2026-10-25 · 整形605（合计 24）
    dict(date="2026-10-25", device="整形605", code="[290]", count=10, shift=None,
         note="吸塑盒真空吸盘1前进超时"),
    dict(date="2026-10-25", device="整形605", code="[300]", count=7, shift=None,
         note="吸塑盒真空吸盘2前进超时"),
    dict(date="2026-10-25", device="整形605", code="[70]", count=2, shift=None,
         note="侧面拍照缓存超限"),
    dict(date="2026-10-25", device="整形605", code="[63]", count=2, shift=None,
         note="吸塑盒已取完停机"),
    dict(date="2026-10-25", device="整形605", code="[240]", count=1, shift=None,
         note="取盒升降气缸超时"),
    dict(date="2026-10-25", device="整形605", code="[230]", count=1, shift=None,
         note="气缸超时（补发列于 605 其他项，未注明具体气缸）"),
    dict(date="2026-10-25", device="整形605", code="[69]", count=1, shift=None,
         note="进料漏实工件个数超限"),
]

# 看板快照指标（截至 2026-10-24，线上看板 v5.1.18-cursor 口径）。
# 与逐条统计分开存储、分开呈现，页面明确标注「快照·截至10-24」，不参与逐条现算。
BOARD_SNAPSHOT = {
    "label": "看板快照 · 截至2026-10-24",
    "data_until": "2026-10-24",
    "alarm_total": 381,
    "pending": 272,
    "share_605": "84.8%",
    "night_share": "54%",
    "excel_days": 20,
    "board_version": "v5.1.18-cursor",
}

# ---- 画布下钻子节点（第一期样板：feishu-photo 的内部图「采集设备」） ----
# conn_state: live=已接入有数据 / registered=登记未连接 / planned=筹备中
# upstream_key: 同一内部图内的连线（可空）；live 设备的汇聚连线由前端统一连到飞书群汇聚盒
SUB_NODES = [
    dict(key="device-605", parent_key="feishu-photo", name="整形605",
         detail="报警经飞书群 HMI 照片 + 每日报 Excel 在流，是当前报警数据主力",
         conn_state="live", upstream_key="", sort=1),
    dict(key="device-601", parent_key="feishu-photo", name="整形601",
         detail="同 605 通道在流，报警量与 605 相当",
         conn_state="live", upstream_key="", sort=2),
    dict(key="device-groove", parent_key="feishu-photo", name="沟槽机械手",
         detail="群照片/视频在流，磁吸立件问题持续跟踪",
         conn_state="live", upstream_key="", sort=3),
    dict(key="device-shuttle", parent_key="feishu-photo", name="穿梭车",
         detail="群现场图在流（10-27 推料板后极限位报警）",
         conn_state="live", upstream_key="", sort=4),
    dict(key="device-press", parent_key="feishu-photo", name="压入/压入洗涤",
         detail="日报 Excel 有记录，量少",
         conn_state="live", upstream_key="", sort=5),
    dict(key="device-post", parent_key="feishu-photo", name="后处理二层",
         detail="日报 Excel 有记录，量少",
         conn_state="live", upstream_key="", sort=6),
    dict(key="device-agv218", parent_key="feishu-photo", name="AGV-218（KUKA 小车）",
         detail="厂商平台未接入（未许可不碰控制）；状态靠人工拍照，12:13 放盘故障曾靠照片闭环",
         conn_state="registered", upstream_key="", sort=7),
    dict(key="device-agv223", parent_key="feishu-photo", name="AGV-223",
         detail="仅登记，平台未接入，信息待确认",
         conn_state="registered", upstream_key="", sort=8),
    dict(key="device-plc605", parent_key="feishu-photo", name="PLC 只读采集（整形605 试点）",
         detail="只读采集方案已备（Notion），等冯工/领导确认；接入后 605 增加实时状态通道",
         conn_state="planned", upstream_key="device-605", sort=9),
]

# ---- 第③层内部图「三引擎存储」子节点（父节点 alarms-sqlite） ----
# 状态口径（2026-10-29 服务器实查）：alarms.sqlite 平台在用、alarm_events
# 498 条（2026-10-05~10-27）在库 = live；WeKnora / TDengine 服务器无部署、
# 无服务在跑，仅 seed 里的框架规划 = planned；图数据库无任何承载 = registered（未建）。
SUB_NODES += [
    dict(key="eng-sqlite", parent_key="alarms-sqlite", name="alarms.sqlite（关系型）",
         detail="平台在用库：结构化报警事件 alarm_events 498 条（2026-10-05~10-27，18 天），日报 Excel 每 10 分钟自动入库（服务器实查）",
         conn_state="live", upstream_key="", sort=1),
    dict(key="eng-weknora", parent_key="alarms-sqlite", name="向量库 · WeKnora",
         detail="框架规划：PDF 手册/图纸的文本·图像嵌入索引与语义检索；服务器无部署、无服务在跑，仅停留在规划",
         conn_state="planned", upstream_key="", sort=2),
    dict(key="eng-tdengine", parent_key="alarms-sqlite", name="时序引擎 · TDengine",
         detail="框架规划：温度/速度/计数等时序数据按时间画曲线；服务器未部署，无 taos 服务在跑",
         conn_state="planned", upstream_key="", sort=3),
    dict(key="eng-graph", parent_key="alarms-sqlite", name="图数据库 · 知识图谱关联",
         detail="未建：设备—报警—根因关联关系尚无图库承载，现靠档案文本与人工关联维护",
         conn_state="registered", upstream_key="", sort=4),
]

# ---- 画布下钻内部图的右向出口（portals） ----
# 内部图不是断头图：汇聚点必须继续向右连到下一层入口（层层递进）。
# 每个有内部图的父节点可声明 exit_portals：target_key 是总图上的顶层节点 key，
# 内部图里汇聚盒 → 出口门的连线状态按目标节点的新鲜度判定（与总图同一套规则）。
EXIT_PORTALS = {
    "feishu-photo": [
        dict(target_key="jarvis-analysis", label="Jarves 识图分析（飞书群内）",
             note="第②层 · 加工与档案 入口"),
    ],
    "alarms-sqlite": [
        dict(target_key="unified-search", label="统一检索网关 unified_search",
             note="第④层 · 统一检索网关（只读）入口"),
    ],
}

# ---- 画布下钻内部图的左向入口（entry portals） ----
# 与出口门对称：内部图左有来源。source_key 是总图上的上一层顶层节点 key，
# 点击入口门复用 gotoPortal 回总图定位；入口 → 已接入子节点的连线状态
# 按来源顶层节点的新鲜度判定（与总图同一套规则）。
ENTRY_PORTALS = {
    "alarms-sqlite": [
        dict(source_key="data-cleaning", label="数据清洗与口径校验",
             note="第②层 · 加工与档案 出口"),
    ],
}

# ---- 内部图呈现规格（按父节点） ----
# layout: converge=子节点左列汇入汇聚盒（feishu-photo 第一张图）；
#         strands=多股纵向并列：入口门 → 各股 → 汇聚盒 → 出口门（第③层三引擎）。
# hub_* 是汇聚盒文案；col_label 是子节点列标题。未声明的父节点走 converge 默认值。
DRILL_VIEWS = {
    "alarms-sqlite": dict(
        layout="strands",
        col_label="三引擎存储",
        hub_name="数据服务出口",
        hub_sub="对外供数 · 只读查询",
        hub_note="已接入的引擎在此汇合，供第④层网关只读检索与各调用方取数",
    ),
}
