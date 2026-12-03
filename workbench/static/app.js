// 总工作台前端：所有数据均来自后端 API（fetch），无写死业务数据。
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const KIND_BADGE = { live: "badge-live", snapshot: "badge-snapshot", external: "badge-external", manual: "badge-manual" };

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error(path + " -> " + r.status);
  return r.json();
}

// ---------- 导航 ----------
document.querySelectorAll("#nav a").forEach(a => {
  a.addEventListener("click", () => {
    document.querySelectorAll("#nav a").forEach(x => x.classList.remove("active"));
    a.classList.add("active");
    document.querySelectorAll(".view").forEach(v => v.classList.remove("active"));
    $("#view-" + a.dataset.view).classList.add("active");
    ({ overview: loadHome, workflow: loadWorkflow, data: loadData,
       tasks: loadTasks, users: loadUsers, settings: loadSettings, dev: loadDev })[a.dataset.view]();
  });
});

// ---------- 首页 · 实时统计总台 ----------
const DEV_COLORS = { "整形605": "#d97706", "整形601": "#1450a0" };
const devColor = (d, i) => DEV_COLORS[d] || ["#8492a6", "#7c5cbf", "#2ea44f"][i % 3];
let deviceOptionsLoaded = false;
let pieDeviceLoaded = false;

function statsParams(withDevice) {
  const p = new URLSearchParams();
  p.set("days", $("#f-days").value);
  const s = $("#f-shift").value;
  if (s) p.set("shift", s);
  if (withDevice) {
    const d = $("#f-device").value;
    if (d) p.set("device", d);
  }
  return p.toString();
}

function kpiCard(value, label, sub, na) {
  if (na || value === null || value === undefined) {
    return `<div class="card"><div class="num na">待接入</div><div class="lbl">${esc(label)}</div><div class="sub2">${esc(sub || "")}</div></div>`;
  }
  return `<div class="card"><div class="num">${esc(value)}</div><div class="lbl">${esc(label)}</div><div class="sub2">${esc(sub || "")}</div></div>`;
}

function renderTrend(daily) {
  const el = $("#trend-chart");
  const days = daily.days || [];
  if (!days.length) { el.innerHTML = `<p class="empty">暂无逐条数据</p>`; return; }
  const devs = daily.devices || [];
  const max = Math.max(...days.map(d => d.total), 1);
  const W = 560, H = 190, base = 158, bw = Math.min(56, (W - 20) / days.length - 14);
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img">`;
  days.forEach((d, i) => {
    const cx = 16 + i * ((W - 20) / days.length) + ((W - 20) / days.length - bw) / 2;
    let y = base;
    devs.forEach((dev, di) => {
      const v = d.by_device[dev] || 0;
      if (!v) return;
      const h = Math.max(2, (v / max) * (base - 26));
      y -= h;
      svg += `<rect x="${cx}" y="${y}" width="${bw}" height="${h}" fill="${devColor(dev, di)}"><title>${esc(d.date)} · ${esc(dev)}：${v}</title></rect>`;
    });
    svg += `<text x="${cx + bw / 2}" y="${y - 5}" text-anchor="middle" font-size="12" font-weight="600" fill="#1f2733">${d.total}</text>`;
    svg += `<text x="${cx + bw / 2}" y="${base + 16}" text-anchor="middle" font-size="11" fill="#68788e">${esc(d.date.slice(5))}</text>`;
  });
  svg += `<line x1="10" y1="${base}" x2="${W - 6}" y2="${base}" stroke="#ccd5e0"/>`;
  svg += "</svg>";
  svg += `<div class="legend">` + devs.map((dev, di) =>
    `<span><i style="background:${devColor(dev, di)}"></i>${esc(dev)}</span>`).join("") + "</div>";
  el.innerHTML = svg;
}

// ---------- 时间段分布（柱+折线）/ 圆图 ----------
const PIE_COLORS = ["#d97706", "#1450a0", "#2ea44f", "#7c5cbf", "#8492a6", "#c2410c", "#0e7c86", "#b08900", "#5b8c5a", "#98a2b3"];

function renderHourly(data) {
  const el = $("#hourly-chart");
  const hours = data.hours || [];
  const total = data.total || 0;
  const day = data.date || "";
  if (!total) { el.innerHTML = `<p class="empty">${day ? esc(day) + " 当天暂无逐条时间数据" : "暂无逐条时间数据"}</p>`; return; }
  const max = Math.max(...hours.map(h => h.count), 1);
  const W = 560, H = 190, base = 158, top = 22;
  const step = (W - 30) / 24, bw = step - 6;
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img">`;
  hours.forEach((h, i) => {
    const x = 16 + i * step, bh = (h.count / max) * (base - top);
    if (h.count) svg += `<rect x="${x}" y="${base - bh}" width="${bw}" height="${bh}" rx="2" fill="#7db3ec"><title>${h.hour} 时：${h.count} 次</title></rect>`;
    const px = x + bw / 2;
    if (i % 3 === 0) svg += `<text x="${px}" y="${base + 16}" text-anchor="middle" font-size="11" fill="#68788e">${String(h.hour).padStart(2, "0")}</text>`;
  });
  svg += `<line x1="10" y1="${base}" x2="${W - 6}" y2="${base}" stroke="#ccd5e0"/></svg>`;
  const peak = hours.reduce((a, b) => (b.count > a.count ? b : a), hours[0]);
  el.innerHTML = svg + `<p class="empty" style="margin-top:2px">${day ? esc(day) + " · " : ""}当天共 ${total} 次 · 高峰在 ${peak.hour} 时（${peak.count} 次）</p>`;
}

// 单日口径两张图共用：有逐条数据的日期（默认最新一天）
let eventDatesReady = null;
function ensureEventDates() {
  if (eventDatesReady) return eventDatesReady;
  eventDatesReady = api("/api/stats/event-dates").then(r => {
    const dates = r.dates || [];
    const fill = (sel, keep) => {
      if (!sel) return;
      const cur = keep || sel.value;
      sel.innerHTML = dates.map(d => `<option value="${esc(d)}">${esc(d)}</option>`).join("");
      if (dates.includes(cur)) sel.value = cur;
    };
    fill($("#hourly-date"));
    fill($("#pie-date"));
    const note = $("#event-days-note");
    if (note) note.textContent = dates.length
      ? `逐条数据共 ${dates.length} 天（种子日 2026-10-25 只有聚合数、无逐条，不在此列）`
      : "暂无逐条数据日期";
    return dates;
  }).catch(() => []);
  return eventDatesReady;
}

async function loadHourly() {
  await ensureEventDates();
  const sel = $("#hourly-date");
  if (!sel || !sel.value) { renderHourly({ hours: [], total: 0, date: "" }); return; }
  const p = new URLSearchParams();
  p.set("date", sel.value);
  const d = $("#f-device").value; if (d) p.set("device", d);
  const s = $("#f-shift").value; if (s) p.set("shift", s);
  try {
    renderHourly(await api("/api/stats/hourly?" + p.toString()));
  } catch (e) {
    $("#hourly-chart").innerHTML = `<p class="empty">加载失败（${esc(e.message)}）</p>`;
  }
}

function donutSVG(items) {
  const total = items.reduce((s, x) => s + x.value, 0);
  const cx = 90, cy = 90, R = 84, r = 52;
  const pt = (rad, ang) => [cx + rad * Math.cos(ang), cy + rad * Math.sin(ang)];
  let a0 = -Math.PI / 2, paths = "";
  items.forEach(it => {
    const frac = it.value / total, a1 = a0 + frac * Math.PI * 2;
    if (frac >= 0.9999) {
      paths += `<circle cx="${cx}" cy="${cy}" r="${(R + r) / 2}" fill="none" stroke="${it.color}" stroke-width="${R - r}"><title>${esc(it.label)}：${it.value}</title></circle>`;
    } else if (frac > 0) {
      const large = (a1 - a0) > Math.PI ? 1 : 0;
      const [x0, y0] = pt(R, a0), [x1, y1] = pt(R, a1), [x2, y2] = pt(r, a1), [x3, y3] = pt(r, a0);
      paths += `<path d="M ${x0} ${y0} A ${R} ${R} 0 ${large} 1 ${x1} ${y1} L ${x2} ${y2} A ${r} ${r} 0 ${large} 0 ${x3} ${y3} Z" fill="${it.color}"><title>${esc(it.label)}：${it.value}（${(frac * 100).toFixed(1)}%）</title></path>`;
    }
    a0 = a1;
  });
  return `<svg viewBox="0 0 180 180" width="172" height="172" role="img">${paths}<text x="${cx}" y="${cy - 2}" text-anchor="middle" font-size="20" font-weight="700" fill="#1f2733">${total}</text><text x="${cx}" y="${cy + 16}" text-anchor="middle" font-size="11" fill="#68788e">总次数</text></svg>`;
}

