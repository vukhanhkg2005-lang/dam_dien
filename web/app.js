"use strict";

const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const format = value => Number.isFinite(value) ? number.format(value) : "—";
const storedTripKey = "dam-dien.trip";
const drivingModeKey = "dam-dien.driving-mode";
let corridor = null;
let trip = null;
let busy = false;
let focused = false;
let polling = false;
let disconnected = false;
let nodes = new Map();
let regions = [], vehicles = [], places = null;
let previewVersion = 0, previewTimer, displayedRoute = "";
let chargePreviewVersion = 0, chargePreviewTimer, chargeEstimate = null;
let chatDraft = null;
let modelEnabled = true;
let previewReady = false;
for (let temp = 5; temp <= 32; temp++) {
  byId("outside-temp").add(new Option(temp + " °C", String(temp), temp === 25, temp === 25));
}

function configuration() {
  const config = {origin: byId("origin").value, destination: byId("destination").value,
    vehicle_id: vehicleGarage.selected(), soc: Number(byId("soc").value),
    weather: document.querySelector('input[name="weather"]:checked').value};
  if (modelEnabled) {
    config.highway_kmh = Number(byId("speed").value);
    config.ambient_c = Number(byId("outside-temp").value);
  }
  return config;
}

function syncSpeed() {
  const slider = byId("speed");
  slider.max = vehicleGarage.selected() === "vf3" ? "100" : "120";
  slider.value = String(Math.min(Number(slider.value), Number(slider.max)));
  byId("speed-limit").textContent = slider.max;
  byId("speed-label").value = slider.value + " km/h";
  slider.setAttribute("aria-valuetext", byId("speed-label").value);
}

function renderForecast(next) {
  const item = next.highway;
  byId("motorway").hidden = !item;
  const warning = byId("ml-warning");
  warning.hidden = !!item;
  if (!item) {
    warning.textContent = next.highway_km > 0 ? "Chưa có mô hình hợp lệ. Đang dùng mức tiêu hao gốc." :
      "Tuyến đã chọn không có đoạn cao tốc trong dữ liệu bản đồ.";
    return;
  }
  byId("motorway-km").textContent = format(item.km) + " km";
  byId("express-energy").textContent = "≈ " + format(item.kwh) + " kWh";
  byId("express-battery").textContent = format(item.battery_pct) + "% dung lượng pin";
  byId("express-rate").textContent = format(item.rate) + " kWh/100 km · Chưa tính dốc";
  const delta = item.delta_kwh;
  const comparison = delta ? (delta > 0 ? "Tốn thêm " : "Giảm ") + format(Math.abs(delta)) +
    " kWh so với 100 km/h ở 25 °C." : "Mức tham chiếu ở 100 km/h, 25 °C.";
  const margin = item.budget_rate > item.rate ?
    " Lập lịch vẫn tính " + format(item.budget_rate) + " kWh/100 km để dự phòng." : "";
  byId("express-delta").textContent = comparison + margin;
  byId("forecast").hidden = false;
}

function setEndpoints() {
  const region = regions.find(r => r.id === byId("region").value);
  for (const id of ["origin", "destination"]) {
    byId(id).replaceChildren(...region.nodes.map(n => new Option(n.name, n.id)));
  }
  byId("destination").value = region.nodes.at(-1).id;
  distinctDestination();
}

function distinctDestination() {
  const select = byId("destination");
  for (const option of select.options) option.disabled = option.value === byId("origin").value;
  if (select.selectedOptions[0]?.disabled) select.value = Array.from(select.options).find(o => !o.disabled).value;
}

function planForPreview() {
  if (!trip || (trip.origin || "start") !== byId("origin").value ||
      (trip.destination || "end") !== byId("destination").value ||
      (trip.vehicle_id || "reference") !== vehicleGarage.selected()) return null;
  const form = configuration();
  if (trip.weather !== form.weather || (trip.initial_soc ?? trip.soc) !== form.soc) return null;
  if (corridor?.highway && ((trip.highway?.speed ?? 100) !== form.highway_kmh ||
    (trip.highway?.temp_c ?? 25) !== form.ambient_c)) return null;
  return activePlan();
}

