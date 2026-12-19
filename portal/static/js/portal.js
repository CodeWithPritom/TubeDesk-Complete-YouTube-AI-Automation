/* TubeDesk Insights — accurate channel intelligence frontend */

let currentScriptData = null;
let lastChannel = null;

document.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  initActions();
  bootstrap();
});

async function bootstrap() {
  await loadAuthStatus();
  await loadDashboardData(true);
  await loadMemory();
  loadTrendingRadar();
}

function initNavigation() {
  document.querySelectorAll(".rail-item").forEach((item) => {
    item.addEventListener("click", () => switchTab(item.getAttribute("data-tab")));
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
  setTimeout(() => toast.classList.remove("show"), 3200);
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

function copyBoxText(id) {
  const el = document.getElementById(id);
  if (el) copyText(el.innerText || el.textContent || "");
}

function initActions() {
  const bind = (id, fn) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", fn);
  };

  bind("btn-refresh-data", () => loadDashboardData(true));
  bind("btn-connect", () => startAuth("connect"));
  bind("btn-banner-connect", () => startAuth("connect"));
  bind("btn-switch", () => startAuth("switch"));
  bind("btn-reauth-settings", () => startAuth("connect"));
  bind("btn-switch-settings", () => startAuth("switch"));
  bind("btn-disconnect", disconnectAccount);
  bind("btn-refresh-memory", refreshMemory);
  bind("btn-auto-research", () => runAutonomousResearch(null));
  bind("btn-custom-research", () => {
    const v = document.getElementById("input-niche")?.value?.trim();
    runAutonomousResearch(v || null);
  });
  bind("btn-run-strategy", runStrategyAudit);
  bind("btn-refresh-trends", loadTrendingRadar);
  bind("btn-generate-script", generateScript);
  bind("btn-generate-prompts", generatePrompts);
}

async function startAuth(mode) {
  const endpoint = mode === "switch" ? "/api/auth/switch" : "/api/auth/connect";
  try {
    const res = await fetch(endpoint, { method: "POST" });
    const data = await res.json();
    showToast(data.message || "Complete Google sign-in in your browser…");
    // Poll briefly for token / channel after OAuth
    let tries = 0;
    const timer = setInterval(async () => {
      tries += 1;
      await loadAuthStatus();
      if (lastChannel?.connected || tries >= 24) {
        clearInterval(timer);
        if (lastChannel?.connected) {
          await loadDashboardData(true);
          await refreshMemory();
          showToast("Channel attached");
        }
      }
    }, 2500);
  } catch (err) {
    console.error(err);
    showToast("Could not start OAuth");
  }
}

async function disconnectAccount() {
  if (!confirm("Disconnect YouTube from Insights? This removes the local OAuth token.")) return;
  try {
    const res = await fetch("/api/auth/disconnect", { method: "POST" });
    const data = await res.json();
    showToast(data.message || "Disconnected");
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
  if (name) name.textContent = connected ? channel.title || "Connected channel" : "No channel attached";
  if (handle) handle.textContent = connected
    ? (channel.handle || channel.custom_url || channel.id || "OAuth connected")
    : "Connect YouTube to load live data";

  if (avatar) {
    if (connected && channel.avatar) {
      avatar.src = channel.avatar;
      avatar.hidden = false;
    } else {
      avatar.hidden = true;
    }
  }

  if (badge) {
    badge.textContent = connected ? (authStatus || "Connected") : "Not connected";
    badge.className = "status-pill " + (connected ? "ok" : "warn");
  }
  if (banner) banner.hidden = connected;
  if (settingsStatus) settingsStatus.textContent = authStatus || (connected ? "Connected" : "Not connected");
  if (settingsLine) {
    settingsLine.textContent = connected
      ? `${channel.title || "Channel"} ${channel.handle || ""} · ${fmt(channel.subscriber_count)} subs · ${fmt(channel.video_count)} videos · ${fmt(channel.view_count)} views`
      : "No channel attached";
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
    if (grid) grid.innerHTML = '<div class="empty-state">Failed to load channel data. Connect YouTube and retry.</div>';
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

  if (title) title.textContent = connected ? (channel.title || "Connected channel") : "Connect a channel";
  if (url) url.textContent = channel.custom_url || "";
  if (desc) {
    desc.textContent = connected
      ? (channel.description || "No channel description provided.")
      : "Attach YouTube to discover entity, catalogue, and performance.";
  }
  if (sub) {
    sub.textContent = connected
      ? `Live snapshot · ${channel.auth_status || "connected"}`
      : "Attach an account to load accurate metrics";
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
    const q = summary.data_quality || (summary.connected ? "live" : "none");
    quality.textContent = `Data: ${q} · analyzed ${summary.total_analyzed || 0} uploads`;
  }

  renderVideoList("top-performing-list", summary.top_performing || [], true);
  renderVideoList("under-performing-list", summary.under_performing || [], false);

  const days = document.getElementById("best-days-container");
  if (days) {
    if (!summary.best_days || !summary.best_days.length) {
      days.innerHTML = '<p class="muted">Not enough ISO publish timestamps to compute upload days yet.</p>';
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
    el.innerHTML = '<p class="muted">No videos in this sample.</p>';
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
  if (countLbl) countLbl.textContent = videos.length ? `${videos.length} recent uploads` : "No uploads loaded";
  if (!container) return;
  if (!videos.length) {
    container.innerHTML = '<div class="empty-state">No videos found. Connect OAuth and refresh.</div>';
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
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Rebuilding…';
  }
  try {
    const res = await fetch("/api/memory/refresh", { method: "POST" });
    const data = await res.json();
    if (data.success) {
      paintMemory(data.data || {});
      showToast("Channel memory rebuilt");
    } else {
      showToast("Memory refresh failed");
    }
  } catch (err) {
    showToast("Memory refresh failed");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Rebuild memory";
    }
  }
}

function paintMemory(summary) {
  const entity = document.getElementById("memory-entity-list");
  const topics = document.getElementById("memory-topics-list");
  const brief = document.getElementById("memory-brief");
  if (entity) {
    entity.innerHTML = `
      <div><dt>Brand</dt><dd>${esc(summary.brand || "—")} ${esc(summary.handle || "")}</dd></div>
      <div><dt>Persona</dt><dd>${esc(summary.persona || "—")}</dd></div>
      <div><dt>Audience</dt><dd>${esc(summary.audience || "—")}</dd></div>
      <div><dt>Language</dt><dd>${esc(summary.language || "—")}</dd></div>
      <div><dt>Tone</dt><dd>${esc(summary.tone || "—")}</dd></div>
      <div><dt>Updated</dt><dd>${esc(summary.updated_at || "—")} · ${esc(summary.source || "")}</dd></div>
    `;
  }
  if (topics) {
    topics.innerHTML = `
      <div><dt>Pillars</dt><dd>${esc((summary.pillars || []).join(", ") || "—")}</dd></div>
      <div><dt>Frequent topics</dt><dd>${esc((summary.frequent_topics || []).slice(0, 16).join(", ") || "—")}</dd></div>
      <div><dt>Index terms</dt><dd>${esc((summary.index_terms || []).slice(0, 20).join(", ") || "—")}</dd></div>
      <div><dt>Top tags</dt><dd>${esc((summary.top_tags || []).slice(0, 16).join(", ") || "—")}</dd></div>
      <div><dt>Videos analyzed</dt><dd>${fmt(summary.analyzed_videos)}</dd></div>
    `;
  }
  if (brief) brief.textContent = summary.agent_brief || "Refresh memory after connecting your channel.";
}

async function runAutonomousResearch(customOverride) {
  const btn = document.getElementById("btn-auto-research");
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Analyzing catalogue…';
  }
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
      showToast("Ideas generated from your channel");
    } else {
      showToast("Research failed — connect channel and rebuild memory");
    }
  } catch (err) {
    showToast("Research failed");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Generate from my channel";
    }
  }
}

function renderAutonomousResearch(data) {
  const section = document.getElementById("competitor-gaps-section");
  if (section) {
    const landscape = data.competitor_landscape || {};
    const weaknesses = landscape.competitor_weaknesses || [];
    section.innerHTML = `
      <div style="margin-bottom:0.75rem;">
        <div class="muted">Detected niche</div>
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
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Auditing…';
  }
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
            <div><h4 class="panel-title warn">Bottlenecks</h4><ul class="bullet-list">${(s.growth_bottlenecks || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
          </div>
          <p style="margin-top:0.85rem;"><strong>Patterns:</strong> ${esc(s.top_performing_patterns || "")}</p>
          <p style="margin-top:0.45rem;"><strong>Schedule:</strong> ${esc(s.optimal_upload_schedule || "")}</p>
          <h4 style="margin-top:0.85rem;">30-day plan</h4>
          <ul class="bullet-list">${(s.high_impact_30_day_plan || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        </div>`;
      showToast("Strategy audit ready");
    } else {
      showToast("Strategy audit failed");
    }
  } catch (err) {
    showToast("Strategy audit failed");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Run strategy audit";
    }
  }
}

