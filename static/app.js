"use strict";

const byId = (id) => document.getElementById(id);
const canvas = byId("floor-canvas");
const context = canvas.getContext("2d");
const log = byId("chat-log");
const chatHistory = byId("chat-history");
const welcome = byId("welcome");
const modal = byId("modal");
const colors = {
  free: ["#80d9b8", "#248669"], occupied: ["#b9c5da", "#78879f"],
  mine: ["#7b8bef", "#3548c4"], broken: ["#efb9b1", "#b76255"],
  unknown: ["#dce4ef", "#a9b6cc"],
};
const labels = { free: "空闲", occupied: "已预约", mine: "我的预约", broken: "座椅损坏", unknown: "待查询" };
const statusNames = { active: "使用中", upcoming: "待开始", ended: "已结束", cancelled: "已取消" };

let venue="campus";
let floor = 4;
let boot;
let layout;
let details;
let selected;
let live = false;
let highlight = new Map();
let activeList;
let refreshId = 0;
let thread = newThread();
let sending = false;
let toastTimer;
let floorArt;
let frameMode = "manual";
let zoom = 1;
let panX = 0;
let panY = 0;
let canvasWidth = 0;
let canvasHeight = 0;
let transform;
let drag = null;
const layoutCache = new Map();

function newThread() {
  return crypto.randomUUID();
}

function element(tag, classes, content) {
  const node = document.createElement(tag);
  if (classes) node.className = classes;
  if (content !== undefined) node.textContent = content;
  return node;
}

function button(text, classes, action) {
  const node = element("button", classes, text);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

async function api(path, body) {
  const response = await fetch(path, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error("本地服务返回异常，请刷新后重试。");
  }
  if (!response.ok) throw new Error(data.message || "操作暂时不可用，请重试。");
  return data;
}

function notify(text) {
  const toast = byId("toast");
  toast.textContent = text;
  toast.hidden = false;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => { toast.hidden = true; }, 4500);
}

function datePlus(day, amount) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + amount);
  return date.toISOString().slice(0, 10);
}

function makeOption(select, value, text = value) {
  const option = element("option", "", text);
  option.value = value;
  select.append(option);
}

