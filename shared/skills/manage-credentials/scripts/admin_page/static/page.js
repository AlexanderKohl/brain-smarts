// The credential admin page (design credential-admin-page.md 1.2, Stage 1). Everything shown comes
// from /api/state and /api/jobs as names, states and registered codes; text is always set with
// textContent, never as HTML. No value is ever typed here: values go into the masked window on this
// computer. The session value is read once from the page and sent in X-Admin-Page on every request.
"use strict";

(function () {
  const meta = document.querySelector('meta[name="admin-page-session"]');
  const SESSION = meta ? meta.getAttribute("content") : "";
  if (meta) meta.remove();
  history.replaceState(null, "", "/");

  const S = {
    data: null, explain: null, screen: "overview", detail: null, job: null, jobTimer: null,
    peopleTimer: null, lastActivity: 0, ended: false, loading: false, filters: {home: "", kind: "", health: "", text: ""},
    wizard: null, after: null,
  };
  const SEVERITY = {"ended": 0, "uncertain": 1, "disabled on this computer": 2, "unknown": 3, "serving": 4};
  const HOMES = {personal: "Personal vault", team: "Team vault", relay: "Relay"};
  const KINDS = {"static": "Static secret", "shared-signin": "Shared sign-in", "per-person-signin": "App client plus per-person sign-in"};
  const ACTIVE = ["running", "needs-input"];

  // ------------------------------------------------------------ helpers

  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : String(value));
    }
    for (const child of children.flat(Infinity)) {
      if (child === null || child === undefined || child === false) continue;
      node.appendChild(typeof child === "string" || typeof child === "number" ? document.createTextNode(String(child)) : child);
    }
    return node;
  }
  const $ = (id) => document.getElementById(id);
  const fill = (node, ...children) => { node.replaceChildren(); children.flat(Infinity).forEach((c) => c && node.appendChild(c)); return node; };
  const when = (seconds) => (typeof seconds === "number" ? new Date(seconds * 1000).toLocaleString() : "unknown");
  const inv = () => (S.data && S.data.inventory) || {};
  const identity = () => inv().identity || {};
  const isAdmin = () => identity().administrator === true;
  const codeText = (code) => (S.explain && S.explain.codes[code]) || code;

  async function api(method, path, body) {
    const options = {method, headers: {"X-Admin-Page": SESSION}, cache: "no-store", credentials: "omit"};
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    let response;
    try {
      response = await fetch(path, options);
    } catch (error) {
      return {status: 0, data: {code: "session-ended"}};
    }
    let data = {};
    try { data = await response.json(); } catch (error) { data = {}; }
    if (response.status === 403 && data.code === "session-ended") endSession();
    return {status: response.status, data};
  }

  function endSession() {
    if (S.ended) return;
    S.ended = true;
    clearInterval(S.peopleTimer);
    clearTimeout(S.jobTimer);
    setStatus("This page's session has ended. Run the command again for a new page.", "bad");
  }

  function setStatus(text, kind) {
    const node = $("status");
    node.textContent = text;
    node.className = "status " + (kind || "");
  }

  function copyButton(text) {
    return h("button", {class: "act", type: "button", onclick: async (event) => {
      try { await navigator.clipboard.writeText(text); event.target.textContent = "Copied"; }
      catch (error) { event.target.textContent = "Select and copy"; }
    }}, "Copy");
  }

  function commandLine(line) {
    return h("div", {class: "cmd"}, h("code", {text: line}), copyButton(line));
  }

  function later(text) { return h("div", {class: "later"}, h("strong", {}, "Comes later: "), text); }

  function pill(text, kind) { return h("span", {class: "pill " + (kind || "")}, text); }

  function healthPill(state) {
    const kind = state === "disabled on this computer" ? "disabled" : state;
    return h("span", {class: "pill " + kind, title: (S.explain && S.explain.health[state]) || state}, state);
  }

  // ------------------------------------------------------------ activity and the session

  function activity() {
    const now = Date.now();
    if (S.ended || now - S.lastActivity < 30000) return;
    S.lastActivity = now;
    api("POST", "/api/activity");
  }
  document.addEventListener("pointerdown", activity, true);
  document.addEventListener("keydown", activity, true);
  window.addEventListener("beforeunload", (event) => {
    if (!S.ended) { event.preventDefault(); event.returnValue = ""; }
  });

  // ------------------------------------------------------------ loading

  async function load() {
    if (S.ended || S.loading) return;
    S.loading = true;
    setStatus("Reading the stores and the relay...");
    const answer = await api("GET", "/api/state");
    S.loading = false;
    if (answer.status !== 200) {
      setStatus("Could not read: " + codeText(answer.data.code || "unregistered"), "bad");
      return;
    }
    S.data = answer.data;
    const id = identity();
    $("who").textContent = (id.person ? id.person + (id.computer ? " on " + id.computer : "") : "no identity") +
      (id.mode === "member" ? " (member mode)" : id.administrator ? " (administrator)" : "");
    setStatus("Read at " + new Date().toLocaleTimeString());
    const running = (S.data.jobs || []).find((job) => ACTIVE.includes(job.state));
    if (running && !S.job) { S.job = running; pollJob(); }
    render();
  }

  // ------------------------------------------------------------ navigation

  function show(screen) {
    S.screen = screen;
    for (const button of document.querySelectorAll("#nav button")) button.classList.toggle("on", button.dataset.screen === screen);
    for (const section of document.querySelectorAll(".screen")) section.hidden = section.id !== "screen-" + screen;
    clearInterval(S.peopleTimer);
    S.peopleTimer = null;
    if (screen === "people") S.peopleTimer = setInterval(load, 30000);  // computers waiting, live (1.2)
    render();
    window.scrollTo(0, 0);
  }

  function render() {
    if (!S.data || !S.explain) return;
    const screens = {overview: renderOverview, credentials: renderCredentials, detail: renderDetail, add: renderAdd,
                     people: renderPeople, groups: renderGroups, computer: renderComputer, activity: renderActivity,
                     help: renderHelp};
    screens[S.screen]();
  }

  // ------------------------------------------------------------ forms and jobs

  function form(id) { return S.data.forms[id]; }

  function allowed(id, group) {
    const f = form(id);
    if (!f) return false;
    const me = identity();
    const member = me.member === true || me.administrator === true;
    if (f.who === "own") return true;
    if (f.who === "administrator") return me.administrator === true;
    if (f.who === "member") return member;
    if (f.who === "group-member") return me.administrator === true || (member && (!group || (me.groups || []).includes(group)));
    return false;
  }

  function relayUsable() {
    const relay = inv().relay || {};
    return relay.state === "reachable";
  }

  // One action: a button that opens the form, or the command line when the form cannot run here.
  function action(id, prefill, label, extra) {
    const f = form(id);
    if (!f) return null;
    const group = (prefill || {}).group;
    if (!allowed(id, group)) return null;
    if (f.home === "relay" && !relayUsable() && !["relay-status", "relay-log"].includes(id)) {
      return h("div", {}, h("span", {class: "muted small"}, (label || f.title) + " (the relay is not reachable; the command):"),
        commandLine(f.command_line));
    }
    return h("button", {class: "act" + (extra && extra.danger ? " danger" : ""), type: "button",
                        onclick: () => openForm(id, prefill || {}, extra || {})}, label || f.title);
  }

  function fieldLabel(field, f) {
    if (field.name === "secret") return f.command === "relay-put" ? "Field names (values are typed in the window)"
      : "Field names (values are typed in the window on this computer)";
    if (field.name === "empty_json") return "Empty JSON fields (names)";
    if (field.name === "record") return "Relay record (pasted JSON, no secret values)";
    return field.name.replace(/_/g, " ") + (field.flag ? " (" + field.flag + ")" : "");
  }

  function openForm(id, prefill, extra) {
    const f = form(id);
    const inputs = {};
    const box = h("div", {class: "box"});
    const message = h("p", {class: "bad"});
    box.appendChild(h("h2", {}, f.title));
    box.appendChild(h("p", {class: "muted small"}, "Runs today's command, with the same checks as on the command line:"));
    box.appendChild(commandLine(f.command_line));
    if (f.hooks.includes("ask")) box.appendChild(h("p", {class: "note"}, "The values are typed into a masked window this computer opens. Nothing typed there reaches this page."));
    if (f.hooks.includes("display")) box.appendChild(h("p", {class: "note"}, "Words are shown in a window on this computer; compare them with the other computer, then answer here."));
    for (const field of f.fields) {
      let input;
      const given = prefill[field.name];
      if (field.rule === "flag") {
        input = h("input", {type: "checkbox", checked: given === true});
        box.appendChild(h("label", {}, input, " " + fieldLabel(field, f)));
      } else if (field.rule === "record") {
        input = h("textarea", {spellcheck: "false"});
        if (typeof given === "string") input.value = given;
        box.append(h("label", {}, fieldLabel(field, f)), input);
      } else {
        input = h("input", {type: "text", autocomplete: "off", spellcheck: "false", readonly: given !== undefined && extra.lock !== false});
        if (given !== undefined) input.value = Array.isArray(given) ? given.join(", ") : given;
        box.append(h("label", {}, fieldLabel(field, f) + (field.required ? "" : " (optional)")), input);
        if (field.list) box.appendChild(h("div", {class: "help"}, "Separate several with commas."));
      }
      inputs[field.name] = {field, input};
    }
    if (f.one_of.length) box.appendChild(h("p", {class: "help"}, "Give at least one of: " + f.one_of.join(", ").replace(/_/g, " ") + "."));
    if (extra.note) box.appendChild(h("p", {class: "note"}, extra.note));
    const run = h("button", {class: "act primary", type: "button"}, "Run");
    const cancel = h("button", {class: "act", type: "button", onclick: closeDialog}, "Close");
    box.appendChild(message);
    box.appendChild(h("div", {class: "actions"}, run, cancel));
    run.addEventListener("click", async () => {
      const fields = {};
      for (const [name, {field, input}] of Object.entries(inputs)) {
        if (field.rule === "flag") { if (input.checked) fields[name] = true; continue; }
        const text = input.value.trim();
        if (!text) continue;
        fields[name] = field.list ? text.split(/[\s,]+/).filter(Boolean) : text;
      }
      run.disabled = true;
      const started = await startJob(id, fields, extra.after);
      run.disabled = false;
      if (started.ok) closeDialog();
      else message.textContent = codeText(started.code);
    });
    fill($("dialog"), box).hidden = false;
    const first = box.querySelector("input:not([readonly]), textarea");
    if (first) first.focus();
  }

  function closeDialog() { fill($("dialog")).hidden = true; }

  async function startJob(id, fields, after) {
    const answer = await api("POST", "/api/run", {form: id, fields});
    if (answer.status !== 200) return {ok: false, code: answer.data.code || "unregistered"};
    S.job = answer.data;
    S.after = after || null;
    renderJob();
    pollJob();
    return {ok: true, job: answer.data};
  }

  function pollJob() {
    clearTimeout(S.jobTimer);
    if (!S.job || S.ended) return;
    S.jobTimer = setTimeout(async () => {
      const answer = await api("GET", "/api/jobs/" + S.job.id);
      if (answer.status === 200) {
        const before = S.job.state;
        S.job = answer.data;
        renderJob();
        if (ACTIVE.includes(S.job.state)) pollJob();
        else if (ACTIVE.includes(before)) jobEnded();
      } else if (!S.ended) pollJob();
    }, 2000);
  }

  function jobEnded() {
    const job = S.job;
    const resolve = S.waiter;
    S.waiter = null;
    load();
    if (resolve) resolve(job);
  }

  function waitForJob() { return new Promise((resolve) => { S.waiter = resolve; }); }

  async function answerPrompt(text) {
    const job = S.job;
    const answer = await api("POST", "/api/jobs/" + job.id + "/answer", {prompt: job.prompt.id, text});
    if (answer.status === 200) S.job = answer.data;
    else S.jobMessage = codeText(answer.data.code || "unregistered");
    renderJob();
  }

  async function cancelJob() {
    const answer = await api("POST", "/api/jobs/" + S.job.id + "/cancel");
    if (answer.status === 200) S.job = answer.data;
    else S.jobMessage = codeText(answer.data.code || "unregistered");
    renderJob();
  }

  function renderEvent(event) {
    const texts = S.explain.events;
    const p = event.params || {};
    if (event.kind === "invitation") {
      const message = texts.invitation.lines.map((line) => line.replace("{fingerprint}", p.fingerprint).replace("{address}", p.address));
      const printed = texts.invitation.intro.replace("{login}", p.login) + "\n\n" + message.join("\n") + "\n";
      return h("div", {}, h("pre", {class: "event"}, printed), copyButton(message.join("\n")),
        h("p", {class: "note small"}, texts.invitation.note));
    }
    if (event.kind === "signin-disclosure") {
      return h("div", {class: "note"}, h("strong", {}, "Before you connect " + p.credential + ": "), texts["signin-disclosure"].text);
    }
    if (event.kind === "rotate-after-removal") {
      const names = (p.secrets || []).join(", ") || texts["rotate-after-removal"].none;
      return h("pre", {class: "event"}, texts["rotate-after-removal"].text.replace("{secrets}", names));
    }
    return h("p", {class: "muted"}, texts.unregistered.text);
  }

  function renderJob() {
    const panel = $("job");
    const job = S.job;
    if (!job) { panel.hidden = true; return; }
    const f = form(job.command) || {title: job.command};
    const active = ACTIVE.includes(job.state);
    const items = job.codes.map((c) => h("li", {}, codeText(c.code) +
      (c.code === "finished" && typeof c.exit_code === "number" ? " Exit code " + c.exit_code + "." : "") +
      (c.reason ? " (" + c.reason + ")" : "")));
    const parts = [
      h("div", {class: "head"}, h("strong", {}, f.title), h("span", {class: "pill"}, job.state)),
      h("ol", {}, items),
      job.events.map(renderEvent),
    ];
    if (job.prompt && job.state === "needs-input") {
      if (job.prompt.kind === "approve") {
        parts.push(h("div", {class: "prompt"}, h("p", {}, job.prompt.text),
          h("button", {class: "act primary", type: "button", onclick: () => answerPrompt("approve")}, "Approve"),
          h("button", {class: "act danger", type: "button", onclick: () => answerPrompt("reject")}, "Reject")));
      } else {
        const input = h("input", {type: "text", autocomplete: "off", spellcheck: "false"});
        const send = () => answerPrompt(input.value);
        input.addEventListener("keydown", (event) => { if (event.key === "Enter") send(); });
        parts.push(h("div", {class: "prompt"}, h("p", {}, "The command asks:"), h("pre", {class: "event"}, job.prompt.text), input,
          h("button", {class: "act primary", type: "button", onclick: send}, "Answer"),
          h("button", {class: "act", type: "button", onclick: () => answerPrompt("")}, "Decline")));
      }
    }
    if (active) {
      parts.push(h("div", {class: "actions"}, h("button", {class: "act", type: "button", disabled: !job.cancellable, onclick: cancelJob}, "Cancel")));
      if (!job.cancellable) parts.push(h("p", {class: "muted small"}, "Cancel works only while the job waits for this page or a window. While the command waits on its own (for example invite waiting for the person's computer) it is off; stop the page with Ctrl+C in its terminal if you must."));
    } else {
      if (job.state === "done" && job.exit_code === 0 && S.after) parts.push(S.after(job));
      parts.push(h("div", {class: "actions"}, h("button", {class: "act", type: "button", onclick: () => { S.job = null; S.after = null; renderJob(); }}, "Close")));
    }
    if (S.jobMessage) { parts.push(h("p", {class: "bad"}, S.jobMessage)); S.jobMessage = null; }
    fill(panel, ...parts).hidden = false;
    if (S.screen === "activity") renderActivity();
  }

  // ------------------------------------------------------------ the model cards

  function kindCard(kind, opts) {
    return h("div", {class: "card" + ((opts && opts.class) || ""), onclick: opts && opts.onclick},
      h("div", {}, h("span", {class: "icon"}, kind.icon), h("span", {class: "title"}, kind.title), " ", h("span", {class: "muted small"}, kind.example ? "(" + kind.example + ")" : "")),
      h("p", {}, kind.line), h("div", {class: "means"}, kind.means || ""),
      opts && opts.extra);
  }

  function homeCard(home, opts) {
    return h("div", {class: "card" + ((opts && opts.class) || ""), onclick: opts && opts.onclick},
      h("div", {}, h("span", {class: "icon"}, home.icon), h("span", {class: "title"}, home.title)),
      h("p", {}, home.line), h("div", {class: "means"}, home.means || ""), opts && opts.extra);
  }

  function model() {
    return h("div", {},
      h("p", {class: "muted"}, S.explain.intro),
      h("h3", {}, "Three kinds"), h("div", {class: "cards"}, S.explain.kinds.map((k) => kindCard(k))),
      h("h3", {}, "Three homes"), h("div", {class: "cards"}, S.explain.homes.map((x) => homeCard(x))));
  }

  // ------------------------------------------------------------ Overview

  function homeState(name) {
    const home = (inv().homes || {})[name] || {state: "not-configured"};
    const lines = [h("div", {}, h("strong", {}, HOMES[name] + ": "), home.state + (home.epoch !== undefined && home.epoch !== null ? ", epoch " + home.epoch : ""))];
    if (home.code) lines.push(h("div", {class: "bad small"}, codeText(home.code)));
    if (home.command) lines.push(h("div", {class: "small muted"}, "In a terminal instead:"), commandLine(home.command));
    return h("div", {class: "card"}, lines);
  }

  function renderOverview() {
    const data = inv();
    const creds = data.credentials || [];
    const counts = h("table", {class: "counts"}, h("tr", {}, h("th", {}, "Home"), Object.values(KINDS).map((k) => h("th", {}, k)), h("th", {}, "All")),
      Object.keys(HOMES).map((home) => h("tr", {}, h("td", {}, HOMES[home]),
        Object.keys(KINDS).map((kind) => h("td", {}, String(creds.filter((c) => c.home === home && c.kind === kind).length))),
        h("td", {}, String(creds.filter((c) => c.home === home).length)))));
    const attention = creds.filter((c) => ["ended", "uncertain", "disabled on this computer"].includes(c.health))
      .sort((a, b) => (a.home === "relay" ? 0 : 1) - (b.home === "relay" ? 0 : 1) || SEVERITY[a.health] - SEVERITY[b.health]);
    const relay = data.relay || {};
    const waiting = data.waiting || [];
    const running = (S.data.jobs || []).find((job) => ACTIVE.includes(job.state));
    fill($("screen-overview"),
      h("h1", {}, "Overview"),
      model(),
      h("h2", {}, "Credentials by home and kind"), counts,
      h("h2", {}, "Needs attention"),
      attention.length ? credentialTable(attention) : h("p", {class: "muted"}, "Nothing ended, uncertain or switched off that the sources know of."),
      h("h2", {}, "Computers waiting"),
      waiting.length ? h("p", {}, waiting.length + " waiting. ", h("button", {class: "act", type: "button", onclick: () => show("people")}, "Open People")) : h("p", {class: "muted"}, "None."),
      h("h2", {}, "Running job"),
      h("p", {class: running ? "" : "muted"}, running ? (form(running.command) || {}).title + ": " + running.state : "None."),
      h("h2", {}, "Homes"),
      h("div", {class: "cards"}, Object.keys(HOMES).map(homeState)),
      h("h2", {}, "Relay"),
      h("div", {class: "grid2"},
        h("div", {class: "k"}, "State"), h("div", {}, relay.state || "not configured", relay.code ? " (" + codeText(relay.code) + ")" : ""),
        h("div", {class: "k"}, "Document epoch"), h("div", {}, String(relay.document_epoch ?? "unknown")),
        h("div", {class: "k"}, "Relay epoch"), h("div", {}, String(relay.relay_epoch ?? "unknown")),
        h("div", {class: "k"}, "Relay version"), h("div", {}, relay.version || "unknown"),
        h("div", {class: "k"}, "Skill version"), h("div", {}, data.skill_version || "unknown")),
      h("p", {class: "muted small"}, S.explain.last_refresh));
  }

  // ------------------------------------------------------------ Credentials

  function users(c) {
    const people = c.users.people.map((p) => pill(p));
    const groups = c.users.groups.map((g) => pill("group " + g));
    return [...groups, ...people];
  }

  function credentialTable(list) {
    return h("table", {},
      h("tr", {}, ["Name", "Kind", "Home", "Fields held", "Who may use it", "Refresher", "Health", "Last refresh"].map((t) => h("th", {}, t))),
      list.map((c) => h("tr", {class: "row", onclick: () => { S.detail = {name: c.name, home: c.home, group: c.group}; show("detail"); }},
        h("td", {}, h("strong", {}, c.name)), h("td", {}, KINDS[c.kind]),
        h("td", {}, HOMES[c.home] + (c.group ? " / " + c.group : "")),
        h("td", {}, c.fields.map((f) => pill(f))), h("td", {}, users(c)),
        h("td", {}, c.refresher || "none (static)"), h("td", {}, healthPill(c.health)), h("td", {class: "muted"}, c.last_refresh))));
  }

  function renderCredentials() {
    const f = S.filters;
    const creds = (inv().credentials || []).filter((c) => (!f.home || c.home === f.home) && (!f.kind || c.kind === f.kind) &&
      (!f.health || c.health === f.health) && (!f.text || (c.name + " " + (c.group || "") + " " + c.users.people.join(" ")).toLowerCase().includes(f.text.toLowerCase())));
    const select = (key, options, label) => {
      const node = h("select", {onchange: (event) => { S.filters[key] = event.target.value; renderCredentials(); }},
        h("option", {value: ""}, label), Object.entries(options).map(([value, text]) => h("option", {value, selected: f[key] === value}, text)));
      return node;
    };
    const search = h("input", {type: "text", placeholder: "Name, group or person", value: f.text});
    search.addEventListener("input", (event) => { S.filters.text = event.target.value; renderCredentials(); search.focus(); });
    const health = Object.fromEntries(Object.keys(SEVERITY).map((s) => [s, s]));
    fill($("screen-credentials"),
      h("h1", {}, "Credentials"),
      h("p", {class: "muted"}, "One list across the three homes. Click a row for its detail. Field names only; values are never shown."),
      h("div", {class: "filters"}, select("home", HOMES, "Every home"), select("kind", KINDS, "Every kind"), select("health", health, "Any health"), search,
        h("button", {class: "act", type: "button", onclick: () => show("add")}, "Add a credential")),
      creds.length ? credentialTable(creds) : h("p", {class: "muted"}, "No credential matches."),
      h("p", {class: "muted small"}, S.explain.last_refresh));
    const again = $("screen-credentials").querySelector("input[type=text]");
    if (again && document.activeElement !== again && f.text) { again.focus(); again.setSelectionRange(f.text.length, f.text.length); }
  }

  // ------------------------------------------------------------ Credential detail

  function renderDetail() {
    const d = S.detail;
    const c = d && (inv().credentials || []).find((x) => x.name === d.name && x.home === d.home && (x.group || null) === (d.group || null));
    const section = $("screen-detail");
    if (!c) { fill(section, h("h1", {}, "Credential"), h("p", {class: "muted"}, "It is no longer in the inventory."), h("button", {class: "act", type: "button", onclick: () => show("credentials")}, "Back")); return; }
    const kind = S.explain.kinds.find((k) => k.id === c.kind);
    const home = S.explain.homes.find((x) => x.id === c.home);
    const p = {entry: c.name, group: c.group || undefined, credential: c.name};
    const acts = [];
    const notOffered = [];
    if (c.home === "personal") {
      acts.push(action("put", {entry: c.name}, "Change values"), action("delete", {entry: c.name}, "Delete", {danger: true, note: "The command asks you to type the name to confirm."}),
        action("share", {entry: c.name}, "Share with a member"));
      if (c.kind !== "static") acts.push(action("delete-field", {entry: c.name}, "Delete one sign-in", {danger: true}), action("replace-signin", {entry: c.name}, "End an uncertain sign-in"),
        action("handover-release", {entry: c.name}, "Release to another computer"));
    } else if (c.home === "team") {
      acts.push(action("put-group-update", {entry: c.name, group: c.group}, "Change values"),
        action("delete-group", {entry: c.name, group: c.group}, "Delete", {danger: true, note: "The command asks you to type the name to confirm."}));
      if (c.kind !== "static") acts.push(action("delete-group-field", {entry: c.name, group: c.group}, "Delete one sign-in", {danger: true}),
        action("replace-signin-group", {entry: c.name, group: c.group}, "End an uncertain sign-in"),
        action("handover-release-group", {entry: c.name, group: c.group}, "Release to another computer"),
        action("handover-accept", {entry: c.name, group: c.group}, "Move a released sign-in"),
        action("supersede", {entry: c.name, group: c.group}, "Move from an unreachable refresher"));
    } else {
      acts.push(action("relay-put", {credential: c.name}, "Type fields straight to the relay"), action("relay-record", {credential: c.name}, "Set the relay record"),
        action("relay-connect", {credential: c.name}, "The relay's own browser sign-in"), action("relay-test", {credential: c.name}, "Test"),
        action("relay-disable-credential", {credential: c.name}, "Switch off at the relay", {danger: true}), action("relay-enable-credential", {credential: c.name}, "Switch on at the relay"),
        action("relay-account", {credential: c.name}, "Set a person's account"), action("relay-account-remove", {credential: c.name, remove: true}, "Remove a person's account"));
      if (c.kind === "per-person-signin") acts.push(action("relay-signin", {credential: c.name}, "Connect my own account"), action("relay-signout", {credential: c.name}, "Disconnect my own account"));
      for (const item of S.data.not_offered) notOffered.push(h("div", {}, h("strong", {}, item.command), " ", h("span", {class: "muted small"}, item.why + ". Comes with " + item.comes_with + "."), commandLine(item.command_line)));
    }
    const relay = c.relay ? h("div", {class: "grid2"}, Object.entries(c.relay).map(([k, v]) => [h("div", {class: "k"}, k), h("div", {}, String(v))])) : null;
    fill(section,
      h("button", {class: "act", type: "button", onclick: () => show("credentials")}, "Back to credentials"),
      h("h1", {}, c.name),
      h("div", {class: "cards"}, kindCard(kind), homeCard(home, {extra: c.group ? h("p", {}, "Group: " + c.group) : null})),
      h("h2", {}, "What it holds and who may use it"),
      h("div", {class: "grid2"},
        h("div", {class: "k"}, "Fields (names)"), h("div", {}, c.fields.length ? c.fields.map((f) => pill(f)) : "none listed"),
        h("div", {class: "k"}, "Who may use it"), h("div", {}, users(c).length ? users(c) : "nobody listed"),
        h("div", {class: "k"}, "Refresher"), h("div", {}, c.refresher || "none (a static secret is not refreshed)"),
        h("div", {class: "k"}, "Health"), h("div", {}, healthPill(c.health), " ", h("span", {class: "muted small"}, S.explain.health[c.health] || "")),
        h("div", {class: "k"}, "Last refresh"), h("div", {class: "muted"}, c.last_refresh + ". " + S.explain.last_refresh)),
      relay ? [h("h2", {}, "The relay record"), relay] : null,
      h("h2", {}, "Actions"),
      h("div", {class: "actions"}, acts.filter(Boolean).length ? acts.filter(Boolean) : h("p", {class: "muted"}, "Nothing this computer's identity may run here.")),
      notOffered.length ? [h("h2", {}, "On the command line only in Stage 1"), notOffered] : null,
      later(S.explain.later.move + " " + S.explain.later.roles));
  }

  // ------------------------------------------------------------ Add a credential (guided)

  function renderAdd() {
    const w = S.wizard || (S.wizard = {step: 1, kind: null, home: null, group: "", name: "", fields: "", record: "", groups: []});
    const section = $("screen-add");
    const steps = h("div", {class: "steps"}, ["1 Kind", "2 Home", "3 Name and fields", "4 Who may use it"].map((t, i) => h("span", {class: w.step === i + 1 ? "on" : ""}, t)));
    const nav = (back, next, nextLabel) => h("div", {class: "actions"},
      back ? h("button", {class: "act", type: "button", onclick: () => { w.step -= 1; renderAdd(); }}, "Back") : null,
      next ? h("button", {class: "act primary", type: "button", onclick: next}, nextLabel || "Next") : null,
      h("button", {class: "act", type: "button", onclick: () => { S.wizard = null; renderAdd(); }}, "Start again"));
    const body = [];
    if (w.step === 1) {
      body.push(h("p", {}, "What kind of credential is it?"),
        h("div", {class: "cards"}, S.explain.kinds.map((k) => kindCard(k, {class: " pick" + (w.kind === k.id ? " chosen" : ""), onclick: () => { w.kind = k.id; w.home = null; w.step = 2; renderAdd(); }}))));
    } else if (w.step === 2) {
      const kind = S.explain.kinds.find((k) => k.id === w.kind);
      const groups = isAdmin() ? (inv().groups || []).map((g) => g.name) : identity().groups || [];
      const groupSelect = h("select", {onchange: (event) => { w.group = event.target.value; }}, h("option", {value: ""}, "Choose a group"),
        groups.map((g) => h("option", {value: g, selected: w.group === g}, g)));
      body.push(h("p", {}, "Where does it live?"),
        h("div", {class: "cards"}, S.explain.homes.map((x) => {
          const can = kind.homes.includes(x.id) && (x.id !== "relay" || (isAdmin() && relayUsable())) && (x.id !== "team" || groups.length > 0);
          const why = !kind.homes.includes(x.id) ? kind.greyed : x.id === "relay" && !isAdmin() ? "Only an administrator adds to the relay." :
            x.id === "relay" && !relayUsable() ? "The relay is not reachable now." : x.id === "team" && !groups.length ? "You are in no team group." : null;
          return homeCard(x, {class: can ? " pick" + (w.home === x.id ? " chosen" : "") : " greyed",
            onclick: can ? () => { w.home = x.id; renderAdd(); } : null, extra: why ? h("p", {class: "small warn"}, why) : null});
        })));
      if (w.home === "team") body.push(h("label", {}, "Group: ", groupSelect));
      body.push(nav(true, () => { if (w.home && (w.home !== "team" || w.group)) { w.step = 3; renderAdd(); } }));
    } else if (w.step === 3) {
      const name = h("input", {type: "text", value: w.name, autocomplete: "off", spellcheck: "false"});
      const fields = h("input", {type: "text", value: w.fields, autocomplete: "off", spellcheck: "false", placeholder: "for example api_key, password"});
      const record = h("textarea", {spellcheck: "false"});
      record.value = w.record;
      body.push(h("label", {}, (w.home === "relay" ? "Credential name" : "Entry name") + " (letters, digits, _ and -)"), name);
      if (w.kind === "static") body.push(h("label", {}, "Field names, separated by commas"), fields,
        h("p", {class: "note"}, "Only the names go here. When you run it, a masked window opens on this computer for the values; nothing typed there reaches this page."));
      if (w.home === "relay") body.push(h("label", {}, "Relay record (pasted JSON: provider, groups and settings; no secret values)"), record);
      body.push(nav(true, () => { w.name = name.value.trim(); w.fields = fields.value.trim(); w.record = record.value; if (w.name) { w.step = 4; renderAdd(); } }));
    } else {
      if (w.home === "personal") body.push(h("p", {}, "Only you, on your own computers."));
      if (w.home === "team") body.push(h("p", {}, "The members of group " + w.group + " (and the administrators, who can read every team-vault entry)."));
      if (w.home === "relay") {
        body.push(h("p", {}, "Tick the groups whose people get calls with it:"));
        for (const g of inv().groups || []) {
          const box = h("input", {type: "checkbox", checked: w.groups.includes(g.name), onchange: (event) => {
            w.groups = event.target.checked ? [...w.groups, g.name] : w.groups.filter((x) => x !== g.name); }});
          body.push(h("label", {}, box, " " + g.name + " (" + g.members.join(", ") + ")"));
        }
        if (w.kind === "per-person-signin") body.push(h("p", {class: "note"}, "Each person then connects their own account on My computer (relay-signin), after reading what the relay operator could see."));
      }
      body.push(h("h3", {}, "What will run, one job after another"), h("ol", {}, addPlan(w).map((step) => h("li", {}, step.label))));
      const message = h("p", {class: "bad"});
      body.push(message, nav(true, async () => {
        for (const step of addPlan(w)) {
          if (step.assign) {
            const answer = await api("POST", "/api/assign", step.assign);
            if (answer.status !== 200 || answer.data.result === "refused") { message.textContent = step.label + ": " + codeText(answer.data.code || "refused"); return; }
            continue;
          }
          const started = await startJob(step.form, step.fields);
          if (!started.ok) { message.textContent = step.label + ": " + codeText(started.code); return; }
          const job = await waitForJob();
          if (job.state !== "done" || job.exit_code !== 0) { message.textContent = step.label + ": did not finish; see the job."; return; }
        }
        S.wizard = null;
        S.addDone = "Done: " + w.name + " was added. Find it under Credentials.";
        load();
      }, "Run"));
    }
    const done = S.addDone ? h("p", {class: "good"}, S.addDone) : null;
    if (w.step !== 1) S.addDone = null;
    fill(section, h("h1", {}, "Add a credential"), done, steps, body, later(S.explain.later.roles));
  }

  function addPlan(w) {
    const names = w.fields.split(/[\s,]+/).filter(Boolean);
    if (w.home === "personal") return [{label: "put (masked window)", form: "put", fields: {entry: w.name, secret: names}}];
    if (w.home === "team") {
      const exists = (inv().credentials || []).some((c) => c.home === "team" && c.group === w.group && c.name === w.name);
      return [{label: "put --group " + w.group + " (masked window)", form: exists ? "put-group-update" : "put-group-new", fields: {entry: w.name, secret: names, group: w.group}}];
    }
    const steps = [{label: "relay-record", form: "relay-record", fields: {credential: w.name, record: w.record}}];
    if (w.kind === "static" && names.length) steps.push({label: "relay-put (masked window)", form: "relay-put", fields: {credential: w.name, secret: names}});
    if (w.kind === "shared-signin") steps.push({label: "relay-connect (the relay's own sign-in)", form: "relay-connect", fields: {credential: w.name}});
    for (const g of w.groups) steps.push({label: "give group " + g + " the credential", assign: {kind: "credential-group", credential: w.name, group: g, on: true}});
    return steps;
  }

  // ------------------------------------------------------------ People

  function renderPeople() {
    const data = inv();
    const waiting = data.waiting || [];
    const people = data.people || [];
    const admitNext = (r) => () => h("div", {class: "note"}, h("p", {}, "Approved. The manual approval ends after the store enrolment; continue with:"),
      action("team-admit", {login: r.login}, "Admit " + r.login + " to their first groups", {lock: false}),
      action("relay-admit-waiting", {waiting: r.login + "/" + r.computer}, "Add the computer's relay key"));
    fill($("screen-people"),
      h("h1", {}, "People"),
      h("div", {class: "actions"}, action("invite", {}, "Invite a person", {note: "The invitation's message and fingerprint appear in the job; they must reach the person unchanged. The job then waits for their computer; words appear in a window here."}),
        action("team-groups-create", {}, "Create groups")),
      h("h2", {}, "Computers waiting"),
      h("p", {class: "muted small"}, "Re-read every 30 seconds while this screen is open; a computer that runs setup_store.py --join appears within a minute."),
      waiting.length ? h("table", {}, h("tr", {}, ["Login", "Computer", "Home", "Request", "Expires", ""].map((t) => h("th", {}, t))),
        waiting.map((r) => h("tr", {}, h("td", {}, r.login), h("td", {}, r.computer), h("td", {}, HOMES[r.home]), h("td", {class: "small"}, r.request), h("td", {}, when(r.expires)),
          h("td", {}, r.home === "team" ? action("enrol-approve-team", {request: r.request}, "Approve", {after: admitNext(r)}) : action("enrol-approve", {request: r.request}, "Approve")))))
        : h("p", {class: "muted"}, "None."),
      h("h2", {}, "Everyone"),
      people.length ? h("table", {}, h("tr", {}, ["Login", "Groups", "Computers", "Own sign-ins", ""].map((t) => h("th", {}, t))),
        people.map((p) => h("tr", {},
          h("td", {}, h("strong", {}, p.login), p.administrator ? pill("administrator") : null, p.invited ? pill("invited, not joined", "uncertain") : null),
          h("td", {}, p.groups.map((g) => pill(g))),
          h("td", {}, p.computers.map((c) => h("div", {}, c.name + " ", pill(c.state === "relay-key" ? "approved, relay key" : c.state),
            action("team-remove-computer", {login: p.login, computer: c.name}, "Remove", {danger: true})))),
          h("td", {}, p.signins.map((s) => pill(s))),
          h("td", {}, p.invited ? null : [action("team-groups-set", {login: p.login}, "Set groups"), action("team-remove", {login: p.login}, "Remove", {danger: true}),
            action("relay-disable-person", {person: p.login}, "Switch off at the relay"), action("relay-enable-person", {person: p.login}, "Switch on at the relay"),
            action("relay-account", {person: p.login}, "Set an account")]))))
        : h("p", {class: "muted"}, isAdmin() ? "Nobody listed." : "The people of the team are shown to administrators."),
      later(S.explain.later.roles));
  }

  // ------------------------------------------------------------ Groups

  async function tick(actionBody) {
    setStatus("Changing...");
    const answer = await api("POST", "/api/assign", actionBody);
    await load();
    if (answer.status !== 200) setStatus("Refused: " + codeText(answer.data.code || "unregistered"), "bad");
    else setStatus(answer.data.result === "refused" ? "Refused: " + codeText(answer.data.code || "refused") : answer.data.result === "changed" ? "Changed." : "Nothing needed to change.",
      answer.data.result === "refused" ? "bad" : "good");
  }

  function renderGroups() {
    const data = inv();
    const groups = data.groups || [];
    const relayCreds = (data.credentials || []).filter((c) => c.home === "relay");
    const canTick = isAdmin() && relayUsable() && !(S.job && ACTIVE.includes(S.job.state));
    const matrix = (rows, label, has, body) => h("table", {}, h("tr", {}, h("th", {}, label), groups.map((g) => h("th", {}, g.name))),
      rows.map((row) => h("tr", {}, h("td", {}, row), groups.map((g) => h("td", {}, h("input", {type: "checkbox", class: "tick", checked: has(row, g), disabled: !canTick,
        onchange: (event) => tick(body(row, g, event.target.checked))}))))));
    fill($("screen-groups"),
      h("h1", {}, "Groups"),
      h("div", {class: "actions"}, action("team-groups-create", {}, "Create groups")),
      groups.length ? h("table", {}, h("tr", {}, ["Group", "Members", "Team entries", "Relay credentials"].map((t) => h("th", {}, t))),
        groups.map((g) => h("tr", {}, h("td", {}, h("strong", {}, g.name)), h("td", {}, g.members.map((m) => pill(m))), h("td", {}, g.entries.map((e) => pill(e))), h("td", {}, g.relay_credentials.map((r) => pill(r))))))
        : h("p", {class: "muted"}, "No groups this computer can read."),
      h("h2", {}, "Relay credentials by group"),
      h("p", {class: "muted small"}, "Each tick is one signed relay.json version, checked at the relay before it is pushed, exactly as relay-page did. The result is changed, unchanged or refused."),
      relayCreds.length && groups.length ? matrix(relayCreds.map((c) => c.name), "Credential", (name, g) => g.relay_credentials.includes(name),
        (name, g, on) => ({kind: "credential-group", credential: name, group: g.name, on})) : h("p", {class: "muted"}, "No relay credentials."),
      h("h2", {}, "People by group"),
      (data.people || []).filter((p) => !p.invited).length && groups.length ? matrix((data.people || []).filter((p) => !p.invited).map((p) => p.login), "Person",
        (login, g) => g.members.includes(login), (login, g, on) => ({kind: "person-group", login, group: g.name, on})) : h("p", {class: "muted"}, "No people."),
      canTick ? null : h("p", {class: "muted small"}, "Ticks need an administrator's computer, a reachable relay and no running job."),
      later(S.explain.later.groups));
  }

  // ------------------------------------------------------------ My computer

  function renderComputer() {
    const data = inv();
    const computer = data.computer || {};
    const unfinished = computer.unfinished || [];
    const pkg = computer.recovery_package || {};
    const proof = computer.proof || {};
    const perPerson = (data.credentials || []).filter((c) => c.home === "relay" && c.kind === "per-person-signin");
    fill($("screen-computer"),
      h("h1", {}, "My computer and store health"),
      h("h2", {}, "Launch proof"),
      h("p", {class: proof.passed ? "good" : "muted"}, proof.passed ? "Passed: the interpreter, the skill, the stores' folders and the tools are writable only by you and the system." : "Not reported."),
      h("h2", {}, "Unfinished writes"),
      unfinished.length ? h("table", {}, h("tr", {}, ["Id", "Home", "Entry", "Time", ""].map((t) => h("th", {}, t))),
        unfinished.map((u) => h("tr", {}, h("td", {class: "small"}, u.id), h("td", {}, HOMES[u.home]), h("td", {}, u.entry || ""), h("td", {}, when(u.time)),
          h("td", {}, u.home === "team" ? [action("unfinished-team-apply", {apply: u.id}, "Apply"), action("unfinished-team-discard", {discard: u.id}, "Discard", {danger: true})]
            : [action("unfinished-apply", {apply: u.id}, "Apply"), action("unfinished-discard", {discard: u.id}, "Discard", {danger: true})]))))
        : h("p", {class: "muted"}, "None."),
      h("h2", {}, "Recovery package"),
      h("p", {}, pkg.code ? codeText(pkg.code) : "Age: " + (pkg.age_days === null || pkg.age_days === undefined ? "unknown" : pkg.age_days + " days") + (pkg.folder ? ". Folder: " + pkg.folder : "")),
      h("div", {class: "actions"}, action("recovery-package", {}, "Write a fresh personal package"), action("recovery-package-team", {}, "Write a fresh team package")),
      h("h2", {}, "Grant exposures"),
      (computer.grant_exposures || []).length ? h("ul", {}, computer.grant_exposures.map((g) => h("li", {}, g))) : h("p", {class: "muted"}, "None found."),
      h("div", {class: "actions"}, action("grant-scan", {}, "Scan personal"), action("grant-scan-team", {}, "Scan team")),
      h("h2", {}, "My computers"),
      h("div", {class: "actions"}, action("add-computer", {}, "Enrol another of my computers")),
      h("h2", {}, "My own sign-ins at the relay"),
      perPerson.length ? h("table", {}, perPerson.map((c) => h("tr", {}, h("td", {}, c.name), h("td", {}, action("relay-signin", {credential: c.name}, "Connect my account"),
        action("relay-signout", {credential: c.name}, "Disconnect"))))) : h("p", {class: "muted"}, "No per-person sign-ins at the relay."),
      h("h2", {}, "Shared logins"),
      h("div", {class: "actions"}, action("share-accept-list", {}, "List logins shared with me"), action("share-accept", {}, "Take a shared login")),
      h("h2", {}, "Store status"),
      Object.keys(HOMES).map(homeState));
  }

  // ------------------------------------------------------------ Activity

  function renderActivity() {
    const jobs = (S.data && S.data.jobs) || [];
    const list = S.job && !jobs.some((j) => j.id === S.job.id) ? [S.job, ...jobs] : jobs.map((j) => (S.job && j.id === S.job.id ? S.job : j));
    fill($("screen-activity"),
      h("h1", {}, "Activity"),
      h("p", {class: "muted"}, S.explain.later.activity),
      list.length ? h("table", {}, h("tr", {}, ["Started", "Action", "State", "What happened"].map((t) => h("th", {}, t))),
        list.map((j) => h("tr", {}, h("td", {}, when(j.started)), h("td", {}, (form(j.command) || {title: j.command}).title),
          h("td", {}, pill(j.state)), h("td", {class: "small"}, j.codes.map((c) => c.code + (c.exit_code !== undefined ? " " + c.exit_code : "") + (c.reason ? " (" + c.reason + ")" : "")).join(", ")))))
        : h("p", {class: "muted"}, "No jobs yet in this session."),
      h("h2", {}, "The relay's log"),
      h("div", {class: "actions"}, action("relay-log", {}, "Show the relay log in the terminal") || h("p", {class: "muted"}, "Administrators only.")),
      later(S.explain.later.publication));
  }

  // ------------------------------------------------------------ Help

  function renderHelp() {
    fill($("screen-help"),
      h("h1", {}, "How it works"),
      model(),
      h("h2", {}, "Stages"),
      h("div", {class: "cards"}, S.explain.stages.map((s) => h("div", {class: "card"}, h("div", {class: "title"}, s.stage), h("p", {}, s.text)))),
      h("h2", {}, "Not offered in Stage 1"),
      h("p", {class: "muted"}, "These run only on the command line. Copy the line into PowerShell; replace the capitals."),
      S.data.not_offered.map((item) => h("div", {class: "card"}, h("strong", {}, item.command), h("p", {}, item.why + ". Comes with " + item.comes_with + "."), commandLine(item.command_line))),
      h("h2", {}, "Command line only"),
      S.data.command_line_only.map((item) => h("div", {class: "card"}, h("strong", {}, item.command), h("p", {}, item.why + "."), commandLine(item.command_line))),
      h("h2", {}, "Every action on this page as a command"),
      h("p", {class: "muted"}, "Each form runs exactly this command, with the same checks and prompts."),
      Object.values(S.data.forms).map((f) => h("div", {}, h("span", {class: "small"}, f.title), commandLine(f.command_line))));
  }

  // ------------------------------------------------------------ start

  for (const button of document.querySelectorAll("#nav button")) button.addEventListener("click", () => show(button.dataset.screen));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !$("dialog").hidden) closeDialog(); });

  (async function start() {
    try {
      const response = await fetch("/static/explain.json", {cache: "no-store", credentials: "omit"});
      S.explain = await response.json();
    } catch (error) {
      setStatus("The page's own texts could not be read.", "bad");
      return;
    }
    show("overview");
    await load();
  })();
})();