async function loadTrendingRadar() {
  const grid = document.getElementById("trending-topics-grid");
  if (grid) grid.innerHTML = '<div class="loading"><span class="spinner"></span> Loading trends…</div>';
  try {
    const res = await fetch("/api/ai/trending");
    const data = await res.json();
    if (!grid) return;
    const payload = data.data || {};
    const topics = payload.trending_topics || payload.topics || payload.trends || [];
    if (Array.isArray(topics) && topics.length) {
      grid.innerHTML = topics.map((t) => {
        if (typeof t === "string") return `<article class="idea-card"><h4>${esc(t)}</h4></article>`;
        return `<article class="idea-card"><h4>${esc(t.title || t.topic || "Trend")}</h4><p class="muted">${esc(t.reason || t.description || "")}</p></article>`;
      }).join("");
    } else if (payload.raw_analysis) {
      grid.innerHTML = `<pre class="code-block">${esc(payload.raw_analysis)}</pre>`;
    } else {
      grid.innerHTML = '<div class="empty-state">No trend data yet. Rebuild memory and retry.</div>';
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
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Writing…';
  }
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
    } else showToast("Script generation failed");
  } catch (err) {
    showToast("Script generation failed");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Generate script";
    }
  }
}

async function generatePrompts() {
  const topic = document.getElementById("prompt-topic-input")?.value?.trim();
  if (!topic) return showToast("Enter a topic");
  const btn = document.getElementById("btn-generate-prompts");
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Generating…';
  }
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
    } else showToast("Prompt generation failed");
  } catch (err) {
    showToast("Prompt generation failed");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Generate prompts";
    }
  }
}
