let state = {
  lang: "fa",
  connected: false,
  connecting: false,
  pinging: false,
  checking_account: false,
  creating_account: false,
  refreshing_servers: false,
  mode: "proxy",
  kill_switch: false,
  split_tunnel: true,
  system_proxy: true,
  auto_renew: true,
  local_port: 8080,
  selected_endpoint: "",
  servers: [],
  sort_by_ping: false,
  ip: "IP: ...",
  sub_text: "...",
  sub_ok: false,
  sub_expired: false,
  singbox_hint: "",
  down_bps: 0,
  up_bps: 0,
  uptime_sec: 0,
  update_available: false,
  latest_version: "3.0.2",
  updating: false,
  toast: null,
  logs: []
};

let lastServersDigest = "";
let lastLogsDigest = "";
let lastToastId = 0;
let toastTimer = null;

const TEXT = {
  fa: {
    subtitle: "فیلترشکن رایگان و متن‌باز (HTTPS / TUN)",
    langBtn: "EN",
    disconnected: "● قطع است",
    connecting: "● در حال اتصال...",
    connectedProxy: "● متصل (Proxy)",
    connectedTun: "● متصل (Full TUN)",
    connect: "اتصال",
    disconnect: "قطع اتصال",
    fastest: "⚡ سریع‌ترین",
    modeLabel: "حالت اتصال:",
    modeTun: "Full TUN (همه برنامه‌ها)",
    modeProxy: "پروکسی سیستم (سریع / بدون ادمین)",
    tabServers: "سرورها",
    tabSettings: "اکانت و تنظیمات",
    allCountries: "همه کشورها",
    searchPlaceholder: "جستجوی کشور، شهر یا آدرس...",
    sortPing: "مرتب‌سازی پینگ",
    pingAll: "تست پینگ همه",
    pinging: "در حال پینگ...",
    thCountry: "کشور و شهر",
    thHost: "آدرس سرور",
    thProto: "پروتکل",
    thPing: "پینگ (TLS)",
    thAction: "عملیات",
    rowConnect: "اتصال",
    rowConnected: "متصل",
    acctTitle: "اطلاعات اکانت و پورت محلی",
    lblEmail: "ایمیل",
    lblPassword: "رمز عبور",
    lblPort: "پورت محلی",
    show: "نمایش",
    hide: "مخفی",
    lblSysProxy: "تنظیم خودکار پروکسی سیستم (ویندوز / لینوکس)",
    descSysProxy: "تنظیم خودکار آدرس 127.0.0.1:8080 هنگام اتصال در حالت پروکسی",
    lblAutoRenew: "ساخت خودکار اکانت تصادفی در صورت نبود یا انقضا",
    descAutoRenew: "تمدید خودکار اشتراک ۳ روزه پیش از قطع شدن تونل",
    lblSplit: "عبور مستقیم دامنه‌های ایران (Split Tunneling)",
    descSplit: "باز کردن سایت‌های *.ir و شبکه محلی بدون عبور از VPN",
    save: "ذخیره تنظیمات",
    checkAcct: "بررسی اکانت",
    newAcct: "اکانت تصادفی جدید",
    refreshSrv: "بروزرسانی سرورها",
    logsTitle: "لاگ زنده هسته (sing-box)",
    copy: "کپی",
    clear: "پاک کردن"
  },
  en: {
    subtitle: "Open-Source HTTPS & TUN VPN",
    langBtn: "FA",
    disconnected: "● Disconnected",
    connecting: "● Connecting...",
    connectedProxy: "● Connected (Proxy)",
    connectedTun: "● Connected (Full TUN)",
    connect: "Connect",
    disconnect: "Disconnect",
    fastest: "⚡ Fastest",
    modeLabel: "Tunnel Mode:",
    modeTun: "Full TUN (All Apps)",
    modeProxy: "System Proxy (Fast / No Admin)",
    tabServers: "Servers",
    tabSettings: "Account & Settings",
    allCountries: "All Countries",
    searchPlaceholder: "Search country, city, or host...",
    sortPing: "Sort by Ping",
    pingAll: "Ping All (TLS)",
    pinging: "Pinging...",
    thCountry: "Location",
    thHost: "Endpoint",
    thProto: "Protocol",
    thPing: "Ping (TLS)",
    thAction: "Action",
    rowConnect: "Connect",
    rowConnected: "Connected",
    acctTitle: "Account & Local Port",
    lblEmail: "Email",
    lblPassword: "Password",
    lblPort: "Local Port",
    show: "Show",
    hide: "Hide",
    lblSysProxy: "Set OS System Proxy automatically (Windows / Linux)",
    descSysProxy: "Automatically routes OS traffic via 127.0.0.1:8080 in Proxy mode",
    lblAutoRenew: "Auto-create random account if missing or expired",
    descAutoRenew: "Automatically renews 3-day trial before tunnel drops",
    lblSplit: "Bypass Iranian domains (Split Tunneling)",
    descSplit: "Open *.ir sites and local networks directly without VPN",
    save: "Save Settings",
    checkAcct: "Check Account",
    newAcct: "New Random Account",
    refreshSrv: "Refresh Servers",
    logsTitle: "Live Core Logs (sing-box)",
    copy: "Copy",
    clear: "Clear"
  }
};

