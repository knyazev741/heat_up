const API = "/dashboard/api";
const state = { route: "overview", accountId: null };

const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
const stateClass = (value) => /succeeded|completed|healthy|eligible|ready/i.test(value) ? "state-good" : /unknown|failed|error|expired|closed|blocked/i.test(value) ? "state-bad" : "state-warn";
const text = (value, fallback = "—") => value === null || value === undefined || value === "" ? fallback : esc(value);

async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, {
    credentials: "same-origin",
    headers: {"Content-Type": "application/json"},
    ...options,
  });
  if (response.status === 401) {
    showLogin();
    throw new Error("Требуется вход");
  }
  let body = {};
  try { body = await response.json(); } catch (_) { body = {}; }
  if (!response.ok) throw new Error(body.detail || body.message || `HTTP ${response.status}`);
  return body;
}

function showLogin() {
  $("app-shell").hidden = true;
  $("login-view").hidden = false;
}
function showApp() {
  $("login-view").hidden = true;
  $("app-shell").hidden = false;
}
function setBusy(button, busy) {
  if (!button) return;
  button.disabled = busy;
}
function stat(label, value) {
  return `<div class="stat"><span class="stat-value">${text(value)}</span><span class="stat-label">${esc(label)}</span></div>`;
}
function metric(label, value) {
  return `<div class="metric-row"><span>${esc(label)}</span><span>${text(value)}</span></div>`;
}
function episodeRow(item) {
  return `<tr><td><button class="table-link" data-episode="${esc(item.episode_uuid)}">${text(item.goal)}</button></td><td class="${stateClass(item.state)}">${text(item.state)}</td><td>${text(item.planned_start)}<br><span class="muted">${text(item.planned_end)}</span></td></tr>`;
}
function actionRow(item) {
  return `<tr><td>${text(item.request_id)}</td><td>${text(item.action_class)}</td><td class="${stateClass(item.outcome)}">${text(item.outcome)}</td><td>${text(item.ks_go_task_uuid)}</td></tr>`;
}

function renderExecutionChart(episodes) {
  const counts = episodes.reduce((acc, item) => {
    acc[item.state] = (acc[item.state] || 0) + 1;
    return acc;
  }, {});
  const total = Object.values(counts).reduce((sum, value) => sum + value, 0) || 1;
  const palette = {completed: "completed", noop: "noop", expired: "expired", failed: "failed", running: "running", scheduled: "scheduled"};
  $("execution-total").textContent = `${total} episodes`;
  $("execution-chart").innerHTML = Object.entries(counts).map(([name, count]) => {
    const height = Math.max(8, Math.round((count / total) * 100));
    return `<div class="chart-bar ${palette[name] || "scheduled"}" style="height:${height}%" title="${name}: ${count}"></div>`;
  }).join("");
  $("execution-legend").innerHTML = Object.entries(counts).map(([name, count]) => `<span class="legend-item"><i class="legend-swatch ${palette[name] || "scheduled"}"></i>${name}: ${count}</span>`).join("");
}

async function loadOverview() {
  const [overview, episodes, actions, settings] = await Promise.all([
    api("/overview"), api("/episodes"), api("/actions"), api("/settings"),
  ]);
  $("connection-status").textContent = overview.full_logic_enabled ? "Полная логика · healthy" : "Ограниченный режим";
  $("pilot-mode").textContent = settings.full_logic_enabled ? "Full logic" : "Limited mode";
  $("pilot-ids").textContent = settings.pilot_account_ids.join(", ") || "allowlist disabled";
  renderExecutionChart(episodes);
  $("overview-stats").innerHTML = [
    stat("Programs", overview.programs), stat("Work attached", overview.attached),
    stat("UNKNOWN", overview.unknown), stat("Accounts", overview.accounts),
    stat("Targets", overview.targets), stat("Open handoffs", overview.handoffs_open),
  ].join("");
  $("overview-episodes").innerHTML = episodes.slice(0, 12).map(episodeRow).join("") || "<tr><td colspan=3>Нет Episodes</td></tr>";
  $("overview-work").innerHTML = [
    metric("Scheduler", overview.scheduler_enabled ? "enabled" : "manual only"),
    metric("Full logic", overview.full_logic_enabled ? "enabled" : "disabled"),
    metric("Safety switch", overview.warmup_actions_switch.paused ? "paused" : "active"),
    metric("Open UNKNOWN", overview.unknown),
  ].join("");
}