function timeText(minutes) {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

function dateOptions(today) {
  const select = byId("day-select");
  const old = select.value;
  select.replaceChildren();
  for (const [offset, label] of [[0, "今天"], [1, "明天"]]) {
    const date = datePlus(today, offset);
    makeOption(select, date, `${label} · ${date.slice(5).replace("-", "/")}`);
  }
  if ([...select.options].some((option) => option.value === old)) select.value = old;
}

function initTime() {
  dateOptions(boot.now.slice(0, 10));
  for (let minute = 360; minute <= 1320; minute += 30) {
    const value = timeText(minute);
    if (minute < 1320) makeOption(byId("start-select"), value);
    if (minute > 360) makeOption(byId("end-select"), value);
  }
  applyWindow(boot.window);
}

function applyWindow(windowValue) {
  live = windowValue.now === true;
  byId("view-now").setAttribute("aria-pressed", String(live));
  byId("next-day").checked=Boolean(windowValue.end_date);
  if (!live) {
    if (![...byId("day-select").options].some((option) => option.value === windowValue.date)) {
      dateOptions(windowValue.date);
    }
    byId("day-select").value = windowValue.date;
    byId("start-select").value = windowValue.start;
    byId("end-select").value = windowValue.end;
  }
}

function stateLabel(status) {
  return status==="occupied" && boot.venues[venue]?.bookable===false ? "已占用" : labels[status || "unknown"];
}

function chosenWindow() {
  if (live) return { now: true };
  const date=byId("day-select").value, start=byId("start-select").value;
  if(boot.venues[venue]?.bookable===false) return {date,start};
  return {date,start,end:byId("end-select").value,...(venue==="study" && byId("next-day").checked ? {end_date:datePlus(date,1)}:{})};
}

function windowLabel(windowValue) {
  if (windowValue.now) return `此刻 ${windowValue.at || ""}`.trim();
  return `${windowValue.date}  ·  ${windowValue.start}–${windowValue.end_date?windowValue.end_date+" ":""}${windowValue.end}`;
}

function mapMessage(text) {
  const node = byId("map-message");
  node.hidden = !text;
  node.textContent = text || "";
}

function rounded(x, y, width, height, radius) {
  context.beginPath();
  context.roundRect(x, y, width, height, radius);
}

function paintSeat(seat) {
  const state = details?.seats[seat.id]?.state || "unknown";
  const [fill, stroke] = colors[state];
  const proposed = highlight.has(seat.id);
  const focused = selected === seat.id;
  context.save();
  context.translate(seat.x, seat.y);
  context.rotate(seat.angle * Math.PI / 180);
  if(venue==="study") context.scale(1.13,1.13);
  if(boot.venues[venue]?.bookable===false) context.scale(1.55,1.55);
  if (proposed || focused) {
    // Stay centred on this chair even at overview scale.
    const edge = Math.max(6, 5 / transform.scale);
    rounded(-edge, -edge, edge * 2, edge * 2, 2);
    context.strokeStyle = "white";
    context.lineWidth = 4 / transform.scale;
    context.stroke();
    context.strokeStyle = focused ? "#2337d5" : "#5965e4";
    context.lineWidth = 2.3 / transform.scale;
    context.stroke();
  }
  if(venue!=="qwc") {
    rounded(-4.9,-4.8,9.5,9.6,2.4);
    context.fillStyle=stroke;
    context.fill();
    rounded(-3.2,-4.05,7.9,8.1,1.8);
  } else rounded(-4.65, -4.65, 9.3, 9.3, 1.35);
  context.fillStyle = fill;
  context.strokeStyle = stroke;
  context.lineWidth = 1.15;
  context.fill();
  context.stroke();
  context.fillStyle = stroke;
  if (venue==="qwc") context.fillRect(-4.25, -3.4, 1.35, 6.8);
  else {
    rounded(-5.45,-4.1,1.85,8.2,0.8);
    context.fill();
    context.fillStyle="#ffffff95";
    context.fillRect(-4.94,-3.1,.65,6.2);
  }
  context.fillStyle = "#ffffff90";
  context.fillRect(-2.2, -3.95, 5.9, 1);
  if (state === "broken") {
    context.beginPath();
    context.moveTo(-2, -2);
    context.lineTo(2, 2);
    context.moveTo(2, -2);
    context.lineTo(-2, 2);
    context.stroke();
  }
  context.restore();
  if (transform.scale >= (venue==="study"?1.25:1.65) && state !== "broken") {
    context.font = "bold 4.65px system-ui, sans-serif";
    context.fillStyle = state === "mine" ? "white" : "#20354b";
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.fillText(seat.number, seat.x, seat.y, 9);
  }
}

function currentCandidates() {
  if (!layout || !highlight.size) return [];
  const seats = new Map(layout.seats.map(s => [s.id, s]));
  return [...highlight.keys()].map(id => seats.get(id)).filter(Boolean);
}

function setCandidates(seats = [], list = null) {
  activeList?.querySelectorAll(".result-seat").forEach(item => item.removeAttribute("aria-pressed"));
  activeList = list;
  highlight = new Map(seats.map((s, i) => [s.id, { ...s, rank: i + 1 }]));
  for (const tab of document.querySelectorAll("[data-floor]")) {
    const n = seats.filter(s => s.floor === Number(tab.dataset.floor)).length;
    const badge = tab.querySelector("em");
    badge.hidden = !n;
    badge.textContent = n ? n + " 席" : "";
  }
  byId("map-pins").replaceChildren();
}

function fitMap(seats) {
  if (!layout || !seats.length || !canvasWidth || !canvasHeight) return;
  const [width, height] = layout.view_size;
  const xs = seats.map(s => s.x), ys = seats.map(s => s.y);
  const left = Math.min(...xs), right = Math.max(...xs);
  const top = Math.min(...ys), bottom = Math.max(...ys);
  // Reserve room for the floor caption, callouts and zoom buttons.
  const scale = Math.min(3.2 * baseScale(), (canvasWidth - 142) / Math.max(1, right - left),
    (canvasHeight - 142) / Math.max(1, bottom - top));
  zoom = Math.max(1, scale / baseScale());
  panX = zoom === 1 ? 0 : (width - left - right) / 2 * scale - 10;
  panY = zoom === 1 ? 0 : (height - top - bottom) / 2 * scale + 12;
  frameMode = "candidates";
}

function chooseSeat(seat) {
  selected = seat?.id;
  if (seat) {
    frameMode = "seat";
    zoom = Math.max(zoom, venue==="study"?4.2:2.6);
  } else {
    frameMode = "manual";
  }
  renderSelected();
  drawMap();

}

function baseScale() {
  const [width, height] = layout.view_size;
  return Math.min((canvasWidth - 16) / width, (canvasHeight - 21) / height);
}

function leadersCross(a, b, p, q) {
  const side = (u, v, w) => (v.x - u.x) * (w.y - u.y) - (v.y - u.y) * (w.x - u.x);
  return side(a, b, p) * side(a, b, q) < 0 && side(p, q, a) * side(p, q, b) < 0;
}

function throughLabel(a, b, box) {
  const left = box.x - 2, right = box.x + box.w + 2;
  const top = box.y - 2, bottom = box.y + box.h + 2;
  const corners = [{ x: left, y: top }, { x: right, y: top }, { x: right, y: bottom }, { x: left, y: bottom }];
  return corners.some((p, i) => leadersCross(a, b, p, corners[(i + 1) % 4]));
}

// Work in CSS pixels. Try several short leader positions before expanding
// outwards, never hiding a neighbouring candidate behind a label.
function pinBox(point, points, placed, furniture) {
  const w = 84, h = 32;
  const obstacles = [
    { x: 0, y: 0, w: 118, h: 48 },
    { x: canvasWidth - 142, y: 0, w: 142, h: 48 },
    { x: canvasWidth - 51, y: canvasHeight - 110, w: 51, h: 110 },
    ...points.map(p => ({ x: p.x - 12, y: p.y - 12, w: 24, h: 24 })),
    ...placed,
  ];
  let best, lowest = Infinity;
  for (const gap of [24, 50, 80, 110]) {
    const dx = w / 2 + gap, dy = h / 2 + gap;
    for (const [ox, oy] of [[0,-dy], [dx,0], [-dx,0], [0,dy], [dx,-dy], [-dx,-dy], [dx,dy], [-dx,dy]]) {
      const x = Math.max(6, Math.min(canvasWidth - w - 6, point.x + ox - w / 2));
      const y = Math.max(6, Math.min(canvasHeight - h - 6, point.y + oy - h / 2));
      const overlaps = obstacles.filter(r => x < r.x + r.w + 5 && x + w + 5 > r.x && y < r.y + r.h + 5 && y + h + 5 > r.y);
      const cx = x + w / 2, cy = y + h / 2;
      const vx = cx - point.x, vy = cy - point.y;
      const distance = Math.hypot(vx, vy);
      const end = { x: cx, y: cy };
      const crosses = placed.some(box => leadersCross(point, end, box.start, box.end)) || points.some(p => {
        if (p === point) return false;
        const t = ((p.x - point.x) * vx + (p.y - point.y) * vy) / (distance ** 2);
        return t > 0 && t < 1 && Math.hypot(p.x - point.x - t * vx, p.y - point.y - t * vy) < 15;
      });
      const box = { x, y, w, h, start: point, end };
      const obscured = placed.some(old => throughLabel(point, end, old) || throughLabel(old.start, old.end, box));
      // Keep neighbouring chairs readable when there is open floor nearby.
      const covered = furniture.some(p => p.x > x - p.pad && p.x < x + w + p.pad &&
        p.y > y - p.pad && p.y < y + h + p.pad);
      const score = overlaps.length * 1000 + (obscured ? 400 : 0) + (crosses ? 150 : 0) + (covered ? 75 : 0) + distance;
      if (score < lowest) {
        best = box;
        lowest = score;
      }
    }
  }
  return best;
}

function paintPins() {
  const layer = byId("map-pins");
  const { x, y, scale } = transform;
  const points = currentCandidates().map(seat => ({ seat, x: seat.x * scale + x, y: seat.y * scale + y }))
    .filter(p => p.x >= 0 && p.x <= canvasWidth && p.y >= 0 && p.y <= canvasHeight);
  const placed = [];
  const visible = new Set(points.map(p => p.seat.id));
  for (const pin of [...layer.children]) if (!visible.has(pin.dataset.seat)) pin.remove();
  if (!points.length) return;
  const furniture = [...layout.seats, ...layout.desks, ...layout.markers].map(item => ({
    x: item.x * scale + x, y: item.y * scale + y,
    pad: item.id ? 6 * scale + 2 : Math.max(12, 16 * scale),
  }));
  for (const point of points) {
    const { seat } = point;
    const box = pinBox(point, points, placed, furniture);
    placed.push(box);
    const active = selected === seat.id;
    const status = details?.seats[seat.id]?.state;
    const rank = highlight.get(seat.id).rank;
    const color = active ? "#273bcc" : "#5260d4";
    const dx = box.x + box.w / 2 - point.x, dy = box.y + box.h / 2 - point.y;
    const offset = Math.max(5, 6 * scale) / Math.hypot(dx, dy);
    context.beginPath();
    context.moveTo(point.x + dx * offset, point.y + dy * offset);
    context.lineTo(box.x + box.w / 2, box.y + box.h / 2);
    context.strokeStyle = "white";
    context.lineWidth = 4;
    context.stroke();
    context.strokeStyle = color;
    context.lineWidth = 1.8;
    context.stroke();
    let pin = layer.querySelector('[data-seat="' + seat.id + '"]');
    if (!pin) {
      pin = button("", "map-pin", () => chooseSeat(seat));
      pin.dataset.seat = seat.id;
      pin.append(element("b", "rank", rank), element("span", "", seat.code || (seat.zone === "in" ? "内 " : "外 ") + seat.number));
      layer.append(pin);
    }
    pin.setAttribute("aria-pressed", String(active));
    pin.classList.toggle("unavailable", Boolean(status && status !== "free"));
    pin.title = "候选 " + rank + " · " + seat.label + " · " + stateLabel(status) + "，点击查看详情";
    pin.setAttribute("aria-label", pin.title);
    pin.style.transform = "translate(" + box.x + "px," + box.y + "px)";
  }
}

function drawMap() {
  if (!canvasWidth || !canvasHeight) return;
  const pixelRatio = window.devicePixelRatio || 1;
  context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  context.clearRect(0, 0, canvasWidth, canvasHeight);
  if (!layout) {
    byId("map-pins").replaceChildren();
    return;
  }
  canvas.style.touchAction = zoom > 1 ? "none" : "pan-y";
  const [width, height] = layout.view_size;
  const scale = baseScale() * zoom;
  // The detail panel changes the canvas height. Anchor to the current
  // viewport, including after ResizeObserver measures the new size.
  if (frameMode === "seat") {
    const anchor = layout.seats.find(s => s.id === selected);
    if (anchor) {
      panX = (width / 2 - anchor.x) * scale;
      panY = (height / 2 - anchor.y) * scale;
    }
  }
  const x = (canvasWidth - width * scale) / 2 + panX;
  const y = (canvasHeight - height * scale) / 2 + panY;
  transform = { x, y, scale };
  context.save();
  context.translate(x, y);
  context.scale(scale, scale);
  context.imageSmoothingQuality = "medium";
  context.drawImage(floorArt, 0, 0, width, height);
  if(venue==="qwc") paintFloorSigns(context, layout, scale);
  for (const seat of layout.seats) {
    if (!highlight.has(seat.id) && selected !== seat.id) paintSeat(seat);
  }
  for (const seat of layout.seats) {
    if (highlight.has(seat.id) || selected === seat.id) paintSeat(seat);
  }
  context.restore();
  paintPins();
}

function resizeCanvas() {
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvasWidth = rect.width;
  canvasHeight = rect.height;
  canvas.width = Math.round(rect.width * ratio);
  canvas.height = Math.round(rect.height * ratio);
  if (frameMode === "candidates") fitMap(currentCandidates());
  drawMap();
}

function resetZoom() {
  frameMode = "manual";
  zoom = 1;
  panX = panY = 0;
  drawMap();
}

function zoomMap(multiplier, px = canvasWidth / 2, py = canvasHeight / 2) {
  frameMode = "manual";
  const next = Math.min(5, Math.max(1, zoom * multiplier));
  if (next === 1) return resetZoom();
  const ratio = next / zoom;
  panX = (panX + canvasWidth / 2 - px) * ratio - canvasWidth / 2 + px;
  panY = (panY + canvasHeight / 2 - py) * ratio - canvasHeight / 2 + py;
  zoom = next;
  drawMap();
}

function selectAt(px, py) {
  if (!layout || !transform) return;
  const { x, y, scale } = transform;
  let closest, available = Math.max(8, 6 * scale);
  for (const entry of layout.seats) {
    const distance = Math.hypot(entry.x * scale + x - px, entry.y * scale + y - py);
    if (distance < available) {
      available = distance;
      closest = entry;
    }
  }
  chooseSeat(closest);
}

function renderSelected() {
  activeList?.querySelectorAll(".result-seat").forEach(item => {
    item.setAttribute("aria-pressed", String(item.dataset.seat === selected));
  });
  const popover = byId("seat-popover");
  popover.replaceChildren();
  const entry = layout?.seats.find((seat) => seat.id === selected);
  popover.hidden = !entry;
  if (!entry || !boot) return;
  const state = details?.seats[entry.id];
  const head = element("div", "seat-head");
  const candidate = highlight.get(entry.id);
  if (candidate) head.append(element("b", "rank", candidate.rank));
  head.append(element("h3", "", entry.label));
  head.append(element("span", "seat-tag", stateLabel(state?.state)));
  const close = button("×", "icon-button", () => chooseSeat(null));
  close.setAttribute("aria-label", "关闭座位详情");
  const info = element("div", "seat-info");
  const win=details?.window || chosenWindow();
  const type = [boot.types[entry.type], entry.row_label, !boot.venues[venue].bookable && !win.now ?
    win.date+" · "+win.start+" 到店":windowLabel(win)];
  info.append(head, element("p", "seat-type", type.filter(Boolean).join(" · ")));
  const distance = Object.entries(entry.band).map(([name, band]) => `${boot.facilities[name]} ${boot.distance_bands[band]}`);
  const description = element("p", "seat-description",
    [state ? (boot.venues[venue].bookable?"高峰邻座 ":"预计到店时邻座 ")+state.density+" 人":"",...distance].filter(Boolean).join(" · "));
  info.append(description);
  popover.append(info, close);
  if (state?.state === "free" && details.bookable) {
    popover.append(button("预约该座位", "button primary", () => manualAction("book", entry.id)));
  } else if (state?.state === "mine") {
    popover.append(button("查看我的预约", "button", showBookings));
  } else if (state?.state === "free" && boot.venues[venue].bookable) {
    popover.append(button("选择预约时段", "button", () => {
      byId("day-select").focus();
      notify("请选择尚未开始的日期和起止时间，再确认该座位。");
    }));
  }
}

function renderMapStatus() {
  const counts = details?.counts;
  byId("free-count").textContent = counts?.free ?? "—";
  byId("occupied-count").textContent = counts?.occupied ?? "—";
  byId("broken-count").textContent = counts?.broken ?? "—";
  byId("mine-count").textContent = counts?.mine ?? "—";
  byId("updated-at").textContent = details ? `更新于 ${details.as_of.slice(11, 19)}` : "";
  renderSelected();
  drawMap();
}

async function refreshMap(clear = false) {
  if (!boot || !layout) return;
  const id = ++refreshId;
  if (clear) {
    details = null;
    renderMapStatus();
  }
  mapMessage("");
  try {
    const result = await api("/api/state", { venue,floor, window: chosenWindow() });
    if (id !== refreshId) return;
    details = result;
    renderMapStatus();
  } catch (error) {
    if (id !== refreshId) return;
    details = null;
    mapMessage(error.message);
    renderMapStatus();
  }
}

async function changeFloor(next) {
  floor = next;
  const requestId = ++refreshId;
  layout = details = selected = null;
  resetZoom();
  renderMapStatus();
  document.querySelectorAll("[data-floor]").forEach((tab) =>
    tab.setAttribute("aria-pressed", String(Number(tab.dataset.floor) === floor)));
  byId("floor-caption").textContent = venue==="qwc"?`${floor}F`:shortName(venue);
  byId("floor-description").textContent = venue!=="qwc"?"座位图":floor === 4 ? "四楼平面图" : "五楼平面图";
  byId("seat-search-input").value = "";
  try {
    const plan = await loadPlan(venue,next);
    if(requestId!==refreshId) return;
    layout=plan;
    byId("quiet-legend").hidden = !layout.facility_areas?.some(a=>a.kind==="quiet");
    byId("reception-legend").hidden = !layout.reception;
    floorArt = artFor(layout);
    fitMap(currentCandidates());
    const options = byId("seat-options");
    options.replaceChildren();
    for (const seat of layout.seats) {
      const option = element("option");
      option.value = seat.code || `${seat.zone === "in" ? "内圈" : "外圈"} ${seat.number}`;
      options.append(option);
    }
    drawMap();
    await refreshMap(true);
  } catch (error) {
    if (requestId===refreshId) mapMessage(error.message);
  }
}

async function focusSeat(seat, windowValue, explicit = true) {
  const id=seat.venue||"qwc";
  if (id!==venue || seat.floor!==floor || !layout) await enterPlace(id,windowValue,seat.floor,false);
  else if(windowValue) {applyWindow(windowValue); await refreshMap(true);}
  if(layout?.floor===seat.floor && venue===id) {
    if (explicit) return chooseSeat(layout.seats.find(s => s.id === seat.id));
    selected = seat.id;
    fitMap(currentCandidates());
    renderSelected();
    drawMap();
  }
}

function showModal(title, content) {
  byId("modal-title").textContent = title;
  byId("modal-body").replaceChildren(content);
  if (!modal.open) modal.showModal();
}

function updateModelStatus(configured) {
  if (boot) boot.model_ready = configured;
  const badge = byId("model-badge");
  badge.classList.toggle("ready", configured);
  badge.title = configured ? "模型已配置" : "模型待配置";
  byId("service-note").hidden = configured;
}

async function showModelSettings() {
  showModal("模型设置", element("p", "", "正在读取模型设置…"));
  try {
    const config = await api("/api/model-settings");
    if (!modal.open || byId("modal-title").textContent !== "模型设置") return;
    showModal("模型设置", byId("model-settings-template").content.cloneNode(true));
    const form = byId("model-form");
    const url = byId("provider-url");
    const model = byId("provider-model");
    const key = byId("provider-key");
    const note = byId("provider-key-note");
    const result = byId("settings-result");
    const save = byId("save-model");
    const test = byId("test-model");
    url.value = config.base_url;
    model.value = config.model;

    function showKeyState(data) {
      key.required = !data.has_key;
      key.placeholder = data.has_key ? "已配置，留空保留当前密钥" : "输入服务商提供的 API 密钥";
      if (data.source === "key_unavailable") note.textContent = "请重新输入 API 密钥。";
      else if (data.persistent_keys) note.textContent = "网页保存的密钥由当前 Windows 用户加密保管。";
      else note.textContent = "当前系统的网页设置在应用运行期间有效。";
    }

    function showResult(message, tone = "") {
      result.hidden = false;
      result.textContent = message;
      result.className = `settings-result ${tone}`;
    }

    async function applySettings(probe) {
      if (!form.reportValidity() || save.disabled) return;
      const request = { base_url: url.value.trim(), model: model.value.trim(), api_key: key.value.trim() };
      save.disabled = test.disabled = true;
      const fields = form.querySelector("fieldset");
      fields.disabled = true;
      showResult(probe ? "正在测试连接和工具调用…" : "正在保存设置…");
      try {
        const response = await api(probe ? "/api/model-settings/test" : "/api/model-settings", request);
        if (probe) showResult(response.message, "success");
        else {
          key.value = "";
          showKeyState(response);
          updateModelStatus(response.configured);
          showResult("设置已保存，下一条聊天消息将使用这个模型。", "success");
        }
      } catch (error) {
        showResult(error.message, "error");
      } finally {
        fields.disabled = save.disabled = test.disabled = false;
      }
    }

    showKeyState(config);
    if (!config.configured) model.focus();
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      applySettings(false);
    });
    test.addEventListener("click", () => applySettings(true));
  } catch (error) {
    if (modal.open && byId("modal-title").textContent === "模型设置") {
      byId("modal-body").textContent = error.message;
    }
  }
}

