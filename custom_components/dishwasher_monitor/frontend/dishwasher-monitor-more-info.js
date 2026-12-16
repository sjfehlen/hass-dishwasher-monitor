/*
 * Dishwasher Monitor: a thermostat-style view in the dishwasher's more-info dialog.
 *
 * Home Assistant only has dedicated more-info controls for built-in domains, so
 * this swaps the content of the standard dialog for the dishwasher's main entity
 * (the phase sensor). The dialog's header, settings, history and related tabs
 * are untouched. If a future frontend changes the dialog's internals, the same
 * view opens in a pop-up of its own instead.
 */

const DOMAIN = "dishwasher_monitor";
const VIEW_TAG = "dishwasher-monitor-view";
const VERSION = "0.1.0";

// Colours come from the active theme. A theme can set --dishwasher-<phase>-color
// to override one phase; otherwise the theme's semantic colours are used.
const themed = (phase, fallback) => `var(--dishwasher-${phase}-color, ${fallback})`;
const PHASES = {
  idle: { label: "Idle", icon: "mdi:dishwasher-off", color: themed("idle", "var(--state-icon-color, var(--disabled-text-color, #8a8a8a))") },
  prewash: { label: "Pre-wash", icon: "mdi:water", color: themed("prewash", "var(--info-color, #4fc3f7)") },
  main_wash: { label: "Main wash", icon: "mdi:dishwasher", color: themed("main_wash", "var(--primary-color, #1e88e5)") },
  rinse: { label: "Rinse", icon: "mdi:water-sync", color: themed("rinse", "var(--accent-color, #26a69a)") },
  final_rinse: { label: "Final rinse", icon: "mdi:thermometer-water", color: themed("final_rinse", "var(--deep-orange-color, #f4511e)") },
  drying: { label: "Drying", icon: "mdi:heat-wave", color: themed("drying", "var(--warning-color, #ffb300)") },
  clean: { label: "Clean", icon: "mdi:check-circle-outline", color: themed("clean", "var(--success-color, #43a047)") },
};

const isDishwasher = (hass, entityId) => {
  const entry = hass?.entities?.[entityId];
  if (entry) return entry.platform === DOMAIN && entry.translation_key === "phase";
  const attrs = hass?.states?.[entityId]?.attributes;
  return !!(attrs && "phases" in attrs && "power_entity" in attrs && "cycles_completed" in attrs);
};

const formatDuration = (minutes) => {
  const total = Math.max(0, Math.round(minutes));
  const h = Math.floor(total / 60);
  const m = total % 60;
  if (h && m) return `${h} h ${m} min`;
  if (h) return `${h} h`;
  return `${m} min`;
};

const clock = (minutes) => {
  const total = Math.max(0, Math.ceil(minutes));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
};

