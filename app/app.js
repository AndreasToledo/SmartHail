const REFRESH_INTERVAL_MS = 15000;
const labels = {
  low: "Baixo",
  moderate: "Moderado",
  high: "Alto",
  unknown: "Indisponível",
  hybrid: "Misto",
  retracted: "Recolhida",
  deployed: "Ativada",
  deploying: "Ativando",
  retracting: "Recolhendo",
  fault: "Falha",
  unknown_state: "Desconhecido",
};

const byId = (id) => document.getElementById(id);
let toastTimer;
let requestInFlight = false;

function displayTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Horário inválido" : date.toLocaleString("pt-BR");
}

function showToast(message, isError = false) {
  const toast = byId("toast");
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("show");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("show"), 3500);
}

async function requestJson(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body) headers["Content-Type"] = "application/json";
  if (options.method === "POST") {
    const token = sessionStorage.getItem("smarthailApiToken");
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  const response = await fetch(path, {
    cache: "no-store",
    ...options,
    headers,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Falha HTTP ${response.status}`);
  return data;
}

function setConnection(connected, message) {
  const element = byId("connection");
  element.classList.toggle("online", connected);
  element.classList.toggle("offline", !connected);
  byId("connection-label").textContent = message;
}

function setChip(element, value, classNamePrefix = "chip") {
  element.className = `chip ${classNamePrefix}-${value || "unknown"}`;
  element.textContent = labels[value] || value || "Indisponível";
}

function renderStatus(data) {
  const record = data.sensor.record;
  const measures = record.measures;
  const risk = data.risk;
  const cover = data.cover;

  byId("system-mode").textContent = labels[data.mode] || "Indisponível";
  byId("risco").dataset.level = risk.risk_level;
  byId("capa").dataset.state = cover.device_state;
  byId("sensor-updated").textContent = displayTime(record.recorded_at);
  byId("cover-state").textContent = labels[cover.device_state] || "Desconhecido";
  byId("sensor-source").textContent = data.sensor.is_simulated ? "Sensor simulado" : "Sensor físico";
  byId("temperature").textContent = measures.temperature_c === undefined
    ? "—"
    : `${Number(measures.temperature_c).toFixed(1)} °C`;
  byId("humidity").textContent = measures.relative_humidity_pct === undefined
    ? "—"
    : `${Number(measures.relative_humidity_pct).toFixed(0)}%`;
  byId("wind").textContent = measures.wind_speed_m_s === undefined
    ? "—"
    : `${Number(measures.wind_speed_m_s).toFixed(1)} m/s`;
  byId("pressure").textContent = measures.pressure_hpa === undefined
    ? "—"
    : `${Number(measures.pressure_hpa).toFixed(0)} hPa`;
  byId("sensor-note").textContent = `Leitura ${record.record_id.slice(0, 8)} · registrada em ${displayTime(record.recorded_at)}.`;

  setChip(byId("risk-level"), risk.risk_level);
  byId("risk-explanation").textContent = risk.explanation;
  byId("risk-method").textContent = `Método: ${risk.method_version}`;
  byId("risk-time").textContent = displayTime(risk.evaluated_at);

  setChip(byId("cover-chip"), cover.device_state);
  byId("cover-device").textContent =
    `${cover.device_id} · ${cover.is_simulated ? "atuador simulado" : "hardware"} · ${cover.adapter_id}`;
  byId("simulator-panel").hidden = !data.sensor.is_simulated;

  renderWeather(data.weather_api);
  byId("last-updated").textContent = `Painel atualizado: ${displayTime(data.generated_at)}`;
}

function renderWeather(weather) {
  const state = byId("weather-state");
  const list = byId("forecast-list");
  list.replaceChildren();
  if (!weather.configured) {
    state.textContent = "Configure latitude e longitude em API_confs/settings.json para habilitar a consulta.";
    return;
  }
  if (weather.error) {
    state.textContent = `Última consulta falhou: ${weather.error}`;
  } else if (!weather.updated_at) {
    state.textContent = "Local configurado; previsão ainda não consultada.";
  } else {
    state.textContent = `Atualizada em ${displayTime(weather.updated_at)}.`;
  }
  for (const record of weather.records || []) {
    const item = document.createElement("div");
    item.className = "forecast-item";
    const name = document.createElement("span");
    name.textContent = record.record_type === "forecast" ? "Previsão" : "Observação da API";
    const detail = document.createElement("span");
    const m = record.measures;
    const parts = [];
    if (m.temperature_c !== undefined) parts.push(`${Number(m.temperature_c).toFixed(1)} °C`);
    if (m.relative_humidity_pct !== undefined) parts.push(`${Number(m.relative_humidity_pct).toFixed(0)}% umidade`);
    if (m.precipitation_probability_pct !== undefined) parts.push(`${Number(m.precipitation_probability_pct).toFixed(0)}% chuva`);
    detail.textContent = `${parts.join(" · ") || "Sem medidas"} · ${displayTime(record.valid_at || record.recorded_at)}`;
    item.append(name, detail);
    list.append(item);
  }
}

async function refreshStatus() {
  if (requestInFlight) return;
  requestInFlight = true;
  try {
    const status = await requestJson("/api/v1/status");
    renderStatus(status);
    setConnection(true, status.mode === "simulation" ? "API conectada · simulação" : "API conectada");
  } catch (error) {
    setConnection(false, "Sem conexão com o sistema");
    byId("sensor-note").textContent = error.message;
  } finally {
    requestInFlight = false;
  }
}

async function refreshEvents() {
  try {
    const result = await requestJson("/api/v1/events?limit=12");
    const container = byId("events-list");
    container.replaceChildren();
    if (result.events.length === 0) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "Nenhum evento registrado ainda.";
      container.append(empty);
      return;
    }
    for (const event of result.events) {
      const row = document.createElement("div");
      row.className = "event-row";
      const type = document.createElement("strong");
      type.textContent = event.event_type.replaceAll("_", " ");
      const time = document.createElement("span");
      time.textContent = displayTime(event.recorded_at);
      const details = document.createElement("span");
      const payload = event.payload || {};
      details.textContent = payload.action
        ? `${payload.action} · ${payload.device_id || ""}`
        : payload.status
          ? `${payload.status} · ${payload.device_state || ""}`
          : payload.scenario
            ? `Cenário: ${payload.scenario}`
            : payload.message || event.correlation_id;
      row.append(type, time, details);
      container.append(row);
    }
  } catch (error) {
    showToast(`Não foi possível carregar o histórico: ${error.message}`, true);
  }
}

async function sendCoverCommand(action) {
  const actionText = action === "deploy" ? "ativar a capa" : "recolher a capa";
  if (!window.confirm(`Confirmar ${actionText}? No MVP, a ação será executada apenas no simulador.`)) return;
  const buttons = [byId("deploy-button"), byId("retract-button")];
  buttons.forEach((button) => { button.disabled = true; });
  byId("command-result").textContent = "Comando enviado; aguardando confirmação do dispositivo...";
  try {
    const response = await requestJson("/api/v1/device/commands", {
      method: "POST",
      body: JSON.stringify({ action, confirmed: true }),
    });
    const completed = response.status === "completed";
    byId("command-result").textContent = completed
      ? `Confirmado: ${labels[response.device_state] || response.device_state} · ${displayTime(response.reported_at)}`
      : `Dispositivo respondeu ${response.status}: ${response.error_code || "sem detalhe"}.`;
    showToast(completed ? "Estado confirmado pelo simulador." : "O dispositivo não confirmou a ação.", !completed);
    await Promise.all([refreshStatus(), refreshEvents()]);
  } catch (error) {
    byId("command-result").textContent = `Falha no comando: ${error.message}`;
    showToast(error.message, true);
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

byId("refresh-button").addEventListener("click", refreshStatus);
byId("events-button").addEventListener("click", refreshEvents);
byId("deploy-button").addEventListener("click", () => sendCoverCommand("deploy"));
byId("retract-button").addEventListener("click", () => sendCoverCommand("retract"));
byId("weather-button").addEventListener("click", async () => {
  const button = byId("weather-button");
  button.disabled = true;
  try {
    await requestJson("/api/v1/weather/refresh", { method: "POST", body: "{}" });
    showToast("Previsão meteorológica atualizada.");
    await refreshStatus();
  } catch (error) {
    showToast(`Falha na consulta: ${error.message}`, true);
    await refreshStatus();
  } finally {
    button.disabled = false;
  }
});
byId("scenario-button").addEventListener("click", async () => {
  try {
    await requestJson("/api/v1/simulation/scenario", {
      method: "POST",
      body: JSON.stringify({ scenario: byId("scenario-select").value }),
    });
    showToast("Cenário do sensor atualizado.");
    await Promise.all([refreshStatus(), refreshEvents()]);
  } catch (error) {
    showToast(`Não foi possível alterar o cenário: ${error.message}`, true);
  }
});
byId("save-token").addEventListener("click", () => {
  const token = byId("api-token").value.trim();
  if (token) sessionStorage.setItem("smarthailApiToken", token);
  else sessionStorage.removeItem("smarthailApiToken");
  byId("api-token").value = "";
  showToast(token ? "Token guardado somente nesta sessão do navegador." : "Token de sessão removido.");
});

refreshStatus();
refreshEvents();
window.setInterval(refreshStatus, REFRESH_INTERVAL_MS);

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js").catch((error) => {
      console.warn("Service worker indisponível:", error);
    });
  });
}
