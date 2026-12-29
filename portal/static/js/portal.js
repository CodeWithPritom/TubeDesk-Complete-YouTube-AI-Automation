/* TubeDesk Growth Studio — dynamically synced with TubeDesk Desktop v0.7.5 */

let currentScriptData = null;
let lastChannel = null;
let portalStatus = null;
let lastVideos = [];
let lastSummary = null;
let activeDrawerVideo = null;
let activeUserAlert = false;

document.addEventListener("DOMContentLoaded", () => {
  applySavedTheme();
  initNavigation();
  initActions();
  bootstrap();
  window.addEventListener("focus", () => loadPortalStatus(false));
});

async function bootstrap() {
  await loadPortalStatus(false);
  await loadAuthStatus();
  await Promise.all([
    loadDashboardData(false),
    loadDna(),
    loadMemory(),
    loadSavedIdeas(),
  ]);
}

function applySavedTheme(serverDefault) {
  const saved = localStorage.getItem("tubedesk_portal_theme");
  const theme = saved === "light" || saved === "dark"
    ? saved
    : (serverDefault === "light" ? "light" : "dark");
  document.documentElement.setAttribute("data-theme", theme);
  const btn = document.getElementById("btn-portal-theme");
  if (btn) btn.textContent = theme === "light" ? "Dark" : "Light";
}

function togglePortalTheme() {
  const cur = document.documentElement.getAttribute("data-theme") || "dark";
  const next = cur === "light" ? "dark" : "light";
  localStorage.setItem("tubedesk_portal_theme", next);
  document.documentElement.setAttribute("data-theme", next);
  const btn = document.getElementById("btn-portal-theme");
  if (btn) btn.textContent = next === "light" ? "Dark" : "Light";
}

function initNavigation() {
  document.querySelectorAll(".rail-item").forEach((item) => {
    item.addEventListener("click", () => {
      const tabId = item.getAttribute("data-tab");
      switchTab(tabId);
      if (tabId === "tab-memory") loadDna();
      if (tabId === "tab-ideas") loadSavedIdeas();
      if (tabId === "tab-prompts" || tabId === "tab-settings") loadPortalStatus(false);
    });
  });
}

function switchTab(tabId) {
  document.querySelectorAll(".rail-item").forEach((el) => el.classList.remove("active"));
  document.querySelectorAll(".pane").forEach((el) => el.classList.remove("active"));
  const nav = document.querySelector(`.rail-item[data-tab="${tabId}"]`);
  const pane = document.getElementById(tabId);
  if (nav) nav.classList.add("active");
  if (pane) pane.classList.add("active");
}

function showToast(message) {
  const toast = document.getElementById("app-toast");
  if (!toast) return;
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(window.__tdToastTimer);
  window.__tdToastTimer = setTimeout(() => toast.classList.remove("show"), 3600);
}

function showAiCallout(title, body) {
  const banner = document.getElementById("ai-callout-banner");
  const t = document.getElementById("ai-callout-title");
  const b = document.getElementById("ai-callout-body");
  if (!banner) return;
  activeUserAlert = true;
  if (t) t.textContent = title;
  if (b) b.textContent = body;
  banner.hidden = false;
}

function hideAiCallout() {
  activeUserAlert = false;
  const banner = document.getElementById("ai-callout-banner");
  if (banner) banner.hidden = true;
}

function handleStructuredError(data, fallbackMsg) {
  const code = data?.code || "";
  const detail = data?.detail || fallbackMsg || "Request failed.";
  if (code === "ai_not_configured") {
    showAiCallout("AI Setup Needed", detail);
  } else if (code === "ollama_stopped") {
    showAiCallout("Local Ollama Is Stopped", detail);
  } else if (code === "insufficient_credits") {
    showAiCallout("Out of Cloud Credits", detail);
  } else if (code === "cloud_auth_error") {
    showAiCallout("Cloud Sign-In Required", detail);
  } else if (code === "browser_profile_locked") {
    showAiCallout("Browser Sign-In Window Open", detail);
  } else if (code === "browser_signin_required") {
    showAiCallout("Thumbnail Browser Sign-In Required", detail);
  }
  showToast(detail);
}

function updateLiveCredits(creditsRemaining) {
  if (creditsRemaining === null || creditsRemaining === undefined || creditsRemaining === "") return;
  const num = Number(creditsRemaining);
  if (!Number.isFinite(num)) return;
  if (portalStatus?.ai?.mode === "cloud") {
    portalStatus.ai.credits_remaining = num;
    portalStatus.ai.pill_text = `AI: TubeDesk Cloud · ${num} cr`;
    const aiPill = document.getElementById("header-ai-pill");
    if (aiPill) {
      aiPill.textContent = portalStatus.ai.pill_text;
      aiPill.className = "status-pill ok";
    }
    const aiSettingsLbl = document.getElementById("settings-ai-label");
    if (aiSettingsLbl) aiSettingsLbl.textContent = portalStatus.ai.pill_text;
  }
}

function paintCreditCostBadges(statusData) {
  const isCloud = statusData?.ai?.mode === "cloud";
  const costs = statusData?.credit_costs || {};
  document.querySelectorAll(".cost-pill[data-cost-key]").forEach((el) => {
    const key = el.getAttribute("data-cost-key");
    if (isCloud && costs[key]) {
      el.textContent = `${costs[key]} cr`;
    } else if (statusData?.ai?.ready) {
      el.textContent = "Free";
    } else {
      el.textContent = "";
    }
  });
}

function restoreActionButton(btn, labelHtml, costKey) {
  if (!btn) return;
  btn.disabled = false;
  btn.innerHTML = costKey
    ? `${labelHtml} <span class="cost-pill" data-cost-key="${esc(costKey)}"></span>`
    : labelHtml;
  paintCreditCostBadges(portalStatus);
}

function fmt(n) {
  const num = Number(n || 0);
  return Number.isFinite(num) ? num.toLocaleString() : "—";
}

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeImgUrl(url) {
  const value = String(url || "").trim();
  if (!value) return "";
  if (value.startsWith("/") && !value.startsWith("//")) return value;
  try {
    const parsed = new URL(value, window.location.origin);
    if (parsed.protocol === "https:") return parsed.href;
    if (
      parsed.protocol === "http:" &&
      (parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost")
    ) {
      return parsed.href;
    }
  } catch {
    return "";
  }
  return "";
}

function copyText(text, label) {
  navigator.clipboard.writeText(String(text || "")).then(() => showToast(label ? `${label} copied` : "Copied"));
}

function outlierBadgeHtml(mult) {
  const m = Number(mult || 0);
  if (!m) return "";
  if (m >= 2.0) return `<span class="outlier-pill outlier-viral">${m.toFixed(1)}x</span>`;
  if (m >= 1.25) return `<span class="outlier-pill outlier-strong">${m.toFixed(1)}x</span>`;
  return `<span class="outlier-pill outlier-normal">${m.toFixed(1)}x</span>`;
}

function scoreBadgeHtml(score) {
  const s = Number(score ?? -1);
  if (s < 0) return "";
  const cls = s >= 80 ? "score-high" : (s >= 55 ? "score-mid" : "score-low");
  return `<span class="score-pill ${cls}">${s}/100</span>`;
}

function initActions() {
  document.addEventListener(
    "error",
    (e) => {
      const target = e.target;
      if (target && target.tagName === "IMG" && target.hasAttribute("data-hide-on-error")) {
        target.style.display = "none";
      }
    },
    true,
  );

  document.addEventListener("click", (e) => {
    const el = e.target?.closest?.("[data-action]");
    if (!el) return;
    const action = el.getAttribute("data-action");
    if (el.hasAttribute("data-stop-prop")) {
      e.stopPropagation();
    }
    switch (action) {
      case "copy-text":
        copyText(el.dataset.copy || "", el.dataset.label || "");
        break;
      case "copy-el": {
        const target = el.dataset.target ? document.getElementById(el.dataset.target) : null;
        if (target) copyText(target.value ?? target.textContent ?? "", el.dataset.label || "");
        break;
      }
      case "open-audit":
        openAuditDrawerById(el.dataset.videoId || "");
        break;
      case "run-ai-fix":
        runAiFixVideo();
        break;
      case "steal-outlier":
        stealOutlierFormat(Number(el.dataset.idx));
        break;
      case "hide-el": {
        const target = el.dataset.target ? document.getElementById(el.dataset.target) : null;
        if (target) target.hidden = true;
        break;
      }
      case "save-idea":
        saveIdeaDirect(
          el.dataset.title || "",
          el.dataset.source || "ideas",
          el.dataset.hook || "",
          el.dataset.category || "",
        );
        break;
      case "prepare-script":
        prepareScriptPrompt(el.dataset.title || "");
        break;
      case "delete-saved-idea":
        deleteSavedIdea(el.dataset.id || "");
        break;
      default:
        break;
    }
  });

  const bind = (id, fn) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", fn);
  };

  bind("btn-portal-theme", togglePortalTheme);
  bind("btn-dismiss-callout", hideAiCallout);
  bind("btn-close-drawer", closeAuditDrawer);
  bind("audit-drawer-backdrop", closeAuditDrawer);

  bind("btn-refresh-data", async () => {
    await loadPortalStatus(true);
    await loadDashboardData(true);
    await loadDna();
    await loadMemory();
    await loadSavedIdeas();
    showToast("Data & credits refreshed");
  });

  bind("qa-ideas", () => switchTab("tab-ideas"));
  bind("qa-spy", () => switchTab("tab-competitor"));
  bind("qa-audit-worst", () => {
    const worst = lastSummary?.worst_audit_video;
    if (worst) {
      switchTab("tab-analytics");
      openAuditDrawer(worst);
    } else {
      switchTab("tab-analytics");
    }
  });

  bind("btn-connect", () => startAuth("connect"));
  bind("btn-banner-connect", () => startAuth("connect"));
  bind("btn-switch", () => startAuth("switch"));
  bind("btn-reauth-settings", () => startAuth("connect"));
  bind("btn-switch-settings", () => startAuth("switch"));
  bind("btn-disconnect", disconnectAccount);
  bind("btn-save-dna", saveDna);
  bind("btn-optimize-dna", optimizeDna);
  bind("btn-refresh-memory", refreshMemory);
  bind("btn-spy-competitor", runCompetitorSpy);
  bind("btn-run-title-lab", runTitleLab);
  bind("btn-auto-research", () => runAutonomousResearch(null));
  bind("btn-custom-research", () => {
    const v = document.getElementById("input-niche")?.value?.trim();
    runAutonomousResearch(v || null);
  });
  bind("btn-run-strategy", runStrategyAudit);
  bind("btn-refresh-trends", loadTrendingRadar);
  bind("btn-generate-script", generateScript);
  bind("btn-copy-script-md", () => {
    if (currentScriptData?.markdown) copyText(currentScriptData.markdown, "Markdown script");
  });
  bind("btn-download-script-md", downloadScriptMarkdown);
  bind("btn-generate-thumbnail", generateThumbnail);
  bind("btn-generate-prompts", generatePrompts);

  const compInput = document.getElementById("competitor-query-input");
  if (compInput) {
    compInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") runCompetitorSpy();
    });
  }
  const titleLabInput = document.getElementById("title-lab-input");
  if (titleLabInput) {
    titleLabInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") runTitleLab();
    });
  }
  const switcher = document.getElementById("workspace-switcher");
  if (switcher) {
    switcher.addEventListener("change", () => switchWorkspace(switcher.value));
  }
}