async function updatePreview() {
  const sequence = ++previewVersion;
  syncSpeed();
  const form = configuration();
  let next;
  try {
    next = await request("/api/preview", form);
  } catch (error) {
    if (sequence !== previewVersion) return;
    if (error.status !== 503 || !modelEnabled) throw error;
    modelEnabled = false;
    next = await request("/api/preview", configuration());
  }
  if (sequence !== previewVersion) return;
  const key = form.origin + "/" + form.destination;
  corridor = next;
  previewReady = true;
  renderForecast(next);
  byId("route-heading").textContent = next.title;
  byId("distance").textContent = format(next.distance_km) + " km";
  byId("expressway").textContent = format(next.highway_km) + " km";
  byId("range-estimate").textContent = format(next.range_km) + " km";
  byId("range-basis").textContent = format(next.available_kwh) + " kWh dùng được tới ngưỡng dự phòng · " +
    format(next.rate) + " kWh/100 km theo tuyến và thời tiết đã chọn.";
  if (key !== displayedRoute) {
    displayedRoute = key;
    stationExplorer.init(next, places);
  }
  stationExplorer.setPlan(planForPreview());
  controls();
}

function schedulePreview() {
  ++previewVersion;
  syncSpeed();
  previewReady = false;
  controls();
  byId("forecast").hidden = true;
  clearTimeout(previewTimer);
  byId("range-estimate").textContent = "…";
  byId("range-basis").textContent = "";
  previewTimer = setTimeout(() => updatePreview().catch(() => notify("Chưa tải được ước tính. Hãy thử lại.")), 100);
}

byId("region").addEventListener("change", () => { setEndpoints(); schedulePreview(); });
byId("origin").addEventListener("change", () => { distinctDestination(); schedulePreview(); });
byId("destination").addEventListener("change", schedulePreview);
byId("vehicle-garage").addEventListener("vehiclechange", schedulePreview);
byId("soc").addEventListener("input", schedulePreview);
byId("speed").addEventListener("input", schedulePreview);
byId("outside-temp").addEventListener("change", schedulePreview);
for (const radio of document.querySelectorAll('input[name="weather"]')) radio.addEventListener("change", schedulePreview);

function remember(id) {
  try {
    if (id) sessionStorage.setItem(storedTripKey, id);
    else sessionStorage.removeItem(storedTripKey);
  } catch { /* The current tab also keeps the trip in memory. */ }
}

function remembered() {
  try { return sessionStorage.getItem(storedTripKey); }
  catch { return null; }
}

function tripPath(id) {
  return "/api/trips/" + encodeURIComponent(id);
}

async function request(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  };
  const response = await fetch(path, {
    ...options, credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(8000)
  });
  const result = await response.json();
  if (!response.ok) {
    const message = typeof result.error === "string" ? result.error : "Chưa thể xử lý yêu cầu.";
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return result;
}

function notify(message) {
  byId("error").textContent = message;
  byId("error").hidden = !message;
}

function place(id) { return nodes.get(id)?.name ?? "Điểm trên tuyến"; }
function activePlan() {
  if (!trip || trip.state === "blocked") return null;
  return trip.state === "pending" ? trip.proposal : trip.active;
}

function hasArrived() {
  return trip?.state === "completed";
}

function controls() {
  byId("create").disabled = busy || !corridor || !previewReady;
  byId("refresh").disabled = busy;
  byId("accept").disabled = busy || disconnected || !trip?.proposal?.safe;
  byId("reject").disabled = busy || disconnected;
  for (const button of document.querySelectorAll("#ask button, #suggestions button")) {
    button.disabled = busy || !corridor || disconnected;
  }
  byId("chat-review").disabled = busy || disconnected || !draftIsCurrent();
  byId("charge-stop").disabled = busy || disconnected;
  byId("charge-minutes").disabled = busy || disconnected;
  byId("charge-apply").disabled = busy || disconnected || !chargeEstimate?.safe;
  for (const button of document.querySelectorAll("#risk-panel button")) {
    button.disabled = busy || disconnected || focused || trip?.state !== "active";
  }
  for (const button of document.querySelectorAll("[data-event]")) {
    const kind = button.dataset.event;
    const needsStation = ["full", "offline"].includes(kind);
    const simulatedPlan = trip?.previous_plan || activePlan();
    button.disabled = busy || disconnected || !["active", "pending"].includes(trip?.state) ||
      (kind === "advance" && trip.state !== "active") || (needsStation && !simulatedPlan?.stops?.length);
  }
}