function renderPie(el, items) {
  if (!el) return;
  const total = items.reduce((s, x) => s + x.value, 0);
  if (!total) { el.innerHTML = `<p class="empty">暂无数据</p>`; return; }
  const legend = items.map(it => `<div style="display:flex;align-items:center;gap:8px;margin:5px 0;font-size:13px"><i style="width:10px;height:10px;border-radius:2px;background:${it.color};flex-shrink:0"></i><span style="flex:1;color:#3c4a5e">${esc(it.label)}</span><b>${it.value}</b><span style="color:#8492a6;width:52px;text-align:right">${(it.value * 100 / total).toFixed(1)}%</span></div>`).join("");
  el.innerHTML = `<div style="display:flex;gap:18px;align-items:center;flex-wrap:wrap">${donutSVG(items)}<div style="flex:1;min-width:190px">${legend}</div></div>`;
}

// 整块版式：圆环居中在上，图例紧凑多列排在下方（设备报警构成用）
function renderPieStacked(el, items) {
  if (!el) return;
  const total = items.reduce((s, x) => s + x.value, 0);
  if (!total) { el.innerHTML = `<p class="empty">暂无数据</p>`; return; }
  const legend = items.map(it => `<div style="display:flex;align-items:center;gap:6px;font-size:12.5px;min-width:0"><i style="width:10px;height:10px;border-radius:2px;background:${it.color};flex-shrink:0"></i><span style="flex:1;color:#3c4a5e;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="${esc(it.label)}">${esc(it.label)}</span><b>${it.value}</b><span style="color:#8492a6">${(it.value * 100 / total).toFixed(1)}%</span></div>`).join("");
  el.innerHTML = `<div style="text-align:center">${donutSVG(items)}</div><div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(215px,1fr));gap:4px 18px;margin-top:10px">${legend}</div>`;
}

function renderAreas(data) {
  const items = (data.areas || []).map((a, i) => ({ label: a.area, value: a.n, color: PIE_COLORS[i % PIE_COLORS.length] }));
  renderPie($("#area-pie"), items);
}

async function loadDevicePie() {
  const sel = $("#pie-device");
  if (!sel || !sel.value) return;
  await ensureEventDates();
  const p = new URLSearchParams();
  const day = $("#pie-date") ? $("#pie-date").value : "";
  if (day) p.set("date", day); else p.set("days", $("#f-days").value);
  const s = $("#f-shift").value;
  if (s) p.set("shift", s);
  p.set("device", sel.value);
  p.set("limit", "100");
  try {
    const { codes } = await api("/api/stats/codes?" + p.toString());
    const rows = codes || [];
    const items = rows.slice(0, 7).map((c, i) => ({
      label: `${c.code} ${c.note || ""}`.trim(), value: c.total, color: PIE_COLORS[i % PIE_COLORS.length] }));
    const rest = rows.slice(7).reduce((s2, c) => s2 + c.total, 0);
    if (rest > 0) items.push({ label: "其他", value: rest, color: "#c3ccd8" });
    renderPieStacked($("#device-pie"), items);
  } catch (e) {
    $("#device-pie").innerHTML = `<p class="empty">加载失败（${esc(e.message)}）</p>`;
  }
}

async function loadHome() {
  try {
    const qFull = statsParams(true), qBase = statsParams(false);
    const [sum, daily, devs, codes, matrix, areas, today, tasksR, wf, ov, chg] = await Promise.all([
      api("/api/stats/summary?" + qFull),
      api("/api/stats/daily?" + qFull),
      api("/api/stats/devices?" + qBase),
      api("/api/stats/codes?" + qFull),
      api("/api/stats/matrix?" + qBase),
      api("/api/stats/areas?" + qBase),
      api("/api/stats/today"),
      api("/api/tasks"),
      api("/api/workflow"),
      api("/api/overview"),
      api("/api/changes?limit=1"),
    ]);
    // 设备筛选下拉（首次从设备排行填充，保留当前选择）
    if (!deviceOptionsLoaded) {
      const cur = $("#f-device").value;
      $("#f-device").innerHTML = `<option value="">全部设备</option>` +
        (devs.devices || []).map(d => `<option value="${esc(d.device)}">${esc(d.device)}</option>`).join("");
      $("#f-device").value = cur;
      deviceOptionsLoaded = true;
    }
    // KPI 卡带（6 张）
    const k = sum.kpi, snap = sum.snapshot || {};
    const delta = (k.today_new !== null && k.yesterday_new !== null)
      ? `数据日 ${k.today_date} · 昨日 ${k.yesterday_new}` : "";
    $("#kpi-cards").innerHTML = [
      kpiCard(k.range_total, "区间总报警（不含[3]）", `逐条现算 · 现有明细 ${sum.data_days} 天`),
      kpiCard(k.today_new, "今日新增", delta),
      kpiCard(k.pending, "待跟进", k.pending_source === "snapshot" ? "看板快照口径" : ""),
      kpiCard(null, "今日闭环", "暂无闭环数据源", true),
      kpiCard(k.share_605 === null ? null : k.share_605 + "%", "整形605 占比", "按当前筛选逐条现算"),
      kpiCard(null, "夜班占比", "逐条数据暂无班次拆分", true),
    ].join("");
    // 看板快照（分开呈现，不混算）
    $("#snap-panel").innerHTML = `<h3>${esc(snap.label || "看板快照")}（与逐条统计分开呈现，不混算）</h3>
      <div class="snap-grid">
        <div><b>${esc(snap.alarm_total)}</b><span>总报警</span></div>
        <div><b>${esc(snap.pending)}</b><span>待跟进</span></div>
        <div><b>${esc(snap.share_605)}</b><span>整形605 占比</span></div>
        <div><b>${esc(snap.night_share)}</b><span>夜班占比</span></div>
        <div><b>${esc(snap.excel_days)} 天</b><span>日报 Excel 已生成</span></div>
        <div><b>${esc(snap.board_version)}</b><span>看板线上版本</span></div>
      </div>`;
    // 趋势图
    renderTrend(daily);
    // 时间段分布（单日口径，独立加载）+ 区域占比 + 设备构成圆图 + 导出链接
    loadHourly();
    renderAreas(areas);
    if (!pieDeviceLoaded) {
      const list = (devs.devices || []).map(d => d.device);
      $("#pie-device").innerHTML = list.map(d => `<option value="${esc(d)}">${esc(d)}</option>`).join("");
      if (list.includes("整形605")) $("#pie-device").value = "整形605";
      pieDeviceLoaded = true;
    }
    loadDevicePie();
    $("#export-xlsx").href = "/api/export/alarms.xlsx?" + qFull;
    // 设备排行
    const devRows = devs.devices || [];
    const devMax = Math.max(...devRows.map(d => d.total), 1);
    $("#device-rank").innerHTML = devRows.length ? devRows.map((d, i) =>
      `<div class="bar-row"><span class="bar-name">${esc(d.device)}</span>
       <span class="bar-track"><i style="width:${Math.round(d.total * 100 / devMax)}%;background:${devColor(d.device, i)}"></i></span>
       <span class="bar-val">${d.total}（${d.share}%）</span></div>`).join("")
      : `<p class="empty">暂无数据</p>`;
    // 班次分布：逐条数据暂无班次拆分，如实显示待接入
    $("#shift-dist").innerHTML = k.night_share === null
      ? `<p class="empty">待接入 —— 逐条统计暂无班次拆分；快照口径夜班占 ${esc(snap.night_share || "—")}（见上方快照区）</p>`
      : `<p>夜班占比 ${esc(k.night_share)}%</p>`;
    // 日 × 设备矩阵
    const mDevs = matrix.devices || [];
    $("#matrix-wrap").innerHTML = (matrix.rows || []).length ?
      `<table class="matrix"><thead><tr><th>日期</th>${mDevs.map(d => `<th>${esc(d)}</th>`).join("")}<th>合计</th></tr></thead>
       <tbody>${matrix.rows.map(r => `<tr><td>${esc(r.date)}</td>${mDevs.map(d =>
        `<td class="num">${r.values[d] ?? "—"}</td>`).join("")}<td class="num"><b>${r.total}</b></td></tr>`).join("")}</tbody></table>`
      : `<p class="empty">暂无数据</p>`;
    // 高频代码 Top10
    $("#codes-tbody").innerHTML = (codes.codes || []).map(c => `<tr>
      <td><code>${esc(c.code)}</code></td><td>${esc(c.note)}</td>
      <td><b>${c.total}</b></td>
      <td>${c.by_device["整形601"] ?? "—"}</td>
      <td>${c.by_device["整形605"] ?? "—"}</td></tr>`).join("");
    // 待跟进清单（复用任务数据）+ 待拍板
    $("#home-tasks").innerHTML = (tasksR.tasks || []).map(t => `<tr>
      <td>${esc(t.name)}</td><td>${esc(t.schedule)}</td><td>${esc(t.status)}</td><td>${esc(t.last_run)}</td></tr>`).join("");
    $("#home-pending").innerHTML = (ov.pending || []).map(p => `<li>${esc(p)}</li>`).join("");
    // 今日明细
    $("#today-date").textContent = today.date ? `（数据日 ${today.date} · 合计 ${today.total}）` : "";
    $("#today-tbody").innerHTML = (today.rows || []).map(r => `<tr>
      <td>${esc(r.device)}</td><td><code>${esc(r.code)}</code></td><td><b>${r.count}</b></td>
      <td>${esc(r.note)}</td><td>${esc(r.shift || "—")}</td></tr>`).join("");
    // 管道与配置状态（复用 nodes）
    $("#pipe-tbody").innerHTML = (wf.nodes || []).map(n => `<tr>
      <td>${esc(n.name)}</td>
      <td><span class="badge ${KIND_BADGE[n.status_kind]}">${esc(n.status_text)}</span>${n.stale ? ` <span class="badge badge-stale">通道掉线</span>` : ""}</td>
      <td>${esc(n.last_active || "—")}</td></tr>`).join("");
    const lc = (chg.changes || [])[0];
    const staleWarn = (ov.stale_nodes || []).length
      ? `<div class="stale-warn">⚠ 上报通道已静默超过 75 分钟，以下节点数据可能过期：${ov.stale_nodes.map(esc).join("、")}</div>` : "";
    $("#home-latest").innerHTML = staleWarn + (lc
      ? `<span class="upd">最近改动：${esc(lc.ts)} · ${esc(lc.actor)} · ${esc(lc.title)}</span>` : "");
    // Notion 轻连接 · 同步状态（节点状态来自各方上报；飞书→Notion 这一段由 Jarves 负责）
    const nn = (wf.nodes || []).find(n => (n.key || "").includes("notion") || (n.name || "").includes("Notion"));
    const nEl = $("#notion-status");
    if (nEl) nEl.textContent = nn
      ? `Notion 同步状态：${nn.status_text || ""} · 最近活动 ${nn.last_active || "—"}（飞书档案 → Notion 由 Jarves 同步）`
      : "Notion 同步状态：节点暂未上报";
    // 刷新时间戳
    $("#stats-updated").textContent = "更新于 " + new Date().toLocaleTimeString("zh-CN", { hour12: false });
  } catch (e) {
    $("#stats-updated").textContent = "刷新失败，保留上次数据（" + e.message + "）";
  }
}