async function loadPortalStatus(forceRefresh = false) {
  try {
    const url = forceRefresh ? "/api/status?force_refresh=true" : "/api/status";
    const res = await fetch(url);
    const data = await res.json();
    if (!data.success) return;
    portalStatus = data;

    if (!localStorage.getItem("tubedesk_portal_theme") && data.theme) {
      applySavedTheme(data.theme);
    }

    const ai = data.ai || {};
    const aiPill = document.getElementById("header-ai-pill");
    if (aiPill) {
      aiPill.textContent = ai.pill_text || "AI: Setup Needed";
      aiPill.title = ai.tooltip || "";
      aiPill.className = "status-pill " + (ai.ready ? "ok" : "warn");
    }
    const aiSettingsLbl = document.getElementById("settings-ai-label");
    if (aiSettingsLbl) aiSettingsLbl.textContent = ai.pill_text || "Not connected";

    // NEVER display stale "AI Setup Needed" banner when AI is ready
    if (ai.ready && !activeUserAlert) {
      hideAiCallout();
    } else if (ai.ready) {
      const curTitle = document.getElementById("ai-callout-title")?.textContent || "";
      if (curTitle === "AI Setup Needed" || curTitle === "Local Ollama Is Stopped") {
        hideAiCallout();
      }
    }

    paintCreditCostBadges(data);

    const thumb = data.thumbnail || {};
    const thumbPill = document.getElementById("thumb-engine-pill");
    if (thumbPill) {
      thumbPill.textContent = thumb.label || "Thumbnail Engine";
      const ok = thumb.mode !== "browser" || !!thumb.sessions?.[thumb.browser_provider]?.signed_in;
      thumbPill.className = "status-pill " + (ok ? "ok" : "warn");
    }
    const thumbSettingsLbl = document.getElementById("settings-thumb-label");
    if (thumbSettingsLbl) thumbSettingsLbl.textContent = thumb.label || "—";

    const ws = data.workspace || {};
    const switcher = document.getElementById("workspace-switcher");
    if (switcher && Array.isArray(ws.workspaces)) {
      const currentVal = ws.active_id || "";
      switcher.innerHTML = ws.workspaces
        .map((w) => `<option value="${esc(w.id)}">${esc(w.name)}${w.connected ? " ✓" : ""}</option>`)
        .join("");
      if (currentVal) switcher.value = currentVal;
    }
    const wsSettingsLbl = document.getElementById("settings-workspace-label");
    if (wsSettingsLbl) wsSettingsLbl.textContent = ws.active_name || "My Channel";

    populateSelectOptions("dna-language", data.languages || [], data.active_language);
    populateSelectOptions("dna-tone", data.voice_tones || [], null);
    populateSelectOptions("script-language", data.languages || [], data.active_language);
  } catch (err) {
    console.error("Status sync error:", err);
  }
}

function populateSelectOptions(id, values, preferred) {
  const sel = document.getElementById(id);
  if (!sel || !Array.isArray(values) || !values.length) return;
  const prev = sel.value;
  sel.innerHTML = values.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
  if (prev && values.includes(prev)) sel.value = prev;
  else if (preferred && values.includes(preferred)) sel.value = preferred;
}

async function switchWorkspace(channelId) {
  if (!channelId) return;
  try {
    const res = await fetch("/api/workspaces/switch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel_id: channelId }),
    });
    const data = await res.json();
    if (!data.success) return showToast(data.detail || "Could not switch workspace");
    showToast(`Switched to ${data.workspace?.active_name || "workspace"}`);
    await loadPortalStatus(false);
    await loadAuthStatus();
    await Promise.all([loadDashboardData(false), loadDna(), loadMemory(), loadSavedIdeas()]);
  } catch (err) {
    showToast("Workspace switch failed");
  }
}

async function startAuth(mode) {
  const endpoint = mode === "switch" ? "/api/auth/switch" : "/api/auth/connect";
  try {
    const res = await fetch(endpoint, { method: "POST" });
    const data = await res.json();
    showToast(data.message || "Complete Google sign-in in your browser…");
    let tries = 0;
    const timer = setInterval(async () => {
      tries += 1;
      await loadAuthStatus();
      if (lastChannel?.connected || tries >= 24) {
        clearInterval(timer);
        if (lastChannel?.connected) {
          await loadPortalStatus(true);
          await loadDashboardData(true);
          await refreshMemory();
          showToast("YouTube channel connected");
        }
      }
    }, 2500);
  } catch (err) {
    showToast("Could not start Google sign-in");
  }
}

async function disconnectAccount() {
  if (!confirm("Disconnect YouTube from Growth Studio? This removes the local sign-in token.")) return;
  try {
    const res = await fetch("/api/auth/disconnect", { method: "POST" });
    const data = await res.json();
    showToast(data.message || "Disconnected");
    await loadPortalStatus(false);
    await loadAuthStatus();
    await loadDashboardData(true);
  } catch (err) {
    showToast("Disconnect failed");
  }
}

async function loadAuthStatus() {
  try {
    const res = await fetch("/api/auth/status");
    const data = await res.json();
    const ch = data.channel || {};
    lastChannel = { connected: !!data.connected, ...ch };
    paintAccountChrome(lastChannel, data.auth_status || "");
  } catch (err) {
    paintAccountChrome({ connected: false }, "Status unavailable");
  }
}

function channelInitials(name) {
  const parts = String(name || "").trim().replace(/[_-]+/g, " ").split(/\s+/).filter(Boolean);
  if (!parts.length) return "TD";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[1][0]).toUpperCase();
}

function setAvatarWithFallback(imgEl, url, channelName, sizeClass) {
  if (!imgEl) return;
  const fallbackId = `${imgEl.id}-monogram`;
  let mono = document.getElementById(fallbackId);
  if (!mono) {
    mono = document.createElement("span");
    mono.id = fallbackId;
    mono.className = `avatar-monogram ${sizeClass || ""}`.trim();
    imgEl.parentNode?.insertBefore(mono, imgEl.nextSibling);
  }
  mono.textContent = channelInitials(channelName);

  const showMono = () => {
    imgEl.hidden = true;
    mono.hidden = false;
  };
  const cleanUrl = safeImgUrl(url);
  if (!cleanUrl) {
    showMono();
    return;
  }
  imgEl.setAttribute("referrerpolicy", "no-referrer");
  imgEl.onerror = showMono;
  imgEl.onload = () => {
    imgEl.hidden = false;
    mono.hidden = true;
  };
  imgEl.src = cleanUrl;
  imgEl.hidden = false;
  mono.hidden = true;
}