async function act(operation) {
  if (busy) return;
  busy = true;
  controls();
  notify("");
  try {
    await operation();
  } catch (error) {
    if (error.status === 409 && trip) {
      try {
        showTrip(await request(tripPath(trip.id)));
        notify("Hành trình đã thay đổi. Kiểm tra phương án vừa cập nhật.");
      } catch { notify("Chưa tải được phiên bản mới. Hãy làm mới hành trình."); }
    } else {
      notify(error.status ? error.message : "Mất kết nối với máy chủ cục bộ. Hãy kiểm tra rồi thử lại.");
    }
  } finally {
    busy = false;
    controls();
  }
}

function element(tag, content, className) {
  const item = document.createElement(tag);
  if (content !== undefined) item.textContent = content;
  if (className) item.className = className;
  return item;
}

function metric(label, value) {
  const row = element("div");
  row.append(element("dt", label), element("dd", value));
  return row;
}

function stopDetails(stop) {
  const parts = ["Sạc " + format(stop.charge_min) + " phút"];
  if (stop.queue_min > 0) parts.unshift("Chờ " + format(stop.queue_min) + " phút");
  if (stop.amenity && !stop.activity) parts.push(stop.amenity);
  return parts.join(" · ");
}

function activityDetails(activity) {
  return activity.name + " · Đi bộ " + format(activity.walk_min) + " phút một chiều. Cả đi, ghé và về " +
    format(activity.total_min) + " phút, dư " + format(activity.spare_min) + " phút theo ước tính.";
}

function renderLegs(plan) {
  const list = byId("legs");
  list.replaceChildren();
  if (!plan?.safe) return;
  const currentStop = plan.stops.find(stop => stop.id === trip.checkpoint);
  if (currentStop) {
    const row = element("li");
    row.append(element("strong", "Sạc tại " + currentStop.name),
      element("p", stopDetails(currentStop) + " · rời trạm với " + format(currentStop.departure_soc) + "% pin", "leg-info"));
    if (currentStop.activity) row.append(element("p", activityDetails(currentStop.activity), "leg-info"));
    list.append(row);
  }
  for (const leg of plan.legs) {
    const item = element("li");
    const stop = plan.stops.find(entry => entry.id === leg.to_id);
    item.append(element("strong", place(leg.to_id)),
      element("p", format(leg.km) + " km từ " + place(leg.from_id) + " · " +
        format(leg.drive_min) + " phút lái · còn " + format(leg.arrival_soc) + "% pin", "leg-info"));
    if (stop) item.append(element("p", stopDetails(stop), "leg-info"));
    if (stop?.activity) item.append(element("p", activityDetails(stop.activity), "leg-info"));
    list.append(item);
  }
}

function chargeEdit() {
  return {revision: trip.revision, station_id: byId("charge-stop").value,
    minutes: Number(byId("charge-minutes").value)};
}

