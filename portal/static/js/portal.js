/* TubeDesk Insights — dynamically synced with TubeDesk Desktop v0.7.1 */

let currentScriptData = null;
let lastChannel = null;
let portalStatus = null;

document.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  initActions();
  bootstrap();
  window.addEventListener("focus", () => loadPortalStatus());
});

async function bootstrap() {
  await loadPortalStatus();
  await loadAuthStatus();
  await Promise.all([
    loadDashboardData(false),
    loadDna(),
    loadMemory(),
  ]);
}

function initNavigation() {
  document.querySelectorAll(".rail-item").forEach((item) => {
    item.addEventListener("click", () => {
      const tabId = item.getAttribute("data-tab");
      switchTab(tabId);
      if (tabId === "tab-memory") loadDna();
      if (tabId === "tab-prompts" || tabId === "tab-settings") loadPortalStatus();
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
  setTimeout(() => toast.classList.remove("show"), 3400);
}

function showAiCallout(title, body) {
  const banner = document.getElementById("ai-callout-banner");
  const t = document.getElementById("ai-callout-title");
  const b = document.getElementById("ai-callout-body");
  if (!banner) return;
  if (t) t.textContent = title;
  if (b) b.textContent = body;
  banner.hidden = false;
}

function hideAiCallout() {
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

function fmt(n) {
  const num = Number(n || 0);
  return Number.isFinite(num) ? num.toLocaleString() : "—";
}

function esc(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function copyText(text) {
  navigator.clipboard.writeText(text).then(() => showToast("Copied"));
}

function initActions() {
  const bind = (id, fn) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", fn);
  };

  bind("btn-dismiss-callout", hideAiCallout);
  bind("btn-refresh-data", async () => {
    await loadPortalStatus();
    await loadDashboardData(true);
    await loadDna();
    await loadMemory();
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
  bind("btn-auto-research", () => runAutonomousResearch(null));
  bind("btn-custom-research", () => {
    const v = document.getElementById("input-niche")?.value?.trim();
    runAutonomousResearch(v || null);
  });
  bind("btn-run-strategy", runStrategyAudit);
  bind("btn-refresh-trends", loadTrendingRadar);
  bind("btn-generate-script", generateScript);
  bind("btn-generate-thumbnail", generateThumbnail);
  bind("btn-generate-prompts", generatePrompts);

  const switcher = document.getElementById("workspace-switcher");
  if (switcher) {
    switcher.addEventListener("change", () => switchWorkspace(switcher.value));
  }
}

async function loadPortalStatus() {
  try {
    const res = await fetch("/api/status");
    const data = await res.json();
    if (!data.success) return;
    portalStatus = data;

    // Live AI Engine Pill
    const aiPill = document.getElementById("header-ai-pill");
    const ai = data.ai || {};
    if (aiPill) {
      aiPill.textContent = ai.pill_text || "AI: Setup Needed";
      aiPill.title = ai.tooltip || "";
      aiPill.className = "status-pill " + (ai.ready ? "ok" : "warn");
    }
    const aiSettingsLbl = document.getElementById("settings-ai-label");
    if (aiSettingsLbl) aiSettingsLbl.textContent = ai.pill_text || "Not connected";

    // Live Thumbnail Engine Pill
    const thumb = data.thumbnail || {};
    const thumbPill = document.getElementById("thumb-engine-pill");
    if (thumbPill) {
      thumbPill.textContent = thumb.label || "Thumbnail Engine";
      const ok = thumb.mode !== "browser" || !!thumb.sessions?.[thumb.browser_provider]?.signed_in;
      thumbPill.className = "status-pill " + (ok ? "ok" : "warn");
    }
    const thumbSettingsLbl = document.getElementById("settings-thumb-label");
    if (thumbSettingsLbl) thumbSettingsLbl.textContent = thumb.label || "—";

    // Workspace Switcher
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

    // Populate global languages & tones dropdowns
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
    if (!data.success) {
      showToast(data.detail || "Could not switch workspace");
      return;
    }
    showToast(`Switched to ${data.workspace?.active_name || "workspace"}`);
    await loadPortalStatus();
    await loadAuthStatus();
    await Promise.all([loadDashboardData(false), loadDna(), loadMemory()]);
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
          await loadPortalStatus();
          await loadDashboardData(true);
          await refreshMemory();
          showToast("YouTube channel connected");
        }
      }
    }, 2500);
  } catch (err) {
    console.error(err);
    showToast("Could not start Google sign-in");
  }
}

async function disconnectAccount() {
  if (!confirm("Disconnect YouTube from Insights? This removes the local sign-in token.")) return;
  try {
    const res = await fetch("/api/auth/disconnect", { method: "POST" });
    const data = await res.json();
    showToast(data.message || "Disconnected");
    await loadPortalStatus();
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

function paintAccountChrome(channel, authStatus) {
  const connected = !!channel.connected && !!(channel.title || channel.id);
  const chip = document.getElementById("account-chip");
  const name = document.getElementById("header-channel-name");
  const handle = document.getElementById("header-channel-handle");
  const badge = document.getElementById("header-status-badge");
  const avatar = document.getElementById("header-avatar");
  const banner = document.getElementById("connect-banner");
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
    if (connected && channel.avatar) {
      avatar.src = channel.avatar;
      avatar.hidden = false;
    } else {
      avatar.hidden = true;
    }
  }

  if (badge) {
    badge.textContent = connected ? "Connected" : "Offline";
    badge.className = "status-pill " + (connected ? "ok" : "warn");
  }
  if (banner) banner.hidden = connected;
  if (settingsStatus) settingsStatus.textContent = connected ? (authStatus || "Connected") : "Offline workspace (YouTube not attached)";
  if (settingsLine) {
    settingsLine.textContent = connected
      ? `${channel.title || "Channel"} ${channel.handle || ""} · ${fmt(channel.subscriber_count)} subs · ${fmt(channel.video_count)} videos · ${fmt(channel.view_count)} views`
      : "No YouTube channel attached yet";
  }

  document.title = connected && channel.title
    ? `${channel.title} — TubeDesk Insights`
    : "TubeDesk Insights";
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

    if (analyticsPayload.success) renderAnalytics(analyticsPayload.data || {});
    if (videosPayload.success) renderVideos(videosPayload.data || []);
  } catch (err) {
    console.error(err);
    if (grid) grid.innerHTML = '<div class="empty-state">Unable to load uploads right now.</div>';
  }
}

function paintHero(channel) {
  const connected = !!channel.connected;
  const title = document.getElementById("hero-title");
  const url = document.getElementById("hero-custom-url");
  const desc = document.getElementById("hero-desc");
  const avatar = document.getElementById("hero-avatar");
  const tags = document.getElementById("hero-tags");
  const sub = document.getElementById("overview-subtitle");

  if (title) title.textContent = connected ? (channel.title || "Connected channel") : "Offline Workspace Ready";
  if (url) url.textContent = channel.custom_url || "";
  if (desc) {
    desc.textContent = connected
      ? (channel.description || "No channel description provided.")
      : "Use Channel DNA, Ideas, Growth Strategy, Scripts, and Thumbnails right away — or connect YouTube to load live analytics.";
  }
  if (sub) {
    sub.textContent = connected
      ? "Live analytics snapshot synced with TubeDesk Desktop"
      : "Working offline with your saved Channel DNA";
  }
  if (avatar) {
    if (channel.avatar) {
      avatar.src = channel.avatar;
      avatar.hidden = false;
    } else {
      avatar.hidden = true;
    }
  }
  if (tags) {
    const raw = String(channel.keywords || "")
      .replace(/'/g, " ")
      .split(/\s+/)
      .map((t) => t.trim())
      .filter((t) => t.length > 2)
      .slice(0, 10);
    tags.innerHTML = raw.map((t) => `<span class="tag" onclick="copyText('${esc(t)}')">#${esc(t)}</span>`).join("");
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
  setText("card-avg-views", summary.total_analyzed ? `Sample avg views: ${fmt(summary.avg_views)}` : "Avg views: —");

  const quality = document.getElementById("data-quality-pill");
  if (quality) {
    const q = summary.data_quality || (summary.connected ? "live" : "offline");
    quality.textContent = `Data: ${q} · analyzed ${summary.total_analyzed || 0} uploads`;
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
    if (!summary.best_hours || !summary.best_hours.length) {
      hours.innerHTML = "";
    } else {
      hours.innerHTML = '<div class="muted" style="margin-bottom:0.35rem;">Peak publish hours</div>' +
        summary.best_hours.map((h) => `<div class="muted">${esc(h.hour)} · ${h.count} uploads</div>`).join("");
    }
  }

  const tags = document.getElementById("top-tags-container");
  if (tags) {
    if (!summary.top_tags || !summary.top_tags.length) {
      tags.innerHTML = '<p class="muted">No tags indexed yet.</p>';
    } else {
      tags.innerHTML = summary.top_tags.map((t) =>
        `<span class="tag" onclick="copyText('${esc(t.tag)}')">#${esc(t.tag)} (${t.frequency})</span>`
      ).join("");
    }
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
    <div class="list-item">
      ${ranked ? `<span class="rank">${idx + 1}</span>` : `<span class="rank">!</span>`}
      <img src="${esc(v.thumbnail || "")}" alt="" onerror="this.style.display='none'">
      <div class="meta">
        <div class="title" title="${esc(v.title)}">${esc(v.title)}</div>
        <div class="sub">${fmt(v.view_count)} views · ${fmt(v.like_count)} likes · ${v.engagement_rate || 0}% eng</div>
      </div>
    </div>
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
  container.innerHTML = videos.map((v) => {
    let engClass = "eng-low";
    if ((v.engagement_rate || 0) >= 8) engClass = "eng-high";
    else if ((v.engagement_rate || 0) >= 4) engClass = "eng-mid";
    return `<article class="video-card">
      <div class="video-thumb-wrap">
        <img class="video-thumb" src="${esc(v.thumbnail || "")}" alt="" loading="lazy">
        <span class="video-duration">${esc(v.duration || "")}</span>
      </div>
      <div class="video-body">
        <h3 class="video-title" title="${esc(v.title)}">${esc(v.title)}</h3>
        <div class="video-stats">
          <span>${fmt(v.view_count)} views</span>
          <span>${fmt(v.like_count)} likes</span>
          <span class="eng-badge ${engClass}">${v.engagement_rate || 0}%</span>
        </div>
      </div>
    </article>`;
  }).join("");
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
  const setVal = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.value = val || "";
  };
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
      await Promise.all([loadPortalStatus(), loadMemory()]);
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
      fillDnaForm(data.dna || {});
      await Promise.all([loadPortalStatus(), loadMemory()]);
      showToast("Channel DNA optimized & saved!");
    } else {
      handleStructuredError(data, "Could not optimize Channel DNA");
    }
  } catch (err) {
    showToast("Optimization request failed");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "✨ Optimize with AI"; }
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
// AI Studio Tools
// --------------------------------------------------------------------------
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
      renderAutonomousResearch(data.data);
      const box = document.getElementById("autonomous-results-container");
      if (box) {
        box.hidden = false;
        box.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      showToast("Ideas generated");
    } else {
      handleStructuredError(data, "Could not generate ideas");
    }
  } catch (err) {
    showToast("Could not generate ideas");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Generate ideas"; }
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
        <button class="btn btn-ghost btn-sm" style="margin-top:0.5rem;" onclick="prepareScriptPrompt('${encodeURIComponent(v.title || "")}')">Write script</button>
      </article>
    `).join("") || '<div class="empty-state">No ideas returned</div>';
  }
}

function prepareScriptPrompt(encodedTitle) {
  const title = decodeURIComponent(encodedTitle || "");
  const input = document.getElementById("script-topic-input");
  if (input) input.value = title;
  switchTab("tab-scripts");
}

async function runStrategyAudit() {
  const btn = document.getElementById("btn-run-strategy");
  const box = document.getElementById("strategy-results-box");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Auditing…'; }
  hideAiCallout();
  try {
    const res = await fetch("/api/ai/strategy", { method: "POST" });
    const data = await res.json();
    if (data.success && data.data && box) {
      const s = data.data;
      box.hidden = false;
      box.innerHTML = `
        <div class="panel">
          <h3>Health score: ${esc(s.channel_health_score ?? "—")}/100</h3>
          <p style="margin-top:0.65rem;">${esc(s.executive_summary || s.raw_analysis || "")}</p>
          <div class="split-2" style="margin-top:1rem;">
            <div><h4 class="panel-title success">Strengths</h4><ul class="bullet-list">${(s.key_strengths || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
            <div><h4 class="panel-title warn">Growth opportunities</h4><ul class="bullet-list">${(s.growth_bottlenecks || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
          </div>
          <p style="margin-top:0.85rem;"><strong>Patterns:</strong> ${esc(s.top_performing_patterns || "")}</p>
          <p style="margin-top:0.45rem;"><strong>Schedule:</strong> ${esc(s.optimal_upload_schedule || "")}</p>
          <h4 style="margin-top:0.85rem;">30-day plan</h4>
          <ul class="bullet-list">${(s.high_impact_30_day_plan || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        </div>`;
      showToast("Strategy audit ready");
    } else {
      handleStructuredError(data, "Strategy audit failed");
    }
  } catch (err) {
    showToast("Strategy audit failed");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Run strategy audit"; }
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
    if (data.success && data.data && box) {
      currentScriptData = data.data;
      box.hidden = false;
      box.innerHTML = `<pre class="code-block">${esc(JSON.stringify(data.data, null, 2))}</pre>`;
      showToast("Script ready");
    } else {
      handleStructuredError(data, "Script generation failed");
    }
  } catch (err) {
    showToast("Script generation failed");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Generate script"; }
  }
}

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
    if (data.success && data.preview_url) {
      const box = document.getElementById("thumb-preview-box");
      const img = document.getElementById("thumb-preview-img");
      const dl = document.getElementById("thumb-download-link");
      if (img) img.src = `${data.preview_url}?t=${Date.now()}`;
      if (dl) dl.href = data.preview_url;
      if (box) box.hidden = false;
      if (statusLine) statusLine.textContent = `Ready — generated via ${data.engine_mode} (${data.provider}).`;
      showToast("Thumbnail generated!");
      loadPortalStatus();
    } else {
      if (statusLine) statusLine.textContent = data.detail || "Could not generate thumbnail.";
      handleStructuredError(data, "Could not generate thumbnail");
    }
  } catch (err) {
    if (statusLine) statusLine.textContent = "Thumbnail generation request failed.";
    showToast("Thumbnail request failed");
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Generate thumbnail"; }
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
    if (btn) { btn.disabled = false; btn.textContent = "Generate prompts"; }
  }
}