function parseKeywordsSafe(channel) {
  if (Array.isArray(channel?.keywords_list) && channel.keywords_list.length) {
    return channel.keywords_list.map((t) => String(t).replace(/^["']+|["']+$/g, "").trim()).filter((t) => t.length > 1);
  }
  const raw = String(channel?.keywords || "").trim();
  if (!raw) return [];
  const matches = raw.match(/"[^"]+"|'[^']+'|\S+/g) || [];
  const seen = new Set();
  const out = [];
  for (const m of matches) {
    const clean = m.replace(/^["']+|["']+$/g, "").trim();
    if (clean.length < 2) continue;
    const key = clean.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(clean);
  }
  return out;
}

function paintAccountChrome(channel, authStatus) {
  const connected = !!channel.connected && !!(channel.title || channel.id);
  const chip = document.getElementById("account-chip");
  const name = document.getElementById("header-channel-name");
  const handle = document.getElementById("header-channel-handle");
  const badge = document.getElementById("header-status-badge");
  const avatar = document.getElementById("header-avatar");
  const banner = document.getElementById("connect-banner");
  const btnConnect = document.getElementById("btn-connect");
  const btnSwitch = document.getElementById("btn-switch");
  const settingsStatus = document.getElementById("settings-auth-status");
  const settingsLine = document.getElementById("settings-channel-line");

  if (chip) chip.classList.toggle("connected", connected);
  if (name) name.textContent = connected ? channel.title || "Connected channel" : "Offline workspace";
  if (handle) {
    handle.textContent = connected
      ? (channel.handle || channel.custom_url || channel.id || "Connected")
      : "Channel DNA active";
  }
  if (avatar) {
    if (connected) {
      setAvatarWithFallback(avatar, channel.avatar, channel.title || "Channel", "sm");
    } else {
      avatar.hidden = true;
      const mono = document.getElementById("header-avatar-monogram");
      if (mono) mono.hidden = true;
    }
  }
  if (badge) {
    badge.textContent = connected ? "Connected" : "Offline";
    badge.className = "status-pill " + (connected ? "ok" : "warn");
  }
  if (banner) banner.hidden = connected;
  if (btnConnect) btnConnect.hidden = connected;
  if (btnSwitch) btnSwitch.hidden = !connected;
  if (settingsStatus) settingsStatus.textContent = connected ? (authStatus || "Connected") : "Offline workspace (YouTube not attached)";
  if (settingsLine) {
    settingsLine.textContent = connected
      ? `${channel.title || "Channel"} ${channel.handle || ""} · ${fmt(channel.subscriber_count)} subs · ${fmt(channel.video_count)} videos · ${fmt(channel.view_count)} views`
      : "No YouTube channel attached yet";
  }
  document.title = connected && channel.title
    ? `${channel.title} — TubeDesk Growth Studio`
    : "TubeDesk Growth Studio";
}

async function loadDashboardData(forceRefresh = false) {
  const q = forceRefresh ? "?force_refresh=true" : "";
  const grid = document.getElementById("recent-videos-grid");
  if (grid) grid.innerHTML = '<div class="loading"><span class="spinner"></span> Loading channel data…</div>';

  try {
    const videoQ = forceRefresh ? "?force_refresh=true&max_results=24" : "?max_results=24";
    const [chRes, anRes, vidRes] = await Promise.all([
      fetch(`/api/channel${q}`),
      fetch(`/api/analytics${q}`),
      fetch(`/api/videos${videoQ}`),
    ]);
    const channelPayload = await chRes.json();
    const analyticsPayload = await anRes.json();
    const videosPayload = await vidRes.json();

    const channel = channelPayload.data || {};
    lastChannel = {
      connected: !!channel.connected,
      title: channel.title,
      handle: channel.custom_url,
      id: channel.id,
      avatar: channel.avatar,
      subscriber_count: channel.subscriber_count,
      video_count: channel.video_count,
      view_count: channel.view_count,
    };
    paintAccountChrome(lastChannel, channel.auth_status || "");
    paintHero(channel);

    lastVideos = videosPayload.success ? (videosPayload.data || []) : [];
    lastSummary = analyticsPayload.success ? (analyticsPayload.data || {}) : {};
    renderAnalytics(lastSummary);
    renderVideos(lastVideos);
    renderAuditTable(lastVideos);
  } catch (err) {
    console.error(err);
    if (grid) grid.innerHTML = '<div class="empty-state">Unable to load uploads right now.</div>';
  }
}

function paintHero(channel) {
  const connected = !!channel.connected;
  const set = (id, text) => {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  };
  set("hero-title", connected ? (channel.title || "Connected channel") : "Offline Workspace Ready");
  set("hero-custom-url", channel.custom_url || "");
  set(
    "hero-desc",
    connected
      ? (channel.description || "No channel description provided.")
      : "Use Channel DNA, Ideas, Title Lab, Growth Strategy, Scripts, and Thumbnails right away — or connect YouTube for live audits and outliers.",
  );
  set(
    "overview-subtitle",
    connected
      ? "Live channel command center synced with TubeDesk Desktop"
      : "Working offline with your saved Channel DNA",
  );
  const avatar = document.getElementById("hero-avatar");
  if (avatar) {
    setAvatarWithFallback(avatar, channel.avatar, channel.title || "Channel", "lg");
  }
  const tags = document.getElementById("hero-tags");
  if (tags) {
    const raw = parseKeywordsSafe(channel).slice(0, 10);
    tags.innerHTML = raw.map((t) => `<span class="tag" data-action="copy-text" data-copy="${esc(t)}" data-label="Tag">#${esc(t)}</span>`).join("");
  }
}

function renderAnalytics(summary) {
  const setText = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  };

  setText("card-subscribers", summary.connected ? fmt(summary.subscriber_count) : "—");
  setText("card-views", summary.connected ? fmt(summary.total_lifetime_views) : "—");
  setText("card-videos", summary.connected ? fmt(summary.total_videos) : "—");
  setText("card-engagement", summary.total_analyzed ? `${summary.avg_engagement || 0}%` : "—");
  setText("card-avg-views", summary.total_analyzed ? `Median: ${fmt(summary.median_views || summary.avg_views)}` : "Median views: —");

  const quality = document.getElementById("data-quality-pill");
  if (quality) {
    const q = summary.data_quality || (summary.connected ? "live" : "offline");
    quality.textContent = `Data: ${q} · ${summary.total_analyzed || 0} uploads`;
  }
  setText("audit-avg-pill", summary.avg_audit_score ? `Avg SEO Score: ${summary.avg_audit_score}/100` : "Avg Score: —");

  // Channel Health Score card
  const health = summary.channel_health || {};
  setText("health-score-num", health.score ? String(health.score) : "—");
  setText("health-score-grade", health.grade && health.grade !== "—" ? `Grade ${health.grade}` : "Health");
  setText("health-score-summary", health.summary || "Connect YouTube to compute your Channel Health Score.");
  const bp = document.getElementById("health-breakdown-pills");
  if (bp) {
    bp.innerHTML = health.score
      ? [
          `Packaging ${health.packaging_avg || 0}`,
          `Engagement ${health.engagement_score || 0}`,
          `Cadence ${health.consistency_score || 0}`,
          `Outliers ${health.outlier_momentum || 0}`,
        ].map((lbl) => `<span class="tag">${esc(lbl)}</span>`).join("")
      : "";
  }

  const worst = summary.worst_audit_video;
  setText(
    "qa-worst-sub",
    worst?.audit ? `Lowest: ${worst.audit.score}/100 — click to fix` : "Spot easy 100-pt SEO wins",
  );

  // Overview Outliers
  setText("overview-median-lbl", summary.median_views ? `Median: ${fmt(summary.median_views)} views` : "—");
  const ovOut = document.getElementById("overview-outliers-list");
  if (ovOut) {
    const outs = summary.outliers || [];
    if (!outs.length) {
      ovOut.innerHTML = '<div class="empty-state">No ≥2.0x outlier videos detected in this sample yet.</div>';
    } else {
      ovOut.innerHTML = outs.slice(0, 4).map((v) => `
        <div class="list-item clickable" data-action="open-audit" data-video-id="${esc(v.id)}">
          <img src="${esc(safeImgUrl(v.thumbnail))}" referrerpolicy="no-referrer" alt="" data-hide-on-error="1">
          <div class="meta">
            <div class="title" title="${esc(v.title)}">${esc(v.title)}</div>
            <div class="sub">${fmt(v.view_count)} views · ${esc(v.age_label || "")} · ${scoreBadgeHtml(v.audit?.score)}</div>
          </div>
          ${outlierBadgeHtml(v.outlier_multiplier)}
        </div>
      `).join("");
    }
  }

  // Optimal Length & Best Publish Day summary
  const opt = summary.optimal_length || {};
  const bestDay = (summary.best_days || [])[0];
  const bestHour = (summary.best_hours || [])[0];
  const optLine = [];
  if (bestDay) optLine.push(`Best day: ${bestDay.day} (avg ${fmt(bestDay.avg_views)})`);
  if (bestHour) optLine.push(`Peak hour: ${bestHour.hour}`);
  if (opt.best_bucket) optLine.push(`Top length: ${opt.best_bucket.label} (median ${fmt(opt.best_bucket.median_views)})`);
  setText("overview-optimal-summary", optLine.length ? optLine.join(" · ") : "Upload timestamps needed for publish window math.");

  const lenBars = document.getElementById("overview-length-bars");
  if (lenBars) {
    const buckets = opt.buckets || [];
    if (!buckets.length) {
      lenBars.innerHTML = '<div class="empty-state">Connect YouTube to compare video runtime buckets.</div>';
    } else {
      const maxM = Math.max(...buckets.map((b) => b.median_views || 1), 1);
      lenBars.innerHTML = buckets.map((b) => {
        const pct = Math.max(8, Math.round(((b.median_views || 0) / maxM) * 100));
        return `<div class="bar-row">
          <div style="display:flex;justify-content:space-between;font-size:12px;">
            <strong>${esc(b.label)} <span class="muted">(${b.count})</span></strong>
            <span class="muted">median ${fmt(b.median_views)}</span>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
        </div>`;
      }).join("");
    }
  }

  renderVideoList("top-performing-list", summary.top_performing || [], true);
  renderVideoList("under-performing-list", summary.under_performing || [], false);

  const days = document.getElementById("best-days-container");
  if (days) {
    if (!summary.best_days || !summary.best_days.length) {
      days.innerHTML = '<p class="muted">Connect YouTube to analyze your best upload days.</p>';
    } else {
      const maxViews = Math.max(...summary.best_days.map((d) => d.avg_views || 1), 1);
      days.innerHTML = summary.best_days.map((d) => {
        const pct = Math.max(8, Math.round(((d.avg_views || 0) / maxViews) * 100));
        return `<div class="bar-row">
          <div style="display:flex;justify-content:space-between;"><strong>${esc(d.day)}</strong><span class="muted">${d.count} uploads · avg ${fmt(d.avg_views)}</span></div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
        </div>`;
      }).join("");
    }
  }

  const hours = document.getElementById("best-hours-container");
  if (hours) {
    hours.innerHTML = summary.best_hours?.length
      ? '<div class="muted" style="margin-bottom:0.35rem;">Peak publish hours (UTC)</div>' +
        summary.best_hours.map((h) => `<div class="muted">${esc(h.hour)} · ${h.count} uploads</div>`).join("")
      : "";
  }

  const tags = document.getElementById("top-tags-container");
  if (tags) {
    tags.innerHTML = summary.top_tags?.length
      ? summary.top_tags.map((t) =>
          `<span class="tag" data-action="copy-text" data-copy="${esc(t.tag)}" data-label="Keyword">#${esc(t.tag)} (${t.frequency})</span>`
        ).join("")
      : '<p class="muted">No tags indexed yet.</p>';
  }
}

function renderVideoList(containerId, videos, ranked) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (!videos.length) {
    el.innerHTML = '<p class="muted">No videos loaded yet.</p>';
    return;
  }
  el.innerHTML = videos.map((v, idx) => `
    <div class="list-item clickable" data-action="open-audit" data-video-id="${esc(v.id)}">
      <span class="rank">${ranked ? idx + 1 : "!"}</span>
      <img src="${esc(safeImgUrl(v.thumbnail))}" referrerpolicy="no-referrer" alt="" data-hide-on-error="1">
      <div class="meta">
        <div class="title" title="${esc(v.title)}">${esc(v.title)}</div>
        <div class="sub">${fmt(v.view_count)} views · ${v.engagement_rate || 0}% eng ${outlierBadgeHtml(v.outlier_multiplier)}</div>
      </div>
      ${scoreBadgeHtml(v.audit?.score)}
    </div>
  `).join("");
}

function renderAuditTable(videos) {
  const tbody = document.getElementById("audit-videos-tbody");
  if (!tbody) return;
  if (!videos.length) {
    tbody.innerHTML = '<tr><td colspan="7" class="muted" style="text-align:center;padding:1.25rem;">Connect YouTube to audit your uploads.</td></tr>';
    return;
  }
  tbody.innerHTML = videos.map((v) => `
    <tr data-action="open-audit" data-video-id="${esc(v.id)}">
      <td>
        <div class="tbl-video-cell">
          <img src="${esc(safeImgUrl(v.thumbnail))}" referrerpolicy="no-referrer" alt="" data-hide-on-error="1">
          <div>
            <div class="tbl-video-title">${esc(v.title)}</div>
            <div class="muted" style="font-size:11px;">${esc(v.duration || "")} · ${esc(v.age_label || "")}</div>
          </div>
        </div>
      </td>
      <td>${fmt(v.view_count)}</td>
      <td>${outlierBadgeHtml(v.outlier_multiplier) || "—"}</td>
      <td>${v.engagement_rate || 0}%</td>
      <td>${v.comment_rate || 0}%</td>
      <td>${scoreBadgeHtml(v.audit?.score)}</td>
      <td><button class="btn btn-ghost btn-sm" data-action="open-audit" data-stop-prop="1" data-video-id="${esc(v.id)}">Audit</button></td>
    </tr>
  `).join("");
}

function renderVideos(videos) {
  const container = document.getElementById("recent-videos-grid");
  const countLbl = document.getElementById("recent-count-lbl");
  if (countLbl) countLbl.textContent = videos.length ? `${videos.length} recent uploads` : "Offline mode";
  if (!container) return;
  if (!videos.length) {
    container.innerHTML = '<div class="empty-state">No uploads loaded yet. Connect YouTube anytime to sync recent videos.</div>';
    return;
  }
  container.innerHTML = videos.map((v) => `
    <article class="video-card clickable ${v.is_outlier ? "is-outlier" : ""}" data-action="open-audit" data-video-id="${esc(v.id)}">
      <div class="video-thumb-wrap">
        <img class="video-thumb" src="${esc(safeImgUrl(v.thumbnail))}" referrerpolicy="no-referrer" alt="" loading="lazy" data-hide-on-error="1">
        ${v.outlier_multiplier >= 1.25 ? `<span class="thumb-badge-tl">${Number(v.outlier_multiplier).toFixed(1)}x</span>` : ""}
        ${v.audit ? `<span class="thumb-badge-tr">${v.audit.score}/100</span>` : ""}
        <span class="video-duration">${esc(v.duration || "")}</span>
      </div>
      <div class="video-body">
        <h3 class="video-title" title="${esc(v.title)}">${esc(v.title)}</h3>
        <div class="video-stats">
          <span>${fmt(v.view_count)} views</span>
          <span>${esc(v.age_label || "")}</span>
          <span>${v.engagement_rate || 0}% eng</span>
        </div>
      </div>
    </article>`).join("");
}

// --------------------------------------------------------------------------
// 100-Point Packaging Audit Drawer + 1-Click AI Fix
// --------------------------------------------------------------------------
function openAuditDrawerById(videoId) {
  const found = (lastVideos || []).find((v) => String(v.id) === String(videoId))
    || (lastSummary?.top_performing || []).find((v) => String(v.id) === String(videoId))
    || (lastSummary?.under_performing || []).find((v) => String(v.id) === String(videoId));
  if (found) openAuditDrawer(found);
}

function openAuditDrawer(video) {
  activeDrawerVideo = video;
  const backdrop = document.getElementById("audit-drawer-backdrop");
  const drawer = document.getElementById("audit-drawer");
  const titleEl = document.getElementById("drawer-video-title");
  const body = document.getElementById("drawer-body");
  if (!drawer || !body) return;

  const audit = video.audit || { score: 0, grade: "—", checks: [], top_fixes: [] };
  if (titleEl) titleEl.textContent = video.title || "Video Audit";
  const costLbl = portalStatus?.ai?.mode === "cloud" ? `${portalStatus.credit_costs?.fix_video || 2} cr` : "Free";

  body.innerHTML = `
    <div style="display:flex;align-items:center;gap:0.85rem;flex-wrap:wrap;">
      ${scoreBadgeHtml(audit.score)}
      ${outlierBadgeHtml(video.outlier_multiplier)}
      <span class="muted">${fmt(video.view_count)} views · ${fmt(video.like_count)} likes · ${fmt(video.comment_count)} comments</span>
      ${video.views_per_hour ? `<span class="tag">${fmt(video.views_per_hour)} VPH</span>` : ""}
    </div>
    <button id="btn-drawer-ai-fix" class="btn btn-primary" data-action="run-ai-fix">
      ✨ AI Fix Title, Description &amp; Tags <span class="cost-pill">${esc(costLbl)}</span>
    </button>
    <div id="drawer-ai-fix-output" hidden></div>
    <div>
      <h4 class="panel-title">Rubric breakdown (${audit.score}/100 · Grade ${esc(audit.grade)})</h4>
      <div class="list-stack">
        ${(audit.checks || []).map((c) => `
          <div class="check-row ${esc(c.status)}">
            <div>
              <strong>${esc(c.label)}</strong>
              <div class="muted" style="font-size:11.5px;margin-top:2px;">${esc(c.note)}</div>
            </div>
            <strong>${c.points}/${c.max_points}</strong>
          </div>
        `).join("")}
      </div>
    </div>
    ${audit.top_fixes?.length ? `
      <div>
        <h4 class="panel-title warn">Priority fixes</h4>
        <ul class="bullet-list">${audit.top_fixes.map((f) => `<li>${esc(f)}</li>`).join("")}</ul>
      </div>` : ""}
  `;
  if (backdrop) backdrop.hidden = false;
  drawer.hidden = false;
}

function closeAuditDrawer() {
  const backdrop = document.getElementById("audit-drawer-backdrop");
  const drawer = document.getElementById("audit-drawer");
  if (backdrop) backdrop.hidden = true;
  if (drawer) drawer.hidden = true;
}

async function runAiFixVideo() {
  if (!activeDrawerVideo) return;
  const btn = document.getElementById("btn-drawer-ai-fix");
  const out = document.getElementById("drawer-ai-fix-output");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Optimizing…'; }
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/fix-video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        video_id: activeDrawerVideo.id || "",
        title: activeDrawerVideo.title || "",
        description: activeDrawerVideo.description || "",
        tags: activeDrawerVideo.tags || [],
        audit: activeDrawerVideo.audit || {},
      }),
    });
    const data = await res.json();
    if (!data.success || !data.data) {
      handleStructuredError(data, "Could not generate AI fixes");
      return;
    }
    updateLiveCredits(data.credits_remaining);
    const fix = data.data;
    const tagsStr = Array.isArray(fix.tags) ? fix.tags.join(", ") : String(fix.tags || "");
    if (out) {
      out.hidden = false;
      out.innerHTML = `
        <div class="panel accent-panel">
          <h4 class="panel-title success">Upgraded Packaging Ready</h4>
          <div style="margin-bottom:0.65rem;">
            <div class="muted" style="font-size:11px;">NEW TITLE</div>
            <div style="font-weight:700;margin:0.2rem 0;">${esc(fix.title)}</div>
            <button class="btn btn-ghost btn-sm" data-action="copy-text" data-copy="${esc(fix.title)}" data-label="Title">Copy title</button>
          </div>
          <div style="margin-bottom:0.65rem;">
            <div class="muted" style="font-size:11px;">DESCRIPTION</div>
            <pre class="code-block" style="max-height:170px;">${esc(fix.description)}</pre>
            <button class="btn btn-ghost btn-sm" style="margin-top:0.35rem;" data-action="copy-el" data-target="drawer-fix-desc" data-label="Description">Copy description</button>
            <textarea id="drawer-fix-desc" hidden>${esc(fix.description)}</textarea>
          </div>
          <div style="margin-bottom:0.65rem;">
            <div class="muted" style="font-size:11px;">TAGS</div>
            <div class="tag-row">${(fix.tags || []).map((t) => `<span class="tag">#${esc(t)}</span>`).join("")}</div>
            <button class="btn btn-ghost btn-sm" style="margin-top:0.35rem;" data-action="copy-text" data-copy="${esc(tagsStr)}" data-label="Tags">Copy all tags</button>
          </div>
          ${fix.thumbnail_concept ? `<div class="muted" style="font-size:12px;"><strong>Thumbnail visual:</strong> ${esc(fix.thumbnail_concept)}</div>` : ""}
        </div>`;
    }
    showToast("AI packaging fix ready!");
  } catch (err) {
    showToast("AI fix request failed");
  } finally {
    restoreActionButton(btn, "✨ AI Fix Title, Description &amp; Tags", "fix_video");
  }
}

// --------------------------------------------------------------------------
// Competitor & Outlier Spy (1of10-style)
// --------------------------------------------------------------------------
async function runCompetitorSpy() {
  const input = document.getElementById("competitor-query-input");
  const query = input?.value?.trim() || "";
  if (!query) return showToast("Paste a YouTube @handle or channel URL");
  const btn = document.getElementById("btn-spy-competitor");
  const statusLine = document.getElementById("competitor-status-line");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Scanning…'; }
  if (statusLine) statusLine.textContent = "Fetching public uploads & calculating outlier multipliers…";

  try {
    const res = await fetch("/api/competitor/spy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, max_results: 20 }),
    });
    const data = await res.json();
    if (!data.success || !data.data) {
      if (statusLine) statusLine.textContent = data.detail || "Could not inspect channel.";
      return showToast(data.detail || "Competitor lookup failed");
    }
    const payload = data.data;
    window.__lastCompetitor = payload;
    const ch = payload.channel || {};
    document.getElementById("competitor-results").hidden = false;
    document.getElementById("comp-title").textContent = ch.title || query;
    document.getElementById("comp-handle").textContent = ch.custom_url || "";
    const av = document.getElementById("comp-avatar");
    if (av) { setAvatarWithFallback(av, ch.avatar, ch.title || query, "lg"); }
    document.getElementById("comp-subs").textContent = fmt(ch.subscriber_count);
    document.getElementById("comp-median").textContent = fmt(payload.median_views);
    document.getElementById("comp-avg").textContent = fmt(payload.avg_views);
    document.getElementById("comp-outlier-count").textContent = String(payload.outlier_count || 0);
    const cachePill = document.getElementById("comp-cache-pill");
    if (cachePill) {
      cachePill.textContent = payload.cached ? "Cached (0 quota)" : `${payload.data_source} (${payload.quota_units_used || 0} units)`;
      cachePill.className = "status-pill ok";
    }
    document.getElementById("adapted-outlier-panel").hidden = true;

    const sorted = [...(payload.videos || [])].sort(
      (a, b) => Number(b.outlier_multiplier || 0) - Number(a.outlier_multiplier || 0),
    );
    document.getElementById("comp-videos-count").textContent = `${sorted.length} uploads analyzed`;
    const grid = document.getElementById("competitor-videos-grid");
    const costLbl = portalStatus?.ai?.mode === "cloud" ? ` (${portalStatus.credit_costs?.adapt_outlier || 2} cr)` : "";
    grid.innerHTML = sorted.map((v, idx) => `
      <article class="video-card ${v.is_outlier ? "is-outlier" : ""}">
        <div class="video-thumb-wrap">
          <img class="video-thumb" src="${esc(safeImgUrl(v.thumbnail))}" referrerpolicy="no-referrer" alt="" loading="lazy" data-hide-on-error="1">
          ${v.outlier_multiplier ? `<span class="thumb-badge-tl">${Number(v.outlier_multiplier).toFixed(1)}x</span>` : ""}
          <span class="video-duration">${esc(v.duration || "")}</span>
        </div>
        <div class="video-body">
          <h3 class="video-title" title="${esc(v.title)}">${esc(v.title)}</h3>
          <div class="video-stats">
            <span>${fmt(v.view_count)} views</span>
            <span>${esc(v.age_label || "")}</span>
            ${v.is_outlier ? '<span class="outlier-pill outlier-viral">OUTLIER</span>' : ""}
          </div>
          <button class="btn btn-primary btn-sm" style="width:100%;margin-top:0.55rem;" data-action="steal-outlier" data-idx="${idx}">
            Steal format for my channel${esc(costLbl)}
          </button>
        </div>
      </article>
    `).join("") || '<div class="empty-state">No public uploads found.</div>';

    window.__lastCompetitorSorted = sorted;
    if (statusLine) {
      statusLine.textContent = `Found ${payload.outlier_count || 0} breakout outlier(s) ≥2.0x above ${ch.title || query}'s median (${fmt(payload.median_views)} views).`;
    }
  } catch (err) {
    showToast("Competitor scan failed");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Spy channel"; }
  }
}