function chargeComparison(card, adjustment) {
  const {next_point: next, previous_next: old} = adjustment;
  if (next) {
    const nextName = next.name + (next.simulated ? " (trạm giả lập)" : "");
    const heading = next.id !== old.id ? old.name + " → " + nextName :
      (next.destination ? "Đi thẳng đến " : "Trạm kế tiếp: ") + nextName;
    card.append(element("strong", heading),
      element("p", format(next.km) + " km từ điểm sạc · Đến nơi còn khoảng " + format(next.arrival_soc) + "% pin."));
    if (!adjustment.previous_next_reachable && next.id !== old.id) {
      card.append(element("p", "Với số phút này, chặng " + format(old.km) + " km đến " +
        old.name + " sẽ xuống dưới 10% pin."));
    }
  } else {
    card.append(element("strong", adjustment.message));
  }
  card.append(element("p", "Pin tại trạm: " + format(adjustment.arrival_soc) + "% → " +
    format(adjustment.departure_soc) + "% (+" + format(adjustment.gain_soc) +
    " điểm %, thêm khoảng " + format(adjustment.gain_km) +
    " km). Tầm đi đến ngưỡng 10%: khoảng " + format(adjustment.range_km) + " km."));
  if (next) {
    const delta = adjustment.time_delta_min;
    const difference = delta === 0 ? "không đổi" :
      (delta > 0 ? "lâu hơn " : "nhanh hơn ") + format(Math.abs(delta)) + " phút";
    card.append(element("p", "Tổng thời gian còn lại theo mô hình: " + format(adjustment.previous_total_min) +
      " → " + format(adjustment.proposed_total_min) + " phút (" + difference + ")."));
    card.append(element("p", adjustment.activity ? activityDetails(adjustment.activity) :
      "Chưa có điểm ăn nghỉ vừa với thời gian sạc này."));
  }
}

function scheduleChargePreview() {
  ++chargePreviewVersion;
  clearTimeout(chargePreviewTimer);
  chargeEstimate = null;
  byId("charge-minutes-label").value = byId("charge-minutes").value + " phút";
  byId("charge-estimate").textContent = "Đang tính pin và trạm kế tiếp…";
  byId("charge-estimate").dataset.unsafe = "false";
  controls();
  if (trip?.state !== "active" || byId("charge-tuner").hidden) return;
  const version = chargePreviewVersion, id = trip.id, edit = chargeEdit();
  chargePreviewTimer = setTimeout(async () => {
    try {
      const result = await request(tripPath(id) + "/charge-preview", edit);
      if (version !== chargePreviewVersion || trip?.id !== id || trip.revision !== edit.revision) return;
      chargeEstimate = result;
      byId("charge-estimate").dataset.unsafe = String(!result.safe);
      byId("charge-estimate").replaceChildren();
      chargeComparison(byId("charge-estimate"), result);
      controls();
    } catch (error) {
      if (version !== chargePreviewVersion) return;
      byId("charge-estimate").textContent = error.message || "Chưa tính được thời gian sạc.";
      byId("charge-estimate").dataset.unsafe = "true";
      controls();
    }
  }, 180);
}

function renderChargeTuner() {
  ++chargePreviewVersion;
  clearTimeout(chargePreviewTimer);
  chargeEstimate = null;
  const eligible = trip.state === "active" ? trip.active?.stops?.slice(0, -1) || [] : [];
  byId("charge-tuner").hidden = !eligible.length;
  if (!eligible.length) return;
  const selected = byId("charge-stop").value;
  byId("charge-stop").replaceChildren(...eligible.map(stop => new Option(stop.name, stop.id)));
  const chosen = eligible.find(stop => stop.id === selected) || eligible[0];
  byId("charge-stop").value = chosen.id;
  byId("charge-minutes").value = Math.min(120, Math.max(5, Math.round(chosen.charge_min)));
  scheduleChargePreview();
}

const riskNames = {fast: "Nhanh", balanced: "Cân bằng", cautious: "Thận trọng"};

function toggleRisk(open) {
  byId("risk-toggle").textContent = open ? "Thu gọn" : "So sánh lịch sạc";
  byId("risk-toggle").setAttribute("aria-expanded", String(open));
  byId("risk-details").hidden = !open;
  if (!open) byId("risk-options").replaceChildren();
}