// 筛选变化 → 立即重算；60 秒自动刷新（总览激活且标签可见时）
["#f-days", "#f-device", "#f-shift"].forEach(sel =>
  $(sel).addEventListener("change", loadHome));
$("#stats-refresh").addEventListener("click", loadHome);
$("#pie-device").addEventListener("change", loadDevicePie);
$("#pie-date").addEventListener("change", loadDevicePie);
$("#hourly-date").addEventListener("change", loadHourly);
setInterval(() => {
  if (document.hidden) return;
  if ($("#view-overview").classList.contains("active")) loadHome();
}, 60000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && $("#view-overview").classList.contains("active")) loadHome();
});

// ---------- 工作流监控 ----------
// 链路画布连边（按节点 key 定义，两端节点都存在才画）：只连语义上确实上下游的相邻环节。
// route "v" = 同层竖线（入口/沉淀层内部的上下游）；其余为跨列贝塞尔（长线从节点盒背后穿过）。
const WF_EDGES = [
  ["feishu-photo", "jarvis-analysis", "v"],   // 群照片是识图分析的输入（同层）
  ["jarvis-analysis", "alarm-archive"],       // 分析结果归档
  ["jarvis-analysis", "data-cleaning"],       // 分析对账定稿清洗口径
  ["alarm-archive", "alarms-sqlite"],         // 档案数据入库为报警事件库
  ["data-cleaning", "alarms-sqlite"],         // 口径决定入库与计数规则
  ["alarms-sqlite", "unified-search"],        // 网关只读检索事件库
  ["tdengine", "unified-search"],             // 时序库同汇入统一检索网关
  ["weknora", "unified-search"],              // 网关按问题类型分发到向量库
  ["unified-search", "trae-agent"],           // 调用方经网关取数
  ["unified-search", "report-script"],        // 日报脚本经统一数据口取数生成
  ["unified-search", "alarm-board"],          // 看板呈现取自统一数据口
  ["unified-search", "twin-plant"],           // 孪生应用消费设备/报警数据
  ["alarm-archive", "notion"],                // Jarves 把群档案同步进 Notion（长线）
  ["trae-agent", "obsidian"],                 // TRAE 侧负责 Obsidian 更新维护
  ["notion", "obsidian", "v"],                // TRAE 从 Notion 接续更新 Obsidian（同层）
];

// 节点新鲜度：优先用后端现算的 age_min（分钟），缺失时前端解析 last_active 兜底。
function wfAgeMin(n) {
  if (typeof n.age_min === "number") return n.age_min;
  if (!n.last_active) return null;
  const t = Date.parse(String(n.last_active).replace(" ", "T"));
  return isNaN(t) ? null : Math.max(0, Math.floor((Date.now() - t) / 60000));
}
// hot = 近 2 小时有活动（高亮）；fresh = 近 24 小时有活动（入线流动）；cold = 其余/掉线（静止灰）。
function wfState(n) {
  if (n.stale) return "cold";
  const a = wfAgeMin(n);
  if (a === null) return "cold";
  if (a <= 120) return "hot";
  if (a <= 1440) return "fresh";
  return "cold";
}

function renderWfCanvas(layers, nodes, customEdges) {
  const el = $("#wf-canvas");
  if (!el) return;
  const byKey = {};
  nodes.forEach(n => { byKey[n.key] = n; });
  // 合并用户手动连线：同层走竖线、跨层走贝塞尔，动静规则与系统边一致（看下游节点新鲜度）
  const allEdges = WF_EDGES.concat((customEdges || []).map(([a, b]) => {
    const A = byKey[a], B = byKey[b];
    return [a, b, A && B && A.layer === B.layer ? "v" : ""];
  }));
  const cols = layers
    .map(L => ({ name: L.name, ns: nodes.filter(n => n.layer === L.layer) }))
    .filter(c => c.ns.length);
  if (!cols.length) { el.innerHTML = ""; return; }
  const NW = 164, NH = 74, CW = 196, RG = 30, PX = 16, PT = 36, PB = 22;
  const maxRows = Math.max(...cols.map(c => c.ns.length));
  const W = PX * 2 + cols.length * CW;
  const H = PT + maxRows * NH + (maxRows - 1) * RG + PB;
  const pos = {};
  cols.forEach((c, ci) => c.ns.forEach((n, r) => {
    const x = PX + ci * CW + (CW - NW) / 2, y = PT + r * (NH + RG);
    pos[n.key] = { x, y, cx: x + NW / 2, cy: y + NH / 2,
                   left: x, right: x + NW, top: y, bottom: y + NH };
  }));
  // 连线（SVG 置于节点盒下层，长线从盒背后穿过、只在列间空隙露线）
  let paths = "";
  allEdges.forEach(([a, b, route]) => {
    const A = pos[a], B = pos[b];
    if (!A || !B) return;
    const st = wfState(byKey[b]);
    const cls = st === "cold" ? "wf-edge" : (st === "hot" ? "wf-edge flow hot" : "wf-edge flow");
    let d;
    if (route === "v") {
      const my = (A.bottom + B.top) / 2;
      d = `M ${A.cx} ${A.bottom} C ${A.cx} ${my}, ${B.cx} ${my}, ${B.cx} ${B.top}`;
    } else {
      const dx = Math.max(36, (B.left - A.right) * 0.45);
      d = `M ${A.right} ${A.cy} C ${A.right + dx} ${A.cy}, ${B.left - dx} ${B.cy}, ${B.left} ${B.cy}`;
    }
    paths += `<path class="${cls}" d="${d}"/>`;
  });
  const titles = cols.map((c, ci) =>
    `<div class="wf-col-title" style="left:${PX + ci * CW}px;width:${CW}px">${esc(c.name)}</div>`).join("");
  const boxes = cols.map(c => c.ns.map(n => {
    const p = pos[n.key];
    const kids = (wfData.children || {})[n.key] || [];
    const hasKids = kids.length > 0;
    const unconn = kids.filter(k => k.conn_state === "registered").length;
    return `<div class="wf-node ${esc(n.status_kind)}${n.custom ? " manual" : ""}${hasKids ? " has-children" : ""}${wfState(n) === "hot" ? " hot" : ""}" data-key="${esc(n.key)}" style="left:${p.x}px;top:${p.y}px" title="${esc(n.detail || "")}"${hasKids ? ` ondblclick="openDrill('${esc(n.key)}')"` : ""}>
      ${n.custom ? `<span class="wf-manual-tag">手动</span>` : ""}
      <div class="wf-name">${esc(n.name)}</div>
      <div class="wf-meta"><span class="badge ${KIND_BADGE[n.status_kind]}">${esc(n.status_text)}</span>${n.stale ? `<span class="badge badge-stale">掉线</span>` : ""}<span class="wf-time">${n.last_active ? esc(String(n.last_active).slice(5)) : "无活动记录"}</span></div>
      ${hasKids ? `<button class="wf-expand" onclick="event.stopPropagation();openDrill('${esc(n.key)}')" title="双击节点也可展开">展开内部（${kids.length} 个 · ${unconn} 未连接）</button>` : ""}
    </div>`;
  }).join("")).join("");
  el.innerHTML = `<div class="wf-stage" style="width:${W}px;height:${H}px">` +
    `<svg class="wf-svg" width="${W}" height="${H}">${paths}</svg>${titles}${boxes}</div>`;
}

