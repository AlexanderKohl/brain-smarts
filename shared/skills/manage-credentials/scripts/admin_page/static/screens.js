// The credential admin page's screens from Credentials to Help (the Move screen is moves.js), moved out of page.js so
// that each file stays under the size limit. page.js, loaded after this file, calls AdminPageScreens
// once with the helpers and the state these screens use, takes back the renderers it dispatches to and
// removes the name again. Text is always set with textContent, never as HTML.
"use strict";

window.AdminPageScreens = function (core) {
  const {
    $, ACTIVE, HOMES, KINDS, S, SEVERITY, act, actButton, action, api, askBox, canAct, closeDialog, codeText,
    commandLine, confirmBox, copyButton, credentialName, fill, form, h, healthPill, homeCard, homeState,
    identity, inv, isAdmin, kindCard, later, liveTemplates, load, model, people, pickBox, pill, relayUsable,
    render, schema2, select, setStatus, show, startJob, templateName, waitForJob, when
  } = core;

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
    const g = c.group || (c.home === "team" && schema2() ? "team" : undefined);  // under schema 2, --group selects the team store
    const manages = !c.access || c.access.manages;
    const acts = [];
    const notOffered = [];
    if (c.home === "personal") {
      acts.push(action("put", {entry: c.name}, "Change values"), action("delete", {entry: c.name}, "Delete", {danger: true, note: "The command asks you to type the name to confirm."}),
        action("share", {entry: c.name}, "Share with a member"));
      if (c.kind !== "static") acts.push(action("delete-field", {entry: c.name}, "Delete one sign-in", {danger: true}), action("replace-signin", {entry: c.name}, "End an uncertain sign-in"),
        action("handover-release", {entry: c.name}, "Release to another computer"));
    } else if (c.home === "team") {
      acts.push(manages ? action("put-group-update", {entry: c.name, group: g}, "Change values") : null,
        action("delete-group", {entry: c.name, group: g}, "Delete", {danger: true, note: "The command asks you to type the name to confirm."}));
      if (c.kind !== "static") acts.push(action("delete-group-field", {entry: c.name, group: g}, "Delete one sign-in", {danger: true}),
        action("replace-signin-group", {entry: c.name, group: g}, "End an uncertain sign-in"),
        action("handover-release-group", {entry: c.name, group: g}, "Release to another computer"),
        action("handover-accept", {entry: c.name, group: g}, "Move a released sign-in"),
        action("supersede", {entry: c.name, group: g}, "Move from an unreachable refresher"));
    } else {
      acts.push(action("relay-put", {credential: c.name}, "Type fields straight to the relay"), action("relay-record", {credential: c.name}, "Set the relay record"),
        action("relay-connect", {credential: c.name}, "The relay's own browser sign-in"), action("relay-test", {credential: c.name}, "Test"),
        action("relay-disable-credential", {credential: c.name}, "Switch off at the relay", {danger: true}), action("relay-enable-credential", {credential: c.name}, "Switch on at the relay"),
        action("relay-account", {credential: c.name}, "Set a person's account"), action("relay-account-remove", {credential: c.name, remove: true}, "Remove a person's account"));
      if (c.kind === "per-person-signin") acts.push(action("relay-signin", {credential: c.name}, "Connect my own account"), action("relay-signout", {credential: c.name}, "Disconnect my own account"));
      for (const item of S.data.not_offered) if (item.command !== "relay-move") notOffered.push(h("div", {}, h("strong", {}, item.command), " ", h("span", {class: "muted small"}, item.why + ". Comes with " + item.comes_with + "."), commandLine(item.command_line)));
    }
    const relay = c.relay ? h("div", {class: "grid2"}, Object.entries(c.relay).filter(([k]) => k !== "condition").map(([k, v]) => [h("div", {class: "k"}, k), h("div", {}, String(v))])) : null;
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
      c.access ? sharing(c) : null,
      c.home === "relay" ? relayMutations(c) : null,
      h("h2", {}, "Actions"),
      h("div", {class: "actions"}, acts.filter(Boolean).length ? acts.filter(Boolean) : h("p", {class: "muted"}, "Nothing this computer's identity may run here.")),
      notOffered.length ? [h("h2", {}, "On the command line only"), notOffered] : null,
      h("h2", {}, "Move"), h("p", {class: "muted"}, S.explain.later.move),  // Stage 3: the Move screen, this credential chosen
      h("div", {class: "actions"}, h("button", {class: "act", type: "button", onclick: () => { S.move = {key: c.home + "/" + (c.group || "") + "/" + c.name, target: "", field: ""}; show("moves"); }}, "Move to another home")));
  }

  // Sharing of one credential (R1, R5): an administrator's change is applied at once; an owner's or
  // co-manager's is written as a request. "Remove one source" and "Remove all access" are two actions.
  function sharing(c) {
    const a = c.access;
    const admin = isAdmin();
    const can = a.manages && !a.suspended.includes(identity().person);
    const base = {home: c.home, cid: a.cid};
    if (c.home === "relay") base.credential = c.name;
    const note = admin ? null : h("p", {class: "note"}, S.explain.stage2.request_note);
    const lines = (field, items, render) => items.length ? items.map(render) : [h("span", {class: "muted"}, "none")];
    const delegation = (tid) => {
      const t = (inv().templates || []).find((x) => x.id === tid) || {people: []};
      return [h("p", {class: "note"}, S.explain.stage2.delegation), h("p", {}, "It gives the credential now to: " + (t.people.join(", ") || "nobody") + ".")];
    };
    const person = (login) => h("div", {}, pill(login), can ? actButton("unshare", "Remove this share", {...base, person: login}, {confirm: {lines: [h("p", {}, S.explain.stage2.remove_one)]}}) : null,
      admin ? actButton("remove-access", "Remove all access", {...base, person: login}, {danger: true, confirm: {lines: [h("p", {}, S.explain.stage2.remove_all)]}}) : null);
    const template = (tid) => h("div", {}, pill(templateName(tid)), can ? actButton("unshare", "Take the template off", {...base, template: tid}, {confirm: {lines: [h("p", {}, S.explain.stage2.remove_one)]}}) : null);
    const manager = (login) => h("div", {}, pill(login), can ? actButton("co-manager-remove", "Remove as co-manager", {...base, person: login}) : null);
    const suspended = (login) => h("div", {}, pill(login, "ended"), admin ? actButton("unsuspend", "Clear the suspension", {home: c.home, cid: a.cid, person: login, ...(c.home === "relay" ? {credential: c.name} : {})}) : null);
    const others = people().filter((p) => p !== a.owner);
    const controls = [];
    if (can) {
      const who = select(others.filter((p) => !a.people.includes(p)).map((p) => ({value: p, label: p})), "Choose a person");
      controls.push(h("div", {}, who, h("button", {class: "act", type: "button", onclick: () => who.value && act("share", {...base, person: who.value})}, "Share with the person")));
      const tpl = select(liveTemplates().filter((x) => !a.templates.includes(x.id)).map((x) => ({value: x.id, label: x.name + " (" + (x.people.join(", ") || "nobody") + ")"})), "Choose a template");
      controls.push(h("div", {}, tpl, h("button", {class: "act", type: "button", onclick: () => tpl.value && confirmBox("Share through " + templateName(tpl.value), delegation(tpl.value), "Share", () => act("share", {...base, template: tpl.value}))}, "Share through the template")));
      const co = select(others.filter((p) => !a.co_managers.includes(p)).map((p) => ({value: p, label: p})), "Choose a person");
      controls.push(h("div", {}, co, h("button", {class: "act", type: "button", onclick: () => co.value && act("co-manager-add", {...base, person: co.value})}, "Add as co-manager")));
      const to = select(others.map((p) => ({value: p, label: p})), "Choose the new owner");
      controls.push(h("div", {}, to, h("button", {class: "act", type: "button", onclick: () => to.value && confirmBox("Transfer " + c.name, [h("p", {}, to.value + " becomes the owner and " + (a.owner || "the owner") + " a co-manager." + (admin ? "" : " The new owner accepts the transfer before an administrator approves it."))], "Transfer", () => act("transfer", {...base, to: to.value}))}, "Transfer ownership")));
      if (!admin && c.home === "team") controls.push(actButton("delete-request", "Ask for deletion", {cid: a.cid}, {danger: true, confirm: {lines: [h("p", {}, "An administrator sees every object and index that would be retired, and approves or declines.")], typed: c.name}}));
      if (!admin && c.home === "relay" && c.kind === "per-person-signin") controls.push(h("button", {class: "act", type: "button", onclick: () => askBox("Bind a person's own account", "PERSON ACCOUNT, for example carol carol@example.com", "Ask", (text) => { const [p, acc] = text.split(/\s+/); return act("account", {cid: a.cid, credential: c.name, person: p, account: acc}); })}, "Ask to bind an account"));
    }
    if (admin) {
      const sus = select(people().filter((p) => !a.suspended.includes(p)).map((p) => ({value: p, label: p})), "Choose a person");
      controls.push(h("div", {}, sus, h("button", {class: "act danger", type: "button", onclick: () => sus.value && act("suspend", {home: c.home, cid: a.cid, person: sus.value, ...(c.home === "relay" ? {credential: c.name} : {})})}, "Suspend on this credential")));
    }
    return [h("h2", {}, "Sharing"),
      h("div", {class: "grid2"},
        h("div", {class: "k"}, "Owner"), h("div", {}, a.owner ? pill(a.owner) : "none"),
        h("div", {class: "k"}, "Co-managers"), h("div", {}, lines("co_managers", a.co_managers, manager)),
        h("div", {class: "k"}, "Direct people"), h("div", {}, lines("people", a.people, person)),
        h("div", {class: "k"}, "Templates"), h("div", {}, lines("templates", a.templates, template)),
        h("div", {class: "k"}, "Suspended"), h("div", {}, lines("suspended", a.suspended, suspended)),
        h("div", {class: "k"}, c.home === "relay" ? "Callers" : "Readers"), h("div", {}, c.users.people.map((x) => pill(x)), h("span", {class: "muted small"}, " (administrators included)"))),
      note, controls.length ? h("div", {class: "actions"}, controls.filter(Boolean)) : null];
  }

  // relay-serve, relay-delete and relay-revoke-grant (R5, R7): each sends back the condition relay-status
  // gave this page, which the relay checks inside its operation lock before contacting any provider.
  function relayMutations(c) {
    const cond = c.relay && c.relay.condition;
    if (!cond) return [h("h2", {}, "At the relay"), h("p", {class: "muted"}, "relay-status reports no row for it, so nothing conditional can be sent. Read the page again once the relay is reachable.")];
    const manages = !c.access || c.access.manages || isAdmin();
    const base = {credential: c.name, cid: cond.cid, incarnation: cond.incarnation, revision: cond.revision};
    const shown = h("p", {class: "small muted"}, "As read: credential id " + cond.cid + ", incarnation " + cond.incarnation + ", revision " + cond.revision + ".");
    const grants = cond.grants.map((g) => g.person + " (incarnation " + g.incarnation + ", revision " + g.revision + ")");
    const acts = [];
    if (manages) {
      acts.push(actButton("relay-serve", "Serve at the relay", base, {confirm: {lines: [shown]}}));
      acts.push(actButton("relay-delete", "Delete at the relay", {...base, grants: cond.grants.map((g) => g.person + ":" + g.incarnation + ":" + g.revision)}, {danger: true,
        confirm: {lines: [shown, h("p", {}, "It also deletes every person's own sign-in under it: " + (grants.join(", ") || "none") + ". If any of these changed meanwhile, the relay refuses.")], typed: c.name}}));
    }
    for (const g of cond.grants) acts.push(actButton("relay-revoke-grant", "Revoke " + g.person + "'s own sign-in", {...base, person: g.person}, {danger: true, confirm: {lines: [shown, h("p", {}, g.person + "'s grant: incarnation " + g.incarnation + ", revision " + g.revision + ".")]}}));
    return [h("h2", {}, "At the relay"), shown, h("p", {}, "Own sign-ins: " + (grants.join(", ") || "none")), h("div", {class: "actions"}, acts.filter(Boolean))];
  }

  // ------------------------------------------------------------ Add a credential (guided)

  function renderAdd() {
    const w = S.wizard || (S.wizard = {step: 1, kind: null, home: null, private: false, group: "", name: "", fields: "", record: "", groups: [], people: [], templates: []});
    if (schema2()) w.group = "team";  // under schema 2 the label only selects the team store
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
      const groups = schema2() ? ["team"] : isAdmin() ? (inv().groups || []).map((g) => g.name) : identity().groups || [];
      const groupSelect = h("select", {onchange: (event) => { w.group = event.target.value; }}, h("option", {value: ""}, "Choose a group"),
        groups.map((g) => h("option", {value: g, selected: w.group === g}, g)));
      body.push(h("p", {}, "Where does it live?"),
        h("div", {class: "cards"}, S.explain.homes.map((x) => {
          const can = kind.homes.includes(x.id) && (x.id !== "relay" || (isAdmin() && relayUsable())) && (x.id !== "team" || groups.length > 0);
          const why = !kind.homes.includes(x.id) ? kind.greyed : x.id === "relay" && !isAdmin() ? "Only an administrator adds to the relay." :
            x.id === "relay" && !relayUsable() ? "The relay is not reachable now." : x.id === "team" && !groups.length ? (schema2() ? "This computer is not enrolled in the team store." : "You are in no team group.") : null;
          return homeCard(x, {class: can ? " pick" + (w.home === x.id ? " chosen" : "") : " greyed",
            onclick: can ? () => { w.home = x.id; w.private = false; renderAdd(); } : null, extra: why ? h("p", {class: "small warn"}, why) : null});
        })));
      if (w.kind !== "per-person-signin") body.push(...privateChoice(w, kind));
      if (w.home === "team" && !schema2()) body.push(h("label", {}, "Group: ", groupSelect));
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
      if (w.private) body.push(h("p", {}, S.explain.stage3.private_rules));
      else if (schema2() && w.home !== "personal") body.push(...whoMayUse(w));
      else if (w.home === "team") body.push(h("p", {}, "The members of group " + w.group + " (and the administrators, who can read every team-vault entry)."));
      if (w.home === "relay" && !schema2()) {
        body.push(h("p", {}, "Tick the groups whose people get calls with it:"));
        for (const g of inv().groups || []) {
          const box = h("input", {type: "checkbox", checked: w.groups.includes(g.name), onchange: (event) => {
            w.groups = event.target.checked ? [...w.groups, g.name] : w.groups.filter((x) => x !== g.name); }});
          body.push(h("label", {}, box, " " + g.name + " (" + g.members.join(", ") + ")"));
        }
        if (w.kind === "per-person-signin") body.push(h("p", {class: "note"}, "Each person then connects their own account on My computer (relay-signin), after reading what the relay operator could see."));
      }
      const plan = addPlan(w);
      body.push(h("h3", {}, "What will run, one job after another"), plan.length ? h("ol", {}, plan.map((step) => h("li", {}, step.label))) : h("p", {class: "muted"}, "Nothing this computer may run for it."));
      const message = h("p", {class: "bad"});
      body.push(message, nav(true, plan.length ? async () => {
        for (const step of plan) {
          if (step.act) {
            const r = await act(step.act.id, step.act.fields);
            if (!r) { message.textContent = step.label + ": refused; see the status line."; return; }
            if (r.result === "started") {
              const job = await waitForJob();
              if (job.state !== "done" || job.exit_code !== 0) { message.textContent = step.label + ": did not finish; see the job."; return; }
            }
            continue;
          }
          if (step.share) {
            await load();
            const made = (inv().credentials || []).find((c) => c.name === w.name && c.home === w.home && c.access);
            if (!made) { message.textContent = step.label + ": " + w.name + " is not in the inventory yet."; return; }
            const r = await act("share", {home: w.home, cid: made.access.cid, ...(w.home === "relay" ? {credential: w.name} : {}), ...step.share});
            if (!r) { message.textContent = step.label + ": refused; see the status line."; return; }
            continue;
          }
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
        S.addDone = schema2() && w.home === "team" && !isAdmin() ? "Done: the request to register " + w.name + " is written. An administrator approves it on the Requests screen; you then own it."
          : "Done: " + w.name + " was added. Find it under Credentials.";
        load();
      } : null, "Run"));
    }
    const done = S.addDone ? h("p", {class: "good"}, S.addDone) : null;
    if (w.step !== 1) S.addDone = null;
    fill(section, h("h1", {}, "Add a credential"), done, steps, body, later(S.explain.later.roles));
  }

  // Add step 4 under schema 2: who may use it, as people and templates (R1); an administrator owns what
  // they add and shares it at once, a member asks to register a static credential (R4, G6).
  function whoMayUse(w) {
    const out = [];
    if (w.home === "team" && !isAdmin()) {
      if (w.kind !== "static") return [h("p", {class: "note"}, S.explain.stage2.signin_by_admin)];
      return [h("p", {}, "You will own it once an administrator approves your request; you can then share it from its detail."),
        h("p", {class: "note"}, S.explain.stage2.request_note)];
    }
    out.push(h("p", {}, "You will own it. Administrators can always read it. Share it now with:"));
    for (const login of people().filter((p) => p !== identity().person)) {
      out.push(h("label", {}, h("input", {type: "checkbox", checked: w.people.includes(login), onchange: (event) => {
        w.people = event.target.checked ? [...w.people, login] : w.people.filter((x) => x !== login); }}), " " + login));
    }
    if (liveTemplates().length) out.push(h("p", {}, "Through templates:"), h("p", {class: "note"}, S.explain.stage2.delegation));
    for (const x of liveTemplates()) {
      out.push(h("label", {}, h("input", {type: "checkbox", checked: w.templates.includes(x.id), onchange: (event) => {
        w.templates = event.target.checked ? [...w.templates, x.id] : w.templates.filter((y) => y !== x.id); }}), " " + x.name + " (" + (x.people.join(", ") || "nobody") + ")"));
    }
    if (w.home === "relay" && w.kind === "per-person-signin") out.push(h("p", {class: "note"}, "Each person then connects their own account on My computer (relay-signin), after reading what the relay operator could see."));
    return out;
  }

  // Add step 2 (P): only for you, in the personal vault (the default) or as a private credential at the
  // relay, with the trade-off beside the choice. A private record is made by an administrator here.
  function privateChoice(w, kind) {
    const st = inv().stage3 || {};
    const can = isAdmin() && relayUsable() && !st.gate && schema2();
    const why = !isAdmin() ? "Only an administrator adds to the relay." : !relayUsable() ? "The relay is not reachable now."
      : st.gate ? S.explain.codes[st.gate] || st.gate : !schema2() ? "A private credential needs the team on templates (Migration screen)." : null;
    const vault = kind.homes.includes("personal");
    return [h("h3", {}, "Only for you?"), h("div", {class: "cards"},
      homeCard({icon: "1", title: "Personal vault (the default)", line: S.explain.stage3.private_vault}, {class: vault ? " pick" + (w.home === "personal" ? " chosen" : "") : " greyed",
        onclick: vault ? () => { w.home = "personal"; w.private = false; renderAdd(); } : null, extra: vault ? null : h("p", {class: "small warn"}, kind.greyed)}),
      homeCard({icon: "R", title: "Private at the relay", line: S.explain.stage3.private_relay, means: S.explain.stage3.private_rules}, {class: can ? " pick" + (w.private ? " chosen" : "") : " greyed",
        onclick: can ? () => { w.home = "relay"; w.private = true; renderAdd(); } : null, extra: why ? h("p", {class: "small warn"}, why) : null}))];
  }

  // The pasted record of a private credential (P): private and owned by this person, nothing shared, for ever.
  function privateRecord(text) {
    try {
      const record = JSON.parse(text);
      if (!record || typeof record !== "object" || Array.isArray(record)) return text;
      for (const k of ["co_managers", "people", "templates", "suspended"]) record[k] = [];
      delete record.per_person;
      return JSON.stringify({...record, private: true, owner: identity().person});
    } catch (error) { return text; }
  }

  function addPlan(w) {
    const names = w.fields.split(/[\s,]+/).filter(Boolean);
    if (w.private) {
      const steps = [{label: "relay-record (private, owned by you)", form: "relay-record", fields: {credential: w.name, record: privateRecord(w.record)}}];
      if (w.kind === "static" && names.length) steps.push({label: "relay-put (masked window)", form: "relay-put", fields: {credential: w.name, secret: names}});
      if (w.kind === "shared-signin") steps.push({label: "relay-connect (the relay's own sign-in)", form: "relay-connect", fields: {credential: w.name}});
      return steps;
    }
    if (schema2() && w.home === "team" && !isAdmin()) {
      return w.kind === "static" && names.length ? [{label: "a register request (masked window)", act: {id: "register-request", fields: {name: w.name, fields: names}}}] : [];
    }
    if (schema2() && w.home !== "personal") {
      const shares = [...w.people.map((p) => ({label: "share with " + p, share: {person: p}})), ...w.templates.map((x) => ({label: "share through " + templateName(x), share: {template: x}}))];
      if (w.home === "team") return [{label: "put (masked window)", form: "put-group-new", fields: {entry: w.name, secret: names, group: "team"}}, ...shares];
      const steps = [{label: "relay-record", form: "relay-record", fields: {credential: w.name, record: w.record}}];
      if (w.kind === "static" && names.length) steps.push({label: "relay-put (masked window)", form: "relay-put", fields: {credential: w.name, secret: names}});
      if (w.kind === "shared-signin") steps.push({label: "relay-connect (the relay's own sign-in)", form: "relay-connect", fields: {credential: w.name}});
      return [...steps, ...shares];
    }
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
        schema2() ? null : action("team-groups-create", {}, "Create groups")),
      h("h2", {}, "Computers waiting"),
      h("p", {class: "muted small"}, "Re-read every 30 seconds while this screen is open; a computer that runs setup_store.py --join appears within a minute."),
      waiting.length ? h("table", {}, h("tr", {}, ["Login", "Computer", "Home", "Request", "Expires", ""].map((t) => h("th", {}, t))),
        waiting.map((r) => h("tr", {}, h("td", {}, r.login), h("td", {}, r.computer), h("td", {}, HOMES[r.home]), h("td", {class: "small"}, r.request), h("td", {}, when(r.expires)),
          h("td", {}, r.home === "team" ? action("enrol-approve-team", {request: r.request}, "Approve", {after: admitNext(r)}) : action("enrol-approve", {request: r.request}, "Approve")))))
        : h("p", {class: "muted"}, "None."),
      h("h2", {}, "Everyone"),
      people.length ? h("table", {}, h("tr", {}, ["Login", schema2() ? "Templates" : "Groups", "Computers", "Own sign-ins", ""].map((t) => h("th", {}, t))),
        people.map((p) => h("tr", {},
          h("td", {}, h("strong", {}, p.login), p.administrator ? pill("administrator") : null, p.invited ? pill("invited, not joined", "uncertain") : null),
          h("td", {}, schema2() ? (p.templates || []).map((x) => pill(templateName(x))) : p.groups.map((g) => pill(g))),
          h("td", {}, p.computers.map((c) => h("div", {}, c.name + " ", pill(c.state === "relay-key" ? "approved, relay key" : c.state),
            action("team-remove-computer", {login: p.login, computer: c.name}, "Remove", {danger: true})))),
          h("td", {}, p.signins.map((s) => pill(s))),
          h("td", {}, p.invited ? null : [schema2() ? actButton("suspend", "Suspend on every credential", {home: "team", person: p.login}, {danger: true, confirm: {lines: [h("p", {}, "Suspension outranks every source and management. Only an administrator clears it, credential by credential.")]}}) : action("team-groups-set", {login: p.login}, "Set groups"), action("team-remove", {login: p.login}, "Remove", {danger: true}),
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
    if (schema2()) {
      fill($("screen-groups"), h("h1", {}, "Groups"), h("p", {class: "muted"}, "Groups are replaced by templates and direct sharing."),
        h("button", {class: "act", type: "button", onclick: () => show("templates")}, "Open Templates"));
      return;
    }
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

  // ------------------------------------------------------------ Templates (Stage 2)

  function renderTemplates() {
    const section = $("screen-templates");
    if (!schema2()) {
      fill(section, h("h1", {}, "Templates"), h("p", {class: "muted"}, "The team still shares through groups. Templates come with the migration (Migration screen)."));
      return;
    }
    const all = inv().templates || [];
    const live = all.filter((x) => !x.retired);
    const retired = all.filter((x) => x.retired);
    const name = h("input", {type: "text", autocomplete: "off", spellcheck: "false", placeholder: "for example Sales"});
    const create = canAct("template-create") ? h("div", {class: "actions"}, h("label", {}, "New template: "), name,
      h("button", {class: "act primary", type: "button", onclick: () => name.value.trim() && pickBox("People of " + name.value.trim(), people().map((p) => ({value: p, label: p})), [], "Create",
        (picked) => act("template-create", {name: name.value.trim(), people: picked}))}, "Create")) : null;
    const row = (x) => h("tr", {},
      h("td", {}, h("strong", {}, x.name), h("div", {class: "small muted"}, x.id)),
      h("td", {}, x.people.map((p) => pill(p))),
      h("td", {}, x.credentials.map((c) => pill(c))),
      h("td", {}, canAct("template-people") ? h("button", {class: "act", type: "button", onclick: () => pickBox("Who " + x.name + " gives its credentials to", people().map((p) => ({value: p, label: p})), x.people, "Set",
        (picked) => act("template-people", {template: x.id, people: picked}),
        "Everyone ticked gets every credential the template is on" + (x.credentials.length ? " (" + x.credentials.join(", ") + ")" : "") + ", now and later.")}, "Set people") : null,
        canAct("template-rename") ? h("button", {class: "act", type: "button", onclick: () => askBox("Rename " + x.name, "New name", "Rename", (text) => act("template-rename", {template: x.id, name: text}))}, "Rename") : null,
        actButton("template-retire", "Retire", {template: x.id}, {danger: true, disabled: x.credentials.length > 0,
          confirm: {lines: [h("p", {}, "A retired template is gone for good: its id never returns.")], typed: x.name}}),
        x.credentials.length && canAct("template-retire") ? h("div", {class: "small muted"}, "Take it off its credentials first.") : null));
    const table = (list) => h("table", {}, h("tr", {}, ["Template", "People", "On credentials", ""].map((x) => h("th", {}, x))), list.map(row));
    fill(section, h("h1", {}, "Templates"),
      h("p", {class: "muted"}, "A template is a live list of people. Every credential it is on reaches whoever is on it, now and later. " + S.explain.stage2.delegation),
      create,
      live.length ? table(live) : h("p", {class: "muted"}, "No templates yet."),
      retired.length ? [h("h2", {}, "Retired (can be put on nothing)"), h("table", {}, retired.map((x) => h("tr", {}, h("td", {}, x.name), h("td", {class: "small muted"}, x.id))))] : null);
  }

  // ------------------------------------------------------------ Requests and approvals (Stage 2)

  function previewBox(r) {
    const p = r.preview;
    const show = (v) => (Array.isArray(v) ? v.join(", ") : v === null || v === undefined ? "none" : v) || "none";
    const parts = [h("h2", {}, (r.action || "request") + " of " + (r.subject.name || credentialName(r.cid)) + " by " + (r.by || "unknown"))];
    if (!p) parts.push(h("p", {class: "bad"}, codeText(r.code || "request-invalid")));
    else {
      if (p.code) parts.push(h("p", {class: "bad"}, codeText(p.code)));
      if (p.rows.length) parts.push(h("table", {}, h("tr", {}, ["", "Before", "After"].map((x) => h("th", {}, x))),
        p.rows.map((x) => h("tr", {class: x.changed ? "changed" : ""}, h("td", {}, (x.changed ? "* " : "") + x.field.replace(/_/g, " ")), h("td", {}, show(x.before)), h("td", {}, show(x.after))))));
      if (p.lost.length) parts.push(h("p", {class: "bad"}, "Loses access: " + p.lost.join(", ")));
      if (p.note) parts.push(h("p", {class: "note"}, S.explain.stage2.delegation));
      for (const x of p.templates) parts.push(h("p", {class: "small"}, "Template " + x.name + (x.retired ? " (retired)" : "") + ": " + (x.people.join(", ") || "nobody")));
      if (p.register) parts.push(h("p", {}, "Registers " + p.register.name + " (static), owned by " + (p.register.owner || "unknown") + "; fields " + (p.register.fields.join(", ") || "none") + "; readers " + p.register.readers.join(", ") + "."));
      if (p.register && p.register.suspended_on.length) parts.push(h("p", {class: "bad"}, "The requester is suspended on " + p.register.suspended_on.map(credentialName).join(", ") + "."));
      if (p.delete) parts.push(h("p", {class: "bad"}, "Retires credential " + (p.delete.retire || "") + " for good: objects " + p.delete.objects.join(", ") + "; indexes " + (p.delete.indexes.join(", ") || "none") + "."));
    }
    const blocked = !p || !!p.code || r.state !== "waiting" || (r.action === "transfer" && r.accepted !== true);
    if (r.action === "transfer" && r.accepted !== true) parts.push(h("p", {class: "note"}, "It waits for the new owner's acceptance."));
    parts.push(h("div", {class: "actions"},
      h("button", {class: "act primary", type: "button", disabled: blocked, onclick: async () => { closeDialog(); await act("request-approve", {request: r.id, hash: p.request_hash}); }}, "Approve"),
      h("button", {class: "act danger", type: "button", onclick: async () => { closeDialog(); await act("request-decline", {request: r.id}); }}, "Decline"),
      h("button", {class: "act", type: "button", onclick: closeDialog}, "Close")));
    fill($("dialog"), h("div", {class: "box"}, parts)).hidden = false;
  }

  function renderRequests() {
    const section = $("screen-requests");
    if (!schema2()) {
      fill(section, h("h1", {}, "Requests"), h("p", {class: "muted"}, "Requests come with templates, after the migration."));
      return;
    }
    const list = inv().requests || [];
    const state = (r) => r.state === "applied" ? "applied, cleanup pending" : r.state;
    fill(section, h("h1", {}, "Requests and approvals"),
      h("p", {class: "muted"}, isAdmin() ? "Every request, oldest first. Review shows the before and after; Approve applies exactly what you saw." : "Your requests and transfers to you, oldest first."),
      list.length ? h("table", {}, h("tr", {}, ["Made", "Action", "Credential", "By", "State", "Expires", ""].map((x) => h("th", {}, x))),
        list.map((r) => h("tr", {},
          h("td", {class: "small"}, r.created_at || ""), h("td", {}, r.action || "unknown", Object.entries(r.subject).filter(([k]) => k !== "name").map(([k, v]) => h("div", {class: "small"}, k + ": " + (k === "template" ? templateName(v) : v)))),
          h("td", {}, r.subject.name || credentialName(r.cid) || ""), h("td", {}, r.by || ""),
          h("td", {}, pill(state(r), r.state === "waiting" ? "" : "uncertain"), r.code ? h("div", {class: "small muted"}, codeText(r.code)) : null),
          h("td", {class: "small"}, r.expires_at || ""),
          h("td", {}, isAdmin() ? h("button", {class: "act", type: "button", onclick: () => previewBox(r)}, "Review") : null,
            r.mine && !isAdmin() ? actButton("request-withdraw", "Withdraw", {request: r.id}) : null,
            r.for_me && r.accepted !== true ? actButton("transfer-accept", "Accept the transfer", {request: r.id}, {confirm: {lines: [h("p", {}, "You become the owner once an administrator approves.")]}}) : null))))
        : h("p", {class: "muted"}, "No requests."),
      h("div", {class: "actions"}, actButton("request-cleanup", "Remove applied requests", {})));
  }

  // ------------------------------------------------------------ Migration from groups (Stage 2, M3 and M4)

  function renderMigration() {
    const section = $("screen-migration");
    const m = inv().migration;
    if (!m) { fill(section, h("h1", {}, "Migration"), h("p", {class: "muted"}, "Administrators see the migration.")); return; }
    const body = [h("h1", {}, "Migration from groups to templates"),
      h("p", {}, "State: ", pill(m.state, m.state === "migration-incomplete" ? "ended" : m.state === "served" ? "serving" : ""),
        m.policy_epoch ? " policy epoch " + m.policy_epoch : "", m.relay_epoch ? ", relay epoch " + m.relay_epoch : ""),
      h("p", {class: "note"}, S.explain.stage2.no_undo)];
    if (m.state === "migration-incomplete") {
      body.push(h("p", {class: "bad"}, codeText("migration-incomplete")),
        h("div", {class: "actions"}, actButton("migration-finish", "Finish", {}, {primary: true})));
    } else if (m.state === "groups") {
      // A date and time picker; the announcement gets it in words with the zone, for example
      // "Saturday 13 December, 10:00 AEST". The value only fills the text: nothing is scheduled.
      const when = h("input", {type: "datetime-local", value: S.announceAt || ""});
      when.addEventListener("input", () => {
        S.announceAt = when.value;
        const at = when.value ? new Date(when.value) : null;
        S.announce = at && !isNaN(at) ? at.toLocaleString("en-AU", {weekday: "long", day: "numeric", month: "long",
          hour: "2-digit", minute: "2-digit", hour12: false, timeZoneName: "short"}) : "";
      });
      const text = () => S.explain.stage2.announcement.replace("{when}", S.announce || "...").replace("{skill}", m.required.skill);
      body.push(h("h2", {}, "1 Announce"), h("label", {}, "When"), when,
        h("div", {class: "cmd"}, h("code", {text: text()}), h("button", {class: "act", type: "button", onclick: () => renderMigration()}, "Update"), copyButton(text())),
        h("p", {class: "small muted"}, "Required: credential skill " + m.required.skill + ", relay " + m.required.relay + "."));
      body.push(h("h2", {}, "2 Version gate"), h("div", {class: "actions"}, h("button", {class: "act", type: "button", disabled: !canAct("migration-gate"), onclick: async () => {
        const r = await act("migration-gate", {});
        S.gate = r ? r.problems : null; renderMigration(); }}, "Check")));
      if (S.gate) body.push(S.gate.length ? h("ul", {class: "bad"}, S.gate.map((c) => h("li", {}, codeText(c)))) : h("p", {class: "good"}, "The gate passes."));
      body.push(h("h2", {}, "3 Compare"), h("div", {class: "actions"}, h("button", {class: "act", type: "button", disabled: !(S.gate && !S.gate.length), onclick: async () => {
        const r = await act("migration-compare", {});
        S.comparison = r ? r.comparison : null; S.accepted = {}; renderMigration(); }}, "Compare")));
      const cmp = S.comparison;
      if (cmp) {
        body.push(h("p", {}, "Against policy epoch " + cmp.policy_epoch + (cmp.relay_epoch ? " and relay epoch " + cmp.relay_epoch : "") + ". Templates it makes: " +
          (cmp.templates.map((x) => x.name + " (" + (x.people.join(", ") || "nobody") + ")").join(", ") || "none") + "."));
        body.push(cmp.differences.length ? h("table", {}, h("tr", {}, ["Accept", "Credential", "What", "Who", "Before", "After"].map((x) => h("th", {}, x))),
          cmp.differences.map((d, i) => h("tr", {class: d.lost ? "lost" : ""},
            h("td", {}, h("input", {type: "checkbox", checked: !!S.accepted[i], onchange: (event) => { S.accepted[i] = event.target.checked; renderMigration(); }})),
            h("td", {}, d.credential), h("td", {}, d.what), h("td", {}, d.who),
            h("td", {class: d.lost ? "bad" : ""}, String(d.before)), h("td", {class: d.lost ? "bad" : ""}, String(d.after)))))
          : h("p", {class: "good"}, "No difference: everyone reads and calls exactly what they do today."));
      }
      const all = cmp && cmp.differences.every((d, i) => S.accepted[i]);
      body.push(h("h2", {}, "4 Publish"), h("p", {class: "muted small"}, "The policy first, then the relay document naming it, each only on the head compared."),
        h("div", {class: "actions"}, actButton("migration-publish", "Publish", cmp ? {policy_hash: cmp.policy_hash, accepted: cmp.differences.length} : {}, {primary: true, disabled: !all,
          confirm: {lines: [h("p", {class: "note"}, S.explain.stage2.no_undo)], typed: "migrate"}})));
    } else {
      body.push(h("p", {}, m.state === "served" ? "Finished: the relay serves the migrated pair." : m.state === "published" ? "Published; the relay serves it from its next pull." : "The state could not be read; the terminal shows why."));
    }
    fill(section, body);
  }

  // ------------------------------------------------------------ My computer

  // Stage 4 (design credential-admin-stage-4.md, decision 3a): the installed copy's offer and Install update, a
  // job that runs start.py install; its window on this computer asks for the version typed, the last word.
  // forms.UPDATE.id, kept outside forms.ACTIONS (who "computer"); tests/test_install_page_unit.py checks the two agree.
  const UPDATE_ACTION = "install-update";
  function updateSection(update) {
    const u = update || {};
    if (u.state === "offered" && u.offer) {
      const o = u.offer;
      const lines = [h("p", {}, "Nothing installs until you type " + o.version + " in the window this computer opens. " +
        "The tray and the Vault Agent run the new copy from their next start.")];
      return [
        h("p", {class: "good"}, "Credential skill " + o.version + " is ready to install."),
        h("table", {}, [["Commit", o.commit], ["Author", o.author || "unknown"], ["Date", o.date || "unknown"],
          ["Files changed", String(o.changed) + (o.changed > o.files.length ? ", the first " + o.files.length + ":" : "")]]
          .map(([k, v]) => h("tr", {}, h("th", {}, k), h("td", {class: "small"}, v)))),
        o.files.length ? h("ul", {class: "small"}, o.files.map((f) => h("li", {}, f))) : null,
        h("div", {class: "actions"}, h("button", {class: "act primary", type: "button", onclick: () => confirmBox(
          "Install credential skill " + o.version, lines, "Install update",
          () => act(UPDATE_ACTION, {version: o.version, commit: o.commit}))}, "Install update"))];
    }
    const text = {current: "The installed copy is the newest version on origin.",
      unavailable: "The offer could not be read from the installed copy's mirror; the terminal says why.",
      "not-installed": "This page runs from the brain folder, not from an installed copy, so no update is offered here."};
    return h("p", {class: u.state === "unavailable" ? "bad" : "muted"}, text[u.state] || "Not reported.");
  }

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
      h("h2", {}, "Credential skill update"),
      updateSection(computer.update),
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
      h("h2", {}, "Not offered on the page"),
      h("p", {class: "muted"}, "These run only on the command line. Copy the line into PowerShell; replace the capitals."),
      S.data.not_offered.filter((item) => item.command !== "relay-move").map((item) => h("div", {class: "card"}, h("strong", {}, item.command), h("p", {}, item.why + ". Comes with " + item.comes_with + "."), commandLine(item.command_line))),
      h("h2", {}, "Command line only"),
      S.data.command_line_only.map((item) => h("div", {class: "card"}, h("strong", {}, item.command), h("p", {}, item.why + "."), commandLine(item.command_line))),
      h("h2", {}, "Every action on this page as a command"),
      h("p", {class: "muted"}, "Each form runs exactly this command, with the same checks and prompts."),
      Object.values(S.data.forms).map((f) => h("div", {}, h("span", {class: "small"}, f.title), commandLine(f.command_line))));
  }

  return {
    credentialTable, renderActivity, renderAdd, renderComputer, renderCredentials, renderDetail,
    renderGroups, renderHelp, renderMigration, renderPeople, renderRequests, renderTemplates
  };
};