function riskCard(option, id, result) {
  const card = element("article", undefined, "risk-card" + (option.selected ? " current" : ""));
  const name = element("div", undefined, "risk-name");
  const label = riskNames[option.mode];
  name.append(element("h4", label), element("span", option.selected ? "Đang dùng" :
    "Đệm " + format(option.budget_bp / 100 - 100) + "%"));
  card.append(name);
  if (!option.available) {
    card.append(element("p", "Chưa có lịch giữ đủ 10% pin với mức đệm này."));
    return card;
  }
  const delta = option.delta_min;
  const difference = delta ? (delta > 0 ? " · +" : " · −") + format(Math.abs(delta)) + " phút" : "";
  const risk = option.replay;
  const track = element("span", undefined, "risk-track");
  const fill = element("i");
  fill.style.width = (100 * risk.breaches / risk.trials) + "%";
  track.append(fill);
  track.setAttribute("aria-hidden", "true");
  card.append(element("strong", format(option.total_min) + " phút" + difference),
    element("p", risk.breaches + "/" + risk.trials + " lần dưới 10% pin", "risk-trials"), track);
  if (risk.before_charge && option.stops.length) {
    card.append(element("p", "Trong đó có " + risk.before_charge + " lần trước trạm sạc đầu tiên."));
  }
  const stops = option.stops.map(stop => place(stop.id) + " (" + format(stop.minutes) + " phút)");
  card.append(element("p", stops.join(" → ") || "Đi thẳng, không dừng sạc.", "risk-stops"));
  if (!option.selected) {
    const button = element("button", "Xem lịch " + label, "quiet");
    button.type = "button";
    button.addEventListener("click", () => act(async () => {
      if (focused || disconnected || id !== trip.id || result.revision !== trip.revision) return;
      showTrip(await request(tripPath(id) + "/risk", {
        revision: result.revision, version: result.version, mode: option.mode
      }));
      byId("review").scrollIntoView({block: "center"});
      byId("review").focus({preventScroll: true});
    }));
    card.append(button);
  }
  return card;
}

byId("risk-toggle").addEventListener("click", () => act(async () => {
  if (!byId("risk-details").hidden) return toggleRisk(false);
  const {id, revision} = trip;
  byId("risk-toggle").textContent = "Đang mô phỏng…";
  try {
    const result = await request(tripPath(id) + "/risk-preview", {revision});
    if (focused || trip.id !== id || trip.revision !== result.revision) return;
    byId("risk-options").replaceChildren(...result.options.map(item => riskCard(item, id, result)));
    toggleRisk(true);
    byId("risk-panel").scrollIntoView({block: "start"});
  } finally {
    if (byId("risk-details").hidden) toggleRisk(false);
  }
}));