async function refreshBookings() {
  const data = await api("/api/reservations");
  const count = data.reservations.filter((item) => ["upcoming", "active"].includes(item.status)).length;
  byId("booking-count").hidden = !count;
  byId("booking-count").textContent = count;
  return data.reservations;
}

async function showBookings() {
  showModal("我的预约", element("p", "", "正在读取模拟预约…"));
  try {
    const entries = await refreshBookings();
    if (!modal.open || byId("modal-title").textContent !== "我的预约") return;
    const list = element("div");
    if (!entries.length) list.append(element("p", "", "目前还没有预约。可在地图选择空闲座位，或请助手推荐。"));
    for (const item of entries) {
      const row = element("div", "reservation-item");
      row.append(element("h3", "", (item.venue==="qwc"?"钱伟长馆 · ":"")+item.label));
      row.append(element("p", "", `${windowLabel(item.window)} · ${statusNames[item.status]}`));
      if (["upcoming", "active"].includes(item.status)) {
        row.append(button("取消预约", "button", () => manualAction("cancel", item.id)));
      }
      list.append(row);
    }
    showModal("我的预约", list);
  } catch (error) {
    if (modal.open) byId("modal-body").textContent = error.message;
  }
}

function confirmationCard(card, inModal = false) {
  const cardElement = element("div", "action-card");
  cardElement.dataset.confirmation = card.token;
  const action = card.action === "book" ? "预约" : "取消";
  cardElement.append(element("strong", "", `确认${action} · ${card.label}`));
  cardElement.append(element("p", "", windowLabel(card.window)));
  const resultLine = element("span", "action-result");
  const confirmButton = button(`确认${action}`, "button primary", async () => {
    confirmButton.disabled = true;
    try {
      const result = await api("/api/confirm", { token: card.token, thread });
      resultLine.textContent = result.message;
      confirmButton.textContent = result.ok ? "已确认" : "请重新操作";
      notify(result.message);
      if (!inModal) {
        const detail = traceDetail("点击确认" + action, [{
          tool: "manage_reservations", arguments: { action: `confirm_${card.action}`, seat_id: card.seat_id }, result,
        }], result.message, "确认记录");
        cardElement.after(detail);
      }
      if (inModal && result.ok) modal.close();
      if (card.action === "book" && result.ok && highlight.has(card.seat_id)) {
        setCandidates();
        selected = card.seat_id;
      }
      await Promise.allSettled([refreshMap(), refreshBookings()]);
    } catch (error) {
      resultLine.textContent = error.message;
      confirmButton.disabled = false;
    }
  });
  cardElement.append(confirmButton, resultLine);
  return cardElement;
}