async function loadAccounts() {
  const accounts = await api("/accounts");
  $("accounts-table").innerHTML = accounts.map((a) => `<tr>
    <td><strong>#${a.id}</strong><br><span class="muted">${text(a.session_id)}</span></td>
    <td class="${stateClass(a.health)}">${text(a.health)}${a.frozen ? " · frozen" : ""}${a.banned ? " · banned" : ""}${a.deleted ? " · deleted" : ""}</td>
    <td>${text(a.program_state)}<br><span class="muted">stage ${a.warmup_stage}</span></td>
    <td>${text(a.work_mode)}<br><span class="muted">fence ${a.work_fence}</span></td>
    <td><span class="state-good">${a.reads_24h} чтений</span> · ${a.joins_24h} joins<br><span class="muted">${a.noop_24h} NOOP · ${a.joined_targets} каналов</span></td>
    <td>${a.allowlisted ? "да" : "нет"}</td>
    <td><button class="button secondary" data-account="${a.id}">Детали</button> <button class="button primary" data-warmup="${a.id}">Запуск</button></td>
  </tr>`).join("") || "<tr><td colspan=6>Нет аккаунтов</td></tr>";
}

async function loadTargets() {
  const targets = await api("/targets");
  $("targets-table").innerHTML = targets.map((t) => `<tr>
    <td><a class="table-link" href="https://t.me/${encodeURIComponent((t.username || "").replace(/^@/, ""))}" target="_blank" rel="noreferrer">${text(t.username)}</a></td>
    <td>${t.account_id}</td><td class="${stateClass(t.status)}">${text(t.status)}</td><td>${text(t.membership)}</td>
    <td>${t.discussion_allowed ? "разрешено" : "запрещено"}</td><td>${text((t.topics || []).join(", "))}</td>
  </tr>`).join("") || "<tr><td colspan=6>Нет eligible targets</td></tr>";
}

async function loadEpisodes() {
  const [episodes, actions] = await Promise.all([api("/episodes"), api("/actions")]);
  $("episodes-table").innerHTML = episodes.map((e) => `<tr><td>${text(e.episode_uuid)}</td><td>${text(e.goal)}</td><td class="${stateClass(e.state)}">${text(e.state)}</td><td>${text(e.reason)}</td></tr>`).join("") || "<tr><td colspan=4>Нет Episodes</td></tr>";
  $("actions-table").innerHTML = actions.map(actionRow).join("") || "<tr><td colspan=4>Нет ActionIntents</td></tr>";
}

async function loadCohort() {
  const report = await api("/cohort");
  $("cohort-report").innerHTML = (report.arms || []).map((arm) => `<article class="cohort-arm">
    <h2>${text(arm.experiment_arm)}</h2>
    <p class="section-intro">Accounts: ${arm.accounts} · incidents: ${arm.incidents} · actions: ${arm.actions}</p>
    <div class="metric-list">
      ${metric("Incident rate", arm.incident_rate)}${metric("Wilson interval", arm.incident_interval.join(" – "))}
      ${metric("Incident / 100 ops", arm.incident_per_100_operations)}${metric("Incident / 1000 account-days", arm.incident_per_1000_account_days)}
      ${metric("Reads / joins / comments", `${arm.reads} / ${arm.joins} / ${arm.comments}`)}
      ${metric("UNKNOWN", arm.unknown)}${metric("Duplicate mutations", arm.duplicate_mutation_count)}
      ${metric("NOOP Episodes", arm.noop_episodes)}${metric("Policy", arm.policy_version)}
    </div>
  </article>`).join("") || "<p class=\"muted\">Нет назначенных cohort arms.</p>";
}

async function loadSettings() {
  const settings = await api("/settings");
  $("settings-flags").innerHTML = [
    metric("Scheduler", settings.scheduler_enabled), metric("Full logic", settings.full_logic_enabled),
    metric("Passive", settings.passive_enabled), metric("Community", settings.community_enabled),
    metric("Passive shared", settings.passive_shared_enabled), metric("Readiness enforce", settings.readiness_enforce),
    metric("Order coexistence", settings.order_coexistence), metric("Pilot IDs", settings.pilot_account_ids.join(", ")),
    metric("Planner model", settings.planner_model), metric("Writer model", settings.writer_model),
    metric("DeepSeek key", settings.deepseek_key_present ? "присутствует" : "не задан"),
    metric("Fallback", settings.fallback_configured ? "настроен" : "не задан"),
    metric("Dashboard password hash", settings.dashboard_password_hash_configured ? "настроен" : "default admin"),
  ].join("");
}

async function warmupAccount(accountId) {
  await api("/warmup-now", {method: "POST", body: JSON.stringify({account_id: accountId})});
  await loadOverview();
}