// 画布当前数据（供添加/编辑节点表单复用）与正在编辑的自定义节点 id
let wfData = { layers: [], nodes: [], customEdges: [], children: {}, portals: {},
               entryPortals: {}, views: {} };
let cnEditingId = null;

// ---------- 画布下钻：节点的内部图（sub_nodes） ----------
// 模型：总图只看主链；有 children 的节点可双击/点角标进入内部图。
// conn_state 是登记的接入状态：live 已接入有数据（连线到汇聚盒）、
// registered 登记未连接（不连线、红框显形）、planned 筹备中（虚线连到其 upstream）。
let wfDrillParent = null;

function openDrill(parentKey) {
  wfDrillParent = parentKey;
  renderDrill();
}

function closeDrill() {
  wfDrillParent = null;
  const d = $("#wf-drill");
  if (d) { d.style.display = "none"; d.innerHTML = ""; }
  const mw = $("#wf-main-wrap"); if (mw) mw.style.display = "";
  const lg = $("#wf-legend"); if (lg) lg.style.display = "";
}

// 出口门点击：回总图，并让目标顶层节点盒脉冲高亮定位（几秒后自动消）。
function gotoPortal(targetKey) {
  closeDrill();
  requestAnimationFrame(() => {
    const box = document.querySelector('.wf-node[data-key="' + targetKey + '"]');
    if (!box) return;
    box.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
    box.classList.add("locate");
    setTimeout(() => box.classList.remove("locate"), 2800);
  });
}

function renderDrill() {
  const d = $("#wf-drill");
  if (!d || !wfDrillParent) return;
  const subs = ((wfData.children || {})[wfDrillParent] || [])
    .slice().sort((a, b) => (a.sort || 0) - (b.sort || 0));
  const parent = wfData.nodes.find(n => n.key === wfDrillParent);
  const pname = parent ? parent.name : wfDrillParent;
  const live = subs.filter(s => s.conn_state === "live");
  const reg = subs.filter(s => s.conn_state === "registered");
  const plan = subs.filter(s => s.conn_state === "planned");
  // 呈现规格（seed.DRILL_VIEWS）：strands 版式走单独渲染，其余走默认 converge。
  const view = (wfData.views || {})[wfDrillParent] || {};
  if (view.layout === "strands") {
    renderDrillStrands({ subs, live, reg, plan, pname, view });
    return;
  }

  const BW = 264, BH = 92, BG = 14, X0 = 16, TOP = 46;
  // 右向出口：内部图不能在汇聚点断掉——汇聚盒右侧接出口门（下一层顶层节点），
  // 连线状态按目标节点新鲜度判定（与总图同一套 wfState 规则），点击出口门回总图定位。
  // 带出口的 stage 总宽压进面板内宽（1140），桌面端整图免横滚、无盒子被右缘截断。
  const portals = (wfData.portals || {})[wfDrillParent] || [];
  const PW = 236, PH = 108, PGAP = 80;
  const HW = 190, HH = 124;
  const SW = portals.length ? 1140 : 1172;
  const portalX = SW - 16 - PW;
  const HX = portals.length ? portalX - PGAP - HW : SW - 16 - HW;
  const pos = {};
  live.forEach((s, i) => {
    const x = X0, y = TOP + i * (BH + BG);
    pos[s.key] = { x, y, cx: x + BW / 2, cy: y + BH / 2,
                   left: x, right: x + BW, top: y, bottom: y + BH };
  });
  plan.forEach((s, j) => {
    const x = X0 + BW + 28, y = TOP + j * (BH + BG);
    pos[s.key] = { x, y, cx: x + BW / 2, cy: y + BH / 2,
                   left: x, right: x + BW, top: y, bottom: y + BH };
  });
  const liveBottom = live.length ? TOP + live.length * (BH + BG) - BG : TOP;
  const planBottom = plan.length ? TOP + plan.length * (BH + BG) - BG : TOP;
  const contentBottom = Math.max(liveBottom, planBottom);
  const hub = { x: HX, y: (TOP + liveBottom) / 2 - HH / 2,
                cx: HX + HW / 2, cy: (TOP + liveBottom) / 2,
                left: HX, right: HX + HW, top: 0, bottom: 0 };
  hub.top = hub.y; hub.bottom = hub.y + HH;
  const ppos = portals.map((pt, i) => {
    const totalH = portals.length * PH + (portals.length - 1) * 16;
    const y = hub.cy - totalH / 2 + i * (PH + 16);
    return { x: portalX, y, cx: portalX + PW / 2, cy: y + PH / 2,
             left: portalX, right: portalX + PW, top: y, bottom: y + PH, pt };
  });
  const regLabelY = contentBottom + 28;
  const regY = regLabelY + 26;
  reg.forEach((s, j) => {
    const x = X0 + j * (BW + 32), y = regY;
    pos[s.key] = { x, y, cx: x + BW / 2, cy: y + BH / 2,
                   left: x, right: x + BW, top: y, bottom: y + BH };
  });
  const SH = Math.max((reg.length ? regY + BH : contentBottom) + 16,
                      ...ppos.map(p => p.bottom + 16));

  let paths = "";
  live.forEach(s => {
    const A = pos[s.key];
    paths += `<path class="sub-edge live" d="M ${A.right} ${A.cy} C ${A.right + 90} ${A.cy}, ${hub.left - 90} ${hub.cy}, ${hub.left} ${hub.cy}"/>`;
  });
  subs.forEach(s => {
    if (!s.upstream_key || !pos[s.key] || !pos[s.upstream_key]) return;
    const A = pos[s.upstream_key], B = pos[s.key];
    const dx = Math.max(24, (B.left - A.right) * 0.45);
    paths += `<path class="sub-edge planned" d="M ${A.right} ${A.cy} C ${A.right + dx} ${A.cy}, ${B.left - dx} ${B.cy}, ${B.left} ${B.cy}"/>`;
  });
  ppos.forEach(pp => {
    const tgt = wfData.nodes.find(n => n.key === pp.pt.target_key);
    const st = tgt ? wfState(tgt) : "cold";
    const cls = st === "cold" ? "wf-edge" : (st === "hot" ? "wf-edge flow hot" : "wf-edge flow");
    const dx = Math.max(30, (pp.left - hub.right) * 0.45);
    paths += `<path class="${cls}" d="M ${hub.right} ${hub.cy} C ${hub.right + dx} ${hub.cy}, ${pp.left - dx} ${pp.cy}, ${pp.left} ${pp.cy}"/>`;
  });

  const TAG = { live: `<span class="sub-tag live">已接入</span>`,
                registered: `<span class="sub-tag registered">未连接</span>`,
                planned: `<span class="sub-tag planned">筹备中</span>` };
  const box = s => {
    const p = pos[s.key];
    return `<div class="sub-node ${esc(s.conn_state)}" style="left:${p.x}px;top:${p.y}px;width:${BW}px;height:${BH}px" title="${esc(s.detail || "")}">
      ${TAG[s.conn_state] || ""}
      <div class="sub-name">${esc(s.name)}</div>
      <div class="sub-detail">${esc(s.detail || "")}</div>
    </div>`;
  };

  d.innerHTML =
    `<div class="wf-drill-head">
       <button class="ghost" onclick="closeDrill()">← 返回总图</button>
       <span class="wf-crumb">总路线 / <b>${esc(pname)}</b> · 内部图</span>
       <span class="wf-drill-stats">已接入 <b class="ok">${live.length}</b> · 未连接 <b class="bad">${reg.length}</b> · 筹备中 <b class="warn">${plan.length}</b></span>
     </div>
     <div class="wf-scroll"><div class="wf-stage" style="width:${SW}px;height:${SH}px">
       <svg class="wf-svg" width="${SW}" height="${SH}">${paths}</svg>
       <div class="sub-col-label" style="left:${X0}px;top:12px">${esc(view.col_label || "采集设备")}</div>
       ${live.map(box).join("")}${plan.map(box).join("")}
       <div class="sub-hub" style="left:${hub.x}px;top:${hub.y}px;width:${HW}px;height:${HH}px">
         <div class="sub-hub-name">${esc(view.hub_name || "生产工艺①群")}</div>
         <div class="sub-hub-sub">${esc(view.hub_sub || "飞书群 · 汇聚点")}</div>
         <div class="sub-hub-note">${esc(view.hub_note || "已接入设备的数据先到群里，再进入加工与档案")}</div>
       </div>
       ${portals.length ? `<div class="sub-col-label" style="left:${portalX}px;top:12px">出口 · 下一层入口</div>` : ""}
       ${ppos.map(pp => `<div class="sub-portal" style="left:${pp.x}px;top:${pp.y}px;width:${PW}px;height:${PH}px" onclick="gotoPortal('${esc(pp.pt.target_key)}')" title="点击：返回总图并定位到该节点">
         <span class="sub-portal-tag">去向 →</span>
         <div class="sub-portal-name">${esc(pp.pt.label)}</div>
         <div class="sub-portal-note">${esc(pp.pt.note || "")}</div>
         <div class="sub-portal-hint">点击回总图定位</div>
       </div>`).join("")}
       ${reg.length ? `<div class="sub-zone-label" style="left:${X0}px;top:${regLabelY}px">未连接（登记了但没接上）</div>` + reg.map(box).join("") : ""}
     </div></div>`;
  const mw = $("#wf-main-wrap"); if (mw) mw.style.display = "none";
  const lg = $("#wf-legend"); if (lg) lg.style.display = "none";
  d.style.display = "";
}