async function stealOutlierFormat(idx) {
  const v = (window.__lastCompetitorSorted || [])[idx];
  const compCh = window.__lastCompetitor?.channel || {};
  if (!v) return;
  const panel = document.getElementById("adapted-outlier-panel");
  if (panel) {
    panel.hidden = false;
    panel.innerHTML = '<div class="loading"><span class="spinner"></span> Adapting winning format to your Channel DNA…</div>';
    panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/adapt-outlier", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: v.title,
        channel_title: compCh.title || "",
        outlier_multiplier: v.outlier_multiplier || 0,
        view_count: v.view_count || 0,
      }),
    });
    const data = await res.json();
    if (!data.success || !data.data) {
      if (panel) panel.hidden = true;
      return handleStructuredError(data, "Could not adapt outlier");
    }
    updateLiveCredits(data.credits_remaining);
    const ad = data.data;
    if (panel) {
      panel.innerHTML = `
        <div class="section-head" style="margin-top:0;">
          <h3>Original Format Adaptation (Inspired by ${Number(v.outlier_multiplier || 0).toFixed(1)}x Outlier)</h3>
          <button class="btn btn-ghost btn-sm" data-action="hide-el" data-target="adapted-outlier-panel">Close</button>
        </div>
        <p><strong>Your original angle:</strong> ${esc(ad.original_angle)}</p>
        <p class="muted" style="margin-top:0.35rem;"><strong>Why the format works:</strong> ${esc(ad.why_format_works)}</p>
        <div class="list-stack" style="margin-top:0.75rem;">
          ${(ad.title_options || []).map((t) => `
            <div class="list-item">
              <div class="meta"><div class="title">${esc(t)}</div></div>
              <button class="btn btn-ghost btn-sm" data-action="save-idea" data-title="${esc(t)}" data-source="competitor_spy" data-hook="${esc(ad.opening_hook_10s || "")}" data-category="">Save</button>
              <button class="btn btn-primary btn-sm" data-action="prepare-script" data-title="${esc(t)}">Script</button>
            </div>
          `).join("")}
        </div>
        <p style="margin-top:0.65rem;"><strong>10s Hook:</strong> ${esc(ad.opening_hook_10s)}</p>
        <p class="muted" style="margin-top:0.35rem;"><strong>Thumbnail hook:</strong> ${esc(ad.thumbnail_hook)}</p>
      `;
    }
    showToast("Original adaptation ready!");
  } catch (err) {
    if (panel) panel.hidden = true;
    showToast("Could not adapt outlier");
  }
}