function showTrip(next) {
  setConnection(true);
  if (!trip || trip.id !== next.id || trip.revision !== next.revision) {
    clearConversation();
  }
  trip = next;
  suggestQuestions();
  remember(next.id);
  const plan = activePlan();
  const pending = next.state === "pending";
  const arrived = hasArrived();
  toggleRisk(false);
  byId("risk-panel").hidden = next.state !== "active";
  const approvedMode = riskNames[next.risk?.mode || "fast"];
  byId("risk-title").textContent = "Lịch " + approvedMode;
  byId("trip").hidden = false;
  byId("focus-toggle").hidden = false;
  byId("create").textContent = "Lập hành trình mới";
  byId("trip-status").textContent = pending ? "CHỜ TÀI XẾ DUYỆT" : next.state === "blocked" ? "TẠM DỪNG" : arrived ? "HOÀN TẤT" : "ĐANG THEO DÕI";
  const nextLeg = plan?.legs?.[0];
  const currentStop = plan?.stops?.find(stop => stop.id === next.checkpoint);
  byId("trip-title").textContent = next.state === "blocked" ? "Chưa có lộ trình an toàn" :
    arrived ? "Đã đến " + place(next.checkpoint) :
    currentStop ? (pending ? "Đề xuất sạc tại " : "Sạc tại ") + currentStop.name :
    nextLeg ? (pending ? "Đề xuất đi đến " : "Tiếp theo: ") + place(nextLeg.to_id) : "Kế hoạch hành trình";
  byId("trip-message").textContent = next.message || plan?.message || "";
  const metrics = [metric("Pin tại " + place(next.checkpoint), format(next.soc) + "%")];
  if (plan?.safe && !arrived) {
    metrics.push(metric("Pin thấp nhất dự kiến", format(plan.min_soc) + "%"),
      metric("Thời gian còn lại", format(plan.total_min) + " phút"));
  }
  byId("trip-metrics").replaceChildren(...metrics);
  byId("review").hidden = !pending;
  byId("accept").textContent = "Dùng phương án mới";
  byId("reject").textContent = next.previous_plan ? "Giữ kế hoạch cũ" : "Dừng hành trình";
  const stop = plan?.stops?.[0];
  const adjustment = plan?.charge_adjustment;
  const review = byId("review-detail");
  review.replaceChildren();
  if (pending && next.proposed_risk) {
    const change = plan.total_min - next.previous_plan.total_min;
    review.append(element("p", approvedMode + " → " + riskNames[next.proposed_risk.mode] + " · " +
      (change === 0 ? "Cùng thời gian" : (change > 0 ? "Thêm " : "Bớt ") + format(Math.abs(change)) + " phút")));
    review.append(element("p", plan.stops.map(s => place(s.id) + " (" + format(s.charge_min) + " phút)").join(" → ")
      || "Đi thẳng, không dừng sạc."));
  } else if (pending && adjustment?.next_point) {
    review.append(element("p", "Sạc tại " + place(adjustment.station_id) +
      (adjustment.station_simulated ? " (trạm giả lập)" : "") + ": " +
      format(adjustment.previous_minutes) + " → " + format(adjustment.minutes) + " phút."));
    chargeComparison(review, adjustment);
  } else if (pending) {
    review.append(element("p", stop ? stop.name + " · " + stopDetails(stop) : "Phương án mới đi thẳng đến đích."));
  }
  byId("simulator").hidden = !["active", "pending"].includes(next.state);
  byId("trip-profile").textContent = [place(next.origin || "start"), place(next.destination || "end")].join(" – ") + " · " + (vehicles.find(v => v.id === next.vehicle_id)?.name || "Xe tham chiếu");
  if (next.highway) byId("trip-profile").textContent += " · Cao tốc " + next.highway.speed +
    " km/h · " + format(next.highway.temp_c) + " °C";
  if (next.risk || next.proposed_risk) byId("trip-profile").textContent +=
    " · " + riskNames[(next.proposed_risk || next.risk).mode];
  renderLegs(plan);
  renderChargeTuner();
  stationExplorer.setPlan(planForPreview());
  controls();
}

function setConnection(online) {
  disconnected = !online;
  byId("connection").hidden = online;
  byId("connection").textContent = online ? "" :
    "Mất kết nối với máy chủ cục bộ. Dữ liệu đang hiển thị là lần cập nhật cuối. Đang thử lại.";
  controls();
}

async function checkUpdates() {
  if (busy || polling || document.hidden || !trip || !["active", "pending"].includes(trip.state)) return;
  const id = trip.id;
  const revision = trip.revision;
  const stillCurrent = () => !busy && trip?.id === id && trip.revision === revision;
  polling = true;
  try {
    const latest = await request(tripPath(id));
    if (!stillCurrent()) return;
    setConnection(true);
    if (latest.revision > revision) {
      showTrip(latest);
      if (latest.state === "pending") byId("review").scrollIntoView({ block: "nearest" });
    }
  } catch {
    if (stillCurrent()) setConnection(false);
  } finally {
    polling = false;
  }
}

function scrollToTrip() {
  byId("trip-title").focus({ preventScroll: true });
  byId("trip").scrollIntoView({ block: "nearest" });
}

