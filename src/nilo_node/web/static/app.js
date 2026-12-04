const TOKEN_KEY = "nilo_setup_token";
const THEME_KEY = "nilo_theme";
const PAGE_META = {
  dashboard: { title: "Resumen", subtitle: "Estado rápido del nodo", icon: "◉" },
  monitoring: { title: "Monitorización", subtitle: "Registro, volcado y calidad", icon: "◷" },
  wifi: { title: "WiFi", subtitle: "Punto de acceso y credenciales", icon: "⌂" },
  btdevices: { title: "Bluetooth", subtitle: "Hardware y diagnóstico", icon: "⎔" },
  cardmed: { title: "CardMed", subtitle: "Dispositivo BT y backend API", icon: "📱" },
  nilocardmedble: {
    title: "NiloCardmed (BLE)",
    subtitle: "Provisionar Pi por GATT · bleak",
    icon: "⧉",
  },
  camera: { title: "Camera AI", subtitle: "OAK · conexión, capturas y modelo", icon: "▣" },
  audio: { title: "Audio", subtitle: "Micrófonos Bluetooth · USB", icon: "♫" },
  mqtt: { title: "MQTT", subtitle: "Broker, pruebas y notificaciones", icon: "⇄" },
  access: { title: "Puertos y acceso", subtitle: "SSH del equipo y firewall", icon: "⌁" },
  test: { title: "Test", subtitle: "Prueba de recogida temporal", icon: "⏱" },
};
const TITLES = Object.fromEntries(Object.entries(PAGE_META).map(([k, v]) => [k, v.title]));

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const CAM_STATE_LABELS = {
  disconnected: "Desconectada",
  connecting: "Conectando…",
  connected: "Conectada",
  error: "Error",
};

/** OAK física (DepthAI), no sesión mock/simulación del pipeline. */
function isCameraHardwareLinked(cam) {
  if (!cam || cam.connection_state !== "connected") return false;
  if (cam.pipeline_mode === "mock") return false;
  if (cam.preview_synthetic) return false;
  if (cam.connected_device_id === "mock-oak-device") return false;
  return cam.depthai_available !== false;
}

function cameraStatusPresentation(cam) {
  if (!cam) return { label: "—", pillOn: false, statClass: "stat-off" };
  const raw = cam.connection_state || "disconnected";
  if (raw === "error") return { label: "Error", pillOn: false, statClass: "stat-warn" };
  if (raw === "connecting") return { label: "Conectando…", pillOn: false, statClass: "stat-warn" };
  if (isCameraHardwareLinked(cam)) {
    return { label: "OAK conectada", pillOn: true, statClass: "stat-ok" };
  }
  return { label: "Desconectada", pillOn: false, statClass: "stat-off" };
}

function countBtMicsLinked(bt) {
  const mics = bt?.mics || [];
  return mics.filter((m) => m.connected && m.paired).length;
}

function countUsbAudioLinked(audioStatus) {
  const list = audioStatus?.usb_inputs || [];
  return list.filter((u) => u.registered && u.available).length;
}

function audioStatusPresentation(audioOrBt) {
  const bt = audioOrBt?.bluetooth || audioOrBt;
  const usbN = audioOrBt?.usb_inputs ? countUsbAudioLinked(audioOrBt) : 0;
  const btN = countBtMicsLinked(bt);
  const total = btN + usbN;
  const paired = (bt?.mics || []).filter((m) => m.paired).length;
  if (bt?.mock && !usbN) {
    return bluetoothStatusPresentation(bt);
  }
  if (total > 0) {
    const parts = [];
    if (btN) parts.push(`${btN} BT`);
    if (usbN) parts.push(`${usbN} USB`);
    return { label: parts.join(" · "), pillOn: true, statClass: "stat-ok" };
  }
  if (paired > 0 || (audioOrBt?.usb_inputs || []).length > 0) {
    return { label: "Sin señal", pillOn: false, statClass: "stat-warn" };
  }
  return { label: "Sin entradas", pillOn: false, statClass: "stat-off" };
}

function bluetoothStatusPresentation(bt) {
  const count = countBtMicsLinked(bt);
  const paired = (bt?.mics || []).filter((m) => m.paired).length;
  if (bt?.mock) {
    return {
      label: count > 0 ? `${count} simulado(s)` : "Sin micrófonos",
      pillOn: false,
      detail: paired ? `${paired} guardado(s)` : "Sin emparejados",
    };
  }
  return {
    label: count > 0 ? `${count} conectado(s)` : "Sin micrófonos",
    pillOn: count > 0,
    detail: paired ? `${paired} emparejado(s)` : "Sin emparejados",
  };
}

async function probeBluetoothState(options = {}) {
  try {
    return await api("/api/v1/bluetooth/probe", {
      method: "POST",
      body: "{}",
      silent: true,
      ...options,
    });
  } catch {
    return null;
  }
}

const MON_DAYS = [
  { id: "mon", label: "Lun" },
  { id: "tue", label: "Mar" },
  { id: "wed", label: "Mié" },
  { id: "thu", label: "Jue" },
  { id: "fri", label: "Vie" },
  { id: "sat", label: "Sáb" },
  { id: "sun", label: "Dom" },
];

const EXPORT_STREAMS = [
  { id: "rgb_video", field: "export_rgb_video", label: "Vídeo RGB" },
  { id: "tof_video", field: "export_tof_video", label: "Vídeo ToF" },
  { id: "person_depth", field: "export_person_depth", label: "Profundidad persona" },
  { id: "pose_data", field: "export_pose_data", label: "Pose Estimator" },
  { id: "audio_data", field: "export_audio_data", label: "Audio" },
];

const $ = (id) => document.getElementById(id);

function getCamModelBackend() {
  return $("cam-model-backend")?.value || "mediapipe";
}

function setCamModelBackend(value) {
  const backend = value === "yolo" ? "yolo" : "mediapipe";
  const hidden = $("cam-model-backend");
  if (hidden) hidden.value = backend;
  document.querySelectorAll(".pose-picker-card").forEach((btn) => {
    const active = btn.dataset.backend === backend;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function initPoseEstimatorPicker() {
  document.querySelectorAll(".pose-picker-card").forEach((btn) => {
    btn.addEventListener("click", () => setCamModelBackend(btn.dataset.backend || "mediapipe"));
  });
}

let loadingCount = 0;
let camStatusCache = null;
let dashboardCache = null;
let monitoringWindows = [];
let monitoringEnabled = false;
let requiredLandmarksSelection = new Set();
let monitoringCameraModelLoaded = false;
let btWaveformAnim = null;
let exportEthernetDevices = [];
let testPollTimer = null;
let testRunning = false;
let testDurationTotal = 60;
const TEST_TIMER_CIRC = 326.73;

const MEDIAPIPE_POSE = {
  points: [
    [140, 52], [128, 38], [122, 38], [116, 40], [152, 38], [158, 38], [164, 40],
    [104, 48], [176, 48], [124, 68], [156, 68], [96, 118], [184, 118], [68, 178],
    [212, 178], [52, 238], [228, 238], [46, 258], [234, 258], [54, 232], [226, 232],
    [58, 208], [222, 208], [112, 292], [168, 292], [104, 378], [176, 378], [98, 468],
    [182, 468], [92, 498], [188, 498], [104, 520], [176, 520],
  ],
  bones: [
    [0, 1], [1, 2], [2, 3], [3, 7], [0, 4], [4, 5], [5, 6], [6, 8], [9, 10], [11, 12],
    [11, 13], [13, 15], [15, 17], [15, 19], [15, 21], [17, 19], [12, 14], [14, 16], [16, 18],
    [16, 20], [16, 22], [18, 20], [11, 23], [12, 24], [23, 24], [23, 25], [25, 27], [27, 29],
    [27, 31], [29, 31], [24, 26], [26, 28], [28, 30], [28, 32], [30, 32],
  ],
};

const YOLO_POSE = {
  points: [
    [140, 52], [124, 40], [156, 40], [108, 48], [172, 48], [96, 118], [184, 118], [68, 178],
    [212, 178], [52, 238], [228, 238], [112, 292], [168, 292], [104, 378], [176, 378], [98, 468],
    [182, 468],
  ],
  bones: [
    [0, 1], [0, 2], [1, 3], [2, 4], [5, 6], [5, 7], [7, 9], [6, 8], [8, 10], [5, 11], [6, 12],
    [11, 12], [11, 13], [13, 15], [12, 14], [14, 16],
  ],
};

const LANDMARK_PRESETS = {
  mediapipe: {
    face: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
    arms: [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22],
    trunk: [11, 12, 23, 24],
    legs: [23, 24, 25, 26, 27, 28, 29, 30, 31, 32],
    upper_body: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22],
    lower_body: [23, 24, 25, 26, 27, 28, 29, 30, 31, 32],
  },
  yolo: {
    face: [0, 1, 2, 3, 4],
    arms: [5, 6, 7, 8, 9, 10],
    trunk: [5, 6, 11, 12],
    legs: [11, 12, 13, 14, 15, 16],
    upper_body: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
    lower_body: [11, 12, 13, 14, 15, 16],
  },
};

function authHeaders() {
  const token = localStorage.getItem(TOKEN_KEY);
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function startLoading() {
  loadingCount += 1;
  $("api-loading-bar").classList.add("active");
}

function stopLoading() {
  loadingCount = Math.max(0, loadingCount - 1);
  if (loadingCount === 0) $("api-loading-bar").classList.remove("active");
}

function showToast(msg, type = "ok") {
  if (!msg) return;
  let host = $("toast-host");
  if (!host) {
    host = document.createElement("div");
    host.id = "toast-host";
    host.className = "toast-host";
    host.setAttribute("aria-live", "polite");
    document.body.appendChild(host);
  }
  const el = document.createElement("div");
  el.className = `toast ${type === "error" ? "error" : "ok"}`;
  el.setAttribute("role", type === "error" ? "alert" : "status");
  el.textContent = msg;
  host.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transform = "translateX(12px)";
    el.style.transition = "opacity 0.25s ease, transform 0.25s ease";
    setTimeout(() => el.remove(), 280);
  }, 4500);
}

function applyTheme(theme) {
  const next = theme === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", next);
  document.documentElement.style.colorScheme = next;
  localStorage.setItem(THEME_KEY, next);
  document.querySelectorAll(".theme-toggle").forEach((btn) => {
    btn.textContent = next === "dark" ? "☾" : "☀";
    btn.title = next === "dark" ? "Cambiar a tema claro" : "Cambiar a tema oscuro";
    btn.setAttribute("aria-label", btn.title);
  });
}

function initTheme() {
  applyTheme(localStorage.getItem(THEME_KEY) || "light");
}

function toggleTheme() {
  const current = document.documentElement.getAttribute("data-theme") || "light";
  const goingDark = current !== "dark";
  applyTheme(goingDark ? "dark" : "light");
  showToast(goingDark ? "Tema oscuro activado" : "Tema claro activado", "ok");
}

async function apiRequest(path, options = {}) {
  const {
    silent = false,
    successMessage = null,
    jsonBody = true,
    method = "GET",
    body,
    headers: extraHeaders = {},
  } = options;

  startLoading();
  try {
    const headers = { ...authHeaders(), ...extraHeaders };
    if (jsonBody && body !== undefined && !(body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
    }

    const res = await fetch(path, {
      method,
      body,
      headers,
    });

    if (res.status === 401) {
      logout();
      const msg = "Sesión expirada";
      if (!silent) showToast(msg, "error");
      throw new Error(msg);
    }

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const detail = err.detail;
      const msg =
        typeof detail === "string"
          ? detail
          : detail
            ? JSON.stringify(detail)
            : res.statusText || `Error HTTP ${res.status}`;
      if (!silent) showToast(msg, "error");
      throw new Error(msg);
    }

    if (successMessage && !silent) showToast(successMessage, "ok");
    return res;
  } catch (err) {
    if (!silent && err instanceof TypeError) {
      showToast("Error de red — comprueba la conexión", "error");
    }
    throw err;
  } finally {
    stopLoading();
  }
}

async function api(path, options = {}) {
  const { body, method = "GET", ...rest } = options;
  const res = await apiRequest(path, {
    ...rest,
    method,
    body: body !== undefined ? body : undefined,
  });
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return res.json();
  return res;
}

function updatePageHeading(name) {
  const meta = PAGE_META[name] || { title: name, subtitle: "", icon: "•" };
  if ($("page-title")) $("page-title").textContent = meta.title;
  if ($("page-subtitle")) $("page-subtitle").textContent = meta.subtitle || "";
  if ($("page-icon")) $("page-icon").textContent = meta.icon || "•";
}

function showTab(name) {
  document.querySelectorAll(".page").forEach((el) => el.classList.add("hidden"));
  document.querySelectorAll(".nav-item").forEach((el) => el.classList.remove("active"));
  $(`tab-${name}`).classList.remove("hidden");
  document.querySelector(`[data-tab="${name}"]`).classList.add("active");
  updatePageHeading(name);
  if (name === "camera") {
    loadCameraStatus({ silent: true }).catch(() => {});
  }
  if (name === "monitoring") {
    loadMonitoringTab({ silent: true }).catch(() => {});
  }
  if (name === "btdevices") {
    loadBtDevicesTab({ silent: true }).catch(() => {});
  }
  if (name === "audio") {
    loadAudioTab({ silent: true }).catch(() => {});
  }
  if (name === "cardmed") {
    loadCardmedTab({ silent: true }).catch(() => {});
  }
  if (name === "nilocardmedble") {
    loadNiloCardmedBleTab({ silent: true }).catch(() => {});
  }
  if (name === "access") {
    loadAccessTab({ silent: true }).catch(() => {});
  }
  if (name === "test") {
    loadTestTab({ silent: true }).catch(() => {});
  }
}

function logout() {
  localStorage.removeItem(TOKEN_KEY);
  $("app").classList.add("hidden");
  $("login-screen").classList.remove("hidden");
}

function fillForm(form, data) {
  if (!data) return;
  for (const el of form.elements) {
    if (!el.name || data[el.name] === undefined) continue;
    if (el.type === "checkbox") el.checked = Boolean(data[el.name]);
    else el.value = data[el.name];
  }
}

function formToPatch(form) {
  const patch = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") patch[el.name] = el.checked;
    else if (el.value !== "") patch[el.name] = el.type === "number" ? Number(el.value) : el.value;
  }
  return patch;
}

async function saveSettings(section, patch, label) {
  const body = { [section]: patch };
  return api("/api/v1/setup/settings", {
    method: "PATCH",
    body: JSON.stringify(body),
    successMessage: `${label || "Configuración"} guardada y aplicada`,
  });
}

function isoToDatetimeLocal(value) {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function datetimeLocalToIso(value) {
  if (!value) return null;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return null;
  return d.toISOString();
}

async function loadSettingsForms() {
  const data = await api("/api/v1/setup/settings", { silent: true });
  const saved = data.settings || {};
  const liveCamera = data.live.camera || {};
  const savedCamera = saved.camera || {};
  const merged = {
    camera: {
      ...liveCamera,
      ...savedCamera,
      record_rgb: savedCamera.record_rgb ?? liveCamera.defaults?.rgb_enabled ?? true,
      record_tof: savedCamera.record_tof ?? liveCamera.defaults?.tof_enabled ?? true,
    },
    wifi: { ...data.live.wifi, ...saved.wifi },
    bluetooth: { ...data.live.bluetooth, ...saved.bluetooth },
    mqtt: { ...data.live.mqtt, ...saved.mqtt },
    monitoring: { ...(saved.monitoring || {}) },
  };
  fillForm($("camera-form"), merged.camera);
  fillForm($("wifi-form"), merged.wifi);
  fillForm($("bt-reconnect-form"), merged.bluetooth);
  fillForm($("mqtt-form"), merged.mqtt);
  fillForm($("mqtt-channels-form"), merged.mqtt);
  setMqttToggle(Boolean(merged.mqtt?.enabled));
  if ($("cam-record-rgb")) $("cam-record-rgb").checked = Boolean(merged.camera.record_rgb);
  if ($("cam-record-tof")) $("cam-record-tof").checked = Boolean(merged.camera.record_tof);
  if ($("cam-model-backend")) {
    setCamModelBackend(merged.camera.pose_backend || "mediapipe");
  }
  if ($("monitoring-form")) {
    const mon = normalizeMonitoringSettings({ ...merged.monitoring });
    monitoringWindows = mon.windows.map((w) => ({
      days: [...(w.days || [])],
      start_time: w.start_time || "09:00",
      end_time: w.end_time || "17:00",
    }));
    if (mon.period_start) mon.period_start = isoToDatetimeLocal(mon.period_start);
    if (mon.period_end) mon.period_end = isoToDatetimeLocal(mon.period_end);
    fillForm($("monitoring-form"), mon);
    toggleMonitoringScheduleFields(mon.schedule_mode || "always");
    renderMonitoringWindows();
    setMonitoringToggle(mon.enabled);
  }
  if ($("monitoring-model-form")) {
    const mon = normalizeMonitoringSettings({ ...merged.monitoring });
    fillForm($("monitoring-model-form"), mon);
    if ($("mon-api-host")) $("mon-api-host").value = mon.api_host || "nilomed.eu";
    if (Array.isArray(mon.required_landmarks)) {
      setRequiredLandmarks(mon.required_landmarks);
    } else if (mon.require_full_pose) {
      const map = landmarkMapForBackend(mon.pose_backend || "mediapipe");
      setRequiredLandmarks(map.points.map((_, i) => i));
    } else {
      requiredLandmarksSelection = new Set();
      renderLandmarksSvg();
    }
    updateMonitoringModelFields().catch(() => {});
  }
  if ($("monitoring-export-form")) {
    loadDataExportSettings(merged.monitoring?.data_export || {});
    loadDatalakeSettings(merged.monitoring?.datalake || {});
  }
  return merged;
}

function initSubtabs(rootId) {
  const root = $(rootId);
  if (!root) return;
  root.querySelectorAll(".subtab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const panelId = btn.dataset.subtab;
      root.querySelectorAll(".subtab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      root.parentElement.querySelectorAll(".subtab-panel").forEach((panel) => {
        panel.classList.toggle("hidden", panel.id !== panelId);
      });
    });
  });
}

function setModelLoading(active) {
  $("cam-model-progress-wrap")?.classList.toggle("hidden", !active);
  const btn = $("cam-model-action");
  if (btn && !btn.dataset.loadedMode) btn.disabled = active;
  if ($("cam-model-test")) $("cam-model-test").disabled = active;
}

function isModelInferenceReady(model) {
  if (!model?.loaded) return false;
  if (typeof model.inference_ready === "boolean") return model.inference_ready;
  return true;
}

function isModelDeviceReady(model) {
  if (!model?.loaded) return false;
  if (typeof model.device_blob_ready === "boolean") return model.device_blob_ready;
  if (model.backend === "mediapipe") return true;
  return Boolean(model.blob_path);
}

function updateCamModelActionButton(model) {
  const btn = $("cam-model-action");
  if (!btn) return;
  const loaded = Boolean(model?.loaded);
  const ready = isModelInferenceReady(model);
  btn.dataset.loadedMode = loaded ? "1" : "";
  if (loaded) {
    btn.textContent = "Limpiar modelo";
    btn.className = ready ? "btn secondary" : "btn secondary";
  } else {
    btn.textContent = "Cargar en cámara";
    btn.className = "btn primary";
  }
  btn.disabled = false;
  document.querySelectorAll(".pose-picker-card").forEach((card) => {
    card.disabled = loaded;
    card.classList.toggle("disabled", loaded);
  });
}