function t(k) {
  return (TEXT[state.lang] || TEXT.fa)[k] || k;
}

function fmtSpeed(bps) {
  if (!bps || bps <= 0) return "0 KB/s";
  if (bps < 1024 * 1024) return `${(bps / 1024).toFixed(1)} KB/s`;
  return `${(bps / (1024 * 1024)).toFixed(2)} MB/s`;
}

function fmtTime(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const h = String(Math.floor(s / 3600)).padStart(2, "0");
  const m = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  const r = String(s % 60).padStart(2, "0");
  return `${h}:${m}:${r}`;
}

function applyState(next) {
  if (!next) return;
  const prevCount = state.servers.length;
  state = { ...state, ...next };

  document.documentElement.lang = state.lang;
  document.documentElement.dir = state.lang === "fa" ? "rtl" : "ltr";

  document.getElementById("appSubtitle").textContent = t("subtitle");
  document.getElementById("langBtn").textContent = t("langBtn");
  document.getElementById("btnFastest").textContent = t("fastest");
  document.getElementById("modeLabel").textContent = t("modeLabel");
  document.getElementById("modeTun").textContent = t("modeTun");
  document.getElementById("modeProxy").textContent = t("modeProxy");
  document.getElementById("tabServersBtn").textContent = `${t("tabServers")} (${state.servers.length})`;
  document.getElementById("tabSettingsBtn").textContent = t("tabSettings");
  document.getElementById("searchInput").placeholder = t("searchPlaceholder");
  document.getElementById("btnSortPing").textContent = t("sortPing");
  document.getElementById("btnPingAll").textContent = state.pinging ? t("pinging") : t("pingAll");
  document.getElementById("btnPingAll").disabled = !!state.pinging;

  document.getElementById("thCountry").textContent = t("thCountry");
  document.getElementById("thHost").textContent = t("thHost");
  document.getElementById("thProto").textContent = t("thProto");
  document.getElementById("thPing").textContent = t("thPing");
  document.getElementById("thAction").textContent = t("thAction");

  document.getElementById("acctCardTitle").textContent = t("acctTitle");
  document.getElementById("lblEmail").textContent = t("lblEmail");
  document.getElementById("lblPassword").textContent = t("lblPassword");
  document.getElementById("lblPort").textContent = t("lblPort");
  document.getElementById("lblSysProxy").textContent = t("lblSysProxy");
  document.getElementById("descSysProxy").textContent = t("descSysProxy");
  document.getElementById("lblAutoRenew").textContent = t("lblAutoRenew");
  document.getElementById("descAutoRenew").textContent = t("descAutoRenew");
  document.getElementById("lblSplit").textContent = t("lblSplit");
  document.getElementById("descSplit").textContent = t("descSplit");
  document.getElementById("btnSave").textContent = t("save");
  setLoadingBtn("btnCheckAcct", state.checking_account, t("checkAcct"), state.lang === "fa" ? "در حال بررسی..." : "Checking...");
  setLoadingBtn("btnNewAcct", state.creating_account, t("newAcct"), state.lang === "fa" ? "در حال ساخت..." : "Creating...");
  setLoadingBtn("btnRefreshSrv", state.refreshing_servers, t("refreshSrv"), state.lang === "fa" ? "در حال دریافت..." : "Refreshing...");
  setLoadingBtn("btnPingAll", state.pinging, t("pingAll"), t("pinging"));
  document.getElementById("logsCardTitle").textContent = t("logsTitle");
  document.getElementById("btnCopyLogs").textContent = t("copy");
  document.getElementById("btnClearLogs").textContent = t("clear");

  document.getElementById("ipPill").textContent = state.ip;
  const updBtn = document.getElementById("btnUpdate");
  if (state.updating) {
    updBtn.innerHTML = `<span class="spinner"></span> ${state.lang === "fa" ? "در حال دانلود..." : "Updating..."}`;
    updBtn.className = "pill pill-amber";
    updBtn.disabled = true;
  } else if (state.update_available) {
    updBtn.textContent = state.lang === "fa" ? `نصب نسخه v${state.latest_version}` : `Update v${state.latest_version}`;
    updBtn.className = "pill pill-green";
    updBtn.disabled = false;
  } else {
    updBtn.textContent = state.lang === "fa" ? "بررسی آپدیت" : "Check Update";
    updBtn.className = "pill";
    updBtn.disabled = false;
  }
  const subPill = document.getElementById("subPill");
  subPill.textContent = state.sub_text;
  subPill.className = "pill " + (state.sub_ok && !state.sub_expired ? "pill-green" : state.sub_expired ? "pill-red" : "pill-amber");
  const acctBadge = document.getElementById("acctBadge");
  acctBadge.textContent = state.sub_text;
  acctBadge.className = "pill " + (state.sub_ok && !state.sub_expired ? "pill-green" : "pill-amber");

  const statusPill = document.getElementById("statusPill");
  const btnConn = document.getElementById("btnConnect");
  if (state.connecting) {
    statusPill.textContent = t("connecting");
    statusPill.className = "pill pill-amber";
    btnConn.innerHTML = `<span class="spinner"></span> ${t("connecting").replace("● ", "")}`;
    btnConn.disabled = true;
  } else if (state.connected) {
    statusPill.textContent = state.mode === "tun" ? t("connectedTun") : t("connectedProxy");
    statusPill.className = "pill pill-green";
    btnConn.textContent = t("disconnect");
    btnConn.className = "btn btn-danger";
    btnConn.disabled = false;
  } else {
    statusPill.textContent = t("disconnected");
    statusPill.className = "pill pill-red";
    btnConn.textContent = t("connect");
    btnConn.className = "btn btn-teal";
    btnConn.disabled = false;
  }

  document.getElementById("modeTun").classList.toggle("active", state.mode === "tun");
  document.getElementById("modeProxy").classList.toggle("active", state.mode === "proxy");
  document.getElementById("ksSwitch").classList.toggle("on", !!state.kill_switch);
  document.getElementById("stSwitch").classList.toggle("on", !!state.split_tunnel);
  document.getElementById("splitSwitch2").classList.toggle("on", !!state.split_tunnel);
  document.getElementById("sysProxySwitch").classList.toggle("on", !!state.system_proxy);
  document.getElementById("autoRenewSwitch").classList.toggle("on", !!state.auto_renew);
  document.getElementById("singboxHint").textContent = state.singbox_hint || "sing-box";

  document.getElementById("btnCopy").textContent = `127.0.0.1:${state.local_port}`;
  document.getElementById("statDown").textContent = fmtSpeed(state.down_bps);
  document.getElementById("statUp").textContent = fmtSpeed(state.up_bps);
  document.getElementById("statTimer").textContent = fmtTime(state.uptime_sec);

  if (document.activeElement !== document.getElementById("inEmail") && state.email !== undefined) {
    document.getElementById("inEmail").value = state.email || "";
  }
  if (document.activeElement !== document.getElementById("inPassword") && state.password !== undefined) {
    document.getElementById("inPassword").value = state.password || "";
  }
  if (document.activeElement !== document.getElementById("inPort") && state.local_port) {
    document.getElementById("inPort").value = String(state.local_port);
  }

  const sel = state.servers.find((s) => s.endpoint === state.selected_endpoint);
  if (sel) {
    document.getElementById("heroTitle").textContent = `${sel.flag} ${sel.label}`;
    document.getElementById("heroEndpoint").textContent =
      state.mode === "tun"
        ? `Full TUN (ArminVPNTUN 172.19.0.1/30) → TLS ${sel.endpoint}`
        : `Local 127.0.0.1:${state.local_port} → TLS ${sel.endpoint}`;
    document.getElementById("statPing").textContent =
      typeof sel.latency_ms === "number" && sel.latency_ms >= 0 ? `${Math.round(sel.latency_ms)} ms` : "—";
  }

  if (prevCount !== state.servers.length || document.getElementById("countrySelect").options.length <= 1) {
    populateCountries();
  }

  if (state.toast && state.toast.id && state.toast.id !== lastToastId) {
    lastToastId = state.toast.id;
    showToast(state.toast.text, state.toast.kind || "info");
  }

  const sDigest = JSON.stringify([
    state.lang,
    state.connected,
    state.mode,
    state.selected_endpoint,
    state.sort_by_ping,
    document.getElementById("searchInput").value,
    document.getElementById("countrySelect").value,
    state.servers.map((s) => `${s.endpoint}:${s.latency_ms}`)
  ]);
  if (sDigest !== lastServersDigest) {
    lastServersDigest = sDigest;
    renderServers();
  }

  const logsArr = state.logs || [];
  const lDigest = `${logsArr.length}:${logsArr[logsArr.length - 1] || ""}`;
  if (lDigest !== lastLogsDigest) {
    lastLogsDigest = lDigest;
    renderLogs();
  }
}