async function showAccount(accountId) {
  const detail = await api(`/accounts/${accountId}`);
  $("account-detail").innerHTML = `
    <div class="detail-block"><h3>Program</h3><pre class="command-block">${text(JSON.stringify(detail.program, null, 2))}</pre></div>
    <div class="detail-block"><h3>Episodes</h3><div class="table-wrap"><table><tbody>${detail.episodes.map(episodeRow).join("")}</tbody></table></div></div>
    <div class="detail-block"><h3>Actions</h3><div class="table-wrap"><table><tbody>${detail.actions.map(actionRow).join("")}</tbody></table></div></div>`;
  $("account-dialog").showModal();
}

function routeTo(route) {
  state.route = route;
  const labels = {overview: "Обзор", accounts: "Аккаунты", targets: "Targets", episodes: "Episodes", work: "Работа", cohort: "Cohort", settings: "Настройки", search: "Поиск"};
  $("current-section").textContent = labels[route] || route;
  $("sidebar").classList.remove("open");
  $("sidebar-overlay").hidden = true;
  document.querySelectorAll(".page-section").forEach((section) => { section.hidden = section.id !== route; });
  document.querySelectorAll(".nav-link").forEach((button) => button.classList.toggle("active", button.dataset.route === route));
  const loaders = {overview: loadOverview, accounts: loadAccounts, targets: loadTargets, episodes: loadEpisodes, cohort: loadCohort, settings: loadSettings, search: () => {}};
  Promise.resolve(loaders[route]()).catch((error) => { $("connection-status").textContent = error.message; });
}

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  setBusy(button, true);
  try {
    await api("/login", {method: "POST", body: JSON.stringify({password: $("password").value})});
    $("password").value = "";
    showApp();
    routeTo("overview");
  } catch (error) {
    $("login-error").textContent = error.message;
    $("login-error").hidden = false;
  } finally { setBusy(button, false); }
});
$("logout-button").addEventListener("click", async () => { await api("/logout", {method: "POST"}); showLogin(); });
$("refresh-button").addEventListener("click", () => routeTo(state.route));
$("pause-button").addEventListener("click", async () => {
  await api("/pause", {method: "POST", body: JSON.stringify({paused: true, reason: "dashboard manual pause"})});
  $("connection-status").textContent = "Пауза включена";
});
$("attach-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.target));
  const button = event.target.querySelector("button");
  setBusy(button, true);
  try {
    const result = await api("/work/attach", {method: "POST", body: JSON.stringify({account_id: Number(data.account_id), work_id: Number(data.work_id), work_mode: data.work_mode})});
    $("attach-result").textContent = `Work ${result.work_id}: ${result.state}`;
  } catch (error) { $("attach-result").textContent = error.message; }
  finally { setBusy(button, false); }
});
$("search-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.target));
  const button = event.target.querySelector("button");
  setBusy(button, true);
  $("search-status").textContent = "Живой поиск…";
  try {
    const result = await api("/search", {method: "POST", body: JSON.stringify({
      interests: data.interests.split(",").map((value) => value.trim()).filter(Boolean),
      limit: Number(data.limit), account_id: data.account_id ? Number(data.account_id) : null,
    })});
    $("search-status").textContent = `Найдено: ${result.count}`;
    $("search-results").innerHTML = result.results.map((item) => `<tr><td>${text(item.chat_username)}</td><td>${text(item.chat_type)}</td><td>${text(item.relevance_score)}</td><td>${text(item.relevance_reason)}</td></tr>`).join("");
  } catch (error) { $("search-status").textContent = error.message; }
  finally { setBusy(button, false); }
});
$("accounts-table").addEventListener("click", (event) => {
  const detail = event.target.closest("[data-account]");
  const warmup = event.target.closest("[data-warmup]");
  if (detail) showAccount(Number(detail.dataset.account)).catch((error) => { $("connection-status").textContent = error.message; });
  if (warmup) warmupAccount(Number(warmup.dataset.warmup)).catch((error) => { $("connection-status").textContent = error.message; });
});
document.querySelectorAll("[data-route]").forEach((button) => button.addEventListener("click", () => routeTo(button.dataset.route)));
$("dialog-close").addEventListener("click", () => $("account-dialog").close());
$("account-dialog").addEventListener("click", (event) => { if (event.target === $("account-dialog")) $("account-dialog").close(); });
$("mobile-menu-button").addEventListener("click", () => {
  const open = !$("sidebar").classList.contains("open");
  $("sidebar").classList.toggle("open", open);
  $("sidebar-overlay").hidden = !open;
});
$("sidebar-overlay").addEventListener("click", () => {
  $("sidebar").classList.remove("open");
  $("sidebar-overlay").hidden = true;
});

(async function boot() {
  try { await api("/session"); showApp(); routeTo("overview"); }
  catch (_) { showLogin(); }
})();