// strands 版式（第③层三引擎）：入口门 → 多股纵向并列 → 汇聚盒 → 出口门。
// 连线诚实规则：live 股两端都连（入口侧连线按来源顶层节点的新鲜度上色，
// 与总图同一套 wfState；入汇聚盒走 sub-edge live）；planned 股只有入口侧
// 一条意向虚线、不入汇聚盒；registered 股无任何连线（孤岛显形）。
// 入口门点击复用 gotoPortal 回总图定位来源节点，与出口门同一机制。
function renderDrillStrands(ctx) {
  const d = $("#wf-drill");
  if (!d || !wfDrillParent) return;
  const { subs, live, reg, plan, pname, view } = ctx;
  const entries = (wfData.entryPortals || {})[wfDrillParent] || [];
  const exits = (wfData.portals || {})[wfDrillParent] || [];
  const BW = 252, BH = 92, BG = 14, TOP = 46, X0 = 16;
  const PW = 216, PH = 124, GAP = 64, HW = 180, HH = 124;
  const engX = X0 + PW + GAP;
  const hubX = engX + BW + GAP;
  const exitX = hubX + HW + GAP;
  const SW = exitX + PW + X0;
  const pos = {};
  subs.forEach((s, i) => {
    const x = engX, y = TOP + i * (BH + BG);
    pos[s.key] = { x, y, cx: x + BW / 2, cy: y + BH / 2,
                   left: x, right: x + BW, top: y, bottom: y + BH };
  });
  const contentBottom = subs.length ? TOP + subs.length * (BH + BG) - BG : TOP + BH;
  const midY = (TOP + contentBottom) / 2;
  const entryPos = entries.map((ep, i) => {
    const totalH = entries.length * PH + (entries.length - 1) * 16;
    const y = midY - totalH / 2 + i * (PH + 16);
    return { x: X0, y, cx: X0 + PW / 2, cy: y + PH / 2,
             left: X0, right: X0 + PW, top: y, bottom: y + PH, ep };
  });
  const hub = { x: hubX, y: midY - HH / 2, cx: hubX + HW / 2, cy: midY,
                left: hubX, right: hubX + HW, top: midY - HH / 2, bottom: midY + HH / 2 };
  const exitPos = exits.map((pt, i) => {
    const totalH = exits.length * PH + (exits.length - 1) * 16;
    const y = midY - totalH / 2 + i * (PH + 16);
    return { x: exitX, y, cx: exitX + PW / 2, cy: y + PH / 2,
             left: exitX, right: exitX + PW, top: y, bottom: y + PH, pt };
  });
  const SH = Math.max(contentBottom, hub.bottom,
                      ...entryPos.map(p => p.bottom),
                      ...exitPos.map(p => p.bottom)) + 16;

  const edgeCls = nodeKey => {
    const n = wfData.nodes.find(x => x.key === nodeKey);
    const st = n ? wfState(n) : "cold";
    return st === "cold" ? "wf-edge" : (st === "hot" ? "wf-edge flow hot" : "wf-edge flow");
  };
  let paths = "";
  const entry = entryPos[0];
  subs.forEach(s => {
    const B = pos[s.key];
    if (!entry || s.conn_state === "registered") return;
    const dx = Math.max(28, (B.left - entry.right) * 0.45);
    if (s.conn_state === "live") {
      paths += `<path class="${edgeCls(entry.ep.source_key)}" d="M ${entry.right} ${entry.cy} C ${entry.right + dx} ${entry.cy}, ${B.left - dx} ${B.cy}, ${B.left} ${B.cy}"/>`;
      const dx2 = Math.max(28, (hub.left - B.right) * 0.45);
      paths += `<path class="sub-edge live" d="M ${B.right} ${B.cy} C ${B.right + dx2} ${B.cy}, ${hub.left - dx2} ${hub.cy}, ${hub.left} ${hub.cy}"/>`;
    } else if (s.conn_state === "planned") {
      paths += `<path class="sub-edge planned" d="M ${entry.right} ${entry.cy} C ${entry.right + dx} ${entry.cy}, ${B.left - dx} ${B.cy}, ${B.left} ${B.cy}"/>`;
    }
  });
  exitPos.forEach(pp => {
    const dx = Math.max(28, (pp.left - hub.right) * 0.45);
    paths += `<path class="${edgeCls(pp.pt.target_key)}" d="M ${hub.right} ${hub.cy} C ${hub.right + dx} ${hub.cy}, ${pp.left - dx} ${pp.cy}, ${pp.left} ${pp.cy}"/>`;
  });

  const TAG = { live: `<span class="sub-tag live">已接入</span>`,
                registered: `<span class="sub-tag registered">未连接</span>`,
                planned: `<span class="sub-tag planned">筹备中</span>` };
  const box = s => {
    const p = pos[s.key];
    return `<div class="sub-node ${esc(s.conn_state)}" style="left:${p.x}px;top:${p.y}px;width:${BW}px;height:${BH}px" title="${esc(s.detail || "")}">
      ${TAG[s.conn_state] || ""}
      <div class="sub-name">${esc(s.name)}</div>
      <div class="sub-detail">${esc(s.detail || "")}</div>
    </div>`;
  };

  d.innerHTML =
    `<div class="wf-drill-head">
       <button class="ghost" onclick="closeDrill()">← 返回总图</button>
       <span class="wf-crumb">总路线 / <b>${esc(pname)}</b> · 内部图</span>
       <span class="wf-drill-stats">已接入 <b class="ok">${live.length}</b> · 未连接 <b class="bad">${reg.length}</b> · 筹备中 <b class="warn">${plan.length}</b></span>
     </div>
     <div class="wf-scroll"><div class="wf-stage" style="width:${SW}px;height:${SH}px">
       <svg class="wf-svg" width="${SW}" height="${SH}">${paths}</svg>
       ${entryPos.length ? `<div class="sub-col-label" style="left:${X0}px;top:12px">入口 · 上一层来向</div>` : ""}
       <div class="sub-col-label" style="left:${engX}px;top:12px">${esc(view.col_label || "")}</div>
       ${entryPos.map(ep => `<div class="sub-portal entry" style="left:${ep.x}px;top:${ep.y}px;width:${PW}px;height:${PH}px" onclick="gotoPortal('${esc(ep.ep.source_key)}')" title="点击：返回总图并定位到该节点">
         <span class="sub-portal-tag">← 来源</span>
         <div class="sub-portal-name">${esc(ep.ep.label)}</div>
         <div class="sub-portal-note">${esc(ep.ep.note || "")}</div>
         <div class="sub-portal-hint">点击回总图定位</div>
       </div>`).join("")}
       ${subs.map(box).join("")}
       <div class="sub-hub" style="left:${hub.x}px;top:${hub.y}px;width:${HW}px;height:${HH}px">
         <div class="sub-hub-name">${esc(view.hub_name || "数据服务出口")}</div>
         <div class="sub-hub-sub">${esc(view.hub_sub || "对外供数 · 只读查询")}</div>
         <div class="sub-hub-note">${esc(view.hub_note || "")}</div>
       </div>
       ${exitPos.length ? `<div class="sub-col-label" style="left:${exitX}px;top:12px">出口 · 下一层入口</div>` : ""}
       ${exitPos.map(pp => `<div class="sub-portal" style="left:${pp.x}px;top:${pp.y}px;width:${PW}px;height:${PH}px" onclick="gotoPortal('${esc(pp.pt.target_key)}')" title="点击：返回总图并定位到该节点">
         <span class="sub-portal-tag">去向 →</span>
         <div class="sub-portal-name">${esc(pp.pt.label)}</div>
         <div class="sub-portal-note">${esc(pp.pt.note || "")}</div>
         <div class="sub-portal-hint">点击回总图定位</div>
       </div>`).join("")}
     </div></div>`;
  const mw = $("#wf-main-wrap"); if (mw) mw.style.display = "none";
  const lg = $("#wf-legend"); if (lg) lg.style.display = "none";
  d.style.display = "";
}

