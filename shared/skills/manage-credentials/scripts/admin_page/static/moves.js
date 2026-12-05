// The Move screen of the credential admin page (design credential-admin-stage-3.md V, V1, H, P; packet 3D):
// this computer's open moves and sign-in handovers, each with its stage and only its next step's button,
// the open operations relay-status reports, and the start of a move or a handover. A provider that keeps
// its refresh token is refused with the text of V and the three steps instead. page.js, loaded after
// this file, calls AdminPageMoves once with the helpers and the state, takes back the renderer and
// removes the name again. Text is always set with textContent, never as HTML; no value is ever typed here.
"use strict";

window.AdminPageMoves = function (core) {
  const {$, HOMES, KINDS, S, act, action, canAct, codeText, confirmBox, fill, h, inv, isAdmin, pill, setStatus} = core;

  // The steps in their order (a sequence, SMART-RULE-0027): V1 for a move, H3 for a handover.
  const MOVE_STEPS = ["copied", "verified", "switched", "retire-committed", "retire-on-GitHub", "finished"];
  const HANDOVER_STEPS = ["fenced", "sealed", "sent", "tested", "activated", "retire-committed", "finished"];
  const text = () => S.explain.stage3;
  const st = () => inv().stage3 || null;
  const keyOf = (c) => c.home + "/" + (c.group || "") + "/" + c.name;
  const withGroup = (fields, group) => (group ? {...fields, group} : fields);

  function steps(list, current, labels) {
    const at = list.indexOf(current);
    return h("div", {class: "steps wrap"}, list.map((s, i) => h("span", {class: i === at ? "on" : at >= 0 && i < at ? "done" : ""}, labels[s] || s)));
  }

  // One step through /api/act; the status line then says where the move or handover stands.
  async function step(id, fields) {
    const r = await act(id, fields);
    if (r && r.result === "progressed") {
      const labels = r.kind === "move" ? text().move_stages : text().handover_states;
      setStatus(codeText("progressed") + " Now: " + (labels[r.stage] || r.stage) + ".", "good");
    }
    return r;
  }

  function stepButton(id, label, fields, opts) {
    if (!canAct(id)) return null;
    const o = opts || {};
    return h("button", {class: "act" + (o.danger ? " danger" : " primary"), type: "button",
      onclick: () => (o.confirm ? confirmBox(o.confirm.title || label, o.confirm.lines || [], label, () => step(id, fields), o.confirm.typed) : step(id, fields))}, label);
  }

  function off(code) { return code ? h("span", {class: "muted small"}, codeText(code)) : null; }

  // ------------------------------------------------------------ open moves (V1)

  function moveNext(m) {
    const s = st();
    const blocked = m.source.home === "relay" || m.destination.home === "relay" ? s.gate : s.vault_gate;
    if (blocked) return off(blocked);
    const f = {operation: m.operation};
    const label = text().move_stages[m.stage] || m.stage;
    if (m.stage === "copied") {  // V1: before verified the page offers to continue or to drop the new copy
      return [stepButton("move-resume", label, f),
        stepButton("move-drop", "Drop the new copy", f, {danger: true, confirm: {lines: [h("p", {}, "The new copy is removed; the old one was never touched.")]}})];
    }
    if (m.stage === "retire-committed" && m.requested) {
      return [h("span", {class: "muted small"}, "A request waits for an administrator. "), stepButton("move-resume", "Check again", f)];
    }
    return stepButton("move-resume", label, f);
  }

  function movesTable(list) {
    return h("table", {}, h("tr", {}, ["Credential", "From", "To", "Where it stands", "Next step"].map((t) => h("th", {}, t))),
      list.map((m) => h("tr", {},
        h("td", {}, h("strong", {}, m.source.name), m.private ? pill("private") : null),
        h("td", {}, HOMES[m.source.home] + (m.source.group ? " / " + m.source.group : "")),
        h("td", {}, HOMES[m.destination.home] + (m.destination.name !== m.source.name ? " as " + m.destination.name : "")),
        h("td", {}, steps(MOVE_STEPS, m.stage, text().move_stages), m.rotate ? h("p", {class: "note small"}, text().privacy_note) : null),
        h("td", {}, moveNext(m)))));
  }

  // ------------------------------------------------------------ open handovers (H3, H6)

  function handoverNext(x) {
    if (st().gate) return off(st().gate);
    const f = {operation: x.operation};
    if (["fenced", "sealed"].includes(x.state)) return stepButton("handover-resume", "Seal and send to the relay", f);
    if (x.state === "sent") return stepButton("handover-resume", "Send again (same operation)", f);
    if (x.state === "tested") {
      if (x.outcome === "passed" && x.rotated) return stepButton("handover-resume", "Record the rotation (pending-delete)", f);
      if (x.outcome === "failed-rotated") return stepButton("handover-resume", "Test again at the relay", f);
      return stepButton("handover-recover", "Recover", f, {danger: true, confirm: {lines: [h("p", {}, text().recovery)]}});
    }
    if (x.state === "activated") return stepButton("handover-resume", "Retire the old sign-in", f);
    if (x.state === "retire-committed") return stepButton("handover-resume", "Push the retire", f);
    if (x.state === "recovery") {
      return [h("p", {class: "note small"}, text().recovery), stepButton("handover-recover", "Put the client material at the relay", f),
        action("relay-connect", {credential: x.credential}, "Sign in afresh at the relay")];
    }
    return null;
  }

  function handoversTable(list) {
    return h("table", {}, h("tr", {}, ["Sign-in", "To the relay as", "Where it stands", "Relay outcome", "Next step"].map((t) => h("th", {}, t))),
      list.map((x) => h("tr", {},
        h("td", {}, h("strong", {}, x.entry), " " + x.field, h("div", {class: "small muted"}, HOMES[x.home] + (x.group ? " / " + x.group : ""))),
        h("td", {}, x.credential),
        h("td", {}, x.state === "recovery" ? pill(text().handover_states.recovery, "uncertain") : steps(HANDOVER_STEPS, x.state, text().handover_states)),
        h("td", {}, x.outcome ? pill(x.outcome + (x.rotated ? ", rotated" : ""), x.outcome === "passed" ? "serving" : "uncertain") : h("span", {class: "muted"}, "none yet")),
        h("td", {}, handoverNext(x)))));
  }

  // ------------------------------------------------------------ the relay's open operations (H4)

  function relayOperations(list) {
    const rows = inv().credentials || [];
    return h("table", {}, h("tr", {}, ["Credential", "Operation", "Stage", "Outcome", ""].map((t) => h("th", {}, t))),
      list.map((o) => {
        const row = rows.find((c) => c.home === "relay" && c.name === o.credential);
        const cond = row && row.relay && row.relay.condition;
        const serve = !o.here && cond && row.relay.state === "pending-delete" && canAct("relay-serve")
          ? stepButton("relay-serve", "Serve at the relay", {credential: o.credential, cid: cond.cid, incarnation: cond.incarnation, revision: cond.revision})
          : null;
        return h("tr", {}, h("td", {}, h("strong", {}, o.credential)), h("td", {class: "small"}, o.operation),
          h("td", {}, o.stage || "unknown"), h("td", {}, (o.outcome || "none yet") + (o.rotated ? ", rotated" : ""), o.code ? h("div", {class: "small muted"}, codeText(o.code)) : null),
          h("td", {}, o.here ? h("span", {class: "muted small"}, "Its handover is listed above.") : [h("p", {class: "small muted"}, text().elsewhere), serve]));
      }));
  }

  // ------------------------------------------------------------ starting a move or a handover

  function targets(filter) {
    return (st().relay_records || []).filter((r) => !r.held && !r.per_person && filter(r));
  }

  function chooser(list, chosen, placeholder, onPick) {
    const node = h("select", {onchange: (event) => onPick(event.target.value)}, h("option", {value: ""}, placeholder),
      list.map((o) => h("option", {value: o.value, selected: o.value === chosen}, o.label)));
    return node;
  }

  function handoverStart(c) {
    const s = st();
    const w = S.move;
    const providers = [...s.rotating, ...s.keeps_token];
    const list = targets((r) => providers.includes(r.provider));
    const out = [h("p", {}, "A sign-in in a vault moves to the relay by the handover, for a provider that rotates its refresh token."),
      h("div", {class: "actions"}, chooser(list.map((r) => ({value: r.name, label: r.name + " (" + r.provider + ")"})), w.target, "Choose the relay record",
        (v) => { w.target = v; renderMoves(); }),
      chooser(c.fields.map((f) => ({value: f, label: f})), w.field, "Choose the sign-in field", (v) => { w.field = v; renderMoves(); }))];
    if (!list.length) out.push(h("p", {class: "muted"}, "No relay record of a sign-in provider waits without a row. Set the relay record first (relay-record)."));
    const target = list.find((r) => r.name === w.target);
    if (!target) return out;
    if (s.keeps_token.includes(target.provider)) {  // V: refused before anything is fenced
      out.push(h("p", {class: "bad"}, text().keeps_token),
        h("ol", {}, h("li", {}, text().keeps_steps[0], " ", action("relay-connect", {credential: target.name}, "Sign in at the relay")),
          h("li", {}, text().keeps_steps[1], " ", action("relay-test", {credential: target.name}, "Test")),
          h("li", {}, text().keeps_steps[2], " ", c.home === "personal" ? action("delete-field", {entry: c.name}, "Sign out here", {danger: true})
            : action("delete-group-field", {entry: c.name, group: c.group || "team"}, "Sign out here", {danger: true}))));
      return out;
    }
    if (s.gate) { out.push(h("p", {class: "bad"}, codeText(s.gate))); return out; }
    out.push(h("p", {class: "note"}, text().handover),
      w.field ? stepButton("handover-start", "Hand " + c.name + " over to " + target.name, withGroup({credential: target.name, entry: c.name, field: w.field, home: c.home}, c.group),
        {confirm: {lines: [h("p", {}, text().handover)], typed: target.name}}) : h("p", {class: "muted small"}, "Choose the sign-in field."));
    return out;
  }

  function toRelay(c) {
    const s = st();
    const w = S.move;
    const list = targets((r) => ![...s.rotating, ...s.keeps_token].includes(r.provider) && (!r.private || (r.mine && c.home === "personal")));
    const out = [h("h3", {}, "To the relay"), chooser(list.map((r) => ({value: r.name, label: r.name + (r.private ? " (private, yours)" : "")})), w.target, "Choose the relay record", (v) => { w.target = v; renderMoves(); })];
    if (!list.length) out.push(h("p", {class: "muted"}, "No relay record waits without a row. Set the relay record first (relay-record)."));
    const target = list.find((r) => r.name === w.target);
    if (!target) return out;
    if (target.private) out.push(h("div", {class: "cards"}, h("div", {class: "card"}, h("div", {class: "title"}, "Personal vault"), h("p", {}, text().private_vault)),
      h("div", {class: "card chosen"}, h("div", {class: "title"}, "Private at the relay"), h("p", {}, text().private_relay), h("div", {class: "means"}, text().private_rules))));
    if (s.gate) { out.push(off(s.gate)); return out; }
    out.push(stepButton("move-start", "Move " + c.name + " to the relay as " + target.name,
      withGroup({kind: "to-relay", name: c.name, source: c.home, credential: target.name, ...(target.private ? {private: true} : {})}, c.group),
      {confirm: {lines: [h("p", {}, "The relay tests the copy; the " + HOMES[c.home].toLowerCase() + " copy is retired only once the relay serves it.")]}}));
    return out;
  }

  function moveStart(c) {
    const s = st();
    if (c.kind === "per-person-signin") return [h("p", {class: "muted"}, "Each person's own sign-in stays at the relay.")];
    if (c.kind === "shared-signin") return c.home === "relay" ? [h("p", {class: "muted"}, text().shared_stays)] : handoverStart(c);
    const out = [];
    const vault = (kind, label, lines) => (s.vault_gate ? off(s.vault_gate)
      : stepButton("move-start", label, withGroup({kind, name: c.name, source: c.home}, c.group), {confirm: {lines}}));
    if (c.home === "personal") out.push(h("div", {class: "actions"}, vault("to-team", "Move to the team vault", [h("p", {}, "The team copy is verified against yours before yours is retired.")])), ...toRelay(c));
    if (c.home === "team") out.push(h("p", {class: "note"}, text().relocation + " " + text().privacy_note),
      h("div", {class: "actions"}, vault("to-personal", "Move to my personal vault", [h("p", {}, text().relocation), h("p", {}, text().privacy_note)])), ...toRelay(c));
    if (c.home === "relay") {
      const fresh = (kind, label) => (s.gate ? off(s.gate) : stepButton("move-start", label, {kind, name: c.name, source: "relay", fields: c.fields},
        {confirm: {lines: [h("p", {}, text().fresh)]}}));
      out.push(h("p", {class: "note"}, text().fresh),
        c.fields.length ? h("div", {class: "actions"}, fresh("to-team", "Type it afresh into the team vault"), fresh("to-personal", "Type it afresh into my personal vault"))
          : h("p", {class: "muted"}, "The relay reports no field names for it; read the page again once it is reachable."));
    }
    return out;
  }

  function startPanel() {
    const w = S.move || (S.move = {key: "", target: "", field: ""});
    const creds = (inv().credentials || []).filter((c) => c.kind !== "per-person-signin");
    const pick = chooser(creds.map((c) => ({value: keyOf(c), label: c.name + " (" + HOMES[c.home] + (c.group ? " / " + c.group : "") + ", " + KINDS[c.kind] + ")"})),
      w.key, "Choose a credential", (v) => { S.move = {key: v, target: "", field: ""}; renderMoves(); });
    const c = creds.find((x) => keyOf(x) === w.key);
    return [h("h2", {}, "Start a move"), h("div", {class: "actions"}, pick), c ? moveStart(c) : null];
  }

  // ------------------------------------------------------------ the screen

  function renderMoves() {
    const section = $("screen-moves");
    const s = st();
    if (!s) { fill(section, h("h1", {}, "Move"), h("p", {class: "muted"}, "The page could not read the moves of this computer.")); return; }
    fill(section,
      h("h1", {}, "Move between homes"),
      h("p", {class: "muted"}, text().intro),
      s.gate ? h("p", {class: "bad"}, codeText(s.gate) + " Moves to or from the relay and the sign-in handover wait until that is resolved.") : null,
      s.code ? h("p", {class: "bad"}, codeText(s.code)) : null,
      h("h2", {}, "Open moves"),
      s.moves.length ? movesTable(s.moves) : h("p", {class: "muted"}, "None on this computer."),
      h("h2", {}, "Open handovers"),
      s.handovers.length ? handoversTable(s.handovers) : h("p", {class: "muted"}, "None on this computer."),
      isAdmin() ? [h("h2", {}, "At the relay: operations in progress"),
        s.relay_operations.length ? relayOperations(s.relay_operations) : h("p", {class: "muted"}, "relay-status reports none.")] : null,
      startPanel());
  }

  return {renderMoves, keyOf};
};