function setLoadingBtn(id, isLoading, normalText, loadingText) {
  const el = document.getElementById(id);
  if (!el) return;
  el.disabled = !!isLoading;
  if (isLoading) {
    el.innerHTML = `<span class="spinner"></span> ${loadingText}`;
  } else {
    el.textContent = normalText;
  }
}

function showToast(text, kind = "info") {
  const el = document.getElementById("toast");
  if (!el || !text) return;
  el.textContent = text;
  el.className = `toast show ${kind}`;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.className = "toast";
  }, 3200);
}

function populateCountries() {
  const sel = document.getElementById("countrySelect");
  const cur = sel.value || "ALL";
  const countries = [...new Set(state.servers.map((s) => s.country).filter(Boolean))].sort();
  sel.innerHTML = `<option value="ALL">${t("allCountries")}</option>` + countries.map((c) => `<option value="${c}">${c}</option>`).join("");
  sel.value = countries.includes(cur) ? cur : "ALL";
}

function renderServers() {
  const q = (document.getElementById("searchInput").value || "").trim().toLowerCase();
  const cFilter = document.getElementById("countrySelect").value || "ALL";
  let list = state.servers.filter((s) => {
    if (cFilter !== "ALL" && s.country !== cFilter) return false;
    if (!q) return true;
    return `${s.country} ${s.city} ${s.host}`.toLowerCase().includes(q);
  });

  if (state.sort_by_ping) {
    list = [...list].sort((a, b) => {
      const va = typeof a.latency_ms === "number" && a.latency_ms >= 0 ? a.latency_ms : 999999;
      const vb = typeof b.latency_ms === "number" && b.latency_ms >= 0 ? b.latency_ms : 999999;
      return va - vb;
    });
  }

  const body = document.getElementById("serversBody");
  body.innerHTML = list
    .map((s) => {
      const isSel = s.endpoint === state.selected_endpoint;
      const isAct = state.connected && isSel;
      const ms = s.latency_ms;
      let pingHtml = `<span style="color:var(--text-muted)">—</span>`;
      if (typeof ms === "number") {
        if (ms < 0) pingHtml = `<span style="color:var(--red)">Timeout</span>`;
        else {
          const color = ms < 180 ? "var(--green)" : ms < 400 ? "var(--amber)" : "var(--red)";
          pingHtml = `<span class="mono" style="color:${color};font-weight:600;">${Math.round(ms)} ms</span>`;
        }
      }
      const proto = state.mode === "tun" && isAct ? `<span class="proto-badge tun mono">Full TUN</span>` : `<span class="proto-badge mono">TLS 1.3</span>`;
      const btn = isAct
        ? `<button class="btn btn-sm" style="background:var(--green-bg);color:var(--green);border-color:rgba(74,222,128,.4);" onclick="event.stopPropagation();toggleConnect()">${t("rowConnected")}</button>`
        : `<button class="btn btn-sm" onclick="event.stopPropagation();connectServer('${s.endpoint}')">${t("rowConnect")}</button>`;
      return `<tr class="${isSel ? "selected" : ""}" onclick="selectServer('${s.endpoint}')">
        <td>${s.flag} ${s.label}</td>
        <td class="mono" style="color:var(--text-muted)">${s.endpoint}</td>
        <td>${proto}</td>
        <td>${pingHtml}</td>
        <td>${btn}</td>
      </tr>`;
    })
    .join("");
}