function renderModelStatus(model) {
  const el = $("cam-model-status");
  const badge = $("cam-model-loaded-badge");
  if (!model) return;
  const ready = isModelInferenceReady(model);
  const deviceReady = isModelDeviceReady(model);
  const loaded = Boolean(model.loaded);
  if (badge) {
    badge.classList.remove("warn", "err");
    if (ready) {
      badge.classList.remove("hidden");
      badge.textContent =
        model.backend === "yolo" && deviceReady && model.placement === "device"
          ? "YOLO cargado en OAK"
          : model.backend === "mediapipe"
            ? "MediaPipe listo"
            : "Modelo listo (CPU)";
      badge.classList.toggle("warn", loaded && !deviceReady && model.placement === "device");
    } else if (loaded) {
      badge.classList.remove("hidden");
      badge.classList.add("err");
      badge.textContent =
        model.backend === "mediapipe" ? "MediaPipe no disponible" : "Motor no disponible";
    } else {
      badge.classList.add("hidden");
    }
  }
  if (!el) return;
  const statusText =
    model.message ||
    model.last_error ||
    (ready ? "Listo para comprobar inferencia" : loaded ? "Preparado con advertencias" : "Sin cargar");
  const rows = [
    ["Pose Estimator", model.backend || "—"],
    ["Estado", statusText],
  ];
  if (model.blob_path) rows.push(["Blob Myriad", "Listo"]);
  else if (loaded && model.placement === "device" && model.backend === "yolo") {
    rows.push(["Blob Myriad", model.blob_path ? "Listo" : "Pendiente (solo CPU por ahora)"]);
  }
  if (model.yolo_weights) rows.push(["Pesos YOLO", model.yolo_weights]);
  el.innerHTML = rows.map(([k, v]) => `<div><span>${k}</span><span>${v}</span></div>`).join("");
  if (model.backend) setCamModelBackend(model.backend);
  updateCamModelActionButton(model);
}

async function saveCameraRecordingToggles() {
  const patch = {
    record_rgb: Boolean($("cam-record-rgb")?.checked),
    record_tof: Boolean($("cam-record-tof")?.checked),
  };
  await saveSettings("camera", patch, "Registro de vídeo");
}

async function showModelTestPreview(blob) {
  const img = $("cam-model-test-preview");
  const ph = $("cam-model-test-placeholder");
  if (!img || !ph) return;
  if (img.dataset.objectUrl) URL.revokeObjectURL(img.dataset.objectUrl);
  const url = URL.createObjectURL(blob);
  img.dataset.objectUrl = url;
  img.src = url;
  img.classList.remove("hidden");
  ph.classList.add("hidden");
}

function statCard(label, value, cls = "") {
  return `<div class="card"><div class="stat-label">${label}</div><div class="stat-value ${cls}">${value}</div></div>`;
}

function wifiStateLabel(wifi) {
  if (!wifi.enabled) return "Deshabilitado";
  if (wifi.running) return "Activo";
  if (wifi.host_ap_detected) return "Activo (host)";
  return "Parado";
}

function normalizeMonitoringSettings(mon = {}) {
  const out = { ...mon };
  if (out.schedule_mode === "fixed_window") {
    out.schedule_mode = "weekly_windows";
    out.windows = [
      {
        days: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
        start_time: out.daily_start_time || "00:00",
        end_time: out.daily_end_time || "23:59",
      },
    ];
  }
  if (!Array.isArray(out.windows) || !out.windows.length) {
    out.windows = [{ days: ["mon", "tue", "wed", "thu", "fri"], start_time: "09:00", end_time: "17:00" }];
  }
  if (!out.api_host) out.api_host = "nilomed.eu";
  if (!out.pose_fps) out.pose_fps = 30;
  return out;
}

function activeLandmarkBackend() {
  const placement = $("mon-model-placement")?.value || "host";
  if (placement === "device" && monitoringCameraModelLoaded) {
    return camStatusCache?.model?.backend || dashboardCache?.camera_model?.backend || "mediapipe";
  }
  const backend = $("mon-pose-backend")?.value || "mediapipe";
  return backend === "none" ? "mediapipe" : backend;
}

function landmarkMapForBackend(backend) {
  return backend === "yolo" ? YOLO_POSE : MEDIAPIPE_POSE;
}

function setRequiredLandmarks(indices) {
  requiredLandmarksSelection = new Set(indices);
  renderLandmarksSvg();
}

function toggleLandmarkPreset(presetId) {
  const backend = activeLandmarkBackend() === "yolo" ? "yolo" : "mediapipe";
  const indices = LANDMARK_PRESETS[backend]?.[presetId] || [];
  if (!indices.length) return;
  const allSelected = indices.every((i) => requiredLandmarksSelection.has(i));
  if (allSelected) indices.forEach((i) => requiredLandmarksSelection.delete(i));
  else indices.forEach((i) => requiredLandmarksSelection.add(i));
  renderLandmarksSvg();
}

function initLandmarkPresets() {
  document.querySelectorAll(".landmarks-preset").forEach((btn) => {
    btn.addEventListener("click", () => toggleLandmarkPreset(btn.dataset.preset));
  });
}

function renderLandmarksSvg() {
  const svg = $("mon-landmarks-svg");
  if (!svg) return;
  const backend = activeLandmarkBackend();
  const map = landmarkMapForBackend(backend);
  const bones = map.bones
    .map(([a, b]) => {
      const p1 = map.points[a];
      const p2 = map.points[b];
      return `<line class="lm-bone" x1="${p1[0]}" y1="${p1[1]}" x2="${p2[0]}" y2="${p2[1]}" />`;
    })
    .join("");
  const dots = map.points
    .map(([x, y], i) => {
      const selected = requiredLandmarksSelection.has(i) ? " selected" : "";
      return `<circle class="lm-point${selected}" data-idx="${i}" cx="${x}" cy="${y}" r="9" tabindex="0" role="button" aria-label="Punto ${i + 1}" />`;
    })
    .join("");
  svg.innerHTML = `${bones}${dots}`;
  svg.querySelectorAll(".lm-point").forEach((pt) => {
    pt.addEventListener("click", () => {
      const idx = Number(pt.dataset.idx);
      if (requiredLandmarksSelection.has(idx)) requiredLandmarksSelection.delete(idx);
      else requiredLandmarksSelection.add(idx);
      renderLandmarksSvg();
    });
  });
}

async function updateMonitoringModelFields() {
  const placement = $("mon-model-placement")?.value || "host";
  const wrap = $("mon-pose-backend-wrap");
  const hint = $("mon-camera-model-hint");
  let loaded = false;
  let backend = null;
  try {
    const s = camStatusCache || (await api("/api/v1/camera/status", { silent: true }));
    camStatusCache = s;
    loaded = Boolean(s.model?.loaded && isModelDeviceReady(s.model));
    backend = s.model?.backend;
    monitoringCameraModelLoaded = loaded;
  } catch {
    loaded = Boolean(dashboardCache?.camera_model?.loaded);
    backend = dashboardCache?.camera_model?.backend;
    monitoringCameraModelLoaded = loaded;
  }
  const hideBackend = placement === "device" && loaded;
  if (wrap) {
    const selectLabel = wrap.querySelector("label");
    if (selectLabel) selectLabel.classList.toggle("hidden", hideBackend);
  }
  if (hint) {
    hint.classList.toggle("hidden", !hideBackend);
    if (hideBackend && backend) {
      hint.textContent = `Usando ${backend === "yolo" ? "YOLO" : "MediaPipe"} ya cargado en la cámara OAK.`;
    }
  }
  renderLandmarksSvg();
}

function setCameraPreviewSynthetic(active) {
  $("cam-panel-live")?.querySelector(".preview-wrap")?.classList.toggle("synthetic-warning", Boolean(active));
}

function getExportDestination(streamId) {
  const stream = EXPORT_STREAMS.find((s) => s.id === streamId);
  if (!stream) return "local";
  const checked = document.querySelector(`input[name="${stream.field}"]:checked`);
  return checked?.value || "local";
}

function updateExportEthernetUi() {
  let anyEthernet = false;
  for (const stream of EXPORT_STREAMS) {
    const dest = getExportDestination(stream.id);
    const row = document.querySelector(`.export-ethernet-row[data-ethernet-for="${stream.id}"]`);
    row?.classList.toggle("hidden", dest !== "ethernet");
    if (dest === "ethernet") anyEthernet = true;
  }
  $("mon-export-ethernet-panel")?.classList.toggle("hidden", !anyEthernet);
}

function populateEthernetDeviceSelects() {
  document.querySelectorAll(".export-eth-device").forEach((sel) => {
    const previous = sel.value;
    const options = ['<option value="">Selecciona dispositivo</option>'];
    for (const dev of exportEthernetDevices) {
      options.push(
        `<option value="${btEscape(dev.id)}">${btEscape(dev.label)} (${btEscape(dev.ip)})</option>`,
      );
    }
    sel.innerHTML = options.join("");
    sel.disabled = exportEthernetDevices.length === 0;
    if (previous && exportEthernetDevices.some((d) => d.id === previous)) sel.value = previous;
  });
}

function renderEthernetDeviceList() {
  const list = $("mon-export-eth-list");
  if (!list) return;
  if (!exportEthernetDevices.length) {
    list.innerHTML = "<li class='empty-item'>Ningún dispositivo — pulsa «Escanear red»</li>";
    return;
  }
  list.innerHTML = exportEthernetDevices
    .map(
      (dev) => `<li>
        <div><div class="name">${btEscape(dev.label)}</div><div class="meta">${btEscape(dev.ip)} · ${btEscape(dev.mac || "—")}</div></div>
        <span class="meta">${btEscape(dev.kind || "ethernet")}</span>
      </li>`,
    )
    .join("");
}

function loadDataExportSettings(dataExport = {}) {
  const form = $("monitoring-export-form");
  if (!form) return;
  for (const stream of EXPORT_STREAMS) {
    const cfg = dataExport[stream.id] || {};
    let dest = cfg.destination || "local";
    if (dest === "backend") dest = "server";
    const radio = form.querySelector(`input[name="${stream.field}"][value="${dest}"]`);
    if (radio) radio.checked = true;
    const select = form.querySelector(`.export-eth-device[data-stream="${stream.id}"]`);
    if (select && cfg.ethernet_device) select.value = cfg.ethernet_device;
  }
  if (Array.isArray(dataExport._ethernet_devices)) {
    exportEthernetDevices = dataExport._ethernet_devices;
    populateEthernetDeviceSelects();
    renderEthernetDeviceList();
  }
  updateExportEthernetUi();
}

function loadDatalakeSettings(dl = {}) {
  if ($("datalake-url")) $("datalake-url").value = dl.url || "";
  if ($("datalake-site-id")) $("datalake-site-id").value = dl.site_id || "hospital-a";
  if ($("datalake-api-key") && dl.api_key) $("datalake-api-key").value = dl.api_key;
}

function collectDatalakeSettings() {
  return {
    url: $("datalake-url")?.value?.trim() || "",
    api_key: $("datalake-api-key")?.value?.trim() || "",
    site_id: $("datalake-site-id")?.value?.trim() || "hospital-a",
  };
}

async function saveDatalakeSettings() {
  await saveSettings("monitoring", { datalake: collectDatalakeSettings() }, "NAS datalake guardado");
}

function collectDataExportSettings() {
  const out = { _ethernet_devices: exportEthernetDevices };
  for (const stream of EXPORT_STREAMS) {
    const select = document.querySelector(`.export-eth-device[data-stream="${stream.id}"]`);
    out[stream.id] = {
      destination: getExportDestination(stream.id),
      ethernet_device: select?.value || null,
    };
  }
  return out;
}

async function mockScanEthernetDevices() {
  const progress = $("mon-export-eth-progress");
  const statusEl = $("mon-export-eth-status");
  const btn = $("mon-export-eth-scan");
  progress?.classList.remove("hidden");
  statusEl?.classList.remove("hidden");
  if (statusEl) statusEl.textContent = "Escaneando dispositivos en la red local…";
  if (btn) btn.disabled = true;
  await new Promise((r) => setTimeout(r, 1400));
  exportEthernetDevices = [
    { id: "eth-nas-01", label: "NAS clínica", ip: "192.168.50.50", mac: "00:11:22:33:44:55", kind: "NAS" },
    { id: "eth-rec-02", label: "Grabador análisis", ip: "192.168.50.120", mac: "AA:BB:CC:DD:EE:01", kind: "Recorder" },
    { id: "eth-poe-03", label: "Estación PoE", ip: "169.254.1.10", mac: "DE:AD:BE:EF:00:01", kind: "Bridge" },
  ];
  populateEthernetDeviceSelects();
  renderEthernetDeviceList();
  if (statusEl) {
    statusEl.textContent = `${exportEthernetDevices.length} dispositivo(s) — selección simulada; volcado real vía backend/NAS en API /export/verify`;
  }
  progress?.classList.add("hidden");
  if (btn) btn.disabled = false;
  showToast("Escaneo Ethernet completado (simulación)", "ok");
}

function setExportProbeStatus(state, title, detail, raw) {
  const statusEl = $("mon-export-probe-status");
  const detailEl = $("mon-export-probe-detail");
  statusEl?.classList.remove("hidden");
  if (statusEl) {
    statusEl.textContent = title || "";
    statusEl.classList.toggle("text-ok", state === "ok");
    statusEl.classList.toggle("text-error", state === "error");
  }
  if (detailEl) {
    if (detail) {
      detailEl.textContent = detail;
      detailEl.classList.remove("hidden");
    } else {
      detailEl.classList.add("hidden");
      detailEl.textContent = "";
    }
    if (raw) {
      detailEl.textContent = typeof raw === "string" ? raw : JSON.stringify(raw, null, 2);
      detailEl.classList.remove("hidden");
    }
  }
}

async function runExportProbe() {
  const progress = $("mon-export-probe-progress");
  const btn = $("mon-export-probe-run");
  const duration = parseInt($("mon-export-probe-duration")?.value || "20", 10) || 20;
  progress?.classList.remove("hidden");
  if (btn) btn.disabled = true;
  setExportProbeStatus("checking", "Generando sesión de prueba y volcando…", "");
  try {
    await api("/api/v1/setup/settings", {
      method: "PATCH",
      body: JSON.stringify({ monitoring: { data_export: collectDataExportSettings() } }),
    });
    const r = await api("/api/v1/export/probe", {
      method: "POST",
      body: JSON.stringify({ duration_sec: duration }),
    });
    if (r.ok) {
      const steps = r.steps || {};
      const parts = Object.entries(steps)
        .filter(([k]) => k !== "cleanup")
        .map(([k, v]) => `${k}: ${v?.ok === false ? "FAIL" : "OK"}`);
      setExportProbeStatus(
        "ok",
        `Volcado OK (${r.probe_id || "probe"}) — ${parts.join(" · ") || "local"}`,
        r.detail || "",
        r,
      );
      showToast("Comprobación de volcado correcta", "ok");
    } else {
      setExportProbeStatus(
        "error",
        `Volcado con errores${r.failed_steps?.length ? `: ${r.failed_steps.join(", ")}` : ""}`,
        r.detail || "",
        r,
      );
      showToast(r.failed_steps?.[0] ? `Fallo en ${r.failed_steps[0]}` : "Error en volcado", "error");
    }
  } catch (err) {
    setExportProbeStatus("error", err.message || "Error de red", "");
    showToast(err.message || "Error comprobando volcado", "error");
  } finally {
    progress?.classList.add("hidden");
    if (btn) btn.disabled = false;
  }
}