async function loadWorkflow() {
  const data = await api("/api/workflow");
  wfData = { layers: data.layers || [], nodes: data.nodes || [],
             customEdges: data.custom_edges || [], children: data.children || {},
             portals: data.portals || {}, entryPortals: data.entry_portals || {},
             views: data.views || {} };
  const { layers, nodes } = wfData;
  try { renderWfCanvas(layers, nodes, wfData.customEdges); } catch (e) { /* 画布失败不影响下方分层卡片 */ }
  if (wfDrillParent) { try { renderDrill(); } catch (e) { closeDrill(); } }
  fillCnFormOptions();
  $("#wf-body").innerHTML = layers.map(L => {
    const ns = nodes.filter(n => n.layer === L.layer);
    if (!ns.length) return "";
    return `<div class="layer-title">${esc(L.name)}</div><div class="node-grid">` +
      ns.map(n => `<div class="node ${esc(n.status_kind)}">
        <h4>${esc(n.name)}</h4>
        <div class="meta"><span class="badge ${KIND_BADGE[n.status_kind]}">${esc(n.status_text)}</span>
        ${n.stale ? `<span class="badge badge-stale">上报通道掉线 · 数据可能过期</span>` : ""}
        ${n.last_active ? `<span class="time">最近活动 ${esc(n.last_active)}</span>` : ""}</div>
        <p>${esc(n.detail)}</p>${n.custom ? `<div class="node-actions"><button class="ghost" onclick="editCanvasNode(${n.id})">编辑</button><button class="danger" onclick="delCanvasNode(${n.id})">删除</button></div>` : ""}</div>`).join("") + "</div>";
  }).join("");
  // 改动流附在工作流页下方
  const { changes } = await api("/api/changes");
  $("#wf-body").innerHTML += `<div class="layer-title">最近改动</div><div class="panel">` +
    changes.map(c => `<div class="change-item">
      <span class="t">${esc(c.ts)} · ${esc(c.actor)} · ${esc(c.source)}</span><br>
      <span class="ttl">${esc(c.title)}</span>${c.detail ? ` <span class="d">— ${esc(c.detail)}</span>` : ""}
    </div>`).join("") + "</div>";
}

// ---------- 画布手动节点：添加 / 编辑 / 删除 ----------
function fillCnUpstream(excludeKey) {
  const sel = $("#cn-upstream");
  if (!sel) return;
  const cur = sel.value;
  sel.innerHTML = `<option value="">不连线</option>` + wfData.nodes
    .filter(n => n.key !== excludeKey)
    .map(n => `<option value="${esc(n.key)}">${esc(n.name)}</option>`).join("");
  if ([...sel.options].some(o => o.value === cur)) sel.value = cur;
}
function fillCnFormOptions() {
  const layerSel = $("#cn-layer");
  if (!layerSel) return;
  const curL = layerSel.value;
  layerSel.innerHTML = wfData.layers.map(L =>
    `<option value="${L.layer}">${esc(L.name)}</option>`).join("");
  if (curL) layerSel.value = curL;
  fillCnUpstream(cnEditingId !== null
    ? (wfData.nodes.find(n => n.custom && n.id === cnEditingId) || {}).key : "");
}
function resetCnForm(hide) {
  cnEditingId = null;
  $("#cn-name").value = ""; $("#cn-detail").value = "";
  $("#cn-upstream").value = "";
  $("#cn-form-title").textContent = "添加节点";
  $("#cn-submit").textContent = "添加";
  $("#cn-msg").textContent = "";
  if (hide) $("#cn-form").style.display = "none";
}
$("#cn-toggle").addEventListener("click", () => {
  const f = $("#cn-form");
  const show = f.style.display === "none";
  if (show) { fillCnFormOptions(); f.style.display = ""; }
  else f.style.display = "none";
});
$("#cn-cancel").addEventListener("click", () => resetCnForm(true));
$("#cn-submit").addEventListener("click", async () => {
  const payload = { name: $("#cn-name").value, layer: Number($("#cn-layer").value),
                    upstream_key: $("#cn-upstream").value, detail: $("#cn-detail").value };
  const opts = { headers: { "Content-Type": "application/json" },
                 body: JSON.stringify(payload) };
  try {
    if (cnEditingId !== null) {
      await api("/api/canvas/nodes/" + cnEditingId, { ...opts, method: "PUT" });
      resetCnForm(false);
      msg("#cn-msg", "已保存修改。");
    } else {
      await api("/api/canvas/nodes", { ...opts, method: "POST" });
      resetCnForm(false);
      msg("#cn-msg", "已添加节点。");
    }
    loadWorkflow();
  } catch (e) { msg("#cn-msg", "保存失败：" + e.message + "（名称不能为空、上游须为已有节点）", true); }
});
async function editCanvasNode(id) {
  const n = wfData.nodes.find(x => x.custom && x.id === id);
  if (!n) return;
  cnEditingId = id;
  fillCnFormOptions();
  fillCnUpstream(n.key);
  $("#cn-form").style.display = "";
  $("#cn-form-title").textContent = "编辑节点";
  $("#cn-submit").textContent = "保存修改";
  $("#cn-name").value = n.name;
  $("#cn-layer").value = String(n.layer);
  $("#cn-upstream").value = n.upstream_key || "";
  $("#cn-detail").value = n.detail || "";
  $("#cn-msg").textContent = "";
  $("#cn-form").scrollIntoView({ behavior: "smooth", block: "center" });
}
async function delCanvasNode(id) {
  const n = wfData.nodes.find(x => x.custom && x.id === id);
  if (!confirm(`确认删除手动节点「${n ? n.name : "#" + id}」？指向它的连线会一并清掉。`)) return;
  try {
    await api("/api/canvas/nodes/" + id, { method: "DELETE" });
    if (cnEditingId === id) resetCnForm(true);
    const m = $("#cn-msg"); if (m) m.textContent = "";
    loadWorkflow();
  } catch (e) { alert("删除失败：" + e.message); }
}

// ---------- 数据管理 ----------
async function loadData() {
  const { nodes } = await api("/api/workflow");
  const assets = nodes.filter(n => [2, 3].includes(n.layer) || ["report-script", "alarm-board"].includes(n.key));
  $("#data-tbody").innerHTML = assets.map(n => `<tr>
    <td>${esc(n.name)}</td><td>第 ${n.layer} 层</td>
    <td><span class="badge ${KIND_BADGE[n.status_kind]}">${esc(n.status_text)}</span></td>
    <td>${esc(n.last_active || "—")}</td><td>${esc(n.detail)}</td></tr>`).join("");
  const rules = nodes.find(n => n.key === "data-cleaning");
  $("#data-rules").innerHTML = rules ? `<p>${esc(rules.detail)}</p>` : "";
  loadAlarms().catch(e => { $("#alarm-status").textContent = "报警明细加载失败：" + e.message; });
  loadAudit().catch(() => {});
}

// ---------- 审计日志 ----------
async function loadAudit() {
  const { audit } = await api("/api/audit?limit=40");
  $("#audit-body").innerHTML = audit.length ? audit.map(a => {
    let ch = "";
    try {
      const obj = JSON.parse(a.changes || "{}");
      ch = Object.entries(obj).map(([k, v]) =>
        (v && typeof v === "object" && "old" in v)
          ? `${k}: ${esc(v.old)} → ${esc(v.new)}`
          : `${k}: ${esc(v)}`).join("；");
    } catch (e) { ch = esc(a.changes || ""); }
    return `<div class="change-item"><span class="t">${esc(a.ts)} · ${esc(a.actor || "—")} · ${esc(a.source)}</span><br>
      <span class="ttl">${esc(a.action)}</span> <span class="d">${esc(a.entity)}${a.entity_id ? "#" + esc(a.entity_id) : ""}${ch ? " — " + ch : ""}</span></div>`;
  }).join("") : `<p class="empty">暂无审计记录</p>`;
}