function renderLogs() {
  const box = document.getElementById("logBox");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 30;
  box.innerHTML = (state.logs || [])
    .map((line) => {
      let cls = "log-info";
      if (line.includes("ERROR") || line.includes("failed") || line.includes("Failed")) cls = "log-err";
      else if (line.includes("WARN") || line.includes("ROUTE") || line.includes("expired")) cls = "log-warn";
      else if (line.includes("Connected") || line.includes("OK") || line.includes("ready")) cls = "log-ok";
      return `<div class="log-line ${cls}">${line.replace(/</g, "&lt;")}</div>`;
    })
    .join("");
  if (atBottom) box.scrollTop = box.scrollHeight;
}

function switchTab(tab) {
  document.getElementById("tabServers").classList.toggle("active", tab === "servers");
  document.getElementById("tabSettings").classList.toggle("active", tab === "settings");
  document.getElementById("tabServersBtn").classList.toggle("active", tab === "servers");
  document.getElementById("tabSettingsBtn").classList.toggle("active", tab === "settings");
}

function togglePassword() {
  const inp = document.getElementById("inPassword");
  const btn = document.getElementById("btnShowPw");
  const showing = inp.type === "text";
  inp.type = showing ? "password" : "text";
  btn.textContent = showing ? t("show") : t("hide");
}