byId("soc").addEventListener("input", e => { byId("soc-readout").value = e.target.value + "%"; });
byId("setup").addEventListener("submit", e => {
  e.preventDefault();
  if (!previewReady) return;
  act(async () => {
    const next = await request("/api/trips", configuration());
    showTrip(next);
    scrollToTrip();
  });
});
byId("refresh").addEventListener("click", () => act(async () => {
  showTrip(await request(tripPath(trip.id)));
}));
byId("charge-stop").addEventListener("change", () => {
  const chosen = trip.active.stops.find(stop => stop.id === byId("charge-stop").value);
  byId("charge-minutes").value = Math.min(120, Math.max(5, Math.round(chosen.charge_min)));
  scheduleChargePreview();
});
byId("charge-minutes").addEventListener("input", scheduleChargePreview);
byId("charge-apply").addEventListener("click", () => act(async () => {
  showTrip(await request(tripPath(trip.id) + "/charge", chargeEdit()));
  scrollToTrip();
}));
for (const button of document.querySelectorAll("[data-event]")) {
  button.addEventListener("click", () => act(async () => {
    showTrip(await request(tripPath(trip.id) + "/event", { revision: trip.revision, kind: button.dataset.event }));
    scrollToTrip();
  }));
}
for (const decision of ["accept", "reject"]) {
  byId(decision).addEventListener("click", () => act(async () => {
    showTrip(await request(tripPath(trip.id) + "/decision", { revision: trip.revision, accept: decision === "accept" }));
    scrollToTrip();
  }));
}
function draftIsCurrent() {
  return !focused && trip?.state === "active" && chatDraft?.id === trip.id &&
    chatDraft.edit.revision === trip.revision;
}

function renderDraft(review) {
  chatDraft = review && trip ? {id: trip.id, edit: review.edit} : null;
  byId("chat-draft").hidden = !draftIsCurrent();
  if (!draftIsCurrent()) return;
  byId("draft-title").textContent = "Sạc " + review.edit.minutes + " phút tại " + review.station;
  byId("draft-detail").textContent = "Đến " + review.next + " còn " + format(review.next_soc) +
    "% pin · Còn " + format(review.total_min) + " phút đến đích. Chưa đổi lịch.";
}

function clearConversation() {
  byId("dialogue").replaceChildren();
  byId("dialogue").hidden = true;
  renderDraft(null);
}

function suggestQuestions() {
  const list = byId("suggestions");
  list.replaceChildren();
  list.hidden = focused || Boolean(trip && trip.state !== "active");
  if (list.hidden) return;
  const stops = trip?.active.stops.length;
  const prompts = trip ? ["Đến đích còn bao nhiêu pin?", "So sánh rủi ro thiếu pin"] : ["Bảo quản pin thế nào?"];
  if (trip?.highway) prompts.push(trip.vehicle_id === "vf3" ?
    "So sánh 80 và 100 km/h trên cao tốc" : "So sánh 90 và 120 km/h trên cao tốc");
  if (stops) prompts.push("Tổng thời gian sạc?", "Lúc sạc ăn gì?");
  if (stops > 1) prompts.push("So sánh sạc 10 và 25 phút");
  if (trip && !stops) prompts.push(trip.weather === "rain" ? "Nếu trời khô thì sao?" : "Nếu trời mưa thì sao?");
  const spec = "Xe này sạc DC tối đa bao nhiêu kW?";
  prompts.push(spec);
  for (const prompt of prompts) {
    const button = element("button", prompt, "quiet");
    button.type = "button";
    button.addEventListener("click", () => {
      byId("question").value = !trip && prompt === spec
        ? prompt.replace("Xe này", vehicleGarage.selected().toUpperCase()) : prompt;
      byId("ask").requestSubmit();
    });
    list.append(button);
  }
}

function manualLink(source) {
  if (!source || !/^https:\/\/vinfastauto\.com\/vn_vi\/[a-z0-9/-]+$/.test(source.url)) return null;
  const link = element("a", source.title + " · " + source.section + " ↗", "manual-link");
  link.href = source.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.setAttribute("aria-label", "Mở nguồn trong thẻ mới, " + source.title + ", " + source.section);
  return link;
}