// ---------- 报警明细（每日 Excel 直读） ----------
async function loadAlarms() {
  const st = await api("/api/alarms/status");
  $("#alarm-status").textContent = st.error
    ? "入库状态异常：" + st.error
    : `数据源 ${st.dir} · 共 ${st.files} 个日报文件 / ${st.events_total} 条明细（${st.days} 天） · 最近入库 ${st.at}`;
  const { days } = await api("/api/alarms/days");
  const sel = $("#alarm-day");
  sel.innerHTML = days.map(d =>
    `<option value="${esc(d.date)}">${esc(d.date)}（${d.events} 条 · 待跟进 ${d.pending}）</option>`).join("");
  if (days.length) await loadAlarmDay(days[0].date);
}
async function loadAlarmDay(date) {
  const { events, total } = await api("/api/alarms/events?date=" + encodeURIComponent(date));
  $("#alarm-day-info").textContent = `共 ${total} 条`;
  $("#alarm-download").href = "/api/alarms/download?date=" + encodeURIComponent(date);
  $("#alarm-events-tbody").innerHTML = events.map(e => `<tr>
    <td>${esc(e.date)} ${esc(e.time)}</td><td>${esc(e.device)}</td><td>${esc(e.code)}</td>
    <td>${esc(e.description)}</td><td>${esc(e.shift)}</td><td>${esc(e.status)}</td></tr>`).join("")
    || `<tr><td colspan="6">该日暂无明细</td></tr>`;
}
$("#alarm-day").addEventListener("change", () => loadAlarmDay($("#alarm-day").value));

// ---------- 任务管理 ----------
async function loadTasks() {
  const { tasks } = await api("/api/tasks");
  $("#tasks-tbody").innerHTML = tasks.map(t => `<tr>
    <td>${esc(t.name)}</td><td>${esc(t.schedule)}</td><td>${esc(t.status)}</td>
    <td>${esc(t.last_run)}</td><td>${esc(t.detail)}</td></tr>`).join("");
}

// ---------- 用户管理 ----------
async function loadUsers() {
  const { users } = await api("/api/users");
  $("#users-tbody").innerHTML = users.map(u => `<tr>
    <td>${u.id}</td>
    <td><input value="${esc(u.name)}" data-f="name" data-id="${u.id}"></td>
    <td><input value="${esc(u.role)}" data-f="role" data-id="${u.id}"></td>
    <td><span class="badge ${u.kind === "bot" ? "badge-bot" : "badge-human"}">${u.kind === "bot" ? "机器人" : "真人"}</span>
        <select data-f="kind" data-id="${u.id}">
          <option value="human" ${u.kind === "human" ? "selected" : ""}>真人</option>
          <option value="bot" ${u.kind === "bot" ? "selected" : ""}>机器人</option></select></td>
    <td><input value="${esc(u.note)}" data-f="note" data-id="${u.id}"></td>
    <td><button class="ghost" onclick="saveUser(${u.id})">保存</button>
        <button class="danger" onclick="delUser(${u.id})">删除</button></td></tr>`).join("");
}
function msg(id, text, isErr) {
  const el = $(id); el.textContent = text; el.className = "msg" + (isErr ? " err" : "");
}
$("#nu-add").addEventListener("click", async () => {
  try {
    await api("/api/users", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("#nu-name").value, role: $("#nu-role").value,
                             kind: $("#nu-kind").value, note: $("#nu-note").value }) });
    msg("#users-msg", "已新增。"); loadUsers();
  } catch (e) { msg("#users-msg", "新增失败：" + e.message, true); }
});
async function saveUser(id) {
  const get = (f) => document.querySelector(`[data-id="${id}"][data-f="${f}"]`).value;
  try {
    await api("/api/users/" + id, { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: get("name"), role: get("role"), kind: get("kind"), note: get("note") }) });
    msg("#users-msg", "已保存用户 #" + id); loadUsers();
  } catch (e) { msg("#users-msg", "保存失败：" + e.message, true); }
}
async function delUser(id) {
  if (!confirm("确认删除用户 #" + id + "？")) return;
  try { await api("/api/users/" + id, { method: "DELETE" }); loadUsers(); }
  catch (e) { msg("#users-msg", "删除失败：" + e.message, true); }
}

// ---------- 备份状态 / 上报令牌 ----------
async function loadBackup() {
  const b = await api("/api/backup/status");
  $("#backup-body").innerHTML = b.latest
    ? `<p>最近备份：<b>${esc(b.latest.name)}</b>（${esc(b.latest.mtime)} · ${b.latest.size_kb} KB）· 共 ${b.count} 份</p>`
    : `<p class="empty">尚无备份（自动备份每日 03:30 运行，或在服务器上手动跑 scripts/backup_db.py）</p>`;
}
async function loadTokens() {
  const { tokens } = await api("/api/tokens");
  $("#tokens-body").innerHTML = tokens.length ? `<table><thead><tr><th>ID</th><th>名称</th><th>发放时间</th><th>状态</th><th>操作</th></tr></thead><tbody>` +
    tokens.map(t => `<tr><td>${t.id}</td><td>${esc(t.name)}</td><td>${esc(t.created_at)}</td>
      <td>${t.revoked ? '<span class="badge badge-stale">已吊销</span>' : '<span class="badge badge-live">有效</span>'}</td>
      <td>${t.revoked ? "" : `<button class="danger" onclick="revokeToken(${t.id})">吊销</button>`}</td></tr>`).join("") +
    "</tbody></table>" : `<p class="empty">尚无分发令牌（各家暂时共用主口令）</p>`;
}
$("#nt-add").addEventListener("click", async () => {
  const name = $("#nt-name").value.trim();
  if (!name) { msg("#tokens-msg", "先填令牌名", true); return; }
  try {
    const r = await api("/api/tokens", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }) });
    msg("#tokens-msg", `已发放「${r.name}」的令牌（只显示这一次，请立即保存）：${r.token}`);
    $("#nt-name").value = "";
    loadTokens();
  } catch (e) { msg("#tokens-msg", "发放失败：" + e.message, true); }
});
async function revokeToken(id) {
  if (!confirm("确认吊销令牌 #" + id + "？吊销后该家将无法上报。")) return;
  try { await api("/api/tokens/" + id, { method: "DELETE" }); loadTokens(); }
  catch (e) { msg("#tokens-msg", "吊销失败：" + e.message, true); }
}