async function apiCall(fn, ...args) {
  if (!window.pywebview || !window.pywebview.api) return;
  const res = await window.pywebview.api[fn](...args);
  if (res) applyState(res);
}

function toggleLang() { apiCall("toggle_language"); }
function setMode(m) { apiCall("set_mode", m); }
function toggleKillSwitch() { apiCall("toggle_setting", "kill_switch"); }
function toggleSplitTunnel() { apiCall("toggle_setting", "split_tunnel"); }
function toggleBool(key) { apiCall("toggle_setting", key); }
function selectServer(ep) { apiCall("select_server", ep); }
function connectServer(ep) { apiCall("connect_server", ep); }
function toggleConnect() { apiCall("toggle_connect"); }
function selectFastest() { apiCall("select_fastest"); }
function copyProxy() { apiCall("copy_proxy"); }
function sortByPing() { state.sort_by_ping = !state.sort_by_ping; renderServers(); }
function pingAll() { apiCall("ping_all"); }
function refreshIp() { apiCall("refresh_ip"); }
function checkAccount() { apiCall("check_account", document.getElementById("inEmail").value, document.getElementById("inPassword").value); }
function newRandomAccount() { apiCall("new_random_account"); }
function refreshServers() { apiCall("refresh_servers", document.getElementById("inEmail").value); }
function clearLogs() { apiCall("clear_logs"); }
function copyLogs() { apiCall("copy_logs"); }
function handleUpdate() {
  if (state.update_available) apiCall("install_update");
  else apiCall("check_update");
}

function saveSettings() {
  apiCall(
    "save_user_settings",
    document.getElementById("inEmail").value,
    document.getElementById("inPassword").value,
    document.getElementById("inPort").value
  );
}

window.addEventListener("pywebviewready", async () => {
  await apiCall("get_state");
  setInterval(() => apiCall("get_state"), 1000);
});