class DishwasherMonitorView extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._timer = undefined;
    this._busy = false;
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    const id = this._stateObj?.entity_id;
    const power = this._stateObj?.attributes?.power_entity;
    if (!old || !id || old.states[id] !== hass.states[id] || old.states[power] !== hass.states[power]) {
      if (id && hass.states[id]) this._stateObj = hass.states[id];
      this._render();
    }
  }

  get hass() {
    return this._hass;
  }

  set stateObj(stateObj) {
    if (stateObj === this._stateObj) return;
    this._stateObj = stateObj;
    this._render();
  }

  connectedCallback() {
    window.__dishwasherMonitorShown = Date.now();
    this._timer = setInterval(() => this._render(), 20000);
    this._render();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  _label(phase) {
    const key = `component.${DOMAIN}.entity.sensor.phase.state.${phase}`;
    return this._hass?.localize?.(key) || PHASES[phase]?.label || phase;
  }

  _time(iso) {
    if (!iso) return "";
    const lang = this._hass?.locale?.language || navigator.language;
    return new Date(iso).toLocaleTimeString(lang, { hour: "numeric", minute: "2-digit" });
  }

  _date(iso) {
    if (!iso) return "";
    const lang = this._hass?.locale?.language || navigator.language;
    const d = new Date(iso);
    const today = new Date();
    if (d.toDateString() === today.toDateString()) return `today ${this._time(iso)}`;
    return d.toLocaleDateString(lang, { weekday: "short", month: "short", day: "numeric" });
  }

  async _call(service, data = {}) {
    if (this._busy || !this._hass) return;
    this._busy = true;
    this._render();
    try {
      await this._hass.callService(DOMAIN, service, { entity_id: this._stateObj.entity_id, ...data });
    } catch (err) {
      console.error("Dishwasher Monitor:", err);
    } finally {
      this._busy = false;
      this._render();
    }
  }

  _openDefault() {
    // The regular more-info content (history, attributes), shown in our pop-up fallback.
    window.__dishwasherMonitorBypass = this._stateObj.entity_id;
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        detail: { entityId: this._stateObj.entity_id, view: "history" },
        bubbles: true,
        composed: true,
      })
    );
  }

  _render() {
    const s = this._stateObj;
    const hass = this._hass;
    if (!s || !hass) return;
    const a = s.attributes;
    const phase = s.state in PHASES ? s.state : "idle";
    const meta = PHASES[phase];
    const running = (a.phases || []).includes(phase);
    const clean = phase === "clean";
    const now = Date.now();

    let left = null;
    if (running && a.finishes_at) left = Math.max(1, (new Date(a.finishes_at) - now) / 60000);
    let progress = 0;
    if (clean) progress = 100;
    else if (running && a.cycle_started && left !== null) {
      const done = (now - new Date(a.cycle_started)) / 60000;
      progress = Math.min(99, (done / (done + left)) * 100);
    }

    // 270° arc like the thermostat dial.
    const r = 84;
    const c = 2 * Math.PI * r;
    const arc = c * 0.75;
    const fill = (arc * progress) / 100;

    let big = "";
    let top = this._label(phase);
    let sub = "";
    if (running) {
      big = `<span class="time">${clock(left)}</span><span class="unit">left</span>`;
      sub = a.finishes_at ? `Done around ${this._time(a.finishes_at)}` : "";
    } else if (clean) {
      big = `<ha-icon class="big-icon" icon="mdi:check-circle"></ha-icon>`;
      const ago = a.finished_at ? (now - new Date(a.finished_at)) / 60000 : null;
      sub = a.finished_at
        ? `Finished ${this._time(a.finished_at)}${ago > 1 ? ` · ${formatDuration(ago)} ago` : ""}`
        : "Ready to unload";
    } else {
      big = `<ha-icon class="big-icon" icon="mdi:dishwasher"></ha-icon>`;
      top = "Ready";
      sub = a.last_cycle_started ? `Last run ${this._date(a.last_cycle_started)}` : "Waiting for a cycle";
    }

    const order = a.phases || ["prewash", "main_wash", "rinse", "final_rinse", "drying"];
    const at = order.indexOf(phase);
    const steps = order
      .map((p, i) => {
        let cls = "todo";
        if (clean || (at >= 0 && i < at)) cls = "done";
        else if (i === at) cls = "now";
        return `
          <div class="step ${cls}" style="--c:${PHASES[p]?.color || "var(--primary-color)"}">
            <div class="dot"><ha-icon icon="${cls === "done" ? "mdi:check" : PHASES[p]?.icon || "mdi:circle"}"></ha-icon></div>
            <div class="name">${this._label(p)}</div>
          </div>`;
      })
      .join('<div class="bar"></div>');

    const powerState = hass.states[a.power_entity];
    const power = powerState && !isNaN(parseFloat(powerState.state))
      ? `${(v => (v < 10 ? v.toFixed(1) : Math.round(v)))(parseFloat(powerState.state))} <small>W</small>` : "—";
    const energy = running
      ? a.cycle_energy != null ? `${a.cycle_energy.toFixed(2)} <small>kWh</small>` : "—"
      : a.last_cycle_energy != null ? `${a.last_cycle_energy.toFixed(2)} <small>kWh</small>` : "—";
    const third = running
      ? { label: "Started", value: this._time(a.cycle_started) || "—" }
      : { label: "Last cycle", value: a.last_cycle_minutes ? formatDuration(a.last_cycle_minutes) : "—" };

    const buttons = clean
      ? `
        <button class="primary" id="emptied" ${this._busy ? "disabled" : ""}>
          <ha-icon icon="mdi:tray-arrow-up"></ha-icon><span>Mark emptied</span>
        </button>
        ${a.reminders ? `<button id="snooze" ${this._busy ? "disabled" : ""}>
          <ha-icon icon="mdi:alarm-snooze"></ha-icon><span>Snooze</span></button>` : ""}`
      : "";

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; --accent: ${meta.color}; color: var(--primary-text-color); font-family: var(--ha-font-family-body, inherit); }
        .dial { position: relative; width: min(280px, 80vw); margin: 8px auto -36px; aspect-ratio: 1; }
        svg { width: 100%; height: 100%; transform: rotate(135deg); }
        circle { fill: none; stroke-width: 14; stroke-linecap: round; }
        .track { stroke: var(--secondary-background-color, rgba(127,127,127,.2)); stroke: color-mix(in srgb, var(--primary-text-color) 14%, transparent); }
        .fill { stroke: var(--accent); transition: stroke-dasharray .6s ease; }
        .center { position: absolute; inset: 0; display: flex; flex-direction: column;
          align-items: center; justify-content: center; text-align: center; gap: 2px; }
        .phase { font-size: 1rem; font-weight: 500; color: var(--accent); letter-spacing: .02em; }
        .big { display: flex; align-items: baseline; gap: 6px; }
        .time { font-size: 3.4rem; font-weight: 400; line-height: 1.1; font-variant-numeric: tabular-nums; }
        .unit { font-size: 1rem; color: var(--secondary-text-color); }
        .big-icon { --mdc-icon-size: 64px; color: var(--accent); margin: 6px 0; }
        .sub { font-size: .9rem; color: var(--secondary-text-color); max-width: 68%; }
        .steps { display: flex; align-items: flex-start; justify-content: center; margin: 20px 4px 8px; }
        .step { display: flex; flex-direction: column; align-items: center; width: 64px; }
        .dot { width: 36px; height: 36px; border-radius: 50%; display: flex; align-items: center;
          justify-content: center; border: 2px solid var(--divider-color); color: var(--secondary-text-color);
          box-sizing: border-box; --mdc-icon-size: 20px; }
        .step.done .dot { background: var(--c); border-color: var(--c); color: var(--text-primary-color, #fff); }
        .step.now .dot { border-color: var(--c); color: var(--c); box-shadow: 0 0 0 0 var(--c);
          animation: pulse 2s infinite; }
        .name { font-size: .72rem; margin-top: 6px; color: var(--secondary-text-color); text-align: center; line-height: 1.2; }
        .step.now .name { color: var(--primary-text-color); font-weight: 500; }
        .bar { flex: 1; height: 2px; background: var(--divider-color); margin-top: 17px; min-width: 6px; max-width: 28px; }
        @keyframes pulse { 0% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--c) 55%, transparent); }
          70% { box-shadow: 0 0 0 10px transparent; } 100% { box-shadow: 0 0 0 0 transparent; } }
        .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 16px 0 4px; }
        .stat { background: var(--secondary-background-color, rgba(127,127,127,.08)); border-radius: var(--ha-card-border-radius, 12px);
          padding: 10px 8px; text-align: center; }
        .stat .v { font-size: 1.1rem; font-weight: 500; }
        .stat .v small { font-size: .75rem; color: var(--secondary-text-color); font-weight: 400; }
        .stat .l { font-size: .75rem; color: var(--secondary-text-color); margin-top: 2px; }
        .actions { display: flex; gap: 8px; margin-top: 16px; }
        .actions:empty { display: none; }
        button { flex: 1; white-space: nowrap; display: flex; align-items: center; justify-content: center; gap: 8px;
          font: inherit; border-radius: var(--ha-button-border-radius, 24px); font-weight: 500; padding: 12px 16px; cursor: pointer;
          border: 1px solid var(--divider-color); background: transparent; color: var(--primary-text-color); }
        button.primary { background: var(--accent); border-color: var(--accent); color: var(--text-primary-color, #fff); }
        button:disabled { opacity: .5; cursor: default; }
        .footer { font-size: .78rem; color: var(--secondary-text-color); text-align: center; margin-top: 12px; }
        .footer a { color: var(--primary-color); cursor: pointer; text-decoration: none; }
      </style>
      <div class="dial">
        <svg viewBox="0 0 200 200" aria-hidden="true">
          <circle class="track" cx="100" cy="100" r="${r}" stroke-dasharray="${arc} ${c}"></circle>
          <circle class="fill" cx="100" cy="100" r="${r}" stroke-dasharray="${fill} ${c}"
            style="${progress ? "" : "display:none"}"></circle>
        </svg>
        <div class="center">
          <div class="phase">${top}</div>
          <div class="big">${big}</div>
          <div class="sub">${sub}</div>
        </div>
      </div>
      <div class="steps">${steps}</div>
      <div class="stats">
        <div class="stat"><div class="v">${power}</div><div class="l">Power</div></div>
        <div class="stat"><div class="v">${energy}</div><div class="l">${running ? "This cycle" : "Last energy"}</div></div>
        <div class="stat"><div class="v">${third.value}</div><div class="l">${third.label}</div></div>
      </div>
      <div class="actions">${buttons}</div>
      <div class="footer">${a.cycles_completed ? `${a.cycles_completed} cycle${a.cycles_completed === 1 ? "" : "s"} tracked` : ""}
        ${this._inPopup ? ` · <a id="details">History and settings</a>` : ""}</div>
    `;
    this.shadowRoot.getElementById("emptied")?.addEventListener("click", () => this._call("mark_emptied"));
    this.shadowRoot.getElementById("snooze")?.addEventListener("click", () => this._call("snooze_reminder"));
    this.shadowRoot.getElementById("details")?.addEventListener("click", () => this._openDefault());
  }
}

if (!customElements.get(VIEW_TAG)) customElements.define(VIEW_TAG, DishwasherMonitorView);

/* ---------------------------------------------------------------- in-dialog */

function applyView(host) {
  const root = host.shadowRoot || host.renderRoot || host;
  if (!root) return;
  let view = root.querySelector(VIEW_TAG);
  const id = host.stateObj?.entity_id;
  const ours = id && window.__dishwasherMonitorBypass !== id && isDishwasher(host.hass, id);
  if (ours) {
    window.__dishwasherMonitorShown = Date.now();
    if (!view) {
      view = document.createElement(VIEW_TAG);
      root.appendChild(view);
    }
    for (const child of root.children) {
      if (child !== view && child.tagName !== "STYLE") child.style.display = "none";
    }
    view.stateObj = host.stateObj;
    view.hass = host.hass;
  } else if (view) {
    view.remove();
    for (const child of root.children) child.style.display = "";
  }
}

function patchMoreInfoContent() {
  const Ctor = customElements.get("more-info-content");
  if (!Ctor || Ctor.prototype.__dishwasherMonitorPatched) return;
  const proto = Ctor.prototype;
  const original = proto.updated;
  proto.updated = function (changed) {
    if (original) original.call(this, changed);
    try {
      applyView(this);
    } catch (err) {
      console.error("Dishwasher Monitor: could not show the dishwasher view", err);
    }
  };
  proto.__dishwasherMonitorPatched = true;
}

customElements.whenDefined("more-info-content").then(patchMoreInfoContent);

/* ------------------------------------------------------------------ fallback */

function haRoot() {
  return document.querySelector("home-assistant");
}

function openPopup(entityId) {
  const hass = haRoot()?.hass;
  if (!hass?.states[entityId]) return;
  document.querySelector("dishwasher-monitor-popup")?.remove();
  const overlay = document.createElement("dishwasher-monitor-popup");
  overlay.attachShadow({ mode: "open" }).innerHTML = `
    <style>
      .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.45); z-index: 9; display: flex;
        align-items: center; justify-content: center; }
      .card { background: var(--ha-dialog-surface-background, var(--card-background-color, #fff)); color: var(--primary-text-color); font-family: var(--ha-font-family-body, inherit);
        border-radius: var(--ha-dialog-border-radius, 24px); width: min(420px, 100vw); max-height: 100vh;
        overflow: auto; padding: 8px 20px 20px; box-sizing: border-box; box-shadow: 0 8px 32px rgba(0,0,0,.3); }
      header { display: flex; align-items: center; gap: 8px; padding: 8px 0; font-size: 1.25rem; }
      header span { flex: 1; }
      .close { cursor: pointer; background: none; border: none; color: inherit; padding: 8px; }
      @media (max-width: 450px) { .card { height: 100vh; border-radius: 0; } }
    </style>
    <div class="backdrop"><div class="card">
      <header><button class="close" aria-label="Close"><ha-icon icon="mdi:close"></ha-icon></button>
        <span></span></header>
    </div></div>`;
  const root = overlay.shadowRoot;
  root.querySelector("header span").textContent =
    hass.states[entityId].attributes.friendly_name || "Dishwasher";
  const view = document.createElement(VIEW_TAG);
  view._inPopup = true;
  view.stateObj = hass.states[entityId];
  view.hass = hass;
  root.querySelector(".card").appendChild(view);
  const close = () => {
    clearInterval(feed);
    overlay.remove();
  };
  root.querySelector(".close").addEventListener("click", close);
  root.querySelector(".backdrop").addEventListener("click", (ev) => {
    if (ev.target === ev.currentTarget) close();
  });
  view.addEventListener("hass-more-info", close);
  const feed = setInterval(() => {
    const h = haRoot()?.hass;
    if (h) view.hass = h;
  }, 1000);
  document.body.appendChild(overlay);
}

// If the dialog content could not be swapped (e.g. a frontend update renamed
// its internals), show the view in a pop-up of its own instead.
window.addEventListener(
  "hass-more-info",
  (ev) => {
    const entityId = ev.detail?.entityId;
    const hass = haRoot()?.hass;
    if (!entityId || !hass || !isDishwasher(hass, entityId)) return;
    if (window.__dishwasherMonitorBypass === entityId) {
      setTimeout(() => (window.__dishwasherMonitorBypass = undefined), 3000);
      return;
    }
    const opened = Date.now();
    setTimeout(() => {
      if ((window.__dishwasherMonitorShown || 0) >= opened) return;
      console.info("Dishwasher Monitor: more-info dialog not patched, using a pop-up");
      document.querySelector("home-assistant")?.dispatchEvent(
        new CustomEvent("hass-more-info", { detail: { entityId: "" }, bubbles: true, composed: true })
      );
      openPopup(entityId);
    }, 1500);
  },
  true
);

console.info(`%c DISHWASHER-MONITOR %c ${VERSION} `, "color:#fff;background:#1b8a9c", "color:#1b8a9c");