function initMonitoringExportPanel() {
  const form = $("monitoring-export-form");
  if (!form) return;
  form.querySelectorAll('input[type="radio"][name^="export_"]').forEach((input) => {
    input.addEventListener("change", updateExportEthernetUi);
  });
  $("mon-export-eth-scan")?.addEventListener("click", () => {
    mockScanEthernetDevices().catch((err) => showToast(err.message, "error"));
  });
  $("mon-export-probe-run")?.addEventListener("click", () => {
    runExportProbe().catch((err) => showToast(err.message, "error"));
  });
  $("datalake-check")?.addEventListener("click", async () => {
    const out = $("datalake-check-result");
    try {
      await saveDatalakeSettings();
      const body = {
        ...collectDatalakeSettings(),
        create_test_batch: true,
      };
      const r = await api("/api/v1/export/nas/datalake/check", {
        method: "POST",
        body: JSON.stringify(body),
        silent: true,
      });
      if (out) {
        out.textContent = JSON.stringify(r, null, 2);
        out.classList.remove("hidden");
      }
      showToast(r.ok ? "NAS datalake: conexión OK" : r.error || "Fallo fase 1", r.ok ? "ok" : "error");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
  $("datalake-scan")?.addEventListener("click", async () => {
    const out = $("datalake-check-result");
    try {
      const r = await api("/api/v1/export/nas/datalake/scan", {
        method: "POST",
        body: JSON.stringify({ subnet: "192.168.7.0/24" }),
        silent: true,
      });
      if (r.found?.length && $("datalake-url") && ! $("datalake-url").value) {
        $("datalake-url").value = r.found[0].url;
      }
      if (out) {
        out.textContent = JSON.stringify(r, null, 2);
        out.classList.remove("hidden");
      }
      showToast(r.ok ? `${r.found.length} datalake encontrado(s)` : "Sin datalake en el escaneo", r.ok ? "ok" : "error");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
  $("datalake-upload-test")?.addEventListener("click", async () => {
    const out = $("datalake-upload-result");
    try {
      await saveDatalakeSettings();
      const r = await api("/api/v1/export/nas/datalake/upload-test", {
        method: "POST",
        body: "{}",
        silent: true,
      });
      if (out) {
        out.textContent = JSON.stringify(r, null, 2);
        out.classList.remove("hidden");
      }
      showToast(r.ok ? `MP4 subido — batch ${r.batch_id || "?"}` : r.error || "Fallo fase 2", r.ok ? "ok" : "error");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const patch = {
      data_export: collectDataExportSettings(),
      datalake: collectDatalakeSettings(),
      api_host: ($("mon-api-host")?.value || "nilomed.eu").trim(),
      enabled: monitoringEnabled,
    };
    await saveSettings("monitoring", patch, "Volcado de datos");
    await loadMonitoringTab({ silent: true });
  });
  updateExportEthernetUi();
  renderEthernetDeviceList();
}

function updateDashboardHero(d) {
  if ($("dash-node-id")) {
    $("dash-node-id").textContent = d.node_short_id || d.node_id || "—";
  }
  if ($("dash-temp")) {
    $("dash-temp").textContent = d.system?.temperature_label || "—";
  }
  if ($("dash-uptime")) {
    $("dash-uptime").textContent = d.system?.uptime_human || "—";
  }
}

function setMonitoringToggle(enabled) {
  monitoringEnabled = Boolean(enabled);
  const btn = $("mon-enabled-toggle");
  const hint = $("mon-toggle-hint");
  const label = $("mon-toggle-label");
  if (!btn) return;
  btn.setAttribute("aria-checked", monitoringEnabled ? "true" : "false");
  if (label) label.textContent = monitoringEnabled ? "ON" : "OFF";
  if (hint) {
    hint.textContent = monitoringEnabled
      ? "Activa — se registrarán datos según la configuración"
      : "Desactivada — no se registran datos";
  }
}

function renderMonitoringWindows() {
  const list = $("mon-windows-list");
  if (!list) return;
  list.innerHTML = monitoringWindows
    .map((win, idx) => {
      const dayChecks = MON_DAYS.map(
        (d) => `<label class="mon-day"><input type="checkbox" data-win="${idx}" data-day="${d.id}" ${win.days.includes(d.id) ? "checked" : ""} />${d.label}</label>`,
      ).join("");
      return `<div class="mon-window-item" data-index="${idx}">
        <header><span>Ventana ${idx + 1}</span>
          <button type="button" class="btn ghost mon-remove-window" data-index="${idx}">Eliminar</button>
        </header>
        <div class="mon-days">${dayChecks}</div>
        <div class="mon-window-times">
          <label>Desde <input type="time" class="mon-win-start" data-index="${idx}" value="${win.start_time || "09:00"}" /></label>
          <label>Hasta <input type="time" class="mon-win-end" data-index="${idx}" value="${win.end_time || "17:00"}" /></label>
        </div>
      </div>`;
    })
    .join("");

  list.querySelectorAll(".mon-day input").forEach((input) => {
    input.addEventListener("change", () => {
      const i = Number(input.dataset.win);
      const day = input.dataset.day;
      const days = new Set(monitoringWindows[i].days);
      if (input.checked) days.add(day);
      else days.delete(day);
      monitoringWindows[i].days = [...days];
    });
  });
  list.querySelectorAll(".mon-win-start").forEach((input) => {
    input.addEventListener("change", () => {
      monitoringWindows[Number(input.dataset.index)].start_time = input.value;
    });
  });
  list.querySelectorAll(".mon-win-end").forEach((input) => {
    input.addEventListener("change", () => {
      monitoringWindows[Number(input.dataset.index)].end_time = input.value;
    });
  });
  list.querySelectorAll(".mon-remove-window").forEach((btn) => {
    btn.addEventListener("click", () => {
      const i = Number(btn.dataset.index);
      monitoringWindows.splice(i, 1);
      if (!monitoringWindows.length) {
        monitoringWindows.push({ days: ["mon", "tue", "wed"], start_time: "09:00", end_time: "14:00" });
      }
      renderMonitoringWindows();
    });
  });
}

function toggleMonitoringScheduleFields(mode) {
  const isWeekly = mode === "weekly_windows" || mode === "fixed_window";
  $("mon-period-fields")?.classList.toggle("hidden", !isWeekly);
  $("mon-windows-section")?.classList.toggle("hidden", !isWeekly);
}

function collectMonitoringWindowsFromDom() {
  return monitoringWindows.map((w) => ({
    days: [...(w.days || [])],
    start_time: w.start_time || "09:00",
    end_time: w.end_time || "17:00",
  }));
}

let mqttListenAbort = null;
let mqttListening = false;
let mqttCodesLoaded = false;

function setMqttToggle(enabled) {
  const on = Boolean(enabled);
  const btn = $("mqtt-enabled-toggle");
  const hint = $("mqtt-status-hint");
  const label = $("mqtt-toggle-label");
  const hidden = $("mqtt-form")?.elements?.enabled;
  if (hidden) hidden.checked = on;
  if (btn) btn.setAttribute("aria-checked", on ? "true" : "false");
  if (label) label.textContent = on ? "ON" : "OFF";
  if (hint) {
    hint.textContent = on
      ? "Activo — publica eventos y escucha comandos al reiniciar el servicio si cambias credenciales"
      : "Desactivado — no publica ni escucha comandos";
  }
}

function setMqttConnectionPill(mqtt) {
  const pill = $("mqtt-connection-pill");
  if (!pill) return;
  if (!mqtt?.enabled) {
    pill.dataset.state = "off";
    pill.textContent = "MQTT deshabilitado";
    return;
  }
  if (mqtt.mock) {
    pill.dataset.state = "mock";
    pill.textContent = "Modo simulación (mock)";
    return;
  }
  if (mqtt.connected) {
    pill.dataset.state = "on";
    pill.textContent = "Conectado al broker";
    return;
  }
  pill.dataset.state = "warn";
  pill.textContent = mqtt.last_error ? `Sin conexión — ${mqtt.last_error}` : "Sin conexión al broker";
}

function renderMqttChannelCards(d) {
  const el = $("mqtt-channel-cards");
  if (!el) return;
  const cmd = d.mqtt?.subscribe_topic || `nilo/commands/${d.node_short_id || ""}`;
  const events = d.mqtt?.events_topic || `nilo/nodes/${d.mqtt?.mac_compact || "…"}/events`;
  const mac = d.mqtt?.mac_address || "—";
  const nodeId = d.node_short_id || "—";
  el.innerHTML = `
    <article class="mqtt-channel-card mqtt-channel-card--events">
      <span class="mqtt-channel-badge">Eventos → backend</span>
      <code class="mqtt-channel-topic">${btEscape(events)}</code>
      <p class="hint sm">Notificaciones con <code>code</code> (MAC: ${btEscape(mac)}).</p>
      <button type="button" class="btn ghost sm mqtt-use-topic" data-topic="${btEscape(events)}">Usar en broker</button>
    </article>
    <article class="mqtt-channel-card mqtt-channel-card--cmd">
      <span class="mqtt-channel-badge">Comandos ← backend</span>
      <code class="mqtt-channel-topic">${btEscape(cmd)}</code>
      <p class="hint sm">Órdenes remotas · nodo ${btEscape(nodeId)}.</p>
      <button type="button" class="btn ghost sm mqtt-use-topic" data-topic="${btEscape(cmd)}">Usar en broker</button>
    </article>`;

  el.querySelectorAll(".mqtt-use-topic").forEach((btn) => {
    btn.addEventListener("click", () => {
      const topicEl = $("mqtt-broker-topic");
      if (!topicEl) return;
      topicEl.value = btn.getAttribute("data-topic") || "";
      topicEl.dataset.userEdited = "1";
      showToast("Canal copiado al panel Broker", "ok");
    });
  });

  const topicInput = $("mqtt-broker-topic");
  const msgInput = $("mqtt-broker-message");
  if (topicInput && !topicInput.dataset.userEdited) {
    topicInput.value = events;
  }
  if (msgInput && !msgInput.dataset.userEdited && d.mqtt?.mac_address) {
    msgInput.value = JSON.stringify(
      {
        code: "storage.nas_limit",
        message: "Prueba manual",
        trace: null,
        occurred_at: new Date().toISOString(),
        meta: { test: true },
        mac_address: d.mqtt.mac_address,
      },
      null,
      2,
    );
  }
}

async function ensureMqttCodesSelect() {
  const sel = $("mqtt-test-code");
  if (!sel || mqttCodesLoaded) return;
  try {
    const r = await api("/api/v1/setup/mqtt/notification-codes", { silent: true });
    const codes = r.codes || [];
    sel.innerHTML = codes
      .map((row) => `<option value="${btEscape(row.code)}">${btEscape(row.code)}</option>`)
      .join("");
    mqttCodesLoaded = true;
  } catch {
    sel.innerHTML = '<option value="nas.video_registered">nas.video_registered</option>';
  }
}

function mqttBrokerFieldsFromForm() {
  const form = $("mqtt-form");
  if (!form) return {};
  const patch = formToPatch(form);
  patch.use_tls = form.elements.use_tls?.checked ?? false;
  return patch;
}

function stopMqttListen() {
  mqttListening = false;
  if (mqttListenAbort) {
    mqttListenAbort.abort();
    mqttListenAbort = null;
  }
  const btn = $("mqtt-broker-listen");
  if (btn) {
    btn.textContent = "Recibir";
    btn.classList.remove("primary", "test-btn-stop");
    btn.classList.add("secondary");
  }
}

function appendMqttListenLog(line) {
  const log = $("mqtt-listen-log");
  if (!log) return;
  log.classList.remove("hidden");
  const stamp = new Date().toLocaleTimeString();
  const text =
    line.type === "message"
      ? `[${stamp}] ${line.topic}\n${line.payload}\n`
      : `[${stamp}] ${line.type}${line.error ? ": " + line.error : ""}\n`;
  log.textContent += text;
  log.scrollTop = log.scrollHeight;
}

async function loadDashboard(options = {}) {
  const { silent = false } = options;
  await probeBluetoothState({ silent: true });
  const d = await api("/api/v1/setup/dashboard", {
    silent,
    successMessage: silent ? null : "Resumen actualizado",
  });
  dashboardCache = d;
  $("node-id").textContent = d.node_short_id || d.node_id;
  updateDashboardHero(d);
  try {
    audioStatusCache = await api("/api/v1/audio/status", { silent: true });
  } catch {
    audioStatusCache = { bluetooth: d.bluetooth, usb_inputs: [] };
  }

  const camPresent = cameraStatusPresentation(d.camera);
  const camCls = camPresent.statClass;
  const camLabel = camPresent.label;
  const btPresent = audioStatusPresentation({ bluetooth: d.bluetooth, usb_inputs: d.audio?.usb_inputs });

  const wifiActive = d.wifi.running || d.wifi.host_ap_detected;
  $("dashboard-cards").innerHTML = [
    statCard("Camera AI", camLabel, camCls),
    statCard("WiFi AP", wifiActive ? d.wifi.ssid : "Parado", wifiActive ? "stat-ok" : "stat-warn"),
    statCard("Audio", btPresent.label, btPresent.pillOn ? "stat-ok" : btPresent.statClass || ""),
    statCard("MQTT", d.mqtt?.connected ? "Conectado" : "Off", d.mqtt?.connected ? "stat-ok" : "stat-off"),
    statCard("Modelo pose", d.camera_model?.loaded ? (d.camera_model.backend || "OK") : "Sin cargar", d.camera_model?.loaded ? "stat-ok" : "stat-off"),
  ].join("");

  const wifiRows = [
    ["SSID", d.wifi.ssid || "—"],
    ["IP AP", d.wifi.ap_ip],
    ["Estado", wifiStateLabel(d.wifi)],
    ["Backend", d.wifi.backend || "—"],
    ["Mock", d.wifi.mock ? "Sí" : "No"],
  ];
  if (d.wifi.error) wifiRows.push(["Error", d.wifi.error]);
  $("wifi-status").innerHTML = wifiRows.map(([k, v]) => `<div><span>${k}</span><span>${v}</span></div>`).join("");

  setMqttConnectionPill(d.mqtt);
  renderMqttChannelCards(d);
  ensureMqttCodesSelect().catch(() => {});

  await loadSettingsForms();
}

function setCamBanner(message, type = "ok") {
  const el = $("cam-banner");
  if (!message) {
    el.classList.add("hidden");
    el.textContent = "";
    return;
  }
  el.textContent = message;
  el.className = `status-banner ${type}`;
  el.classList.remove("hidden");
}

function updateCamConnectionIcon(s) {
  const icon = $("cam-connection-icon");
  const label = $("cam-connection-label");
  const hint = $("cam-connection-hint");
  if (!icon || !label || !hint) return;

  const hardware = isCameraHardwareLinked(s);
  const state = hardware ? s.connection_state || "disconnected" : "disconnected";
  icon.className = `cam-icon ${state}`;
  if (state === "connected") {
    label.textContent = "Conectada";
  } else {
    label.textContent = CAM_STATE_LABELS[state] || state;
  }

  if (state === "connected") {
    icon.textContent = "●";
    hint.textContent = `OAK (${s.connected_device_id || "—"}) — Capturar RGB o ToF`;
  } else if (s.connection_state === "connecting") {
    icon.textContent = "◌";
    hint.textContent = "Estableciendo enlace con la cámara…";
  } else if (s.connection_state === "error") {
    icon.textContent = "✕";
    hint.textContent = s.last_error || "Revisa PoE/USB e IP de la cámara";
  } else {
    icon.textContent = "○";
    hint.textContent = "Detectar → Conectar → Capturar RGB o ToF";
  }
}

function updateCamConnectButton(s) {
  const btn = $("cam-connect");
  if (!btn) return;
  const state = s.connection_state || "disconnected";
  if (state === "connected") {
    btn.textContent = "Refrescar";
    btn.className = "btn secondary";
  } else if (state === "connecting") {
    btn.textContent = "Conectando…";
    btn.className = "btn primary";
    btn.disabled = true;
    return;
  } else {
    btn.textContent = "Conectar";
    btn.className = "btn primary";
  }
  btn.disabled = false;
}

function renderCameraStatusSummary(s) {
  camStatusCache = s;
  const linked = isCameraHardwareLinked(s);
  const state = linked
    ? CAM_STATE_LABELS[s.connection_state] || s.connection_state
    : CAM_STATE_LABELS.disconnected;
  const rows = [
    ["Estado", state],
    ["DepthAI", s.depthai_available ? "Disponible" : "No instalado / no detectado"],
    ["Modo pipeline", s.pipeline_mode],
    ["Dispositivo", s.connected_device_id || "—"],
    ["Cámaras encontradas", String(s.available_devices?.length ?? 0)],
  ];
  if (s.model?.loaded) {
    rows.push(["Modelo cargado", `${s.model.backend} (${s.model.placement})`]);
  }
  if (s.preview_synthetic) rows.push(["Vista previa", "Sintética (sin frames OAK)"]);
  if (s.last_error) rows.push(["Último error", s.last_error]);
  $("cam-status-summary").innerHTML = rows
    .map(([k, v]) => `<div><span>${k}</span><span>${v}</span></div>`)
    .join("");

  updateCamConnectionIcon(s);
  updateCamConnectButton(s);
  renderModelStatus(s.model);

  if (linked && s.connection_state === "connected") {
    setCameraPreviewSynthetic(false);
    setCamBanner(`OAK conectada (${s.connected_device_id || "—"}) — captura bajo demanda`, "ok");
  } else if (s.connection_state === "connected" && !linked) {
    setCameraPreviewSynthetic(false);
    setCamBanner("", "warn");
    $("cam-banner")?.classList.add("hidden");
  } else if (s.connection_state === "error") {
    setCameraPreviewSynthetic(false);
    setCamBanner(s.last_error || "Error al conectar la cámara", "err");
  } else if (s.connection_state === "connecting") {
    setCameraPreviewSynthetic(false);
    setCamBanner("Conectando con la cámara…", "warn");
  } else {
    setCameraPreviewSynthetic(false);
    setCamBanner("", "warn");
    $("cam-banner").classList.add("hidden");
  }
}

async function showPreviewFromBlob(blob, { notify = false, message = "Frame capturado" } = {}) {
  const img = $("cam-preview");
  const ph = $("cam-preview-placeholder");
  if (img.dataset.objectUrl) URL.revokeObjectURL(img.dataset.objectUrl);
  const url = URL.createObjectURL(blob);
  img.dataset.objectUrl = url;
  img.src = url;
  img.classList.remove("hidden");
  ph.classList.add("hidden");
  if (notify) showToast(message, "ok");
  return true;
}

async function showPreviewFromResponse(res, { notify = false, message = "Frame capturado" } = {}) {
  const img = $("cam-preview");
  const ph = $("cam-preview-placeholder");
  if (res.ok) {
    const blob = await res.blob();
    return showPreviewFromBlob(blob, { notify, message });
  }
  img.classList.add("hidden");
  ph.classList.remove("hidden");
  const err = await res.json().catch(() => ({}));
  const msg = typeof err.detail === "string" ? err.detail : "Sin frame disponible";
  ph.textContent = msg;
  if (notify) showToast(msg, "error");
  return false;
}

function clearCameraPreview(message = "Sin captura — conecta la cámara y pulsa «Capturar RGB» o «Capturar ToF»") {
  const img = $("cam-preview");
  const ph = $("cam-preview-placeholder");
  if (img?.dataset.objectUrl) URL.revokeObjectURL(img.dataset.objectUrl);
  if (img) {
    img.classList.add("hidden");
    img.removeAttribute("src");
    delete img.dataset.objectUrl;
  }
  if (ph) {
    ph.classList.remove("hidden");
    ph.textContent = message;
  }
}

function applyCameraStatusPayload(s) {
  $("cam-status").textContent = JSON.stringify(s, null, 2);
  renderCameraStatusSummary(s);
}

async function loadCameraStatus(options = {}) {
  const { silent = false } = options;
  const s = await api("/api/v1/camera/status", { silent });
  applyCameraStatusPayload(s);
  return s;
}

function toggleMonitoringWindowFields(mode) {
  toggleMonitoringScheduleFields(mode);
}

async function loadMonitoringTab(options = {}) {
  const merged = await loadSettingsForms();
  const mon = normalizeMonitoringSettings(merged.monitoring || {});
  $("monitoring-summary").textContent = JSON.stringify(mon, null, 2);
  toggleMonitoringScheduleFields(mon.schedule_mode || "always");
  setMonitoringToggle(mon.enabled);
  await updateMonitoringModelFields();
  await updateMonitoringOverview(mon, options);
}

async function updateMonitoringOverview(mon, options = {}) {
  await probeBluetoothState({ silent: true });
  const dash = await api("/api/v1/setup/dashboard", { silent: true, ...options });
  dashboardCache = dash;
  const enabled = Boolean(mon?.enabled);
  const recPill = $("mon-pill-recording");
  recPill?.setAttribute("data-state", enabled ? "on" : "off");
  if ($("mon-pill-recording-val")) $("mon-pill-recording-val").textContent = enabled ? "Activa" : "Off";

  const camPresent = cameraStatusPresentation(dash.camera);
  $("mon-pill-camera")?.setAttribute("data-state", camPresent.pillOn ? "on" : "off");
  if ($("mon-pill-camera-val")) $("mon-pill-camera-val").textContent = camPresent.label;

  const btPresent = audioStatusPresentation(audioStatusCache || { bluetooth: dash.bluetooth });
  $("mon-pill-audio")?.setAttribute("data-state", btPresent.pillOn ? "on" : "off");
  if ($("mon-pill-audio-val")) $("mon-pill-audio-val").textContent = btPresent.label;

  const exports = mon.data_export || {};
  const vals = Object.values(exports);
  const remote = vals.some((v) => v === "server" || v === "nas");
  $("mon-pill-export")?.setAttribute("data-state", remote ? "on" : "off");
  if ($("mon-pill-export-val")) {
    $("mon-pill-export-val").textContent = remote ? "Remoto" : "Local";
  }
}

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("login-error").classList.add("hidden");
  try {
    const data = await api("/api/v1/setup/login", {
      method: "POST",
      body: JSON.stringify({
        username: $("username").value.trim(),
        password: $("password").value,
      }),
      headers: {},
      jsonBody: true,
      successMessage: "Sesión iniciada",
    });
    localStorage.setItem(TOKEN_KEY, data.token);
    $("login-screen").classList.add("hidden");
    $("app").classList.remove("hidden");
    await loadDashboard({ silent: true });
  } catch (err) {
    $("login-error").textContent = err.message;
    $("login-error").classList.remove("hidden");
    showToast(err.message || "Error de inicio de sesión", "error");
  }
});

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => showTab(btn.dataset.tab));
});

document.querySelectorAll("[data-goto]").forEach((btn) => {
  btn.addEventListener("click", () => showTab(btn.dataset.goto));
});

$("logout-btn-top").addEventListener("click", () => {
  showToast("Sesión cerrada", "ok");
  logout();
});
$("theme-toggle")?.addEventListener("click", toggleTheme);
$("theme-toggle-login")?.addEventListener("click", toggleTheme);

$("dash-refresh").addEventListener("click", () => {
  loadDashboard().catch(() => logout());
});

$("wifi-restart").addEventListener("click", async () => {
  await api("/api/v1/wifi/restart", { method: "POST", successMessage: "WiFi reiniciado" });
  await loadDashboard({ silent: true });
});

$("wifi-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveSettings("wifi", formToPatch(e.target), "WiFi");
  await loadDashboard({ silent: true });
});

$("camera-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveSettings("camera", formToPatch(e.target), "Cámara");
  await loadCameraStatus({ silent: true });
});