// --------------------------------------------------------------------------
// Two-Way Channel DNA
// --------------------------------------------------------------------------
async function loadDna() {
  try {
    const res = await fetch("/api/dna");
    const payload = await res.json();
    if (!payload.success) return;
    populateSelectOptions("dna-language", payload.languages || [], payload.data?.dna?.primary_language);
    populateSelectOptions("dna-tone", payload.voice_tones || [], payload.data?.dna?.voice_tone);
    fillDnaForm(payload.data || {});
  } catch (err) {
    console.error("DNA load error:", err);
  }
}

function fillDnaForm(info) {
  const dna = info.dna || {};
  const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.value = val || ""; };
  setVal("dna-channel-name", dna.channel_name);
  setVal("dna-niche", dna.niche);
  setVal("dna-audience", dna.target_audience);
  setVal("dna-thumbnail-style", dna.thumbnail_style);
  setVal("dna-rough-notes", dna.rough_notes);
  setVal("dna-positioning", dna.positioning);
  setVal("dna-hook-style", dna.hook_style);
  setVal("dna-pillars", Array.isArray(dna.keyword_pillars) ? dna.keyword_pillars.join(", ") : "");
  setVal("dna-footer", info.description_footer || "");
  const langSel = document.getElementById("dna-language");
  if (langSel && dna.primary_language) langSel.value = dna.primary_language;
  const toneSel = document.getElementById("dna-tone");
  if (toneSel && dna.voice_tone) toneSel.value = dna.voice_tone;
  const line = document.getElementById("dna-status-line");
  if (line) {
    line.textContent = dna.ai_optimized_at
      ? `AI-optimized profile synced (${String(dna.ai_optimized_at).slice(0, 10)})`
      : "Changes save directly to your active Desktop channel workspace.";
  }
}

