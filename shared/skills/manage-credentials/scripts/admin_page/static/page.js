// The credential admin page (design credential-admin-page.md 1.2, Stage 1; Stage 2 screens of
// credential-admin-stage-2.md, packet 2D: Templates, Requests, Migration, sharing in Credential detail,
// Add step 4 and the conditional relay mutations, each an action of /api/act; Stage 3's Move screen,
// credential-admin-stage-3.md packet 3D, in moves.js, and the private choice in Add step 2). Everything shown comes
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
    wizard: null, after: null, comparison: null, accepted: {}, gate: null, announce: "", announceAt: "",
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

  // FORM_LINE: start. The form dialog's parts that touch no page, so tests/test_admin_page_form_dialog.py runs this
  // block under Node: the line Run will run, filled in as it is typed, and the templates a form offers.
  const FORM_LINE = (function () {
    const NEW_TEMPLATE = "NEW_TEMPLATE";  // stands in the line for a template Run creates first
    // A token as the server's line quotes it (launch.plain_pattern): as it is when plain, else in ' with ' doubled.
    const quote = (token, plain) => (new RegExp("^(?:" + plain + ")$").test(token) ? token : "'" + token.replace(/'/g, "''") + "'");
    function lastToken(line, token) {  // the last " token" followed by a space or the end, or -1
      for (let at = line.lastIndexOf(" " + token); at >= 0; at = at > 0 ? line.lastIndexOf(" " + token, at - 1) : -1) {
        const end = at + 1 + token.length;
        if (end === line.length || line[end] === " ") return at;
      }
      return -1;
    }
    // Each field's placeholder (NAME or --flag NAME) becomes its values, a list's flag once per value; an empty
    // optional field and an unticked switch leave the line, as Run leaves them out; an empty required one stays.
    function fill(line, fields, values, plain) {
      let out = line;
      for (const field of fields) {
        if (field.rule === "record") continue;
        const value = values[field.name];
        const token = field.rule === "flag" ? field.flag : (field.flag ? field.flag + " " : "") + field.name.toUpperCase();
        const at = lastToken(out, token);
        if (at < 0) continue;
        const given = Array.isArray(value) ? value : value === undefined || value === "" || value === false ? [] : [value];
        let words;
        if (field.rule === "flag") words = value === true ? token : "";
        else if (!given.length) words = field.required ? token : "";
        else words = given.map((v) => (field.flag ? field.flag + " " : "") + quote(String(v), plain)).join(" ");
        out = out.slice(0, at) + (words ? " " + words : "") + out.slice(at + 1 + token.length);
      }
      return out;
    }
    // The live templates only, by name (SMART-RULE-0027); a retired or unknown one is never offered.
    function templateChoices(templates) {
      return (Array.isArray(templates) ? templates : []).filter((t) => t && t.retired === false && typeof t.id === "string")
        .map((t) => ({value: t.id, label: typeof t.name === "string" ? t.name : t.id}))
        .sort((a, b) => a.label.localeCompare(b.label, undefined, {sensitivity: "base"}) || (a.value < b.value ? -1 : 1));
    }
    // The template Run just created: the one live template of that name not offered before, else null.
    function createdId(before, templates, name) {
      const found = templateChoices(templates).filter((o) => o.label === name && !before.includes(o.value));
      return found.length === 1 ? found[0].value : null;
    }
    return {NEW_TEMPLATE, createdId, fill, quote, templateChoices};
  })();
  // FORM_LINE: end

  // Every request but a job poll shows the page as busy: a spinner by the status, a moving bar under the
  // header, and the buttons in the screens paused, so a step that takes a while is seen to be working.
  let busy = 0;
  function working(delta) { busy = Math.max(0, busy + delta); document.body.classList.toggle("busy", busy > 0); }

  async function api(method, path, body) {
    const quiet = path.startsWith("/api/jobs/");
    if (!quiet) working(1);
    try { return await request(method, path, body); } finally { if (!quiet) working(-1); }
  }

  async function request(method, path, body) {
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
    clearInterval(S.publicationTimer);
    clearTimeout(S.jobTimer);
    setStatus("This page's session has ended. Run the command again for a new page.", "bad");
  }

  function setStatus(text, kind) {
    const node = $("status");
    node.textContent = text;
    node.className = "status " + (kind || "");
  }

  // text is the line, or a function giving the line as it is when Copy is pressed (a form's live line).
  function copyButton(text) {
    return h("button", {class: "act", type: "button", onclick: async (event) => {
      try { await navigator.clipboard.writeText(typeof text === "function" ? text() : text); event.target.textContent = "Copied"; }
      catch (error) { event.target.textContent = "Select and copy"; }
    }}, "Copy");
  }

  function commandLine(line) {
    return h("div", {class: "cmd"}, h("code", {text: line}), copyButton(line));
  }

  function later(text, label) { return h("div", {class: "later"}, h("strong", {}, label || "Comes later: "), text); }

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
    setStatus("Read at " + new Date().toLocaleTimeString() + publication());
    // Once the migration is served, and under templates, Migration and Groups have nothing left to do.
    const m = inv().migration;
    for (const [screen, gone] of [["migration", !!(m && m.state === "served")], ["groups", schema2()]]) {
      const item = document.querySelector('#nav button[data-screen="' + screen + '"]');
      if (item) item.hidden = gone && S.screen !== screen;
    }
    const running = (S.data.jobs || []).find((job) => ACTIVE.includes(job.state));
    if (running && !S.job) { S.job = running; pollJob(); }
    render();
  }

  // ------------------------------------------------------------ navigation

  function show(screen) {
    if (screen === "add") screen = "credentials";  // Add a credential sits at the top of Credentials
    S.screen = screen;
    for (const button of document.querySelectorAll("#nav button")) button.classList.toggle("on", button.dataset.screen === screen);
    for (const section of document.querySelectorAll(".screen")) {
      section.hidden = section.id !== "screen-" + screen && !(screen === "credentials" && section.id === "screen-add");
    }
    clearInterval(S.peopleTimer);
    S.peopleTimer = null;
    if (screen === "activity") S.history = null;  // the history is read each time the screen opens (1.2.0)
    if (screen === "people") S.peopleTimer = setInterval(load, 30000);  // computers waiting, live (1.2)
    render();
    window.scrollTo(0, 0);
  }

  function render() {
    if (!S.data || !S.explain) return;
    const screens = {overview: renderOverview, credentials: () => { renderAdd(); renderCredentials(); }, detail: renderDetail, add: renderAdd,
                     people: renderPeople, groups: renderGroups, computer: renderComputer, activity: renderActivity,
                     help: renderHelp, templates: renderTemplates, requests: renderRequests, migration: renderMigration,
                     moves: renderMoves};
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

  // ------------------------------------------------------------ Stage 2 actions (/api/act)

  const schema2 = () => inv().schema === 2;
  const people = () => (inv().people || []).filter((p) => !p.invited).map((p) => p.login);
  const liveTemplates = () => (inv().templates || []).filter((x) => !x.retired);
  const templateName = (id) => ((inv().templates || []).find((x) => x.id === id) || {name: id}).name;
  const credentialName = (cid) => ((inv().credentials || []).find((c) => c.access && c.access.cid === cid) || {name: cid}).name;

  function canAct(id) {
    const a = (S.data.actions || {})[id];
    if (!a) return false;
    const me = identity();
    if (a.who === "administrator") return me.administrator === true;
    if (a.who === "member") return me.member === true || me.administrator === true;
    return !!me.person;
  }

  // One action applied by the page's process; the result is a registered code, shown in the status line.
  async function act(id, fields) {
    if (S.job && ACTIVE.includes(S.job.state)) { setStatus(codeText("job-running"), "bad"); return null; }
    setStatus("Working...");
    const before = epochs();
    const answer = await api("POST", "/api/act", {action: id, fields: fields || {}});
    if (answer.status !== 200) { setStatus("Refused: " + codeText(answer.data.code || "unregistered"), "bad"); return null; }
    const r = answer.data;
    if (r.result === "started" && r.job) { S.job = r.job; renderJob(); pollJob(); return r; }
    if (!["checked", "compared"].includes(r.result)) await load();
    if (r.result === "changed") noteChange(before);
    // A person-wide suspension names every part it did (parts), also when a later part failed.
    const parts = Array.isArray(r.parts) && r.parts.length ? " Done: " + r.parts.map(codeText).join(" ") : "";
    if (r.result === "refused") { setStatus("Refused: " + codeText(r.code || "refused") + parts, "bad"); return null; }
    setStatus(codeText(r.result) + parts + publication(), ["changed", "requested", "checked", "compared"].includes(r.result) ? "good" : "");
    return r;
  }

  // ------------------------------------------------------------ publication of the latest change (1.2.0)
  // After a change, every read of the state says where it stands until the relay serves it: not yet on
  // GitHub, on GitHub and not served yet, or served. When the page cannot tell (the relay not reachable or
  // refusing, a clone that cannot say), it says unknown, never served. The state is read again every 30
  // seconds until then, at most ten times.

  function epochs() {
    const data = inv();
    const team = ((data.homes || {}).team || {}).epoch;
    const relay = (data.relay || {}).document_epoch;
    return {team: typeof team === "number" ? team : null, relay: typeof relay === "number" ? relay : null};
  }

  function noteChange(before) {
    const after = epochs();
    const changed = {};
    for (const repo of ["relay", "team"]) if (after[repo] !== null && after[repo] !== before[repo]) changed[repo] = after[repo];
    S.publication = Object.keys(changed).length ? changed : null;
    S.publicationReads = 0;
    clearInterval(S.publicationTimer);
    S.publicationTimer = S.publication ? setInterval(load, 30000) : null;
  }

  // The least advanced of the changed homes decides (a fixed order, the steps a change goes through).
  const PUBLICATION = ["not_on_github", "github_unknown", "served_unknown", "not_served", "served"];
  function publication() {
    const p = S.publication;
    if (!p || !S.explain) return "";
    const data = inv();
    const relay = data.relay || {};
    const reachable = relay.state === "reachable" && !relay.code;
    const steps = Object.keys(p).map((repo) => {
      const onGithub = ((data.homes || {})[repo] || {}).on_github;
      if (onGithub === false) return 0;
      if (onGithub !== true) return 1;
      const held = repo === "team" ? relay.served_policy_epoch : relay.relay_epoch;
      if (!reachable || typeof held !== "number") return 2;
      return held >= p[repo] ? 4 : 3;
    });
    const step = Math.min(...steps);
    S.publicationReads = (S.publicationReads || 0) + 1;
    if (step === 4 || S.publicationReads > 10) {
      S.publication = null;
      clearInterval(S.publicationTimer);
      S.publicationTimer = null;
    }
    return " " + S.explain.history.status[PUBLICATION[step]];
  }

  function actButton(id, label, fields, opts) {
    if (!canAct(id)) return null;
    const o = opts || {};
    return h("button", {class: "act" + (o.danger ? " danger" : "") + (o.primary ? " primary" : ""), type: "button", disabled: o.disabled,
      onclick: () => (o.confirm ? confirmBox(o.confirm.title || label, o.confirm.lines || [], label, () => act(id, fields), o.confirm.typed) : act(id, fields))}, label);
  }

  // A confirmation in the dialog: the lines say what will change; typed, when given, must be typed exactly.
  function confirmBox(title, lines, label, onConfirm, typed) {
    const box = h("div", {class: "box"}, h("h2", {}, title), lines);
    const input = typed ? h("input", {type: "text", autocomplete: "off", spellcheck: "false"}) : null;
    if (typed) box.append(h("label", {}, "Type " + typed + " to confirm"), input);
    const go = h("button", {class: "act primary", type: "button", onclick: async () => {
      if (typed && input.value !== typed) return;
      closeDialog();
      await onConfirm();
    }}, label);
    box.appendChild(h("div", {class: "actions"}, go, h("button", {class: "act", type: "button", onclick: closeDialog}, "Close")));
    fill($("dialog"), box).hidden = false;
    if (input) input.focus();
  }

  function pickBox(title, options, chosen, label, onPick, note) {
    const ticks = options.map((o) => ({o, box: h("input", {type: "checkbox", checked: chosen.includes(o.value)})}));
    const box = h("div", {class: "box"}, h("h2", {}, title), note ? h("p", {class: "note"}, note) : null,
      ticks.map(({o, box: b}) => h("label", {}, b, " " + o.label)));
    box.appendChild(h("div", {class: "actions"},
      h("button", {class: "act primary", type: "button", onclick: async () => { const picked = ticks.filter((x) => x.box.checked).map((x) => x.o.value); closeDialog(); await onPick(picked); }}, label),
      h("button", {class: "act", type: "button", onclick: closeDialog}, "Close")));
    fill($("dialog"), box).hidden = false;
  }

  function askBox(title, fieldLabel, label, onText, note) {
    const input = h("input", {type: "text", autocomplete: "off", spellcheck: "false"});
    const box = h("div", {class: "box"}, h("h2", {}, title), note ? h("p", {class: "note"}, note) : null, h("label", {}, fieldLabel), input,
      h("div", {class: "actions"}, h("button", {class: "act primary", type: "button", onclick: async () => { const text = input.value.trim(); if (!text) return; closeDialog(); await onText(text); }}, label),
        h("button", {class: "act", type: "button", onclick: closeDialog}, "Close")));
    fill($("dialog"), box).hidden = false;
    input.focus();
  }

  function select(options, placeholder) {
    return h("select", {}, h("option", {value: ""}, placeholder), options.map((o) => h("option", {value: o.value}, o.label)));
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
    if (field.name === "login") return "GitHub user" + (field.flag ? " (" + field.flag + ")" : "");
    return field.name.replace(/_/g, " ") + (field.flag ? " (" + field.flag + ")" : "");
  }

  // Under templates a person's first --group values are template ids (secret_store/team.py _check_groups).
  const TEMPLATE_FORMS = ["invite", "team-admit"];

  // The Template field: a tick per live template, by name, then New template… with a name box. Several may be
  // ticked; the ids are sent, and NEW_TEMPLATE stands for the one Run creates first.
  function templateField(given) {
    const chosen = Array.isArray(given) ? given : given ? [given] : [];
    const ticks = FORM_LINE.templateChoices(inv().templates).map((o) => ({o, box: h("input", {type: "checkbox", checked: chosen.includes(o.value)})}));
    const fresh = h("input", {type: "checkbox"});
    const name = h("input", {type: "text", autocomplete: "off", spellcheck: "false", hidden: true, "aria-label": "Name of the new template"});
    fresh.addEventListener("change", () => { name.hidden = !fresh.checked; if (fresh.checked) name.focus(); });
    const node = h("div", {}, ticks.map(({o, box}) => h("label", {}, box, " " + o.label)), h("label", {}, fresh, " New template…"), name);
    const picked = () => ticks.filter((x) => x.box.checked).map((x) => x.o.value);
    return {node, read: () => (fresh.checked ? [...picked(), FORM_LINE.NEW_TEMPLATE] : picked()), newName: () => name.value.trim()};
  }

  function openForm(id, prefill, extra) {
    const f = form(id);
    const inputs = {};
    const box = h("div", {class: "box"});
    const message = h("p", {class: "bad"});
    const line = h("code", {text: f.command_line});
    box.appendChild(h("h2", {}, f.title));
    box.appendChild(h("p", {class: "muted small"}, "Runs today's command, with the same checks as on the command line:"));
    box.appendChild(h("div", {class: "cmd"}, line, copyButton(() => line.textContent)));
    if (f.hooks.includes("ask")) box.appendChild(h("p", {class: "note"}, "The values are typed into a masked window this computer opens. Nothing typed there reaches this page."));
    if (f.hooks.includes("display")) box.appendChild(h("p", {class: "note"}, "Words are shown in a window on this computer; compare them with the other computer, then answer here."));
    for (const field of f.fields) {
      let input;
      const given = prefill[field.name];
      if (field.name === "group" && TEMPLATE_FORMS.includes(id) && schema2()) {
        const picker = templateField(given);
        box.append(h("label", {}, "Template" + (field.flag ? " (" + field.flag + ")" : "")), picker.node);
        inputs[field.name] = {field, read: picker.read, newName: picker.newName, made: null};
        continue;
      }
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
      inputs[field.name] = {field, read: () => {
        if (field.rule === "flag") return input.checked ? true : undefined;
        const text = input.value.trim();
        if (!text) return undefined;
        return field.list ? text.split(/[\s,]+/).filter(Boolean) : text;
      }};
    }
    // The values as Run sends them; the line shows them as they are typed, so it is always what Run runs.
    const values = () => {
      const out = {};
      for (const [name, entry] of Object.entries(inputs)) {
        const value = entry.read();
        if (value !== undefined && !(Array.isArray(value) && !value.length)) out[name] = value;
      }
      return out;
    };
    const refresh = () => { line.textContent = FORM_LINE.fill(f.command_line, f.fields, values(), f.plain); };
    box.addEventListener("input", refresh);
    box.addEventListener("change", refresh);
    refresh();
    if (f.one_of.length) box.appendChild(h("p", {class: "help"}, "Give at least one of: " + f.one_of.join(", ").replace(/_/g, " ") + "."));
    if (extra.note) box.appendChild(h("p", {class: "note"}, extra.note));
    const run = h("button", {class: "act primary", type: "button"}, "Run");
    const cancel = h("button", {class: "act", type: "button", onclick: closeDialog}, "Close");
    box.appendChild(message);
    box.appendChild(h("div", {class: "actions"}, run, cancel));
    run.addEventListener("click", async () => {
      const fields = values();
      run.disabled = true;
      message.textContent = "";
      for (const [name, entry] of Object.entries(inputs)) {
        if (!entry.newName || !(fields[name] || []).includes(FORM_LINE.NEW_TEMPLATE)) continue;
        const made = await newTemplate(entry);
        if (made.problem) { message.textContent = made.problem; run.disabled = false; return; }
        fields[name] = fields[name].map((v) => (v === FORM_LINE.NEW_TEMPLATE ? made.id : v));
      }
      const started = await startJob(id, fields, extra.after);
      run.disabled = false;
      if (started.ok) closeDialog();
      else message.textContent = codeText(started.code);
    });
    fill($("dialog"), box).hidden = false;
    const first = box.querySelector("input:not([readonly]), textarea");
    if (first) first.focus();
  }

  // New template… on Run: create it through template-create, read the inventory again and take its id. A
  // refusal is shown and the form does not run; a template made by an earlier Run of this dialog is reused.
  async function newTemplate(entry) {
    const name = entry.newName();
    if (!name) return {problem: "Name the new template, or untick New template…"};
    if (entry.made && entry.made.name === name) return {id: entry.made.id};
    const before = FORM_LINE.templateChoices(inv().templates).map((o) => o.value);
    if (!(await act("template-create", {name}))) return {problem: $("status").textContent};
    let id = FORM_LINE.createdId(before, inv().templates, name);
    if (!id) { await load(); id = FORM_LINE.createdId(before, inv().templates, name); }
    if (!id) return {problem: "The template " + name + " was created, but the page cannot tell which it is; choose it from the list."};
    entry.made = {name, id};
    return {id};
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
    if (event.kind === "install-update") {  // Stage 4: the Install update job's result, a registered code
      return h("p", {class: p.result === "update-installed" ? "good" : "note"}, codeText(p.result) + (p.version ? " (" + p.version + ")" : ""));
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
    const f = form(job.command) || (S.data.actions || {})[job.command] ||
      {title: job.command === "install-update" ? "Install update" : job.command};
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
      schema2() ? [h("h2", {}, "Requests waiting"), h("p", {}, String((data.requests || []).filter((r) => r.state === "waiting").length) + " ",
        h("button", {class: "act", type: "button", onclick: () => show("requests")}, "Open Requests"))] : null,
      data.migration && data.migration.state === "migration-incomplete" ? h("p", {class: "bad"}, codeText("migration-incomplete") + " ", h("button", {class: "act", type: "button", onclick: () => show("migration")}, "Open Migration")) : null,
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

  // ------------------------------------------------------------ the screens from Credentials to Help (screens.js)

  const {
    credentialTable, renderAdd, renderComputer, renderCredentials, renderDetail,
    renderGroups, renderMigration, renderPeople, renderRequests, renderTemplates
  } = window.AdminPageScreens({
    $, ACTIVE, HOMES, KINDS, S, SEVERITY, act, actButton, action, api, askBox, canAct, closeDialog, codeText,
    commandLine, confirmBox, copyButton, credentialName, fill, form, h, healthPill, homeCard, homeState,
    identity, inv, isAdmin, kindCard, later, liveTemplates, load, model, people, pickBox, pill, relayUsable,
    render, schema2, select, setStatus, show, startJob, templateName, waitForJob, when
  });
  delete window.AdminPageScreens;

  // ------------------------------------------------------------ the Move screen (moves.js, Stage 3)

  const {renderMoves} = window.AdminPageMoves({
    $, HOMES, KINDS, S, act, action, canAct, codeText, confirmBox, fill, h, inv, isAdmin, pill, setStatus
  });
  delete window.AdminPageMoves;

  // ------------------------------------------------------------ Activity and Help (activity.js, 1.2.0)

  const {renderActivity, renderHelp} = window.AdminPageActivity({
    $, HOMES, S, action, api, codeText, commandLine, fill, form, h, model, pill, when
  });
  delete window.AdminPageActivity;

  // ------------------------------------------------------------ start

  for (const button of document.querySelectorAll("#nav button")) button.addEventListener("click", () => show(button.dataset.screen));
  // Read again: the page reads itself only at the start, after an action and on People; a reload of the tab
  // cannot be used, because the page's address works once.
  $("read-again").addEventListener("click", () => load());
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