$("bt-reconnect-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveSettings("bluetooth", formToPatch(e.target), "Reconexión automática");
});

$("cam-record-rgb")?.addEventListener("change", () => {
  saveCameraRecordingToggles().catch((err) => showToast(err.message, "error"));
});
$("cam-record-tof")?.addEventListener("change", () => {
  saveCameraRecordingToggles().catch((err) => showToast(err.message, "error"));
});

$("mqtt-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const patch = formToPatch(e.target);
  patch.use_tls = e.target.elements.use_tls?.checked ?? false;
  patch.enabled = e.target.elements.enabled?.checked ?? false;
  await saveSettings("mqtt", patch, "MQTT");
  showToast("Broker guardado — reinicia el servicio si cambiaste credenciales", "ok");
});

$("mqtt-enabled-toggle")?.addEventListener("click", async () => {
  const form = $("mqtt-form");
  const hidden = form?.elements?.enabled;
  const next = !(hidden?.checked);
  setMqttToggle(next);
  try {
    await saveSettings("mqtt", { enabled: next }, next ? "MQTT activado" : "MQTT desactivado");
    await loadDashboard({ silent: true });
  } catch (err) {
    setMqttToggle(!next);
    showToast(err.message, "error");
  }
});

$("mqtt-channels-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveSettings("mqtt", formToPatch(e.target), "Plantillas de canal");
  await loadDashboard({ silent: true });
});

async function openMqttCodesModal() {
  const modal = $("mqtt-codes-modal");
  const tbody = $("mqtt-codes-tbody");
  if (!modal || !tbody) return;
  try {
    const r = await api("/api/v1/setup/mqtt/notification-codes", { silent: true });
    tbody.innerHTML = (r.codes || [])
      .map(
        (row) =>
          `<tr><td><code>${btEscape(row.code)}</code></td><td>${btEscape(row.description || "")}</td></tr>`,
      )
      .join("");
    modal.classList.remove("hidden");
  } catch (err) {
    showToast(err.message, "error");
  }
}

function closeMqttCodesModal() {
  $("mqtt-codes-modal")?.classList.add("hidden");
}

$("mqtt-show-codes")?.addEventListener("click", () => openMqttCodesModal());
$("mqtt-codes-close")?.addEventListener("click", () => closeMqttCodesModal());
$("mqtt-codes-modal")?.addEventListener("click", (e) => {
  if (e.target?.id === "mqtt-codes-modal") closeMqttCodesModal();
});

$("mqtt-prueba-send")?.addEventListener("click", async () => {
  const resultEl = $("mqtt-prueba-result");
  const code = $("mqtt-test-code")?.value || "nas.video_registered";
  const message = $("mqtt-test-message")?.value?.trim() || "Prueba desde portal NILO-Node";
  if (resultEl) {
    resultEl.classList.remove("hidden");
    resultEl.textContent = "Enviando…";
  }
  try {
    const r = await api("/api/v1/setup/mqtt/test-publish", {
      method: "POST",
      body: JSON.stringify({ code, message, meta: { portal_test: true } }),
    });
    if (resultEl) {
      resultEl.textContent = r.mock
        ? `Simulado → ${r.topic}`
        : `Enviado → ${r.topic}`;
    }
    showToast(r.mock ? "Notificación simulada (mock)" : "Notificación enviada", "ok");
  } catch (err) {
    if (resultEl) resultEl.textContent = err.message;
    showToast(err.message, "error");
  }
});

$("mqtt-broker-topic")?.addEventListener("input", (e) => {
  e.target.dataset.userEdited = "1";
});
$("mqtt-broker-message")?.addEventListener("input", (e) => {
  e.target.dataset.userEdited = "1";
});

$("mqtt-broker-send")?.addEventListener("click", async () => {
  const topic = $("mqtt-broker-topic")?.value?.trim();
  const message = $("mqtt-broker-message")?.value ?? "";
  if (!topic) {
    showToast("Indica un canal (topic)", "error");
    return;
  }
  try {
    const r = await api("/api/v1/setup/mqtt/publish", {
      method: "POST",
      body: JSON.stringify({ ...mqttBrokerFieldsFromForm(), topic, message }),
    });
    showToast(r.mock ? "Mensaje simulado (mock)" : `Publicado en ${topic}`, "ok");
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("mqtt-broker-listen")?.addEventListener("click", async () => {
  if (mqttListening) {
    stopMqttListen();
    showToast("Escucha detenida", "ok");
    return;
  }
  const topic = $("mqtt-broker-topic")?.value?.trim();
  if (!topic) {
    showToast("Indica un canal para escuchar", "error");
    return;
  }
  const log = $("mqtt-listen-log");
  if (log) {
    log.classList.remove("hidden");
    log.textContent = "";
  }
  const btn = $("mqtt-broker-listen");
  mqttListening = true;
  if (btn) {
    btn.textContent = "Parar escucha";
    btn.classList.remove("secondary");
    btn.classList.add("primary", "test-btn-stop");
  }
  mqttListenAbort = new AbortController();
  try {
    const res = await fetch("/api/v1/setup/mqtt/listen", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ ...mqttBrokerFieldsFromForm(), topic, timeout_sec: 600 }),
      signal: mqttListenAbort.signal,
    });
    if (res.status === 401) {
      logout();
      throw new Error("Sesión expirada");
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(typeof err.detail === "string" ? err.detail : res.statusText);
    }
    const reader = res.body?.getReader();
    if (!reader) throw new Error("Escucha no soportada en este navegador");
    const dec = new TextDecoder();
    let buf = "";
    while (mqttListening) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const lines = buf.split("\n");
      buf = lines.pop() || "";
      for (const line of lines) {
        if (!line.trim()) continue;
        try {
          appendMqttListenLog(JSON.parse(line));
        } catch {
          appendMqttListenLog({ type: "raw", payload: line });
        }
      }
    }
  } catch (err) {
    if (err.name !== "AbortError") showToast(err.message || "Error en escucha", "error");
  } finally {
    stopMqttListen();
  }
});

$("mqtt-test-connection")?.addEventListener("click", async () => {
  const form = $("mqtt-form");
  const patch = formToPatch(form);
  patch.use_tls = form.elements.use_tls?.checked ?? false;
  const resultEl = $("mqtt-test-result");
  if (resultEl) {
    resultEl.classList.remove("hidden", "ok", "err");
    resultEl.textContent = "Probando broker…";
  }
  try {
    const r = await api("/api/v1/setup/mqtt/test-connection", {
      method: "POST",
      body: JSON.stringify(patch),
      silent: true,
    });
    if (resultEl) {
      resultEl.classList.toggle("ok", Boolean(r.ok));
      resultEl.classList.toggle("err", !r.ok);
      resultEl.textContent = r.ok
        ? `✓ Conexión correcta (${r.broker})`
        : `✕ ${r.error || "No se pudo conectar"}`;
    }
    if (r.ok) showToast("Conexión MQTT correcta", "ok");
  } catch (err) {
    if (resultEl) {
      resultEl.classList.add("err");
      resultEl.textContent = `✕ ${err.message}`;
    }
  }
});

$("cam-refresh-check")?.addEventListener("click", async () => {
  const btn = $("cam-refresh-check");
  const msgEl = $("cam-probe-message");
  if (btn) btn.disabled = true;
  try {
    const probe = await api("/api/v1/camera/probe", {
      method: "POST",
      body: "{}",
      silent: true,
    });
    const status = probe.status
      ? { ...probe.status, model: probe.model ?? probe.status.model }
      : null;
    if (status) applyCameraStatusPayload(status);
    else await loadCameraStatus({ silent: true });

    if (msgEl) {
      msgEl.textContent = probe.message || "";
      msgEl.classList.remove("hidden");
    }
    const pres = cameraStatusPresentation(status || probe.status || {});
    const suffix = probe.reconciled ? " · sesión local cerrada" : "";
    showToast(`${pres.label}${suffix}`, pres.pillOn ? "ok" : "error");
    dashboardCache = null;
  } catch (err) {
    showToast(err.message || "Error comprobando OAK", "error");
    if (msgEl) {
      msgEl.textContent = err.message || "";
      msgEl.classList.remove("hidden");
    }
  } finally {
    if (btn) btn.disabled = false;
  }
});

$("cam-discover").addEventListener("click", async () => {
  try {
    const r = await api("/api/v1/camera/discover", { successMessage: "Escaneo completado" });
    const n = r.devices?.length ?? 0;
    if (n === 0) {
      showToast("No se encontró ninguna cámara OAK", "error");
      setCamBanner(
        r.depthai_available
          ? "DepthAI OK pero sin dispositivos — revisa USB/PoE e IP"
          : "DepthAI no disponible en el contenedor",
        "warn",
      );
    } else {
      const names = r.devices.map((d) => d.device_id).join(", ");
      showToast(`${n} cámara(s) encontrada(s)`, "ok");
      setCamBanner(`Encontradas ${n}: ${names}`, "ok");
    }
    $("cam-status").textContent = JSON.stringify(r, null, 2);
    await loadCameraStatus({ silent: true });
  } catch (err) {
    setCamBanner(`Detectar: ${err.message}`, "err");
  }
});

$("cam-connect").addEventListener("click", async () => {
  const btn = $("cam-connect");
  try {
    if (camStatusCache?.connection_state === "connected") {
      await api("/api/v1/camera/refresh", {
        method: "POST",
        body: "{}",
        successMessage: "Estado actualizado",
      });
    } else {
      btn.disabled = true;
      btn.textContent = "Conectando…";
      const s = await api("/api/v1/camera/connect", {
        method: "POST",
        body: "{}",
      });
      if (s.connection_state === "error") {
        showToast(s.last_error || "Error al conectar", "error");
        setCamBanner(s.last_error || "Error al conectar", "err");
      } else if (s.connection_state === "connected") {
        showToast(
          s.pipeline_mode === "mock" ? "Conectado (modo mock)" : "Cámara conectada correctamente",
          "ok",
        );
      }
    }
    await loadCameraStatus({ silent: true });
  } catch (err) {
    setCamBanner(`Conectar: ${err.message}`, "err");
  } finally {
    if (camStatusCache) updateCamConnectButton(camStatusCache);
  }
});

async function captureSnapshot(stream, label) {
  const maxAttempts = 4;
  let lastError = null;
  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    try {
      if (attempt > 1) {
        setCamBanner(`Esperando frames (${attempt}/${maxAttempts})…`, "warn");
        await new Promise((r) => setTimeout(r, 1200));
      }
      const res = await apiRequest(`/api/v1/camera/snapshot?stream=${stream}`, {
        method: "POST",
        jsonBody: false,
        silent: attempt < maxAttempts,
      });
      const ok = await showPreviewFromResponse(res, { notify: false, message: `${label} capturado` });
      if (ok) {
        if (camStatusCache?.preview_synthetic) {
          setCamBanner(
            `${label} capturado (placeholder sintético) — la cámara no entrega imagen real`,
            "err",
          );
          setCameraPreviewSynthetic(true);
          showToast("Captura sintética — revisa conexión PoE/IP de la OAK", "error");
        } else {
          setCamBanner(`${label} capturado correctamente`, "ok");
          setCameraPreviewSynthetic(false);
        }
        await loadCameraStatus({ silent: true });
        return;
      }
    } catch (err) {
      lastError = err;
      const retryable = /sin frame|no hay frame|sin respuesta/i.test(String(err.message || ""));
      if (!retryable || attempt === maxAttempts) break;
    }
  }
  const msg = lastError?.message || `Sin ${label} disponible — la cámara puede necesitar unos segundos tras conectar`;
  setCamBanner(msg, "err");
  showToast(msg, "error");
  await loadCameraStatus({ silent: true });
}

$("cam-snapshot-rgb").addEventListener("click", () => captureSnapshot("rgb", "Frame RGB"));
$("cam-snapshot-tof").addEventListener("click", () => captureSnapshot("tof", "Frame ToF"));

$("cam-disconnect").addEventListener("click", async () => {
  await api("/api/v1/camera/disconnect", {
    method: "POST",
    successMessage: "Cámara desconectada",
  });
  clearCameraPreview("Desconectada");
  await loadCameraStatus({ silent: true });
});

$("cam-model-action").addEventListener("click", async () => {
  const btn = $("cam-model-action");
  const loaded = Boolean(btn?.dataset.loadedMode);
  if (loaded) {
    try {
      const r = await api("/api/v1/camera/model/unload", {
        method: "POST",
        body: "{}",
        successMessage: "Modelo descargado",
      });
      renderModelStatus(r);
      $("cam-model-test-json")?.classList.add("hidden");
      $("cam-model-test-preview")?.classList.add("hidden");
      $("cam-model-test-placeholder")?.classList.remove("hidden");
      await loadCameraStatus({ silent: true });
    } catch (err) {
      setCamBanner(`Limpiar modelo: ${err.message}`, "err");
    }
    return;
  }
  const backend = getCamModelBackend();
  const placement = backend === "yolo" ? "device" : "host";
  setModelLoading(true);
  try {
    const r = await api("/api/v1/camera/model/load", {
      method: "POST",
      body: JSON.stringify({ backend, placement }),
      successMessage: "Modelo procesado",
    });
    renderModelStatus(r);
    if (r.loaded && !isModelDeviceReady(r) && r.placement === "device" && backend === "yolo") {
      showToast(r.message || "YOLO en CPU; blob Myriad pendiente", "warn");
    } else if (r.loaded && isModelInferenceReady(r)) {
      showToast("Modelo listo — puedes pulsar Comprobar", "ok");
    } else if (!isModelInferenceReady(r)) {
      showToast(r.message || "Modelo preparado pero incompleto para OAK", "warn");
    }
    await loadCameraStatus({ silent: true });
    await saveSettings("camera", { pose_backend: backend }, "Backend de pose");
  } catch (err) {
    setCamBanner(`Cargar modelo: ${err.message}`, "err");
  } finally {
    setModelLoading(false);
  }
});

$("cam-model-test").addEventListener("click", async () => {
  try {
    const r = await api("/api/v1/camera/pose-test", {
      method: "POST",
      body: "{}",
    });
    if (r.annotated_jpeg_base64) {
      const raw = atob(r.annotated_jpeg_base64);
      const bytes = new Uint8Array(raw.length);
      for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
      await showModelTestPreview(new Blob([bytes], { type: "image/jpeg" }));
    }
    const details = { ...r };
    delete details.annotated_jpeg_base64;
    const jsonEl = $("cam-model-test-json");
    if (jsonEl) {
      jsonEl.textContent = JSON.stringify(details, null, 2);
      jsonEl.classList.remove("hidden");
    }

    if (!r.engine_available) {
      showToast(r.error || "Motor de pose no disponible en el contenedor", "error");
    } else {
      const n = r.landmarks_detected ?? 0;
      const backend = r.model?.backend || r.engine_id || "modelo";
      const msg = r.pose_detected
        ? `${backend} OK — ${n} landmarks detectados`
        : r.message || `${backend} OK — sin cuerpo visible en el frame`;
      showToast(msg, r.pose_detected ? "ok" : "warn");
    }
    await loadCameraStatus({ silent: true });
  } catch (err) {
    setCamBanner(`Probar modelo: ${err.message}`, "err");
  }
});

$("mon-schedule-mode")?.addEventListener("change", (e) => {
  toggleMonitoringScheduleFields(e.target.value);
});

$("mon-add-window")?.addEventListener("click", () => {
  monitoringWindows.push({ days: ["mon", "tue", "wed"], start_time: "09:00", end_time: "14:00" });
  renderMonitoringWindows();
});