function collectDnaForm() {
  const val = (id) => document.getElementById(id)?.value?.trim() || "";
  return {
    channel_name: val("dna-channel-name"),
    niche: val("dna-niche"),
    primary_language: val("dna-language") || "Auto-Detect",
    voice_tone: val("dna-tone") || "Educational",
    target_audience: val("dna-audience"),
    thumbnail_style: val("dna-thumbnail-style"),
    rough_notes: val("dna-rough-notes"),
    positioning: val("dna-positioning"),
    hook_style: val("dna-hook-style"),
    keyword_pillars: val("dna-pillars"),
    description_footer: document.getElementById("dna-footer")?.value || "",
  };
}

async function saveDna() {
  const btn = document.getElementById("btn-save-dna");
  if (btn) { btn.disabled = true; btn.textContent = "Saving…"; }
  try {
    const res = await fetch("/api/dna", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectDnaForm()),
    });
    const data = await res.json();
    if (data.success) {
      fillDnaForm(data.data || {});
      await Promise.all([loadPortalStatus(false), loadMemory()]);
      showToast("Channel DNA saved & synced with Desktop");
    } else {
      handleStructuredError(data, "Could not save Channel DNA");
    }
  } catch (err) {
    showToast("Could not save Channel DNA");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Save Channel DNA"; }
  }
}

async function optimizeDna() {
  const btn = document.getElementById("btn-optimize-dna");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Optimizing…'; }
  hideAiCallout();
  try {
    const res = await fetch("/api/dna/optimize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectDnaForm()),
    });
    const data = await res.json();
    if (data.success) {
      updateLiveCredits(data.credits_remaining);
      fillDnaForm(data.dna || {});
      await Promise.all([loadPortalStatus(true), loadMemory()]);
      showToast("Channel DNA optimized & saved!");
    } else {
      handleStructuredError(data, "Could not optimize Channel DNA");
    }
  } catch (err) {
    showToast("Optimization request failed");
  } finally {
    restoreActionButton(btn, "✨ Optimize with AI", "dna_optimize");
  }
}

async function loadMemory() {
  try {
    const res = await fetch("/api/memory");
    const data = await res.json();
    if (data.success) paintMemory(data.data || {});
  } catch (err) {
    console.error(err);
  }
}

async function refreshMemory() {
  const btn = document.getElementById("btn-refresh-memory");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Syncing…'; }
  try {
    const res = await fetch("/api/memory/refresh", { method: "POST" });
    const data = await res.json();
    if (data.success) {
      paintMemory(data.data || {});
      showToast("Synced with YouTube channel");
    } else {
      handleStructuredError(data, "Sync failed");
    }
  } catch (err) {
    showToast("Sync failed");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Sync from YouTube"; }
  }
}

function paintMemory(summary) {
  const entity = document.getElementById("memory-entity-list");
  const topics = document.getElementById("memory-topics-list");
  const brief = document.getElementById("memory-brief");
  if (entity) {
    entity.innerHTML = `
      <div><dt>Brand</dt><dd>${esc(summary.brand || "—")} ${esc(summary.handle || "")}</dd></div>
      <div><dt>Positioning</dt><dd>${esc(summary.persona || "—")}</dd></div>
      <div><dt>Audience</dt><dd>${esc(summary.audience || "—")}</dd></div>
      <div><dt>Language</dt><dd>${esc(summary.language || "—")}</dd></div>
      <div><dt>Tone</dt><dd>${esc(summary.tone || "—")}</dd></div>
      <div><dt>Updated</dt><dd>${esc(summary.updated_at || "—")}</dd></div>
    `;
  }
  if (topics) {
    topics.innerHTML = `
      <div><dt>Pillars</dt><dd>${esc((summary.pillars || []).join(", ") || "—")}</dd></div>
      <div><dt>Frequent topics</dt><dd>${esc((summary.frequent_topics || []).slice(0, 16).join(", ") || "—")}</dd></div>
      <div><dt>Top tags</dt><dd>${esc((summary.top_tags || []).slice(0, 16).join(", ") || "—")}</dd></div>
      <div><dt>Videos analyzed</dt><dd>${fmt(summary.analyzed_videos)}</dd></div>
    `;
  }
  if (brief) brief.textContent = summary.agent_brief || "Save your Channel DNA or sync from YouTube to generate your brief.";
}