function displayTurn(text, result) {
  const log = byId("dialogue");
  if (focused) clearConversation();
  const turn = element("div", undefined, "chat-turn");
  if (!focused) turn.append(element("p", text, "chat-question"));
  byId("answer")?.removeAttribute("id");
  const answer = element("p", result.answer, "answer");
  answer.id = "answer";
  turn.append(answer);
  if (!focused && result.sources?.length) {
    const refs = element("div", undefined, "manual-sources");
    refs.append(element("span", "Nguồn"));
    const sections = new Set();
    for (const source of result.sources) {
      const link = manualLink(source);
      if (!link || sections.has(link.href + "#" + source.section)) continue;
      sections.add(link.href + "#" + source.section);
      refs.append(link);
    }
    if (refs.childElementCount > 1) turn.append(refs);
  }
  log.hidden = false;
  log.append(turn);
  while (log.childElementCount > 6) log.firstElementChild.remove();
  log.scrollTop = log.scrollHeight;
  renderDraft(result.review);
  byId("ask").scrollIntoView({block: "nearest"});
}

byId("chat-review").addEventListener("click", () => act(async () => {
  if (!draftIsCurrent() || disconnected) return;
  showTrip(await request(tripPath(chatDraft.id) + "/charge", chatDraft.edit));
  if (trip.state === "pending") {
    byId("review").scrollIntoView({block: "center"});
    byId("review").focus({preventScroll: true});
  } else scrollToTrip();
}));

function syncDrivingMode() {
  document.body.classList.toggle("drive", focused);
  byId("focus-toggle").setAttribute("aria-pressed", String(focused));
  byId("focus-toggle").textContent = focused ? "Thoát chế độ lái xe" : "Chế độ lái xe";
}

try { focused = sessionStorage.getItem(drivingModeKey) === "on"; } catch {}
syncDrivingMode();
byId("focus-toggle").addEventListener("click", () => {
  focused = !focused;
  try { sessionStorage.setItem(drivingModeKey, focused ? "on" : "off"); } catch {}
  clearConversation();
  suggestQuestions();
  syncDrivingMode();
  controls();
});
byId("ask").addEventListener("submit", e => {
  e.preventDefault();
  const text = byId("question").value.trim();
  if (!text || disconnected) return;
  act(async () => {
    const body = { text, driving_mode: focused };
    if (trip) Object.assign(body, {trip_id: trip.id, revision: trip.revision});
    renderDraft(null);
    const submit = byId("ask").querySelector("button");
    submit.textContent = "Đang tra cứu…";
    try {
      const result = await request("/api/ask", body);
      if (body.driving_mode !== focused) return;
      if (byId("question").value.trim() === text) byId("question").value = "";
      displayTurn(text, result);
    } finally {
      submit.textContent = "Hỏi trợ lý";
    }
  });
});

window.setInterval(checkUpdates, 2000);
document.addEventListener("visibilitychange", checkUpdates);

act(async () => {
  [regions, vehicles, places] = await Promise.all([request("/api/regions"), request("/api/vehicles"), request("/api/places")]);
  nodes = new Map(regions.flatMap(r => r.nodes.map(n => [n.id, n])));
  for (const r of regions) byId("region").add(new Option(r.name, r.id));
  vehicleGarage.init(vehicles);
  suggestQuestions();
  setEndpoints();
  const id = remembered();
  if (id) {
    try {
      const saved = await request(tripPath(id));
      if (saved.origin) {
        const region = regions.find(r => r.nodes.some(n => n.id === saved.origin));
        byId("region").value = region.id;
        setEndpoints();
        byId("origin").value = saved.origin;
        distinctDestination();
        byId("destination").value = saved.destination;
        byId("soc").value = saved.initial_soc ?? saved.soc;
        byId("soc-readout").value = byId("soc").value + "%";
        document.querySelector('input[name="weather"][value="' + saved.weather + '"]').checked = true;
        vehicleGarage.restore(saved.vehicle_id);
        if (saved.highway) {
          byId("speed").value = saved.highway.speed;
          byId("outside-temp").value = Math.round(saved.highway.temp_c);
        }
      }
      showTrip(saved);
    }
    catch (error) {
      if (error.status !== 403 && error.status !== 404) throw error;
      remember(null);
      notify("Phiên trước đã đóng. Bạn có thể lập hành trình mới.");
    }
  }
  clearTimeout(previewTimer);
  await updatePreview();
});