async function manualAction(action, key, w=chosenWindow()) {
  const input = action === "book"
    ? { action, seat_id: key, window:w }
    : { action, reservation_id: key };
  try {
    const data = await api("/api/appointment", input);
    showModal(action === "book" ? "模拟预约" : "取消模拟预约", confirmationCard(data.confirmation, true));
  } catch (error) {
    notify(error.message);
    await refreshMap();
  }
}

function updatePreferences(preferences) {
  boot.preferences = preferences;
  byId("memory-status").textContent = preferences.length ? `已记住 ${preferences.length} 条偏好` : "可记住你的选座偏好";
}

function saveButton(action, text = "保存本次偏好") {
  const node = button(text, "button preference-save", async () => {
    node.disabled = true;
    try {
      const data = await api("/api/preferences", { thread, action });
      updatePreferences(data.preferences);
      node.textContent = "已保存";
      notify("已保存长期偏好，新对话会自动读取。");
    } catch (error) {
      notify(error.message);
      node.disabled = false;
    }
  });
  return node;
}

function traceDetail(question, trace, answer, title = "工具调用记录") {
  const detailsElement = element("details", "trace");
  detailsElement.append(element("summary", "", title));
  const body = element("div", "trace-body");
  body.append(element("strong", "", "用户提问"), element("pre", "", question));
  for (const { tool, arguments: args, result } of trace) {
    body.append(element("strong", "", `工具 · ${tool}`), element("pre", "", JSON.stringify(args, null, 2)));
    body.append(element("strong", "", "工具返回"), element("pre", "", JSON.stringify(result, null, 2)));
  }
  body.append(element("strong", "", "中文回答"), element("pre", "", answer));
  detailsElement.append(body);
  return detailsElement;
}