// --------------------------------------------------------------------------
// Title A/B Lab, Ideas & Saved Ideas Tray
// --------------------------------------------------------------------------
async function runTitleLab() {
  const draft = document.getElementById("title-lab-input")?.value?.trim() || "";
  const notes = document.getElementById("title-lab-notes")?.value?.trim() || "";
  if (!draft) return showToast("Enter a draft title first");
  const btn = document.getElementById("btn-run-title-lab");
  const box = document.getElementById("title-lab-results");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Scoring…'; }
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/title-lab", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ draft_title: draft, topic_notes: notes }),
    });
    const data = await res.json();
    if (!data.success || !data.data) return handleStructuredError(data, "Could not score title");
    updateLiveCredits(data.credits_remaining);
    const tl = data.data;
    if (box) {
      box.hidden = false;
      box.innerHTML = `
        <div style="display:flex;align-items:center;gap:0.75rem;margin-bottom:0.7rem;flex-wrap:wrap;">
          ${scoreBadgeHtml(tl.draft_score)}
          <span><strong>Draft diagnosis:</strong> ${esc(tl.draft_diagnosis)}</span>
        </div>
        <div class="list-stack">
          ${(tl.variants || []).map((v) => `
            <div class="list-item">
              <div class="meta">
                <div style="display:flex;align-items:center;gap:0.45rem;flex-wrap:wrap;">
                  <span class="tag">${esc(v.angle)}</span>
                  <span class="score-pill score-high">${esc(v.estimated_ctr_tier || "High")}</span>
                </div>
                <div class="title" style="white-space:normal;margin-top:0.25rem;">${esc(v.title)}</div>
                <div class="sub">${esc(v.predicted_ctr_strength || "")} ${v.weakness_watchout ? `· Watch: ${esc(v.weakness_watchout)}` : ""}</div>
              </div>
              <button class="btn btn-ghost btn-sm" data-action="copy-text" data-copy="${esc(v.title)}" data-label="Title">Copy</button>
              <button class="btn btn-ghost btn-sm" data-action="save-idea" data-title="${esc(v.title)}" data-source="title_lab" data-hook="${esc(tl.opening_hook_10s || "")}" data-category="">Save</button>
              <button class="btn btn-primary btn-sm" data-action="prepare-script" data-title="${esc(v.title)}">Script</button>
            </div>
          `).join("")}
        </div>
        ${tl.opening_hook_10s ? `<div class="script-cue" style="margin-top:0.75rem;"><strong>10s Spoken Opening Hook:</strong> ${esc(tl.opening_hook_10s)}</div>` : ""}
      `;
    }
    showToast("5 title variants ready!");
  } catch (err) {
    showToast("Title Lab request failed");
  } finally {
    restoreActionButton(btn, "Score &amp; rewrite", "title_lab");
  }
}

async function runAutonomousResearch(customOverride) {
  const btn = document.getElementById("btn-auto-research");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Generating…'; }
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/auto-ideas", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(customOverride ? { custom_override: customOverride } : {}),
    });
    const data = await res.json();
    if (data.success && data.data) {
      updateLiveCredits(data.credits_remaining);
      renderAutonomousResearch(data.data);
      const box = document.getElementById("autonomous-results-container");
      if (box) { box.hidden = false; box.scrollIntoView({ behavior: "smooth", block: "start" }); }
      showToast("Ideas generated");
    } else {
      handleStructuredError(data, "Could not generate ideas");
    }
  } catch (err) {
    showToast("Could not generate ideas");
  } finally {
    restoreActionButton(btn, "Generate ideas", "ideas");
  }
}

function renderAutonomousResearch(data) {
  const section = document.getElementById("competitor-gaps-section");
  if (section) {
    const landscape = data.competitor_landscape || {};
    const weaknesses = landscape.competitor_weaknesses || [];
    section.innerHTML = `
      <div style="margin-bottom:0.75rem;">
        <div class="muted">Focus niche</div>
        <h3 style="margin-top:0.25rem;">${esc(data.detected_niche || "—")}</h3>
        <div class="tag-row">${(data.core_content_pillars || []).map((p) => `<span class="tag">${esc(p)}</span>`).join("")}</div>
      </div>
      <div class="split-2">
        <div>
          <h4 class="panel-title warn">Competitor gaps</h4>
          <ul class="bullet-list">${weaknesses.map((w) => `<li>${esc(w)}</li>`).join("") || "<li>None returned</li>"}</ul>
        </div>
        <div>
          <h4 class="panel-title success">Your advantage</h4>
          <p>${esc(landscape.your_winning_advantage || "—")}</p>
        </div>
      </div>
    `;
  }

  const seriesGrid = document.getElementById("series-blueprints-grid");
  if (seriesGrid) {
    seriesGrid.innerHTML = (data.recommended_video_series || []).map((s) => `
      <article class="series-card">
        <h4>${esc(s.series_title || "Series")}</h4>
        <p class="muted">${esc(s.target_goal || "")}</p>
        <ol class="ep-list">${(s.episodes || []).map((ep) => `<li>${esc(ep)}</li>`).join("")}</ol>
        <p class="muted" style="margin-top:0.5rem;">${esc(s.why_binge_worthy || "")}</p>
      </article>
    `).join("") || '<div class="empty-state">No series returned</div>';
  }

  const ideas = document.getElementById("ideas-container");
  if (ideas) {
    ideas.innerHTML = (data.viral_ideas || []).map((v) => `
      <article class="idea-card">
        <h4>${esc(v.title || "")}</h4>
        <div class="tag-row"><span class="tag">${esc(v.category || "Idea")}</span><span class="tag">Score ${esc(v.hype_score || "—")}</span></div>
        <p style="margin-top:0.45rem;">${esc(v.hook || "")}</p>
        <p class="muted" style="margin-top:0.35rem;">${esc(v.why_it_will_perform || "")}</p>
        <div class="btn-row">
          <button class="btn btn-ghost btn-sm" data-action="save-idea" data-title="${esc(v.title || "")}" data-source="ideas" data-hook="${esc(v.hook || "")}" data-category="${esc(v.category || "")}">Save idea</button>
          <button class="btn btn-primary btn-sm" data-action="prepare-script" data-title="${esc(v.title || "")}">Write script</button>
        </div>
      </article>
    `).join("") || '<div class="empty-state">No ideas returned</div>';
  }
}

async function saveIdeaDirect(title, source, hook, category) {
  try {
    const res = await fetch("/api/ideas/saved", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: String(title || ""),
        source: String(source || "ideas"),
        hook: String(hook || ""),
        category: String(category || ""),
      }),
    });
    const data = await res.json();
    if (data.success) {
      showToast("Saved to your ideas tray");
      loadSavedIdeas();
    } else {
      showToast(data.detail || "Could not save idea");
    }
  } catch (err) {
    showToast("Could not save idea");
  }
}

async function loadSavedIdeas() {
  try {
    const res = await fetch("/api/ideas/saved");
    const data = await res.json();
    const list = document.getElementById("saved-ideas-list");
    const cnt = document.getElementById("saved-ideas-count");
    const items = data.data || [];
    if (cnt) cnt.textContent = `${items.length} saved`;
    if (!list) return;
    if (!items.length) {
      list.innerHTML = '<div class="empty-state">Save any idea, title variant, or adapted outlier to queue it for scripting.</div>';
      return;
    }
    list.innerHTML = items.map((item) => `
      <div class="list-item">
        <div class="meta">
          <div class="title">${esc(item.title)}</div>
          <div class="sub">${esc(item.category || item.source || "Saved")} ${item.hook ? `· ${esc(item.hook).slice(0, 90)}` : ""}</div>
        </div>
        <button class="btn btn-primary btn-sm" data-action="prepare-script" data-title="${esc(item.title)}">Script</button>
        <button class="btn btn-danger btn-sm" data-action="delete-saved-idea" data-id="${esc(item.id)}">Delete</button>
      </div>
    `).join("");
  } catch (err) {
    console.error(err);
  }
}

async function deleteSavedIdea(id) {
  try {
    await fetch(`/api/ideas/saved/${encodeURIComponent(id)}`, { method: "DELETE" });
    loadSavedIdeas();
  } catch (err) {
    showToast("Could not remove idea");
  }
}

function prepareScriptPrompt(title) {
  const input = document.getElementById("script-topic-input");
  if (input) input.value = String(title || "");
  switchTab("tab-scripts");
}

// --------------------------------------------------------------------------
// Strategy & Trend Radar
// --------------------------------------------------------------------------
async function runStrategyAudit() {
  const btn = document.getElementById("btn-run-strategy");
  const box = document.getElementById("strategy-results-box");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Auditing…'; }
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/strategy", { method: "POST" });
    const data = await res.json();
    if (data.success && data.data && box) {
      updateLiveCredits(data.credits_remaining);
      const s = data.data;
      box.hidden = false;
      box.innerHTML = `
        <div class="panel">
          <div style="display:flex;align-items:center;gap:0.75rem;flex-wrap:wrap;">
            <h3>30-Day Growth Blueprint</h3>
            ${scoreBadgeHtml(s.channel_health_score)}
          </div>
          <p style="margin-top:0.65rem;">${esc(s.executive_summary || s.raw_analysis || "")}</p>
          <div class="split-2" style="margin-top:1rem;">
            <div><h4 class="panel-title success">Strengths</h4><ul class="bullet-list">${(s.key_strengths || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
            <div><h4 class="panel-title warn">Growth opportunities</h4><ul class="bullet-list">${(s.growth_bottlenecks || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
          </div>
          ${s.content_pillars?.length ? `<div class="tag-row" style="margin-top:0.85rem;">${s.content_pillars.map((p) => `<span class="tag">${esc(p)}</span>`).join("")}</div>` : ""}
          <p style="margin-top:0.85rem;"><strong>Patterns:</strong> ${esc(s.top_performing_patterns || "")}</p>
          <p style="margin-top:0.45rem;"><strong>Upload cadence:</strong> ${esc(s.optimal_upload_schedule || "")}</p>
          <h4 style="margin-top:0.85rem;">30-day action plan</h4>
          <ul class="bullet-list">${(s.high_impact_30_day_plan || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        </div>`;
      showToast("30-day strategy blueprint ready");
    } else {
      handleStructuredError(data, "Strategy audit failed");
    }
  } catch (err) {
    showToast("Strategy audit failed");
  } finally {
    restoreActionButton(btn, "Run 30-day audit", "strategy");
  }
}