$("mon-enabled-toggle")?.addEventListener("click", async () => {
  const next = !monitoringEnabled;
  const msg = next
    ? "¿Activar la monitorización? Se registrarán datos según la configuración guardada."
    : "¿Desactivar la monitorización? Dejará de registrar datos.";
  if (!window.confirm(msg)) return;
  try {
    await saveSettings("monitoring", { enabled: next }, next ? "Monitorización activada" : "Monitorización desactivada");
    setMonitoringToggle(next);
    showToast(next ? "Monitorización activada" : "Monitorización desactivada", "ok");
    await loadMonitoringTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("mon-health-check")?.addEventListener("click", async () => {
  const host = ($("mon-api-host")?.value || "nilomed.eu").trim();
  const resultEl = $("mon-health-result");
  if (resultEl) {
    resultEl.classList.remove("hidden", "ok", "err");
    resultEl.textContent = "Comprobando conexión…";
  }
  try {
    const r = await api("/api/v1/setup/monitoring/health-check", {
      method: "POST",
      body: JSON.stringify({ host }),
      silent: true,
    });
    if (resultEl) {
      resultEl.classList.remove("hidden");
      resultEl.classList.toggle("ok", Boolean(r.ok));
      resultEl.classList.toggle("err", !r.ok);
      if (r.ok) {
        showToast(`Health OK (${r.status_code})`, "ok");
        resultEl.textContent = `✓ ${r.status_code} en ${r.url}`;
      } else {
        const tried = (r.attempts || []).join(" · ");
        resultEl.textContent = `✕ ${r.error || "No responde"}${tried ? `\nProbado: ${tried}` : ""}`;
        showToast(r.error || "El remoto no respondió 200", "error");
      }
    }
    if (r.ok) {
      const saveHost = r.api_base || host.replace(/\/health\/?$/i, "").replace(/\/api\/health\/?$/i, "");
      await saveSettings("monitoring", { api_host: saveHost }, "Host API guardado");
      if ($("mon-api-host") && r.api_base) $("mon-api-host").value = r.api_base;
    }
  } catch (err) {
    if (resultEl) {
      resultEl.classList.add("err");
      resultEl.classList.remove("ok");
      resultEl.textContent = `✕ ${err.message}`;
    }
  }
});

$("monitoring-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const patch = formToPatch(e.target);
  if (patch.period_start) patch.period_start = datetimeLocalToIso(patch.period_start);
  if (patch.period_end) patch.period_end = datetimeLocalToIso(patch.period_end);
  patch.windows = collectMonitoringWindowsFromDom();
  patch.api_host = ($("mon-api-host")?.value || "nilomed.eu").trim();
  patch.enabled = monitoringEnabled;
  await saveSettings("monitoring", patch, "Intervalos de monitorización");
  await loadMonitoringTab({ silent: true });
});

$("monitoring-model-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const patch = formToPatch(e.target);
  patch.require_full_pose = e.target.elements.require_full_pose.checked;
  patch.api_host = ($("mon-api-host")?.value || "nilomed.eu").trim();
  patch.enabled = monitoringEnabled;
  patch.required_landmarks = [...requiredLandmarksSelection].sort((a, b) => a - b);
  await saveSettings("monitoring", patch, "Modelo y calidad de monitorización");
  await loadMonitoringTab({ silent: true });
});

$("mon-model-placement")?.addEventListener("change", () => {
  updateMonitoringModelFields().catch(() => {});
});
$("mon-pose-backend")?.addEventListener("change", () => renderLandmarksSvg());

$("mon-landmarks-btn")?.addEventListener("click", () => {
  const panel = $("mon-landmarks-panel");
  if (!panel) return;
  const opening = panel.classList.contains("hidden");
  panel.classList.toggle("hidden");
  if (opening) renderLandmarksSvg();
});

$("mon-landmarks-all")?.addEventListener("click", () => {
  const map = landmarkMapForBackend(activeLandmarkBackend());
  setRequiredLandmarks(map.points.map((_, i) => i));
});

$("mon-landmarks-none")?.addEventListener("click", () => {
  setRequiredLandmarks([]);
});

const BT_RECORDING_MODE_LABELS = {
  continuous: "Permanente",
  interval: "Intervalos",
  on_demand: "Bajo demanda",
};

let btDiscoveredDevices = [];
let btSelectedDiscoverMac = null;
let btSelectedConnectedMac = null;
let btStatusCache = null;
let audioStatusCache = null;
let usbDiscoveredDevices = [];
let usbSelectedDiscoverSource = null;
let usbSelectedInputId = null;

function stopBtWaveformAnim() {
  if (btWaveformAnim) {
    cancelAnimationFrame(btWaveformAnim);
    btWaveformAnim = null;
  }
}

function drawWaveformPeaks(canvas, peaks, { live = false, phase = 0 } = {}) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;
  const mid = h / 2;
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--bg-elevated").trim() || "#111";
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue("--border").trim() || "#333";
  ctx.beginPath();
  ctx.moveTo(0, mid);
  ctx.lineTo(w, mid);
  ctx.stroke();

  const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#3b82f6";
  ctx.strokeStyle = accent;
  ctx.lineWidth = 2;
  ctx.beginPath();
  const count = peaks?.length || 64;
  for (let i = 0; i < count; i += 1) {
    const x = (i / Math.max(count - 1, 1)) * w;
    let amp = peaks ? peaks[i] ?? 0 : 0;
    if (live) {
      amp = 0.15 + Math.abs(Math.sin(phase * 0.08 + i * 0.35)) * (0.35 + Math.random() * 0.25);
    }
    const y = mid - amp * (mid - 8);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();
}

function animateBtRecordingWaveform(durationSec) {
  const canvas = $("bt-waveform-canvas");
  if (!canvas) return;
  $("bt-test-player-wrap")?.classList.remove("hidden");
  stopBtWaveformAnim();
  const start = performance.now();
  const tick = (now) => {
    const elapsed = (now - start) / 1000;
    if (elapsed >= durationSec) return;
    drawWaveformPeaks(canvas, null, { live: true, phase: now / 40 });
    btWaveformAnim = requestAnimationFrame(tick);
  };
  btWaveformAnim = requestAnimationFrame(tick);
}

function btEscape(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/"/g, "&quot;");
}

function friendlyAudioDeviceName(name) {
  const n = String(name ?? "").trim();
  if (!n) return "Desconocido";
  const lower = n.toLowerCase();
  if (lower === "suspended" || lower.endsWith(" suspended") || lower === "unknown") {
    return "Desconocido";
  }
  return n;
}

function runRecordingCountdown({ totalSec, statusId, countdownWrapId, countdownId }) {
  let left = totalSec;
  const status = $(statusId);
  const wrap = $(countdownWrapId);
  const counter = $(countdownId);
  wrap?.classList.remove("hidden");
  const paint = () => {
    if (counter) counter.textContent = String(Math.max(0, left));
    if (status) {
      status.dataset.phase = left > 0 ? "recording" : "";
      status.textContent =
        left > 0 ? `Grabando… quedan ${left} s — habla ahora` : "Procesando grabación…";
    }
  };
  paint();
  const timer = setInterval(() => {
    left -= 1;
    if (left <= 0) {
      clearInterval(timer);
      paint();
      return;
    }
    paint();
  }, 1000);
  return () => {
    clearInterval(timer);
    wrap?.classList.add("hidden");
    if (status) status.dataset.phase = "";
  };
}

function readDiscoverDisplayName(inputId) {
  const v = ($(inputId)?.value || "").trim();
  return v || null;
}

function updateBtDetailVisibility(mode) {
  const intervalWrap = $("bt-interval-wrap");
  const demandWrap = $("bt-demand-wrap");
  if (intervalWrap) intervalWrap.classList.toggle("hidden", mode !== "interval");
  if (demandWrap) demandWrap.classList.toggle("hidden", mode !== "on_demand");
}

function renderBtDiscoveredList() {
  const list = $("bt-discovered-list");
  const actions = $("bt-discovered-actions");
  const connectedMacs = new Set(
    (btStatusCache?.mics || []).filter((m) => m.connected).map((m) => m.mac_address),
  );
  const items = btDiscoveredDevices.filter((d) => !connectedMacs.has(d.mac_address));
  if (!items.length) {
    list.innerHTML = "<li class='empty-item'>Ningún dispositivo nuevo — escanea de nuevo</li>";
    actions.classList.add("hidden");
    btSelectedDiscoverMac = null;
    return;
  }
  list.innerHTML = items
    .map((d) => {
      const label = friendlyAudioDeviceName(d.label || d.display_name || d.name) || "Desconocido";
      const selected = d.mac_address === btSelectedDiscoverMac ? " selected" : "";
      const meta = [
        d.mac_address,
        d.rssi != null ? `${d.rssi} dBm` : null,
        d.paired ? "emparejado" : null,
      ]
        .filter(Boolean)
        .join(" · ");
      return `<li class="selectable${selected}" data-mac="${btEscape(d.mac_address)}">
        <div><div class="name">${btEscape(label)}</div><div class="mac">${btEscape(meta)}</div></div>
      </li>`;
    })
    .join("");
  list.querySelectorAll("li.selectable").forEach((li) => {
    li.addEventListener("click", () => {
      btSelectedDiscoverMac = li.dataset.mac;
      const picked = items.find((d) => d.mac_address === btSelectedDiscoverMac);
      const nameInput = $("bt-discover-display-name");
      if (nameInput && picked && !nameInput.value.trim()) {
        const hint = friendlyAudioDeviceName(picked.label || picked.name);
        if (hint !== "Desconocido") nameInput.placeholder = `Ej. ${hint}`;
      }
      renderBtDiscoveredList();
      $("bt-discovered-actions").classList.remove("hidden");
    });
  });
  actions.classList.toggle("hidden", !btSelectedDiscoverMac);
}

function renderBtConnectedList() {
  const list = $("bt-connected-list");
  const saved = (btStatusCache?.mics || []).filter((m) => m.paired);
  if (!saved.length) {
    list.innerHTML = "<li class='empty-item'>No hay micrófonos guardados — conecta uno desde el escaneo</li>";
    if (!btSelectedConnectedMac) $("bt-detail-card").classList.add("hidden");
    return;
  }
  list.innerHTML = saved
    .map((m) => {
      const selected = m.mac_address === btSelectedConnectedMac ? " selected" : "";
      const link = m.connected ? "conectado" : "desconectado (reintento auto)";
      const rec = m.record_enabled
        ? m.recording_mode === "on_demand" && !m.recording_active
          ? "activada (en espera)"
          : "grabando"
        : "sin grabación";
      return `<li class="selectable bt-mic-card${selected}" data-mac="${btEscape(m.mac_address)}">
        <div class="bt-mic-card-body">
          <div class="name">${btEscape(m.label || m.mac_address)}</div>
          <div class="mac">${btEscape(m.mac_address)} · ${btEscape(link)}</div>
          <div class="bt-mic-tags"><span class="device-badge">${btEscape(BT_RECORDING_MODE_LABELS[m.recording_mode] || m.recording_mode)}</span><span class="device-badge">${btEscape(rec)}</span></div>
        </div>
      </li>`;
    })
    .join("");
  list.querySelectorAll("li.selectable").forEach((li) => {
    li.addEventListener("click", () => {
      btSelectedConnectedMac = li.dataset.mac;
      renderBtConnectedList();
      showBtMicDetail(btSelectedConnectedMac);
    });
  });
}

function showBtMicDetail(mac) {
  const mic = (btStatusCache?.mics || []).find((m) => m.mac_address === mac);
  if (!mic) {
    $("bt-detail-card").classList.add("hidden");
    return;
  }
  $("bt-detail-card").classList.remove("hidden");
  $("bt-detail-title").textContent = mic.label || mic.mac_address;
  fillForm($("bt-mic-form"), {
    display_name: mic.display_name || "",
    recording_mode: mic.recording_mode || "on_demand",
    recording_interval_sec: mic.recording_interval_sec || 60,
    record_enabled: mic.record_enabled,
    recording_active: mic.recording_active,
  });
  updateBtDetailVisibility(mic.recording_mode || "on_demand");
}

async function loadAudioTab(options = {}) {
  const probed = await probeBluetoothState({ silent: true, ...options });
  if (probed) btStatusCache = probed;
  else btStatusCache = await api("/api/v1/bluetooth/status", options);
  try {
    audioStatusCache = await api("/api/v1/audio/status", options);
    btStatusCache = audioStatusCache.bluetooth || btStatusCache;
  } catch {
    audioStatusCache = { bluetooth: btStatusCache, usb_inputs: [] };
  }
  try {
    const settings = await api("/api/v1/setup/settings", { silent: true });
    fillForm($("bt-reconnect-form"), {
      ...(settings.live?.bluetooth || {}),
      ...(settings.settings?.bluetooth || {}),
    });
  } catch {
    /* optional */
  }
  renderBtConnectedList();
  if (btSelectedConnectedMac) {
    const stillThere = (btStatusCache.mics || []).some(
      (m) => m.mac_address === btSelectedConnectedMac && m.paired,
    );
    if (stillThere) showBtMicDetail(btSelectedConnectedMac);
    else {
      btSelectedConnectedMac = null;
      $("bt-detail-card").classList.add("hidden");
    }
  }
  renderBtDiscoveredList();
  renderUsbSavedList();
  updateAudioZoneMeta();
}

function updateAudioZoneMeta() {
  const btPill = $("audio-bt-mode-pill");
  if (btPill && btStatusCache) {
    const mock = btStatusCache.mock;
    const adapter = btStatusCache.adapter_state || "";
    btPill.dataset.mode = mock ? "mock" : adapter === "running" ? "live" : "unknown";
    btPill.textContent = mock
      ? "Modo simulación"
      : adapter === "running"
        ? "BlueZ activo"
        : adapter === "error"
          ? "Error adaptador"
          : "—";
  }
  const usbPill = $("audio-usb-count-pill");
  if (usbPill) {
    const n = (audioStatusCache?.usb_inputs || []).length;
    usbPill.textContent = `${n} guardada${n === 1 ? "" : "s"}`;
  }
}

async function loadBluetoothTab(options = {}) {
  return loadAudioTab(options);
}

function renderUsbDiscoveredList() {
  const list = $("usb-discovered-list");
  const actions = $("usb-discovered-actions");
  if (!list) return;
  const saved = new Set((audioStatusCache?.usb_inputs || []).map((u) => u.pulse_source));
  const items = usbDiscoveredDevices.filter((d) => !saved.has(d.pulse_source));
  if (!items.length) {
    list.innerHTML = "<li class='empty-item'>Sin fuentes nuevas — escanea (PulseAudio/pactl)</li>";
    actions?.classList.add("hidden");
    usbSelectedDiscoverSource = null;
    return;
  }
  list.innerHTML = items
    .map((d) => {
      const sel = d.pulse_source === usbSelectedDiscoverSource ? " selected" : "";
      return `<li class="selectable${sel}" data-source="${btEscape(d.pulse_source)}">
        <div><div class="name">${btEscape(friendlyAudioDeviceName(d.description || d.pulse_source))}</div>
        <div class="mac">${btEscape(d.pulse_source)} · ${btEscape(d.transport || "usb")}</div></div></li>`;
    })
    .join("");
  list.querySelectorAll("li.selectable").forEach((li) => {
    li.addEventListener("click", () => {
      usbSelectedDiscoverSource = li.dataset.source;
      const picked = items.find((d) => d.pulse_source === usbSelectedDiscoverSource);
      const nameInput = $("usb-discover-display-name");
      if (nameInput && picked && !nameInput.value.trim()) {
        const hint = friendlyAudioDeviceName(picked.description);
        if (hint !== "Desconocido") nameInput.placeholder = `Ej. ${hint}`;
      }
      renderUsbDiscoveredList();
      actions?.classList.remove("hidden");
    });
  });
  actions?.classList.toggle("hidden", !usbSelectedDiscoverSource);
}

function renderUsbSavedList() {
  const list = $("usb-saved-list");
  if (!list) return;
  const saved = audioStatusCache?.usb_inputs || [];
  if (!saved.length) {
    list.innerHTML = "<li class='empty-item'>Ninguna entrada USB guardada</li>";
    if (!usbSelectedInputId) $("usb-detail-card")?.classList.add("hidden");
    return;
  }
  list.innerHTML = saved
    .map((u) => {
      const sel = u.input_id === usbSelectedInputId ? " selected" : "";
      const st = u.available ? "disponible" : "no detectada";
      const rec = u.record_enabled ? "grabación ON" : "sin grabación";
      return `<li class="selectable bt-mic-card${sel}" data-id="${btEscape(u.input_id)}">
        <div class="bt-mic-card-body">
          <div class="name">${btEscape(u.label || u.pulse_source)}</div>
          <div class="mac">${btEscape(st)} · ${btEscape(rec)}</div>
        </div></li>`;
    })
    .join("");
  list.querySelectorAll("li.selectable").forEach((li) => {
    li.addEventListener("click", () => {
      usbSelectedInputId = li.dataset.id;
      renderUsbSavedList();
      showUsbInputDetail(usbSelectedInputId);
    });
  });
}

function showUsbInputDetail(inputId) {
  const u = (audioStatusCache?.usb_inputs || []).find((x) => x.input_id === inputId);
  if (!u) {
    $("usb-detail-card")?.classList.add("hidden");
    return;
  }
  $("usb-detail-card")?.classList.remove("hidden");
  $("usb-detail-title").textContent = u.label || "Entrada USB";
  $("usb-pulse-source-hint").textContent = `Fuente PulseAudio: ${u.pulse_source}`;
  fillForm($("usb-input-form"), {
    display_name: u.display_name || "",
    recording_mode: u.recording_mode || "on_demand",
    recording_interval_sec: u.recording_interval_sec || 60,
    record_enabled: u.record_enabled,
  });
}

$("bt-audio-refresh")?.addEventListener("click", async () => {
  try {
    const probe = await probeBluetoothState({ silent: true });
    await loadAudioTab({ silent: true });
    const n = countAudioInputsLinked(audioStatusCache || { bluetooth: btStatusCache });
    const extra = probe?.cleared_stale ? " · estados corregidos" : "";
    showToast(n ? `${n} entrada(s) activa(s)${extra}` : `Sin audio activo${extra}`, "ok");
  } catch (err) {
    showToast(err.message, "error");
  }
});

const AUDIO_PREVIEW_DURATION_SEC = 5;

async function playPreviewRecordingResult(r, { wrapId, statusId, canvasId, playerId }) {
  $(wrapId)?.classList.remove("hidden");
  const status = $(statusId);
  if (status) {
    status.dataset.phase = "";
    status.textContent = r.mock_audio
      ? "Listo — audio simulado (tono de prueba)"
      : "Listo — reproduce para comprobar el sonido";
  }
  if (Array.isArray(r.waveform) && r.waveform.length) {
    drawWaveformPeaks($(canvasId), r.waveform);
  }
  const res = await apiRequest(r.playback_url, { silent: true, jsonBody: false });
  const blob = await res.blob();
  const player = $(playerId);
  if (!player) return;
  if (player.dataset.objectUrl) URL.revokeObjectURL(player.dataset.objectUrl);
  const url = URL.createObjectURL(blob);
  player.dataset.objectUrl = url;
  player.src = url;
  try {
    await player.play();
  } catch {
    /* autoplay bloqueado — el usuario pulsa play */
  }
}

$("bt-preview-record")?.addEventListener("click", async () => {
  if (!btSelectedDiscoverMac) return;
  const device = btDiscoveredDevices.find((d) => d.mac_address === btSelectedDiscoverMac);
  const btn = $("bt-preview-record");
  const progress = $("bt-connect-progress");
  if (progress) progress.querySelector(".progress-label").textContent = `Grabando ${AUDIO_PREVIEW_DURATION_SEC} s…`;
  progress?.classList.remove("hidden");
  btn.disabled = true;
  $("bt-connect-selected") && ($("bt-connect-selected").disabled = true);
  $("bt-discover-preview")?.classList.remove("hidden");
  let stopCountdown = runRecordingCountdown({
    totalSec: AUDIO_PREVIEW_DURATION_SEC,
    statusId: "bt-preview-status",
    countdownWrapId: "bt-preview-countdown-wrap",
    countdownId: "bt-preview-countdown",
  });
  animateBtRecordingWaveform(AUDIO_PREVIEW_DURATION_SEC);
  try {
    const r = await api("/api/v1/bluetooth/preview-recording", {
      method: "POST",
      body: JSON.stringify({
        mac_address: btSelectedDiscoverMac,
        device_name: device?.name || device?.label || null,
        display_name: readDiscoverDisplayName("bt-discover-display-name"),
        duration_sec: AUDIO_PREVIEW_DURATION_SEC,
      }),
      silent: true,
    });
    stopCountdown();
    stopBtWaveformAnim();
    await playPreviewRecordingResult(r, {
      wrapId: "bt-discover-preview",
      statusId: "bt-preview-status",
      canvasId: "bt-preview-waveform",
      playerId: "bt-preview-player",
    });
    if (r.mock_audio) {
      showToast("Modo simulación — no hay audio real del micrófono", "warn");
    } else {
      showToast("Prueba lista — si suena bien, guarda el micrófono", "ok");
    }
    await loadBluetoothTab({ silent: true });
  } catch (err) {
    stopCountdown();
    stopBtWaveformAnim();
    const status = $("bt-preview-status");
    if (status) {
      status.dataset.phase = "";
      status.textContent = `Error: ${err.message}`;
    }
    showToast(err.message, "error");
  } finally {
    progress?.classList.add("hidden");
    btn.disabled = false;
    if ($("bt-connect-selected")) $("bt-connect-selected").disabled = !btSelectedDiscoverMac;
  }
});

$("usb-preview-record")?.addEventListener("click", async () => {
  if (!usbSelectedDiscoverSource) return;
  const btn = $("usb-preview-record");
  const progress = $("usb-audio-scan-progress");
  if (progress) progress.querySelector(".progress-label").textContent = `Grabando ${AUDIO_PREVIEW_DURATION_SEC} s…`;
  progress?.classList.remove("hidden");
  btn.disabled = true;
  $("usb-register-selected") && ($("usb-register-selected").disabled = true);
  $("usb-discover-preview")?.classList.remove("hidden");
  let stopCountdown = runRecordingCountdown({
    totalSec: AUDIO_PREVIEW_DURATION_SEC,
    statusId: "usb-preview-status",
    countdownWrapId: "usb-preview-countdown-wrap",
    countdownId: "usb-preview-countdown",
  });
  try {
    const r = await api("/api/v1/audio/usb/preview-recording", {
      method: "POST",
      body: JSON.stringify({
        pulse_source: usbSelectedDiscoverSource,
        duration_sec: AUDIO_PREVIEW_DURATION_SEC,
      }),
      silent: true,
    });
    stopCountdown();
    await playPreviewRecordingResult(r, {
      wrapId: "usb-discover-preview",
      statusId: "usb-preview-status",
      canvasId: "usb-preview-waveform",
      playerId: "usb-preview-player",
    });
    if (r.mock_audio) {
      showToast("Modo simulación — comprueba PulseAudio/USB real", "warn");
    } else {
      showToast("Prueba lista — si suena bien, guarda la entrada", "ok");
    }
  } catch (err) {
    stopCountdown();
    const status = $("usb-preview-status");
    if (status) {
      status.dataset.phase = "";
      status.textContent = `Error: ${err.message}`;
    }
    showToast(err.message, "error");
  } finally {
    progress?.classList.add("hidden");
    btn.disabled = false;
    if ($("usb-register-selected")) $("usb-register-selected").disabled = !usbSelectedDiscoverSource;
  }
});

$("bt-discover").addEventListener("click", async () => {
  const statusEl = $("bt-scan-status");
  const progress = $("bt-scan-progress");
  progress?.classList.remove("hidden");
  statusEl.classList.remove("hidden");
  statusEl.textContent = "Escaneando… permanece en esta pantalla unos segundos.";
  btSelectedDiscoverMac = null;
  try {
    const r = await api("/api/v1/bluetooth/discover", {
      successMessage: "Escaneo completado",
    });
    btDiscoveredDevices = r.devices || [];
    statusEl.textContent = r.mock
      ? `Modo simulación — ${btDiscoveredDevices.length} dispositivo(s) de prueba`
      : `${btDiscoveredDevices.length} dispositivo(s) detectado(s)`;
    await loadBluetoothTab({ silent: true });
  } catch (err) {
    statusEl.textContent = `Error: ${err.message}`;
  } finally {
    progress?.classList.add("hidden");
  }
});

$("bt-connect-selected").addEventListener("click", async () => {
  if (!btSelectedDiscoverMac) return;
  const device = btDiscoveredDevices.find((d) => d.mac_address === btSelectedDiscoverMac);
  const progress = $("bt-connect-progress");
  progress?.classList.remove("hidden");
  const savedMac = btSelectedDiscoverMac;
  try {
    await api("/api/v1/bluetooth/connect", {
      method: "POST",
      body: JSON.stringify({
        mac_address: btSelectedDiscoverMac,
        device_name: device?.name || device?.label || null,
        display_name: readDiscoverDisplayName("bt-discover-display-name"),
      }),
      successMessage: "Micrófono conectado y guardado",
    });
    showToast("Guardado — puedes ajustar el nombre en el panel de abajo", "ok");
    btSelectedDiscoverMac = null;
    btSelectedConnectedMac = savedMac;
    await loadBluetoothTab({ silent: true });
    showBtMicDetail(savedMac);
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    progress?.classList.add("hidden");
  }
});

$("bt-mic-form").querySelector('[name="recording_mode"]').addEventListener("change", (e) => {
  updateBtDetailVisibility(e.target.value);
});

$("bt-save-mic").addEventListener("click", async () => {
  if (!btSelectedConnectedMac) return;
  const patch = formToPatch($("bt-mic-form"));
  patch.record_enabled = $("bt-mic-form").elements.record_enabled.checked;
  patch.recording_active = $("bt-mic-form").elements.recording_active.checked;
  try {
    await api(`/api/v1/bluetooth/mics/${encodeURIComponent(btSelectedConnectedMac)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
      successMessage: "Micrófono actualizado",
    });
    await loadBluetoothTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("bt-disconnect-selected").addEventListener("click", async () => {
  if (!btSelectedConnectedMac) return;
  try {
    await api("/api/v1/bluetooth/disconnect", {
      method: "POST",
      body: JSON.stringify({ mac_address: btSelectedConnectedMac }),
      successMessage: "Desconectado",
    });
    btSelectedConnectedMac = null;
    $("bt-detail-card").classList.add("hidden");
    await loadBluetoothTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("bt-unpair-selected").addEventListener("click", async () => {
  if (!btSelectedConnectedMac) return;
  if (!window.confirm("¿Desvincular este micrófono? Tendrás que emparejarlo de nuevo.")) return;
  const mac = btSelectedConnectedMac;
  try {
    await api("/api/v1/bluetooth/unpair", {
      method: "POST",
      body: JSON.stringify({ mac_address: mac }),
      successMessage: "Dispositivo desvinculado",
    });
    btSelectedConnectedMac = null;
    btDiscoveredDevices = btDiscoveredDevices.filter((d) => d.mac_address !== mac);
    $("bt-detail-card").classList.add("hidden");
    $("bt-test-player-wrap").classList.add("hidden");
    await loadBluetoothTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("bt-test-record").addEventListener("click", async () => {
  if (!btSelectedConnectedMac) return;
  const btn = $("bt-test-record");
  const durationSec = 10;
  btn.disabled = true;
  btn.textContent = `Grabando… (${durationSec} s)`;
  animateBtRecordingWaveform(durationSec);
  try {
    const r = await api(
      `/api/v1/bluetooth/mics/${encodeURIComponent(btSelectedConnectedMac)}/test-recording`,
      {
        method: "POST",
        body: JSON.stringify({ duration_sec: durationSec }),
        successMessage: "Prueba de grabación completada",
      },
    );
    stopBtWaveformAnim();
    if (Array.isArray(r.waveform) && r.waveform.length) {
      drawWaveformPeaks($("bt-waveform-canvas"), r.waveform);
    }
    if (r.mock_audio) {
      showToast("Grabación simulada — no se detectó fuente PulseAudio del micrófono", "warn");
    }
    const playbackUrl = r.playback_url?.startsWith("/") ? r.playback_url : r.playback_url;
    const res = await apiRequest(playbackUrl, { silent: true, jsonBody: false });
    const blob = await res.blob();
    const player = $("bt-test-player");
    if (player.dataset.objectUrl) URL.revokeObjectURL(player.dataset.objectUrl);
    const url = URL.createObjectURL(blob);
    player.dataset.objectUrl = url;
    player.src = url;
    $("bt-test-player-wrap").classList.remove("hidden");
  } catch (err) {
    stopBtWaveformAnim();
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Probar grabación (10 s)";
  }
});

function renderWifiClientList(listEl, emptyEl, clients) {
  if (!listEl) return;
  listEl.innerHTML = "";
  if (!clients?.length) {
    emptyEl?.classList.remove("hidden");
    return;
  }
  emptyEl?.classList.add("hidden");
  for (const client of clients) {
    const li = document.createElement("li");
    const name = client.hostname || client.ip_address || client.mac_address || "—";
    li.innerHTML = `
      <div>
        <div class="name">${name}</div>
        <div class="mac">${client.mac_address || ""}${client.ip_address ? ` · ${client.ip_address}` : ""}</div>
      </div>
      <span class="device-badge">${client.source || "ap"}</span>
    `;
    listEl.appendChild(li);
  }
}

function renderCardmedPlatformStatus(platform) {
  const el = $("cardmed-platform-status");
  if (!el) return;
  if (!platform) {
    el.innerHTML = "<div><span>Plataforma</span><span>No configurada</span></div>";
    return;
  }
  const b = platform.binding;
  const rows = [
    ["API", platform.api_base || "—"],
    ["Listo para capturar", platform.ready_to_capture ? "Sí" : "No — escanea QR"],
    ["Binding", b ? `${b.config_snapshot?.brand || "?"} ${b.config_snapshot?.model || ""}`.trim() : "Sin binding"],
    ["Dispositivo QR", b?.device_number != null ? `#${b.device_number}` : "—"],
    ["public_id", b?.public_id || "—"],
  ];
  el.innerHTML = rows.map(([k, v]) => `<div><span>${k}</span><span>${btEscape(String(v))}</span></div>`).join("");
}

function cardmedLooksLike(device) {
  const hay = `${device.name || ""} ${device.label || ""} ${device.display_name || ""} ${device.device_name || ""}`.toLowerCase();
  return hay.includes("cardmed");
}

let cardmedBtSelectedDiscoverMac = null;
let cardmedBtDiscoveredDevices = [];
let cardmedBtSelectedPairedMac = null;

function renderCardmedBtDiscoverList() {
  const list = $("cardmed-bt-discover-list");
  const actions = $("cardmed-bt-discover-actions");
  if (!list) return;
  const items = cardmedBtDiscoveredDevices.filter((d) => !d.connected);
  if (!items.length) {
    list.innerHTML = "<li class='empty-item'>Nada en el último escaneo</li>";
    actions?.classList.add("hidden");
    cardmedBtSelectedDiscoverMac = null;
    return;
  }
  list.innerHTML = items
    .map((d) => {
      const label = d.label || d.display_name || d.name || d.mac_address;
      const selected = d.mac_address === cardmedBtSelectedDiscoverMac ? " selected" : "";
      const tag = cardmedLooksLike(d) ? "CardMed" : "BT";
      return `<li class="selectable bt-mic-card${selected}" data-mac="${btEscape(d.mac_address)}">
        <div class="bt-mic-card-body"><div class="name">${btEscape(label)}</div>
        <div class="mac">${btEscape(d.mac_address)}</div>
        <span class="device-badge">${tag}</span></div></li>`;
    })
    .join("");
  list.querySelectorAll("li.selectable").forEach((li) => {
    li.addEventListener("click", () => {
      cardmedBtSelectedDiscoverMac = li.dataset.mac;
      renderCardmedBtDiscoverList();
      actions?.classList.remove("hidden");
    });
  });
  actions?.classList.toggle("hidden", !cardmedBtSelectedDiscoverMac);
}

function renderCardmedBtPaired(mics) {
  const list = $("cardmed-bt-list");
  const empty = $("cardmed-bt-empty");
  const banner = $("cardmed-device-status");
  if (!list) return;
  const items = (mics || []).filter((m) => m.paired && (cardmedLooksLike(m) || cardmedBtSelectedPairedMac === m.mac_address));
  list.innerHTML = "";
  if (!items.length) {
    empty?.classList.remove("hidden");
    banner?.classList.add("hidden");
    cardmedBtSelectedPairedMac = null;
    return;
  }
  empty?.classList.add("hidden");
  if (!cardmedBtSelectedPairedMac) {
    cardmedBtSelectedPairedMac = items.find((m) => m.connected)?.mac_address || items[0].mac_address;
  }
  const online = items.some((d) => d.connected);
  if (banner) {
    banner.classList.remove("hidden");
    banner.className = `status-banner card-inset ${online ? "ok" : "warn"}`;
    banner.textContent = online
      ? "CardMed conectado por Bluetooth."
      : "CardMed emparejado pero desconectado.";
  }
  for (const d of items) {
    const li = document.createElement("li");
    const selected = d.mac_address === cardmedBtSelectedPairedMac ? " selected" : "";
    li.className = `selectable bt-mic-card${d.connected ? " online" : ""}${selected}`;
    li.dataset.mac = d.mac_address;
    const label = d.label || d.display_name || d.device_name || d.mac_address;
    li.innerHTML = `
      <div class="bt-mic-card-body">
        <div class="name">${btEscape(label)}</div>
        <div class="mac">${btEscape(d.mac_address)}</div>
        <span class="device-badge">${d.connected ? "Conectado" : "Desconectado"}</span>
      </div>`;
    li.addEventListener("click", () => {
      cardmedBtSelectedPairedMac = d.mac_address;
      renderCardmedBtPaired(mics);
    });
    list.appendChild(li);
  }
}

async function loadCardmedTab(options = {}) {
  const [btStatus, registered] = await Promise.all([
    api("/api/v1/bluetooth/status", options),
    api("/api/v1/cardmed/status", options),
  ]);
  renderCardmedBtPaired(btStatus.mics || []);
  const regEl = $("cardmed-registered");
  if (regEl) {
    const devices = registered.devices || [];
    if (!devices.length) {
      regEl.innerHTML = "<div><span>Registro local</span><span>Sin dispositivos API</span></div>";
    } else {
      regEl.innerHTML = devices
        .map(
          (d) =>
            `<div><span>${btEscape(d.device_name || d.device_id)}</span><span>${d.online ? "En línea" : "Inactivo"} · ${btEscape(d.mac_address || "—")}</span></div>`,
        )
        .join("");
    }
  }
  renderCardmedPlatformStatus(registered.platform);
  const b = registered.platform?.binding;
  if (b?.public_id && $("cardmed-public-id")) $("cardmed-public-id").value = b.public_id;
  if (b?.device_number != null && $("cardmed-device-number")) $("cardmed-device-number").value = b.device_number;
  const apiBase = registered.platform?.api_base || "";
  if ($("cardmed-api-base")) $("cardmed-api-base").value = apiBase;
  if (regEl) {
    regEl.classList.toggle("hidden", !(registered.devices || []).length);
  }
}

let cardmedQrPayload = null;
let cardmedQrMediaStream = null;
let cardmedQrCaptureBlob = null;

function parseCardmedDevQr(text) {
  const s = (text || "").trim();
  if (!s.startsWith("cardmed:dev:")) return null;
  const body = s.slice("cardmed:dev:".length);
  const parts = body.split(":");
  if (parts.length < 4) return null;
  const ts = parts[parts.length - 1];
  const token = parts[parts.length - 2];
  const num = parts[parts.length - 3];
  const public_id = parts.slice(0, -3).join(":");
  const device_number = Number(num);
  if (!public_id || !token || Number.isNaN(device_number)) return null;
  return { public_id, device_number, device_token: token, timestamp_ms: ts, raw: s };
}

function fillCardmedQrFields(parsed) {
  if (!parsed) return;
  $("cardmed-qr-input").value = parsed.raw;
  $("cardmed-public-id").value = parsed.public_id;
  $("cardmed-device-number").value = String(parsed.device_number);
  $("cardmed-device-token").value = parsed.device_token;
}

async function stopCardmedQrStream() {
  if (cardmedQrMediaStream) {
    cardmedQrMediaStream.getTracks().forEach((t) => t.stop());
    cardmedQrMediaStream = null;
  }
  const video = $("cardmed-qr-video");
  if (video) {
    video.srcObject = null;
    video.classList.add("hidden");
  }
}

function closeCardmedQrModal() {
  $("cardmed-qr-modal")?.classList.add("hidden");
  stopCardmedQrStream();
  cardmedQrPayload = null;
  cardmedQrCaptureBlob = null;
  $("cardmed-qr-detect")?.setAttribute("disabled", "disabled");
  $("cardmed-qr-apply")?.setAttribute("disabled", "disabled");
  $("cardmed-qr-save-bind")?.setAttribute("disabled", "disabled");
}

async function populateCardmedQrCameras() {
  const select = $("cardmed-qr-cam-select");
  if (!select) return;
  select.innerHTML = "";
  const add = (id, label) => {
    const opt = document.createElement("option");
    opt.value = id;
    opt.textContent = label;
    select.appendChild(opt);
  };
  add("oak", "OAK / sesión Camera AI (snapshot nodo)");
  try {
    const cam = await api("/api/v1/camera/status", { silent: true });
    for (const d of cam.available_devices || []) {
      add(`oak:${d.device_id}`, `OAK · ${d.name || d.device_id}`);
    }
  } catch {
    /* ignore */
  }
  if (navigator.mediaDevices?.enumerateDevices) {
    const devs = await navigator.mediaDevices.enumerateDevices();
    devs
      .filter((d) => d.kind === "videoinput")
      .forEach((d, i) => add(`browser:${d.deviceId}`, d.label || `Cámara web ${i + 1}`));
  }
}

async function openCardmedQrModal() {
  $("cardmed-qr-modal")?.classList.remove("hidden");
  $("cardmed-qr-parsed")?.classList.add("hidden");
  $("cardmed-qr-still")?.classList.add("hidden");
  $("cardmed-qr-preview-ph")?.classList.remove("hidden");
  await populateCardmedQrCameras();
  await stopCardmedQrStream();
  const sel = $("cardmed-qr-cam-select")?.value || "oak";
  if (sel.startsWith("browser:")) {
    const deviceId = sel.slice("browser:".length);
    try {
      cardmedQrMediaStream = await navigator.mediaDevices.getUserMedia({
        video: deviceId ? { deviceId: { exact: deviceId } } : true,
      });
      const video = $("cardmed-qr-video");
      video.srcObject = cardmedQrMediaStream;
      video.classList.remove("hidden");
      $("cardmed-qr-preview-ph")?.classList.add("hidden");
      await video.play();
    } catch (err) {
      showToast(err.message || "No se pudo abrir la cámara web", "error");
    }
  }
}

$("cardmed-api-url-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const api_base = $("cardmed-api-base")?.value?.trim();
  if (!api_base) return showToast("URL vacía", "error");
  try {
    await api("/api/v1/cardmed/platform/settings", {
      method: "PATCH",
      body: JSON.stringify({ api_base }),
      successMessage: "URL CardMed guardada",
    });
    await loadCardmedTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-api-test")?.addEventListener("click", async () => {
  const api_base = $("cardmed-api-base")?.value?.trim();
  const out = $("cardmed-api-test-result");
  try {
    const r = await api("/api/v1/cardmed/platform/api-test", {
      method: "POST",
      body: JSON.stringify({ api_base: api_base || undefined }),
    });
    if (out) {
      out.textContent = JSON.stringify(r, null, 2);
      out.classList.remove("hidden");
    }
    showToast(r.ok ? "Backend responde JSON" : r.error || "Sin respuesta", r.ok ? "ok" : "error");
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-manual-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const public_id = $("cardmed-public-id")?.value?.trim();
  const device_number = Number($("cardmed-device-number")?.value);
  const device_token = $("cardmed-device-token")?.value?.trim();
  if (!public_id || !device_token || Number.isNaN(device_number)) {
    return showToast("Completa identificador, número y token", "error");
  }
  try {
    await api("/api/v1/cardmed/platform/bind-manual", {
      method: "POST",
      body: JSON.stringify({ public_id, device_number, device_token }),
      successMessage: "Credenciales CardMed guardadas",
    });
    $("cardmed-device-token").value = "";
    await loadCardmedTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-bt-discoverable-on")?.addEventListener("click", async () => {
  await api("/api/v1/bluetooth/adapter/discoverable", {
    method: "POST",
    body: JSON.stringify({ enabled: true }),
    successMessage: "Nodo visible para emparejar CardMed",
  });
});

$("cardmed-bt-discoverable-off")?.addEventListener("click", async () => {
  await api("/api/v1/bluetooth/adapter/discoverable", {
    method: "POST",
    body: JSON.stringify({ enabled: false }),
    successMessage: "Modo visible desactivado",
  });
});

$("cardmed-bt-scan")?.addEventListener("click", async () => {
  const progress = $("cardmed-bt-scan-progress");
  progress?.classList.remove("hidden");
  try {
    const r = await api("/api/v1/bluetooth/discover", { silent: true });
    const devices = r.devices || [];
    cardmedBtDiscoveredDevices = devices.filter((d) => cardmedLooksLike(d));
    if (!cardmedBtDiscoveredDevices.length) {
      cardmedBtDiscoveredDevices = devices;
      showToast("No hay nombre «cardmed» — mostrando todos los dispositivos", "ok");
    }
    cardmedBtSelectedDiscoverMac = null;
    renderCardmedBtDiscoverList();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    progress?.classList.add("hidden");
  }
});

$("cardmed-bt-connect")?.addEventListener("click", async () => {
  if (!cardmedBtSelectedDiscoverMac) return;
  const device = cardmedBtDiscoveredDevices.find((d) => d.mac_address === cardmedBtSelectedDiscoverMac);
  const progress = $("cardmed-bt-connect-progress");
  progress?.classList.remove("hidden");
  try {
    await api("/api/v1/bluetooth/connect", {
      method: "POST",
      body: JSON.stringify({
        mac_address: cardmedBtSelectedDiscoverMac,
        device_name: device?.name || device?.label || "CardMed",
      }),
      successMessage: "CardMed emparejado",
    });
    cardmedBtSelectedDiscoverMac = null;
    await loadCardmedTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    progress?.classList.add("hidden");
  }
});

$("cardmed-bt-disconnect")?.addEventListener("click", async () => {
  if (!cardmedBtSelectedPairedMac) return showToast("Selecciona el CardMed emparejado", "error");
  try {
    await api("/api/v1/bluetooth/disconnect", {
      method: "POST",
      body: JSON.stringify({ mac_address: cardmedBtSelectedPairedMac }),
      successMessage: "CardMed desconectado",
    });
    await loadCardmedTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-bt-unpair")?.addEventListener("click", async () => {
  if (!cardmedBtSelectedPairedMac) return showToast("Selecciona el CardMed emparejado", "error");
  if (!confirm("¿Desvincular este CardMed del nodo?")) return;
  try {
    await api("/api/v1/bluetooth/unpair", {
      method: "POST",
      body: JSON.stringify({ mac_address: cardmedBtSelectedPairedMac }),
      successMessage: "CardMed desvinculado",
    });
    cardmedBtSelectedPairedMac = null;
    await loadCardmedTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-bt-check")?.addEventListener("click", async () => {
  try {
    const probe = await probeBluetoothState({ silent: true });
    await loadCardmedTab({ silent: true });
    const n = probe ? countBtMicsLinked(probe) : 0;
    showToast(n ? "Dispositivo CardMed conectado por BT" : "Sin CardMed conectado por BT", n ? "ok" : "error");
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-qr-open-modal")?.addEventListener("click", () => openCardmedQrModal());
$("cardmed-qr-close")?.addEventListener("click", () => closeCardmedQrModal());
$("cardmed-qr-modal")?.addEventListener("click", (e) => {
  if (e.target?.id === "cardmed-qr-modal") closeCardmedQrModal();
});

$("cardmed-qr-cam-select")?.addEventListener("change", async () => {
  await stopCardmedQrStream();
  $("cardmed-qr-still")?.classList.add("hidden");
  $("cardmed-qr-preview-ph")?.classList.remove("hidden");
  const sel = $("cardmed-qr-cam-select")?.value || "oak";
  if (sel.startsWith("browser:")) {
    const deviceId = sel.slice("browser:".length);
    try {
      cardmedQrMediaStream = await navigator.mediaDevices.getUserMedia({
        video: deviceId ? { deviceId: { exact: deviceId } } : true,
      });
      const video = $("cardmed-qr-video");
      video.srcObject = cardmedQrMediaStream;
      video.classList.remove("hidden");
      $("cardmed-qr-preview-ph")?.classList.add("hidden");
      await video.play();
    } catch (err) {
      showToast(err.message || "No se pudo abrir la cámara web", "error");
    }
  }
});

async function cardmedQrCaptureBitmap() {
  const sel = $("cardmed-qr-cam-select")?.value || "oak";
  if (sel.startsWith("browser:")) {
    const video = $("cardmed-qr-video");
    if (!video?.videoWidth) throw new Error("La cámara web no tiene imagen");
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const img = $("cardmed-qr-still");
    img.src = canvas.toDataURL("image/jpeg");
    img.classList.remove("hidden");
    $("cardmed-qr-preview-ph")?.classList.add("hidden");
    cardmedQrCaptureBlob = await new Promise((resolve, reject) => {
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("No se pudo crear imagen"))), "image/jpeg", 0.92);
    });
    return createImageBitmap(canvas);
  }
  const res = await apiRequest("/api/v1/camera/snapshot?stream=rgb", {
    method: "POST",
    jsonBody: false,
    silent: true,
  });
  const blob = await res.blob();
  cardmedQrCaptureBlob = blob;
  const img = $("cardmed-qr-still");
  img.src = URL.createObjectURL(blob);
  img.classList.remove("hidden");
  $("cardmed-qr-preview-ph")?.classList.add("hidden");
  return createImageBitmap(blob);
}

$("cardmed-qr-snapshot")?.addEventListener("click", async () => {
  try {
    await cardmedQrCaptureBitmap();
    $("cardmed-qr-detect")?.removeAttribute("disabled");
    showToast("Frame capturado — pulsa Leer QR", "ok");
  } catch (err) {
    showToast(err.message || "Error al capturar", "error");
  }
});

function applyCardmedQrDecodeResult(r) {
  const p = r?.parsed;
  const raw = r?.qr_text || "";
  if (!raw) throw new Error("Respuesta sin QR");
  cardmedQrPayload = p
    ? {
        public_id: p.public_id,
        device_number: p.device_number,
        device_token: p.device_token,
        timestamp_ms: p.timestamp_ms,
        raw,
      }
    : parseCardmedDevQr(raw) || { raw };
  const pre = $("cardmed-qr-parsed");
  pre.textContent = JSON.stringify(cardmedQrPayload, null, 2);
  pre.classList.remove("hidden");
  $("cardmed-qr-apply")?.removeAttribute("disabled");
  $("cardmed-qr-save-bind")?.removeAttribute("disabled");
}

async function cardmedQrDetectOnServer(blob) {
  const fd = new FormData();
  fd.append("file", blob, "qr-capture.jpg");
  const res = await apiRequest("/api/v1/cardmed/platform/qr-decode", {
    method: "POST",
    body: fd,
    jsonBody: false,
    silent: true,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const err = await res.json();
      detail = err.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json();
}

async function cardmedQrDetectInBrowser(still) {
  if (!window.BarcodeDetector) return null;
  const bitmap = await createImageBitmap(still);
  const detector = new BarcodeDetector({ formats: ["qr_code"] });
  const codes = await detector.detect(bitmap);
  if (!codes.length) return null;
  const parsed = parseCardmedDevQr(codes[0].rawValue);
  return parsed ? { qr_text: parsed.raw, parsed: { ...parsed, kind: "device" } } : { qr_text: codes[0].rawValue };
}

$("cardmed-qr-detect")?.addEventListener("click", async () => {
  const still = $("cardmed-qr-still");
  if (!still?.src || still.classList.contains("hidden")) {
    return showToast("Captura un frame primero", "error");
  }
  $("cardmed-qr-detect")?.setAttribute("disabled", "disabled");
  try {
    let result = null;
    if (cardmedQrCaptureBlob) {
      result = await cardmedQrDetectOnServer(cardmedQrCaptureBlob);
      showToast("QR leído en el nodo (servidor)", "ok");
    } else {
      try {
        result = await cardmedQrDetectInBrowser(still);
      } catch {
        result = null;
      }
      if (!result) {
        const resp = await fetch(still.src);
        const blob = await resp.blob();
        result = await cardmedQrDetectOnServer(blob);
        showToast("QR leído en el nodo (servidor)", "ok");
      } else {
        showToast("QR leído en el navegador", "ok");
      }
    }
    applyCardmedQrDecodeResult(result);
  } catch (err) {
    showToast(err.message || "No se pudo leer el QR", "error");
  } finally {
    $("cardmed-qr-detect")?.removeAttribute("disabled");
  }
});

$("cardmed-qr-apply")?.addEventListener("click", () => {
  if (!cardmedQrPayload) return;
  fillCardmedQrFields(cardmedQrPayload);
  closeCardmedQrModal();
  showTab("cardmed");
  showToast("Campos rellenados — guarda credenciales en Backend", "ok");
});

$("cardmed-qr-save-bind")?.addEventListener("click", async () => {
  if (!cardmedQrPayload?.raw) return;
  try {
    await api("/api/v1/cardmed/platform/bind", {
      method: "POST",
      body: JSON.stringify({ qr_text: cardmedQrPayload.raw }),
      successMessage: "Binding desde QR guardado",
    });
    closeCardmedQrModal();
    await loadCardmedTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-bind-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const qr = $("cardmed-qr-input")?.value?.trim();
  if (!qr) return showToast("Pega el contenido del QR", "error");
  const msg = $("cardmed-platform-msg");
  try {
    const r = await api("/api/v1/cardmed/platform/bind", {
      method: "POST",
      body: JSON.stringify({ qr_text: qr }),
    });
    if (msg) {
      msg.textContent = r.binding?.config_snapshot?.customname || "Binding guardado";
      msg.classList.remove("hidden");
    }
    showToast("CardMed configurado", "ok");
    await loadCardmedTab({ silent: true });
  } catch (err) {
    showToast(err.message || "Error en binding", "error");
  }
});

$("cardmed-health-check")?.addEventListener("click", async () => {
  try {
    const r = await api("/api/v1/cardmed/platform/health");
    showToast(r.ok ? "CardMed /health OK" : r.error || "Fallo", r.ok ? "ok" : "error");
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-clear-binding")?.addEventListener("click", async () => {
  try {
    await api("/api/v1/cardmed/platform/binding", { method: "DELETE" });
    showToast("Binding eliminado", "ok");
    await loadCardmedTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("cardmed-process-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("cardmed-process-file");
  const file = input?.files?.[0];
  if (!file) return showToast("Selecciona una imagen", "error");
  const form = new FormData();
  form.append("file", file);
  try {
    const res = await fetch("/api/v1/cardmed/platform/process", {
      method: "POST",
      headers: authHeaders(),
      body: form,
    });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || res.statusText);
    const pre = $("cardmed-process-result");
    if (pre) {
      pre.textContent = JSON.stringify(body, null, 2);
      pre.classList.remove("hidden");
    }
    showToast("Procesado correctamente", "ok");
  } catch (err) {
    showToast(err.message || "Error process", "error");
  }
});

const TEST_KIND_ICON = {
  camera: "▣",
  audio: "♫",
  cardmed: "📱",
  mqtt: "⇄",
  session: "⏱",
};

function clampTestDuration(raw) {
  const n = Number(raw);
  if (!Number.isFinite(n)) return 60;
  return Math.max(5, Math.min(3600, Math.round(n)));
}

function readTestDurationInput() {
  return clampTestDuration($("test-duration-sec")?.value ?? 60);
}

function setTestTimerProgress(remaining, total) {
  const progress = $("test-timer-progress");
  const valueEl = $("test-countdown-value");
  const safeTotal = Math.max(1, total || 1);
  const safeRemaining = Math.max(0, remaining ?? 0);
  if (valueEl) valueEl.textContent = String(safeRemaining);
  if (progress) {
    const ratio = safeRemaining / safeTotal;
    progress.style.strokeDashoffset = String(TEST_TIMER_CIRC * (1 - ratio));
  }
}

function updateTestTimerPreview() {
  const phase = $("test-timer-panel")?.dataset.phase || "idle";
  if (phase === "running" || phase === "finished") return;
  const duration = readTestDurationInput();
  testDurationTotal = duration;
  setTestTimerProgress(duration, duration);
  const label = $("test-timer-label");
  if (label) label.textContent = "Duración configurada";
}

function setTestBackendStatus(state, title, detail) {
  const box = $("test-backend-status");
  const titleEl = $("test-backend-status-title");
  const detailEl = $("test-backend-status-detail");
  if (box) box.dataset.state = state;
  if (titleEl) titleEl.textContent = title;
  if (detailEl) detailEl.textContent = detail;
}

function renderTestDeviceList(devices) {
  const list = $("test-device-list");
  const badge = $("test-sources-badge");
  if (!list) return;
  list.innerHTML = "";
  const rows = devices || [];
  const online = rows.filter((d) => d.connected).length;
  if (badge) {
    badge.textContent = rows.length ? `${online}/${rows.length} conectadas` : "Sin fuentes";
    badge.classList.toggle("partial", online > 0 && online < rows.length);
  }
  for (const dev of rows) {
    const li = document.createElement("li");
    li.classList.add(dev.connected ? "online" : "offline");
    li.innerHTML = `
      <span class="test-dev-icon">${TEST_KIND_ICON[dev.kind] || "•"}</span>
      <div class="test-dev-copy">
        <strong>${dev.label}</strong>
        <span>${dev.detail || "—"}</span>
      </div>
      <span class="test-dev-state">${dev.connected ? "OK" : "Off"}</span>
    `;
    list.appendChild(li);
  }
}

function renderTestFeeds(status) {
  const grid = $("test-feed-grid");
  if (!grid) return;
  const devices = status.devices || [];
  const feeds = status.feeds || {};
  const ids = ["session", ...devices.map((d) => d.id)];
  grid.innerHTML = "";
  for (const id of ids) {
    const dev = devices.find((d) => d.id === id);
    const title = id === "session" ? "Sesión" : dev?.label || id;
    const card = document.createElement("article");
    card.className = "test-feed-card";
    const lines = (feeds[id] || [])
      .slice(-12)
      .map((entry) => {
        const metrics =
          entry.metrics && Object.keys(entry.metrics).length
            ? ` · ${JSON.stringify(entry.metrics)}`
            : "";
        return `<div class="test-feed-line"><time>${entry.at}</time><span>${entry.message}${metrics}</span></div>`;
      })
      .join("");
    if (testRunning && (feeds[id] || []).length) card.classList.add("active");
    card.innerHTML = `
      <div class="test-feed-card-head"><h4>${title}</h4><span class="hint">${dev?.kind || "log"}</span></div>
      <div class="test-feed-card-body">${lines || '<span class="hint">Esperando eventos…</span>'}</div>
    `;
    grid.appendChild(card);
  }
}

function updateTestUi(status) {
  const phase = status.phase || "idle";
  testRunning = phase === "running";
  const toggle = $("test-toggle");
  const panel = $("test-timer-panel");
  const label = $("test-timer-label");
  const hint = $("test-phase-hint");
  const sessionLabel = $("test-session-label");
  const total = status.duration_sec || testDurationTotal || readTestDurationInput();

  if (panel) panel.dataset.phase = phase;
  if (toggle) {
    toggle.textContent = testRunning ? "Parar" : "Iniciar";
    toggle.classList.toggle("primary", !testRunning);
    toggle.classList.toggle("secondary", testRunning);
    toggle.classList.toggle("test-btn-stop", testRunning);
  }

  if (phase === "running") {
    testDurationTotal = total;
    setTestTimerProgress(status.remaining_sec ?? 0, total);
    if (label) label.textContent = "Tiempo restante";
    if (hint) hint.textContent = "Recogida en curso — observa el registro en vivo abajo.";
    if (sessionLabel) {
      sessionLabel.textContent = status.session_id ? `Sesión: ${status.session_id}` : "";
      sessionLabel.classList.remove("hidden");
    }
  } else if (phase === "finished") {
    setTestTimerProgress(0, total);
    if (label) label.textContent = "Completado";
    if (hint) hint.textContent = "Prueba finalizada. Revisa los registros por dispositivo.";
    if (sessionLabel) sessionLabel.classList.add("hidden");
  } else if (phase === "stopped") {
    setTestTimerProgress(readTestDurationInput(), readTestDurationInput());
    if (label) label.textContent = "Detenido";
    if (hint) hint.textContent = "Prueba detenida manualmente.";
    if (sessionLabel) sessionLabel.classList.add("hidden");
    updateTestTimerPreview();
  } else {
    updateTestTimerPreview();
    if (hint) hint.textContent = "Valida fuentes locales y conexión al backend NILO.";
    if (sessionLabel) sessionLabel.classList.add("hidden");
  }

  renderTestDeviceList(status.devices);
  renderTestFeeds(status);
}

function stopTestPolling() {
  if (testPollTimer) {
    clearInterval(testPollTimer);
    testPollTimer = null;
  }
}

function startTestPolling() {
  stopTestPolling();
  testPollTimer = setInterval(async () => {
    try {
      const status = await api("/api/v1/test/status", { silent: true });
      updateTestUi(status);
      if (status.phase !== "running") stopTestPolling();
    } catch {
      stopTestPolling();
    }
  }, 1000);
}

async function loadTestTab(options = {}) {
  updateTestTimerPreview();
  const status = await api("/api/v1/test/status", options);
  if (status.duration_sec) testDurationTotal = status.duration_sec;
  updateTestUi(status);
  if (status.phase === "running") startTestPolling();
  else stopTestPolling();
}

$("test-duration-sec")?.addEventListener("input", updateTestTimerPreview);
$("test-duration-sec")?.addEventListener("change", updateTestTimerPreview);

$("cardmed-refresh")?.addEventListener("click", () => {
  loadCardmedTab().catch((err) => showToast(err.message, "error"));
});

$("test-toggle")?.addEventListener("click", async () => {
  try {
    if (testRunning) {
      const status = await api("/api/v1/test/stop", { method: "POST", body: "{}" });
      updateTestUi(status);
      stopTestPolling();
      showToast("Prueba detenida", "ok");
      return;
    }
    const sessionId = $("test-session-id")?.value?.trim() || "";
    const durationSec = readTestDurationInput();
    testDurationTotal = durationSec;
    const status = await api("/api/v1/test/start", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId, duration_sec: durationSec }),
      successMessage: "Prueba iniciada",
    });
    updateTestUi(status);
    startTestPolling();
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("test-backend-check")?.addEventListener("click", async () => {
  setTestBackendStatus("checking", "Comprobando backend…", "Login y paciente asignado al nodo");
  try {
    const r = await api("/api/v1/test/backend-check", { method: "POST", body: "{}" });
    if (r.ok) {
      setTestBackendStatus(
        "ok",
        "Backend conectado",
        `${r.detail || "Operativo"}${r.patient_id ? ` · patient ${r.patient_id}` : ""}${r.api_base ? ` · ${r.api_base}` : ""}`,
      );
      showToast("Backend operativo", "ok");
    } else {
      const detail = [r.step && `Paso: ${r.step}`, r.api_base, r.error].filter(Boolean).join(" — ");
      setTestBackendStatus("err", "Backend no disponible", detail || "Sin respuesta");
      showToast(r.error || "Error comprobando backend", "error");
    }
  } catch (err) {
    setTestBackendStatus("err", "Error de red", err.message);
    showToast(err.message, "error");
  }
});

let btdevDiscoveredDevices = [];
let btdevStatusCache = null;

function renderBtdevAdapterStatus(status) {
  const el = $("btdev-adapter-status");
  if (!el || !status) return;
  const rows = [
    ["Interfaz", status.adapter || "—"],
    ["MAC adaptador", status.adapter_mac || "—"],
    ["Estado", status.adapter_state || "—"],
    ["Encendido", status.powered ? "Sí" : "No"],
    ["Mock", status.mock ? "Sí (simulación)" : "No"],
    ["Emparejados (total)", String((status.mics || []).filter((m) => m.paired).length)],
  ];
  if (status.error) rows.push(["Error", status.error]);
  el.innerHTML = rows.map(([k, v]) => `<div><span>${k}</span><span>${btEscape(v)}</span></div>`).join("");
}

function renderBtdevDiscovered() {
  const list = $("btdev-discovered-list");
  if (!list) return;
  if (!btdevDiscoveredDevices.length) {
    list.innerHTML = "<li class='empty-item'>Pulsa «Escanear dispositivos» para listar hardware cercano</li>";
    return;
  }
  list.innerHTML = btdevDiscoveredDevices
    .map((d) => {
      const label = d.label || d.display_name || d.name || d.mac_address;
      return `<li class="bt-mic-card">
        <div class="bt-mic-card-body"><div class="name">${btEscape(label)}</div>
        <div class="mac">${btEscape(d.mac_address)}${d.rssi != null ? ` · ${d.rssi} dBm` : ""} · ${d.paired ? "emparejado" : "nuevo"}</div></div></li>`;
    })
    .join("");
}

async function loadBtDevicesTab(options = {}) {
  btdevStatusCache = await api("/api/v1/bluetooth/status", options);
  renderBtdevAdapterStatus(btdevStatusCache);
  renderBtdevDiscovered();
}

$("btdev-refresh")?.addEventListener("click", () => loadBtDevicesTab());

$("btdev-power-on")?.addEventListener("click", async () => {
  btdevStatusCache = await api("/api/v1/bluetooth/adapter/power", {
    method: "POST",
    body: JSON.stringify({ enabled: true }),
    successMessage: "Bluetooth encendido",
  });
  renderBtdevAdapterStatus(btdevStatusCache);
});

$("btdev-power-off")?.addEventListener("click", async () => {
  btdevStatusCache = await api("/api/v1/bluetooth/adapter/power", {
    method: "POST",
    body: JSON.stringify({ enabled: false }),
    successMessage: "Bluetooth apagado",
  });
  renderBtdevAdapterStatus(btdevStatusCache);
});

$("btdev-discover")?.addEventListener("click", async () => {
  const progress = $("btdev-scan-progress");
  progress?.classList.remove("hidden");
  try {
    const r = await api("/api/v1/bluetooth/discover", { silent: true });
    btdevDiscoveredDevices = r.devices || [];
    renderBtdevDiscovered();
    showToast(`${btdevDiscoveredDevices.length} dispositivo(s) en alcance`, "ok");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    progress?.classList.add("hidden");
  }
});

async function patchAccessSsh(enabled) {
  const data = await api("/api/v1/access/ssh", {
    method: "PATCH",
    body: JSON.stringify({ enabled }),
    successMessage: enabled ? "SSH activado" : "SSH desactivado",
  });
  renderAccessSsh(data);
  renderAccessPorts(data);
  return data;
}

function renderAccessSsh(data) {
  const svc = $("access-ssh-status");
  const detail = $("access-ssh-detail");
  const startBtn = $("access-ssh-start");
  const stopBtn = $("access-ssh-stop");
  const active = data.sshd_active;
  const portOpen = Boolean(data.ssh_port_listening || data.any_open);
  const unit = data.ssh_unit || "ssh.service";
  const running = active === true || portOpen;
  if (svc) {
    svc.className = `status-banner card-inset ${running ? "ok" : "warn"}`;
    svc.textContent = running
      ? portOpen
        ? `SSH accesible — puerto 22 en escucha`
        : "Servicio SSH activo (systemd)"
      : "SSH no accesible — servicio parado y puerto 22 cerrado";
  }
  if (detail) {
    const parts = [
      data.has_systemctl ? `Unidad: ${unit}` : "Sin systemctl",
      portOpen ? "Puerto 22: en escucha" : "Puerto 22: sin escucha",
      active === null ? "Estado systemd: desconocido" : active ? "Estado systemd: activo" : "Estado systemd: parado",
    ];
    if (data.ssh_enabled === false) parts.push("Preferencia guardada: SSH desactivado");
    detail.textContent = parts.join(" · ");
  }
  if (startBtn) startBtn.disabled = running;
  if (stopBtn) stopBtn.disabled = !running;
}

function portRowStatus(p) {
  const listening = Boolean(p.listening || p.open);
  const allowed = p.allowed_inbound !== false;
  if (listening) return "En escucha";
  if (p.configured_only && allowed) return "Permitido (solo firewall)";
  if (!allowed) return "Bloqueado (firewall)";
  return "Sin escucha";
}

function renderAccessPorts(data) {
  const tbody = $("access-ports-body");
  if (!tbody) return;
  const rows = data.ports || [];
  tbody.innerHTML = rows.length
    ? rows
        .map((p) => {
          const allowed = p.allowed_inbound !== false;
          const addrs = (p.addresses || []).slice(0, 2).join(", ") || "—";
          const label = p.label ? btEscape(p.label) : p.port === 22 || p.port === 2222 ? "SSH" : "";
          return `<tr data-port="${p.port}">
            <td class="access-port-num">:${p.port}</td>
            <td>${label || "—"}</td>
            <td>${portRowStatus(p)}</td>
            <td class="hint sm">${btEscape(addrs)}</td>
            <td class="access-port-actions">
              <button type="button" class="btn sm secondary access-port-allow" data-port="${p.port}" ${allowed ? "disabled" : ""}>Abrir</button>
              <button type="button" class="btn sm ghost access-port-deny" data-port="${p.port}" ${!allowed ? "disabled" : ""}>Cerrar</button>
            </td>
          </tr>`;
        })
        .join("")
    : "<tr><td colspan=\"5\" class='empty-item'>Sin puertos TCP en escucha — pulsa Actualizar</td></tr>";
}

function renderAccessUfw(data) {
  const el = $("access-ufw-banner");
  if (!el) return;
  const u = data.ufw || {};
  if (!u.installed) {
    el.classList.remove("hidden");
    el.className = "status-banner card-inset warn";
    el.textContent =
      "Sin ufw en el equipo: solo verás puertos en escucha; «Permitir en firewall» no podrá ejecutar sudo ufw allow.";
    return;
  }
  el.classList.remove("hidden");
  el.className = `status-banner card-inset ${u.active ? "ok" : "warn"}`;
  el.textContent = u.active
    ? `Firewall ufw activo — Abrir/Cerrar ejecuta «sudo ufw allow/deny <puerto>/tcp»`
    : `ufw instalado pero inactivo (${u.status_text || "activa con: sudo ufw enable"})`;
}

async function loadAccessTab(options = {}) {
  const data = await api("/api/v1/access/status", options);
  renderAccessSsh(data);
  renderAccessUfw(data);
  renderAccessPorts(data);
}

$("access-refresh")?.addEventListener("click", async () => {
  try {
    const data = await api("/api/v1/access/ports/refresh", {
      method: "POST",
      body: "{}",
      successMessage: "Puertos actualizados",
    });
    renderAccessSsh(data);
    renderAccessUfw(data);
    renderAccessPorts(data);
  } catch (err) {
    showToast(err.message, "error");
  }
});

function accessPortApplyToast(data) {
  const apply = data.apply;
  if (!apply) return;
  if (apply.applied) {
    const cmd = apply.command || apply.ufw?.command;
    if (cmd) showToast(`Aplicado: ${cmd}`, "ok");
    return;
  }
  if (apply.detail) showToast(apply.detail, "error");
}

$("access-ssh-start")?.addEventListener("click", async () => {
  try {
    await patchAccessSsh(true);
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("access-ssh-stop")?.addEventListener("click", async () => {
  if (!confirm("¿Parar SSH en el dispositivo? Perderás acceso remoto hasta reactivarlo desde consola o el portal.")) return;
  try {
    await patchAccessSsh(false);
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("access-port-add-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const port = Number($("access-port-new")?.value);
  const label = $("access-port-label")?.value?.trim() || undefined;
  if (!port || port < 1 || port > 65535) return showToast("Puerto inválido", "error");
  try {
    const data = await api("/api/v1/access/ports", {
      method: "PATCH",
      body: JSON.stringify({ port, allowed: true, label }),
      successMessage: `Puerto ${port} permitido en firewall`,
    });
    renderAccessUfw(data);
    renderAccessPorts(data);
    $("access-port-new").value = "";
    $("access-port-label").value = "";
    accessPortApplyToast(data);
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("access-ports-body")?.addEventListener("click", async (e) => {
  const allowBtn = e.target.closest(".access-port-allow");
  const denyBtn = e.target.closest(".access-port-deny");
  const port = Number(allowBtn?.dataset.port || denyBtn?.dataset.port);
  if (!port || Number.isNaN(port)) return;
  const allowed = Boolean(allowBtn);
  try {
    const data = await api("/api/v1/access/ports", {
      method: "PATCH",
      body: JSON.stringify({ port, allowed }),
      successMessage: allowed ? `Puerto ${port} abierto (política)` : `Puerto ${port} cerrado (política)`,
    });
    renderAccessSsh(data);
    renderAccessUfw(data);
    renderAccessPorts(data);
    accessPortApplyToast(data);
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("usb-audio-discover")?.addEventListener("click", async () => {
  const progress = $("usb-audio-scan-progress");
  progress?.classList.remove("hidden");
  usbSelectedDiscoverSource = null;
  try {
    const r = await api("/api/v1/audio/usb/discover", { silent: true });
    usbDiscoveredDevices = r.devices || [];
    renderUsbDiscoveredList();
    showToast(`${usbDiscoveredDevices.length} fuente(s) de captura`, "ok");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    progress?.classList.add("hidden");
  }
});

$("usb-register-selected")?.addEventListener("click", async () => {
  if (!usbSelectedDiscoverSource) return;
  const dev = usbDiscoveredDevices.find((d) => d.pulse_source === usbSelectedDiscoverSource);
  const savedSource = usbSelectedDiscoverSource;
  try {
    const row = await api("/api/v1/audio/usb/register", {
      method: "POST",
      body: JSON.stringify({
        pulse_source: usbSelectedDiscoverSource,
        device_name: friendlyAudioDeviceName(dev?.description) || usbSelectedDiscoverSource,
        display_name: readDiscoverDisplayName("usb-discover-display-name"),
      }),
      successMessage: "Entrada USB guardada",
    });
    usbSelectedDiscoverSource = null;
    usbSelectedInputId = row.input_id;
    await loadAudioTab({ silent: true });
    showUsbInputDetail(row.input_id);
    showToast("Puedes cambiar el nombre en el panel de abajo", "ok");
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("usb-save-input")?.addEventListener("click", async () => {
  if (!usbSelectedInputId) return;
  const patch = formToPatch($("usb-input-form"));
  patch.record_enabled = $("usb-input-form").elements.record_enabled.checked;
  try {
    await api(`/api/v1/audio/usb/inputs/${encodeURIComponent(usbSelectedInputId)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
      successMessage: "Entrada USB actualizada",
    });
    await loadAudioTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("usb-unregister")?.addEventListener("click", async () => {
  if (!usbSelectedInputId || !confirm("¿Quitar esta entrada USB del nodo?")) return;
  try {
    await api(`/api/v1/audio/usb/inputs/${encodeURIComponent(usbSelectedInputId)}`, {
      method: "DELETE",
      successMessage: "Entrada eliminada",
    });
    usbSelectedInputId = null;
    $("usb-detail-card")?.classList.add("hidden");
    await loadAudioTab({ silent: true });
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("usb-test-record")?.addEventListener("click", async () => {
  if (!usbSelectedInputId) return;
  const btn = $("usb-test-record");
  btn.disabled = true;
  try {
    const r = await api(`/api/v1/audio/usb/inputs/${encodeURIComponent(usbSelectedInputId)}/test-recording`, {
      method: "POST",
      body: JSON.stringify({ duration_sec: 10 }),
    });
    if (Array.isArray(r.waveform) && r.waveform.length) {
      drawWaveformPeaks($("usb-waveform-canvas"), r.waveform);
    }
    const res = await apiRequest(r.playback_url, { silent: true, jsonBody: false });
    const blob = await res.blob();
    const player = $("usb-test-player");
    if (player.dataset.objectUrl) URL.revokeObjectURL(player.dataset.objectUrl);
    const url = URL.createObjectURL(blob);
    player.dataset.objectUrl = url;
    player.src = url;
    $("usb-test-player-wrap")?.classList.remove("hidden");
    if (r.mock_audio) showToast("Grabación simulada — sin fuente PulseAudio real", "ok");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

let ncmBleSelectedAddress = null;
let ncmBleCommandBusy = false;

function ncmPhaseLabel(phase) {
  const map = {
    disconnected: "Desconectado",
    scanning: "Escaneando…",
    connecting: "Conectando…",
    connected: "GATT conectado",
    authenticated: "Autenticado",
    error: "Error",
  };
  return map[phase] || phase || "—";
}

function renderNcmBleStatus(st) {
  const el = $("ncm-ble-status");
  if (!el || !st) return;
  const rows = [
    ["Fase", ncmPhaseLabel(st.phase)],
    ["Mock", st.mock ? "sí" : "no"],
    ["bleak", st.bleak_available ? "disponible" : "no instalado"],
    ["MAC", st.address || "—"],
    ["Nombre", st.name || st.device_name || "—"],
    ["Token hasta", st.token_expires_at || "—"],
    ["Push recibidos", String(st.push_count ?? 0)],
    ["Último error", st.last_error || "—"],
  ];
  el.innerHTML = rows.map(([k, v]) => `<div><span>${k}</span><strong>${escapeHtml(String(v))}</strong></div>`).join("");
  const connectBtn = $("ncm-ble-connect");
  if (connectBtn) connectBtn.disabled = !ncmBleSelectedAddress || ncmBleCommandBusy;
}

async function loadNiloCardmedBleTab({ silent = false } = {}) {
  try {
    const st = await api("/api/v1/nilocardmed-device/status", { silent });
    renderNcmBleStatus(st);
    const push = await api("/api/v1/nilocardmed-device/push-events", { silent: true });
    const pre = $("ncm-ble-push");
    if (pre) {
      pre.textContent =
        push.events && push.events.length
          ? JSON.stringify(push.events.slice(-5), null, 2)
          : "—";
    }
  } catch (err) {
    if (!silent) showToast(err.message, "error");
  }
}

function renderNcmBleDeviceList(devices) {
  const list = $("ncm-ble-device-list");
  if (!list) return;
  list.innerHTML = "";
  ncmBleSelectedAddress = null;
  for (const d of devices || []) {
    const li = document.createElement("li");
    li.className = "device-list-item";
    const label = d.name || d.address;
    li.innerHTML = `<label class="device-pick"><input type="radio" name="ncm-ble-pick" value="${escapeHtml(d.address)}" /> <span>${escapeHtml(label)}</span> <small>${escapeHtml(d.address)}${d.rssi != null ? ` · ${d.rssi} dBm` : ""}</small></label>`;
    li.querySelector("input")?.addEventListener("change", (ev) => {
      if (ev.target.checked) ncmBleSelectedAddress = d.address;
      const connectBtn = $("ncm-ble-connect");
      if (connectBtn) connectBtn.disabled = !ncmBleSelectedAddress || ncmBleCommandBusy;
    });
    list.appendChild(li);
  }
}

async function ncmBleRunCommand(cmd, payload = {}) {
  if (ncmBleCommandBusy) return;
  ncmBleCommandBusy = true;
  const connectBtn = $("ncm-ble-connect");
  if (connectBtn) connectBtn.disabled = true;
  try {
    const body = { cmd, payload, id: `ui-${cmd}-${Date.now()}` };
    const r = await api("/api/v1/nilocardmed-device/command", {
      method: "POST",
      body: JSON.stringify(body),
      successMessage: `Comando ${cmd}`,
    });
    renderNcmBleStatus(r.status);
    const pre = $("ncm-ble-response");
    if (pre) pre.textContent = JSON.stringify(r.response, null, 2);
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    ncmBleCommandBusy = false;
    const connectBtn2 = $("ncm-ble-connect");
    if (connectBtn2) connectBtn2.disabled = !ncmBleSelectedAddress;
  }
}

$("ncm-ble-refresh")?.addEventListener("click", () => loadNiloCardmedBleTab({}));

$("ncm-ble-scan")?.addEventListener("click", async () => {
  const prog = $("ncm-ble-scan-progress");
  prog?.classList.remove("hidden");
  try {
    const r = await api("/api/v1/nilocardmed-device/scan", {
      method: "POST",
      body: JSON.stringify({}),
      successMessage: "Escaneo BLE",
    });
    renderNcmBleDeviceList(r.devices);
    renderNcmBleStatus(r.status);
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    prog?.classList.add("hidden");
  }
});

$("ncm-ble-connect")?.addEventListener("click", async () => {
  if (!ncmBleSelectedAddress) return;
  try {
    const r = await api("/api/v1/nilocardmed-device/connect", {
      method: "POST",
      body: JSON.stringify({ address: ncmBleSelectedAddress }),
      successMessage: "Conectado por GATT",
    });
    renderNcmBleStatus(r.status);
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("ncm-ble-disconnect")?.addEventListener("click", async () => {
  try {
    const r = await api("/api/v1/nilocardmed-device/disconnect", { method: "POST" });
    renderNcmBleStatus(r.status);
    showToast("Sesión BLE cerrada", "ok");
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("ncm-ble-auth-form")?.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const pwd = $("ncm-ble-password")?.value || "0000";
  try {
    const r = await api("/api/v1/nilocardmed-device/auth", {
      method: "POST",
      body: JSON.stringify({ password: pwd }),
      successMessage: "Autenticado",
    });
    renderNcmBleStatus(r.status);
    const pre = $("ncm-ble-response");
    if (pre) pre.textContent = JSON.stringify(r.response, null, 2);
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.querySelectorAll("[id^=ncm-cmd-]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const cmd = btn.getAttribute("data-cmd");
    if (cmd) ncmBleRunCommand(cmd).catch(() => {});
  });
});

$("ncm-custom-run")?.addEventListener("click", () => {
  const cmd = ($("ncm-custom-cmd")?.value || "").trim();
  if (!cmd) return;
  ncmBleRunCommand(cmd).catch(() => {});
});

if (localStorage.getItem(TOKEN_KEY)) {
  $("login-screen").classList.add("hidden");
  $("app").classList.remove("hidden");
  loadDashboard({ silent: true }).catch(logout);
}

initTheme();
initSubtabs("camera-subtabs");
initSubtabs("monitoring-subtabs");
initSubtabs("mqtt-subtabs");
initSubtabs("cardmed-subtabs");
initMonitoringExportPanel();
initPoseEstimatorPicker();
initLandmarkPresets();
updateTestTimerPreview();
updatePageHeading("dashboard");