function appendAnswerInline(node, text) {
  const formatting = /\*\*\*([^*\n]+)\*\*\*|\*\*([^*\n]+)\*\*|__([^_\n]+)__|\*([^*\n]+)\*|`([^`\n]+)`/g;
  let end = 0;
  for (const match of text.matchAll(formatting)) {
    const [token, both, bold, alternateBold, italic, code] = match;
    node.append(text.slice(end, match.index));
    if (both) {
      const strong = element("strong");
      strong.append(element("em", "", both));
      node.append(strong);
    } else if (bold || alternateBold) {
      node.append(element("strong", "", bold || alternateBold));
    } else {
      node.append(element(italic ? "em" : "code", "", italic || code));
    }
    end = match.index + token.length;
  }
  node.append(text.slice(end));
}

function answerContent(text) {
  const answer = element("div", "answer");
  let list = null;
  let paragraph = null;
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) {
      list = paragraph = null;
      continue;
    }
    const item = line.match(/^\s*(?:([-+*•])\s+|\d+(?:[.)]\s+|、\s*))(\S.*)$/);
    if (item) {
      paragraph = null;
      const tag = item[1] ? "UL" : "OL";
      if (list?.tagName !== tag) {
        list = element(tag.toLowerCase());
        answer.append(list);
      }
      const entry = element("li");
      appendAnswerInline(entry, item[2]);
      list.append(entry);
      continue;
    }
    list = null;
    const heading = line.match(/^\s*#{1,6}\s+(.+)$/);
    if (heading) {
      paragraph = null;
      const title = element("h3");
      appendAnswerInline(title, heading[1]);
      answer.append(title);
      continue;
    }
    if (!paragraph) {
      paragraph = element("p");
      answer.append(paragraph);
    } else {
      paragraph.append(element("br"));
    }
    appendAnswerInline(paragraph, line.trim());
  }
  return answer;
}

function renderAnswer(result, original, pendingMessage) {
  if (result.confirmed_token) {
    const confirmed = [...log.querySelectorAll("[data-confirmation]")].find(
      (card) => card.dataset.confirmation === result.confirmed_token);
    if (confirmed) {
      const control = confirmed.querySelector("button");
      control.disabled = true;
      control.textContent = result.trace[0].result.ok ? "已确认" : "请重新操作";
    }
  }
  const block = element("div", `message assistant${result.error ? " error" : ""}`);
  const answer=result.itinerary?.warnings?.length ?
    result.answer.replace(result.itinerary.warnings.join(" "),"").trim():result.answer;
  block.append(answerContent(answer));
  if(result.itinerary) tripCards(block,result);
  else if (result.highlights?.length) {
    const seats = element("div", "result-list");
    for (const [index, seat] of result.highlights.entries()) {
      const item = button("", "result-seat", () => {
        locate(result.highlights,result.window,seat,seats);
      });
      item.append(element("b", "rank", index + 1));
      item.dataset.seat = seat.id;
      item.title = "在地图查看 " + seat.label;
      const description = [seat.type, seat.row_label, seat.reasons.join(" · ")].filter(Boolean).join(" · ");
      item.append(element("strong", "", seat.label), element("span", "", description));
      thumbnail(item,seat).catch(()=>{});
      seats.append(item);
    }
    block.append(seats);
  }
  if(!result.itinerary) for(const card of result.confirmations || (result.confirmation?[result.confirmation]:[])) block.append(confirmationCard(card));
  if (result.memory_confirmation?.length) {
    const card = element("div", "action-card");
    card.append(element("strong", "", "保存长期偏好"));
    card.append(element("p", "", result.memory_confirmation.map((c) => c.text).join("、")));
    card.append(saveButton("confirm", "确认保存"));
    block.append(card);
  }
  if (result.trace?.length) block.append(traceDetail(original, result.trace, result.answer));
  const actions = element("div", "minor-actions");
  if (result.can_save) actions.append(saveButton("last"));
  if (result.error) actions.append(button("重试", "button", () => send(original)),button("手动查座","button",()=>showCampus()));
  if (actions.childElementCount) block.append(actions);
  const followLatest = log.scrollHeight - log.clientHeight - log.scrollTop < 24;
  if (pendingMessage.isConnected) pendingMessage.replaceWith(block);
  else chatHistory.append(block);
  if (followLatest) log.scrollTop = log.scrollHeight;
  return block;
}

async function send(value) {
  const userText = value.trim();
  if (!userText || sending || !boot) return;
  sending = true;
  const activeThread = thread;
  byId("send-chat").disabled = true;
  byId("chat-input").value = "";
  welcome.hidden = true;
  for (const oldButton of log.querySelectorAll(".preference-save,.station-retry")) oldButton.disabled = true;
  chatHistory.append(element("div", "message user", userText));
  const busy = element("div", "message assistant");
  busy.append(element("div", "answer", "正在处理…"));
  chatHistory.append(busy);
  log.scrollTop = log.scrollHeight;
  try {
    const result = await api("/api/chat", { text: userText, thread: activeThread, view: venue==="campus"?null:{ venue,floor, window: chosenWindow() } });
    if (thread !== activeThread) return;
    const reply = renderAnswer(result, userText, busy);
    if (result.clarification) {
      if (highlight.size || venue === "campus") showCampus(null);
    } else if(result.itinerary) {
      if(result.itinerary.stops.length===1 && result.itinerary.stops[0].seats.length){
        trip=result.itinerary;
        const stop=trip.stops[0];
        await locate(stop.seats,mapWindow(stop),stop.seats[0]);
      } else showCampus(result.itinerary);
      log.scrollTop+=reply.getBoundingClientRect().top-log.getBoundingClientRect().top-10;
    } else if (result.highlights?.length) {
      setCandidates(result.highlights, reply.querySelector(".result-list"));
      if (result.tied) {
        selected = null;
        if (result.window) applyWindow(result.window);
        const preferredFloor = result.highlights[0].floor;
        if(venue!=="qwc"||preferredFloor!==floor) await enterPlace("qwc",result.window,preferredFloor,false);
        else { fitMap(currentCandidates()); await refreshMap(true); }
      } else {
        await locate(result.highlights,result.window,result.highlights[0],reply.querySelector(".result-list"));
      }
    } else if (result.window && !result.error) {
      applyWindow(result.window);
      setCandidates();
      selected = null;
      resetZoom();
      const queryCall = result.trace?.findLast((call) => call.tool === "query_seats" && call.result.ok);
      const target = queryCall?.result.floor;
      if(queryCall) await enterPlace(queryCall.result.venue,result.window,target);
      else await refreshMap(true);
    }
    if (result.confirmed_token && result.trace[0].result.ok && result.trace[0].arguments.action === "confirm_book") {
      const booked = result.trace[0].arguments.seat_id;
      if (highlight.has(booked)) {
        setCandidates();
        selected = booked;
      }
    }
    if (result.refresh) {
      const fresh = await api("/api/bootstrap");
      updatePreferences(fresh.preferences);
      await Promise.allSettled([refreshBookings(), refreshMap()]);
    }
  } catch (error) {
    if (thread !== activeThread) return;
    renderAnswer({ answer: error.message, error: true }, userText, busy);
  } finally {
    if (thread === activeThread) {
      sending = false;
      byId("send-chat").disabled = false;
    }
  }
}

byId("time-form").addEventListener("submit", (event) => event.preventDefault());
byId("time-form").addEventListener("change", (event) => {
  live = false;
  byId("view-now").setAttribute("aria-pressed", "false");
  const start = byId("start-select");
  const end = byId("end-select");
  if(venue==="study" && event.target===start && start.value>=end.value && !byId("next-day").checked) {
    end.value=timeText(Number(start.value.slice(0,2))*60+Number(start.value.slice(3))+30);
  } else if (venue==="qwc" && start.value >= end.value && event.target === start) {
    end.value = end.options[start.selectedIndex].value;
  }
  setCandidates();
  refreshMap(true);
});
byId("view-now").addEventListener("click", () => {
  live = !live;
  byId("view-now").setAttribute("aria-pressed", String(live));
  setCandidates();
  refreshMap(true);
});
for (const tab of document.querySelectorAll("[data-floor]")) {
  tab.addEventListener("click", () => { if (Number(tab.dataset.floor) !== floor || !layout) changeFloor(Number(tab.dataset.floor)); });
}
byId("seat-search").addEventListener("submit", (event) => {
  event.preventDefault();
  const value = byId("seat-search-input").value.trim();
  const number = value.match(/(?:^|\D)(\d{1,3})(?:号)?$/)?.[1]?.padStart(3, "0");
  const zone = value.includes("内") ? "in" : value.includes("外") ? "out" : null;
  const options = layout?.seats.filter(seat=>seat.id===value || (seat.code ?
    seat.code===value.toUpperCase() || (seat.number===number && !/[a-z]/i.test(value)) :
    seat.number===number && (!zone || seat.zone===zone))) || [];
  if (options.length === 1) focusSeat(options[0]);
  else if (options.length > 1) notify("多个区域使用这个编号，请加上区域。");
  else notify("该楼层找不到这个座号。");
});
byId("seat-search-input").addEventListener("change", () => {
  if (/^(?:[ABCLSYM]|(?:内圈|外圈) )\d{3}$/i.test(byId("seat-search-input").value)) byId("seat-search").requestSubmit();
});
byId("zoom-plus").addEventListener("click", () => zoomMap(1.34));
byId("zoom-minus").addEventListener("click", () => zoomMap(1 / 1.34));
byId("zoom-reset").addEventListener("click", resetZoom);
byId("refresh-map").addEventListener("click", () => refreshMap());
canvas.addEventListener("pointerdown", (event) => {
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY, panX, panY, moved: false };
  canvas.setPointerCapture(event.pointerId);
});
canvas.addEventListener("pointermove", (event) => {
  if (!drag || drag.id !== event.pointerId) return;
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (Math.hypot(dx, dy) > 5) drag.moved = true;
  if (!drag.moved || zoom === 1) return;
  frameMode = "manual";
  panX = Math.max(-canvasWidth * zoom / 2, Math.min(canvasWidth * zoom / 2, drag.panX + dx));
  panY = Math.max(-canvasHeight * zoom / 2, Math.min(canvasHeight * zoom / 2, drag.panY + dy));
  canvas.classList.add("dragging");
  drawMap();
});
canvas.addEventListener("pointerup", (event) => {
  if (drag && !drag.moved) {
    const rect = canvas.getBoundingClientRect();
    selectAt(event.clientX - rect.x, event.clientY - rect.y);
  }
  drag = null;
  canvas.classList.remove("dragging");
});
canvas.addEventListener("pointercancel", () => { drag = null; canvas.classList.remove("dragging"); });
canvas.addEventListener("wheel", (event) => {
  if (!event.ctrlKey) return;
  event.preventDefault();
  const rect = canvas.getBoundingClientRect();
  zoomMap(event.deltaY < 0 ? 1.15 : 1 / 1.15, event.clientX - rect.x, event.clientY - rect.y);
}, { passive: false });
byId("open-bookings").addEventListener("click", showBookings);
byId("model-badge").addEventListener("click", showModelSettings);
byId("configure-model").addEventListener("click", showModelSettings);
byId("view-preferences").addEventListener("click", showPreferences);
byId("modal-close").addEventListener("click", () => modal.close());
modal.addEventListener("click", (event) => { if (event.target === modal) modal.close(); });
byId("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  send(byId("chat-input").value);
});
byId("chat-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    byId("chat-form").requestSubmit();
  }
});
byId("prompt-list").addEventListener("click", (event) => {
  const choice = event.target.closest("[data-prompt]");
  if (choice) send(choice.dataset.prompt);
});
byId("new-chat").addEventListener("click", () => {
  thread = newThread();
  activeTripView=null;
  trip=null; if(venue==="campus") showCampus(null);
  chatHistory.replaceChildren(welcome);
  welcome.hidden = false;
  sending = false;
  byId("send-chat").disabled = false;
  byId("chat-input").value = "";
  setCandidates();
  selected = null;
  renderSelected();
  resetZoom();
});

new ResizeObserver(resizeCanvas).observe(canvas);

async function initialize() {
  try {
    boot = await api("/api/bootstrap");
    updateModelStatus(boot.model_ready);
    initTime();
    updatePreferences(boot.preferences);
    document.querySelectorAll("[data-venue]").forEach(b=>b.onclick=()=>enterPlace(b.dataset.venue));
    byId("walk-speed").onclick=editWalkingSpeed;
    byId("walk-speed").disabled=false;
    showCampus();
    await Promise.allSettled([refreshBookings()]);
    window.setInterval(() => { if (document.visibilityState === "visible") refreshMap(); }, 30_000);
  } catch (error) {
    byId("model-badge").title = "本地服务连接失败";
    mapMessage(error.message);
  }
}

initialize();

function showPreferences() {
  if (!boot) return;
  const draft = boot.preferences.map(({feature, operator, value, required}) =>
    ({feature, operator, value, required}));
  const labels = {
    floor:"钱伟长馆楼层", type:"钱伟长馆座型", row_side:"多排桌位置", zone:"图书楼区域",
    density:"周边", left:"左侧", right:"右侧", across:"对面", ...boot.facilities
  };
  const choices = {
    floor:{"4":"四楼","5":"五楼"}, zone:{A:"A 区",B:"B 区",C:"C 区"},
    type:Object.fromEntries(Object.entries(boot.types).filter(([id])=>/^[45]-/.test(id))),
    row_side:{inner:"靠内圈",outer:"靠外圈"}
  };
  const root = element("div","preference-editor");
  const rows = element("div","pref-rows");
  const error = element("p","pref-error");
  error.setAttribute("role","alert");
  const add = button("＋ 添加偏好","button",()=>{
    const feature=Object.keys(labels).find(key=>!draft.some(c=>c.feature===key));
    if (!feature) return;
    draft.push({feature,required:false});
    render();
    rows.lastElementChild.querySelector("select").focus();
  });
  const save = button("保存修改","button primary",async()=>{
    save.disabled=true;
    try {
      const result=await api("/api/preferences",{thread,action:"edit",criteria:draft});
      updatePreferences(result.preferences);
      for(const old of log.querySelectorAll(".preference-save")) old.disabled=true;
      if (root.isConnected) modal.close();
      notify(result.preferences.length?"偏好已保存，下次推荐生效。":"已清空选座偏好。");
    } catch(e) { error.textContent=e.message; }
    finally {save.disabled=false;}
  });
  const footer=element("div","pref-footer");
  footer.append(add,button("取消","button",()=>modal.close()),save);
  root.append(element("p","", "按从上到下的顺序优先匹配。勾选「必须」后，只推荐符合该项的座位。"),rows,error,footer);
  function render() {
    rows.replaceChildren();
    error.textContent="";
    save.textContent=draft.length?"保存修改":"保存并清空";
    add.disabled=draft.length>=Object.keys(labels).length;
    if(!draft.length) rows.append(element("p","pref-empty","暂无偏好，可添加楼层、区域、邻座或设施要求。"));
    draft.forEach((c,i)=>{
      const row=element("div","pref-row");
      const fields=element("div","pref-fields");
      const controls=element("div","pref-controls");
      function select(name,options,value,change) {
        const input=element("select");
        input.setAttribute("aria-label","第 "+(i+1)+" 项"+name);
        for(const [k,v] of Object.entries(options)) makeOption(input,k,v);
        input.value=value;
        input.onchange=()=>change(input.value);
        fields.append(input);
      }
      const features=Object.fromEntries(Object.entries(labels).filter(([k])=>
        k===c.feature || !draft.some(other=>other.feature===k)));
      select("条件",features,c.feature,key=>{
        draft[i]={feature:key,required:c.required};render();
      });
      const values=choices[c.feature];
      const ops=values?{is:"选择",is_not:"避开"}:
        boot.facilities[c.feature]?{near:"靠近",far:"远离"}:{low:"人少",empty:"无人"};
      c.operator ??= c.required && ops.empty?"empty":Object.keys(ops)[0];
      c.value ??= values?Object.keys(values)[0]:null;
      select("方式",ops,c.operator,key=>{
        c.operator=key;if(key==="low") c.required=false;render();
      });
      if(values) select("取值",values,c.value,v=>{c.value=v;});
      const must=element("label");
      const check=element("input");
      check.type="checkbox"; check.checked=c.required;
      check.onchange=()=>{
        c.required=check.checked;
        if(c.required && c.operator==="low") {c.operator="empty";render();}
      };
      must.append(check," 必须");
      function move(delta) {
        const other=i+delta;
        [draft[i],draft[other]]=[draft[other],draft[i]];
        render();
      }
      const up=button("上移","",()=>move(-1)),down=button("下移","",()=>move(1));
      up.disabled=i===0;down.disabled=i===draft.length-1;
      controls.append(must,up,down,button("移除","",()=>{draft.splice(i,1);render();}));
      row.append(fields,controls);
      rows.append(row);
    });
  }
  render();
  showModal("编辑选座偏好",root);
}