async function loadTrendingRadar() {
  const grid = document.getElementById("trending-topics-grid");
  if (grid) grid.innerHTML = '<div class="loading"><span class="spinner"></span> Loading trends…</div>';
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/trending");
    const data = await res.json();
    if (!grid) return;
    if (!data.success) {
      grid.innerHTML = `<div class="empty-state">${esc(data.detail || "Connect AI in TubeDesk Desktop to load trends.")}</div>`;
      handleStructuredError(data, "Trends unavailable");
      return;
    }
    updateLiveCredits(data.credits_remaining);
    const payload = data.data || {};
    const topics = payload.hot_topics || payload.trending_topics || payload.topics || payload.trends || [];
    if (Array.isArray(topics) && topics.length) {
      grid.innerHTML = topics.map((t) => {
        if (typeof t === "string") return `<article class="idea-card"><h4>${esc(t)}</h4></article>`;
        return `<article class="idea-card">
          <h4>${esc(t.topic || t.title || "Trend")}</h4>
          ${t.trend_velocity ? `<div class="tag-row"><span class="tag">${esc(t.trend_velocity)}</span></div>` : ""}
          <p class="muted" style="margin-top:0.4rem;">${esc(t.search_intent || t.reason || t.description || "")}</p>
          ${t.recommended_angle ? `<p style="margin-top:0.35rem;"><strong>Angle:</strong> ${esc(t.recommended_angle)}</p>` : ""}
        </article>`;
      }).join("");
    } else if (payload.raw_analysis) {
      grid.innerHTML = `<pre class="code-block">${esc(payload.raw_analysis)}</pre>`;
    } else {
      grid.innerHTML = '<div class="empty-state">No trend topics returned yet.</div>';
    }
  } catch (err) {
    if (grid) grid.innerHTML = '<div class="empty-state">Trend radar unavailable.</div>';
  }
}

// --------------------------------------------------------------------------
// Script Studio (Structured cards + Copy/Export .md)
// --------------------------------------------------------------------------
async function generateScript() {
  const topic = document.getElementById("script-topic-input")?.value?.trim();
  if (!topic) return showToast("Enter a topic");
  const language = document.getElementById("script-language")?.value;
  const minutes = Number(document.getElementById("script-minutes")?.value || 8);
  const btn = document.getElementById("btn-generate-script");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Writing…'; }
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/script", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic, language, target_minutes: minutes }),
    });
    const data = await res.json();
    const box = document.getElementById("script-display-box");
    const exportBar = document.getElementById("script-export-actions");
    if (data.success && data.data && box) {
      updateLiveCredits(data.credits_remaining);
      currentScriptData = data.data;
      box.hidden = false;
      if (exportBar) exportBar.hidden = false;
      renderScriptCards(box, data.data);
      showToast("Script ready");
    } else {
      handleStructuredError(data, "Script generation failed");
    }
  } catch (err) {
    showToast("Script generation failed");
  } finally {
    restoreActionButton(btn, "Generate script", "script");
  }
}

function renderScriptCards(container, s) {
  const parts = [];
  parts.push(`<div class="script-card"><h3>${esc(s.video_title || "Generated Script")}</h3><div class="tag-row"><span class="tag">${esc(s.estimated_duration || "")}</span><span class="tag">${esc(s.target_language || "")}</span></div></div>`);
  if (s.hook_section) {
    parts.push(`<div class="script-card"><div class="panel-title">0–10s Hook (${esc(s.hook_section.timestamp || "00:00")})</div><p style="white-space:pre-wrap;line-height:1.55;">${esc(s.hook_section.content || s.hook_section.spoken_script || "")}</p>${s.hook_section.visual_cue ? `<div class="script-cue"><strong>Visual:</strong> ${esc(s.hook_section.visual_cue)}</div>` : ""}</div>`);
  }
  if (Array.isArray(s.pattern_interrupts) && s.pattern_interrupts.length) {
    parts.push(`<div class="script-card"><div class="panel-title">Pattern Interrupts</div><ul class="bullet-list">${s.pattern_interrupts.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></div>`);
  }
  if (Array.isArray(s.body_sections) && s.body_sections.length) {
    s.body_sections.forEach((sec, idx) => {
      parts.push(`<div class="script-card"><div class="panel-title">${esc(sec.section_title || `Section ${idx + 1}`)} ${sec.timestamp ? `<span class="muted">(${esc(sec.timestamp)})</span>` : ""}</div><p style="white-space:pre-wrap;line-height:1.55;">${esc(sec.spoken_script || "")}</p>${sec.screen_action ? `<div class="script-cue"><strong>On screen:</strong> ${esc(sec.screen_action)}</div>` : ""}</div>`);
    });
  }
  if (s.call_to_action) {
    parts.push(`<div class="script-card"><div class="panel-title">Call to Action</div><p style="white-space:pre-wrap;">${esc(s.call_to_action.spoken_script || s.call_to_action.content || "")}</p></div>`);
  }
  if (s.pinned_comment) {
    parts.push(`<div class="script-card"><div class="panel-title">Pinned Comment</div><p>${esc(s.pinned_comment)}</p></div>`);
  }
  if (s.markdown) {
    parts.push(`<details class="override-box"><summary>View raw Markdown</summary><pre class="code-block" style="margin-top:0.5rem;">${esc(s.markdown)}</pre></details>`);
  }
  container.innerHTML = parts.join("");
}

function downloadScriptMarkdown() {
  if (!currentScriptData?.markdown) return;
  const slug = String(currentScriptData.video_title || "script").toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 48) || "script";
  const blob = new Blob([currentScriptData.markdown], { type: "text/markdown;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${slug}.md`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}

// --------------------------------------------------------------------------
// Thumbnails & Visual Prompts
// --------------------------------------------------------------------------
async function generateThumbnail() {
  const prompt = document.getElementById("prompt-topic-input")?.value?.trim();
  if (!prompt) return showToast("Enter a topic or thumbnail prompt");
  const btn = document.getElementById("btn-generate-thumbnail");
  const statusLine = document.getElementById("thumb-status-line");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Generating…'; }
  if (statusLine) statusLine.textContent = "Generating 16:9 thumbnail using your Desktop Thumbnail Engine…";
  hideAiCallout();
  try {
    const res = await fetch("/api/thumbnails/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: prompt, prompt }),
    });
    const data = await res.json();
    if (data.success && data.preview_url && String(data.preview_url).startsWith("/api/thumbnails/preview/")) {
      updateLiveCredits(data.credits_remaining);
      const box = document.getElementById("thumb-preview-box");
      const img = document.getElementById("thumb-preview-img");
      const dl = document.getElementById("thumb-download-link");
      if (img) img.src = `${data.preview_url}?t=${Date.now()}`;
      if (dl) dl.href = data.preview_url;
      if (box) box.hidden = false;
      if (statusLine) statusLine.textContent = `Ready — generated via ${data.engine_mode} (${data.provider}).`;
      showToast("Thumbnail generated!");
      loadPortalStatus(false);
    } else {
      if (statusLine) statusLine.textContent = data.detail || "Could not generate thumbnail.";
      handleStructuredError(data, "Could not generate thumbnail");
    }
  } catch (err) {
    if (statusLine) statusLine.textContent = "Thumbnail generation request failed.";
    showToast("Thumbnail request failed");
  } finally {
    restoreActionButton(btn, "Generate thumbnail", "thumbnail");
  }
}

async function generatePrompts() {
  const topic = document.getElementById("prompt-topic-input")?.value?.trim();
  if (!topic) return showToast("Enter a topic");
  const btn = document.getElementById("btn-generate-prompts");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Generating…'; }
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/prompts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic }),
    });
    const data = await res.json();
    const box = document.getElementById("prompts-display-box");
    if (data.success && data.data && box) {
      updateLiveCredits(data.credits_remaining);
      const p = data.data;
      box.hidden = false;
      document.getElementById("flux-prompt-text").textContent = p.thumbnail_flux_prompt || "";
      document.getElementById("sdxl-prompt-text").textContent = p.thumbnail_sdxl_prompt || "";
      document.getElementById("text-overlay-content").textContent = p.thumbnail_text_overlay || "";
      document.getElementById("palette-content").textContent =
        typeof p.color_palette === "string" ? p.color_palette : JSON.stringify(p.color_palette || {});
      const broll = document.getElementById("broll-prompts-list");
      const list = p.b_roll_prompts || [];
      broll.innerHTML = list.map((x) => `<div class="muted">• ${esc(x)}</div>`).join("") || "—";
      showToast("Prompts ready");
    } else {
      handleStructuredError(data, "Prompt generation failed");
    }
  } catch (err) {
    showToast("Prompt generation failed");
  } finally {
    restoreActionButton(btn, "Visual prompts", "prompts");
  }
}