// ---------- 系统配置 ----------
async function loadSettings() {
  loadBackup().catch(() => {});
  loadTokens().catch(() => {});
  const { settings } = await api("/api/settings");
  $("#settings-body").innerHTML = settings.map(s => {
    if (s.type === "switch") {
      return `<div style="margin-bottom:12px"><label>${esc(s.label)}　
        <select data-skey="${esc(s.key)}" style="width:120px;display:inline-block">
          <option value="on" ${s.value === "on" ? "selected" : ""}>开启</option>
          <option value="off" ${s.value === "off" ? "selected" : ""}>关闭</option></select></label></div>`;
    }
    return `<div style="margin-bottom:12px"><label>${esc(s.label)}</label>
      <input data-skey="${esc(s.key)}" value="${esc(s.value)}"></div>`;
  }).join("");
}
$("#settings-save").addEventListener("click", async () => {
  const items = [...document.querySelectorAll("[data-skey]")].map(el => ({ key: el.dataset.skey, value: el.value }));
  try {
    await api("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ settings: items }) });
    msg("#settings-msg", "配置已保存。");
  } catch (e) { msg("#settings-msg", "保存失败：" + e.message, true); }
});

// ---------- 开发者后台 ----------
async function loadDev() {
  loadDevHealth().catch(e => { $("#dev-health").innerHTML = `<p class="empty">状态读取失败：${esc(e.message)}</p>`; });
  loadDevLogs().catch(e => { $("#dev-log").textContent = "日志读取失败：" + e.message; });
  loadDevFlow().catch(() => {});
  loadDevBackup().catch(() => {});
  loadDevIntegrations().catch(e => { $("#dev-mcp").innerHTML = `<p class="empty">接口区读取失败：${esc(e.message)}</p>`; });
  loadDevChanges().catch(() => {});
}

async function loadDevHealth() {
  const [rz, ov] = await Promise.all([api("/readyz"), api("/api/dev/overview")]);
  $("#dev-health").innerHTML = [
    kpiCard(rz.status, "平台健康", "readyz 实时判定"),
    kpiCard(rz.db, "数据库", "SQLite 连通性"),
    kpiCard(rz.last_report_at || "—", "最近上报", `通道静默 ${rz.reporter_silent_min ?? "—"} 分钟`),
    kpiCard(rz.last_ingest_at || "—", "最近入库", "每日 Excel 直读"),
    kpiCard(rz.disk_free_gb != null ? rz.disk_free_gb + " GB" : "—", "磁盘剩余", `库文件 ${rz.db_size_mb ?? "—"} MB`),
    kpiCard((rz.stale_nodes || []).length ? rz.stale_nodes.join("、") : "无", "掉线节点", "静默超 75 分钟判定"),
  ].join("");
  $("#dev-services").innerHTML = (ov.services || []).map(s =>
    `<div class="bar-row"><span style="width:10px;height:10px;border-radius:50%;background:${s.active === "active" ? "#2ea44f" : "#d1495b"};flex-shrink:0"></span>
     <span style="flex:1;color:#3c4a5e">${esc(s.label)}（${esc(s.unit)}）</span>
     <span>${esc(s.active)}</span>${s.since ? `<span style="color:#8492a6">自 ${esc(s.since)}</span>` : ""}</div>`).join("")
    || `<p class="empty">读取失败</p>`;
  const v = ov.vitals || {};
  $("#dev-vitals").innerHTML = v.error ? `<p class="empty">读取失败：${esc(v.error)}</p>` :
    `<div class="bar-row"><span class="bar-name">内存</span><span class="bar-track"><i style="width:${v.mem_total_mb ? Math.round(v.mem_used_mb * 100 / v.mem_total_mb) : 0}%;background:#1450a0"></i></span><span class="bar-val">${v.mem_used_mb} / ${v.mem_total_mb} MB</span></div>
     <div class="bar-row"><span class="bar-name">Swap</span><span class="bar-track"><i style="width:${v.swap_total_mb ? Math.round(v.swap_used_mb * 100 / v.swap_total_mb) : 0}%;background:#d97706"></i></span><span class="bar-val">${v.swap_used_mb} / ${v.swap_total_mb} MB</span></div>
     <p class="empty">负载（1 分钟）${v.load1} · 系统已运行 ${v.uptime_h} 小时</p>`;
}

function _fmtLocal(dt) {
  const p = n => String(n).padStart(2, "0");
  return `${dt.getFullYear()}-${p(dt.getMonth() + 1)}-${p(dt.getDate())}T${p(dt.getHours())}:${p(dt.getMinutes())}`;
}
async function loadDevLogs() {
  const unit = $("#dev-unit").value, lines = $("#dev-lines").value;
  const p = new URLSearchParams({ unit, lines });
  const since = $("#dev-since").value, until = $("#dev-until").value;
  if (since) p.set("since", since.replace("T", " ") + ":00");
  if (until) p.set("until", until.replace("T", " ") + ":59");
  const r = await api("/api/dev/logs?" + p.toString());
  const pre = $("#dev-log");
  if (r.error) { pre.textContent = "读取失败：" + r.error; return; }
  pre.textContent = (r.lines || []).join("\n") || "（该时间段暂无日志）";
  pre.scrollTop = pre.scrollHeight;
  $("#dev-log-updated").textContent = "更新于 " + new Date().toLocaleTimeString("zh-CN", { hour12: false });
}
$("#dev-log-refresh").addEventListener("click", () => loadDevLogs().catch(() => {}));
$("#dev-unit").addEventListener("change", () => loadDevLogs().catch(() => {}));
$("#dev-lines").addEventListener("change", () => loadDevLogs().catch(() => {}));
$("#dev-log-query").addEventListener("click", () => loadDevLogs().catch(() => {}));
document.querySelectorAll(".dev-range").forEach(btn => btn.addEventListener("click", () => {
  const h = Number(btn.dataset.hours || 48);
  const now = new Date();
  $("#dev-since").value = _fmtLocal(new Date(now.getTime() - h * 3600 * 1000));
  $("#dev-until").value = _fmtLocal(now);
  loadDevLogs().catch(() => {});
}));

async function loadDevFlow() {
  const [st, reps] = await Promise.all([api("/api/alarms/status"), api("/api/reports?limit=8")]);
  const ing = st.error ? `入库异常：${esc(st.error)}`
    : `日报目录 ${esc(st.dir)} · ${st.files} 个文件 / ${st.events_total} 条明细 · 最近入库 ${esc(st.at || "—")}`;
  const rows = (reps.reports || []).map(r => `<div class="change-item"><span class="t">${esc(r.ts)} · ${esc(r.source || "")}</span><br><span class="ttl">${esc(String(r.payload_json || "").slice(0, 140))}</span></div>`).join("");
  $("#dev-flow").innerHTML = `<p style="margin:4px 0 10px">${ing}</p>` + (rows || `<p class="empty">暂无上报记录</p>`);
}
$("#dev-ingest-refresh").addEventListener("click", async () => {
  try {
    const r = await api("/api/alarms/refresh", { method: "POST" });
    msg("#dev-ingest-msg", `完成：${r.status.files} 个文件，变更 ${r.status.changed}，共 ${r.status.events_total} 条`);
    loadDevFlow().catch(() => {});
  } catch (e) { msg("#dev-ingest-msg", "刷新失败：" + e.message, true); }
});

async function loadDevBackup() {
  const b = await api("/api/backup/status");
  $("#dev-backup").innerHTML = (b.items || []).length ?
    `<p class="sub">目录 ${esc(b.dir)} · 共 ${b.count} 份（自动备份每日 03:30，保留 14 份）</p>` +
    `<table><thead><tr><th>文件</th><th>时间</th><th>大小</th><th>操作</th></tr></thead><tbody>` +
    b.items.map(i => `<tr><td>${esc(i.name)}</td><td>${esc(i.mtime)}</td><td>${i.size_kb} KB</td><td><a href="/api/dev/backup/download?name=${encodeURIComponent(i.name)}" download>下载</a></td></tr>`).join("") +
    "</tbody></table>" : `<p class="empty">尚无备份</p>`;
}
$("#dev-backup-run").addEventListener("click", async () => {
  if (!confirm("确认立即备份一份数据库？")) return;
  try {
    const r = await api("/api/dev/backup/run", { method: "POST" });
    msg("#dev-backup-msg", `已备份：${r.file}（${r.size_kb} KB）`);
    loadDevBackup().catch(() => {});
  } catch (e) { msg("#dev-backup-msg", "备份失败：" + e.message, true); }
});

async function loadDevIntegrations() {
  const [mcp, wf, tk, dom] = await Promise.all([
    api("/api/dev/mcp"), api("/api/workflow"), api("/api/tokens"), api("/api/dev/domains")]);
  $("#dev-mcp").innerHTML = `<p style="margin:4px 0">MCP 端点 <code>${esc(mcp.endpoint)}</code> · 只读 · ${esc(mcp.auth)}</p>
    <div class="legend">${mcp.tools.map(t => `<span><i style="background:#1450a0"></i>${esc(t)}</span>`).join("")}</div>`;
  $("#dev-channels").innerHTML = (wf.nodes || []).map(n => `<div class="bar-row"><span style="flex:1;color:#3c4a5e">${esc(n.name)}</span><span class="badge ${KIND_BADGE[n.status_kind]}">${esc(n.status_text)}</span>${n.stale ? ` <span class="badge badge-stale">通道掉线</span>` : ""}<span style="color:#8492a6">${esc(n.last_active || "—")}</span></div>`).join("") || `<p class="empty">暂无节点</p>`;
  $("#dev-tokens").innerHTML = (tk.tokens || []).length
    ? tk.tokens.map(t => `<div class="bar-row"><span style="flex:1;color:#3c4a5e">${esc(t.name)}</span><span>${t.revoked ? "已吊销" : "有效"}</span><span style="color:#8492a6">${esc(t.created_at)}</span></div>`).join("")
    : `<p class="empty">尚无分发令牌（各家共用主口令中）</p>`;
  $("#dev-domains").innerHTML = `<table><thead><tr><th>域名</th><th>解析 IP</th><th>走向</th><th>源站证书到期</th><th>剩余</th></tr></thead><tbody>` +
    (dom.domains || []).map(d => `<tr><td>${esc(d.host)}</td><td>${esc((d.ips || []).join(", ") || "—")}</td><td>${d.via_cloudflare === null || d.via_cloudflare === undefined ? "—" : d.via_cloudflare ? "经 Cloudflare" : "直连源站"}</td><td>${esc(d.cert_not_after || "—")}</td><td>${d.cert_days_left === null || d.cert_days_left === undefined ? "—" : (d.cert_days_left < 30 ? `<b style="color:#b42318">${d.cert_days_left} 天</b>` : d.cert_days_left + " 天")}</td></tr>${d.error ? `<tr><td colspan="5" style="color:#b42318">${esc(d.error)}</td></tr>` : ""}`).join("") +
    `</tbody></table><p class="empty">检查于 ${esc(dom.checked_at || "")} · 证书为源站直读（SNI），与代理状态无关</p>`;
}

async function loadDevChanges() {
  const { changes } = await api("/api/changes?limit=15");
  $("#dev-changes").innerHTML = (changes || []).map(c => `<div class="change-item"><span class="t">${esc(c.ts)} · ${esc(c.actor)} · ${esc(c.source)}</span><br><span class="ttl">${esc(c.title)}</span>${c.detail ? ` <span class="d">— ${esc(c.detail)}</span>` : ""}</div>`).join("") || `<p class="empty">暂无变更</p>`;
}

// 首屏
loadHome();
