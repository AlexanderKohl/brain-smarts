// The Activity and Help screens of the credential admin page, moved out of screens.js so that each file stays
// under the size limit (credential skill 1.2.0). Activity: this session's jobs, then who changed the team store
// and the relay, newest first, from GET /api/history (schemas/history.json), read each time the screen opens,
// with whether each change is on GitHub and served by the relay. page.js, loaded after this file, calls
// AdminPageActivity once with the helpers and the state, takes back the renderers and removes the name again.
// Text is always set with textContent, never as HTML.
"use strict";

window.AdminPageActivity = function (core) {
  const {$, HOMES, S, action, api, codeText, commandLine, fill, form, h, model, pill, when} = core;
  const text = () => S.explain.history;

  // ------------------------------------------------------------ Activity

  async function readHistory() {
    if (S.historyLoading) return;
    S.historyLoading = true;
    const answer = await api("GET", "/api/history");
    S.historyLoading = false;
    S.history = answer.status === 200 ? answer.data : {code: (answer.data && answer.data.code) || "unregistered"};
    if (S.screen === "activity") renderActivity();
  }

  function who(row) {
    if (!row.verified) return h("span", {class: "bad"}, text().who.unknown);
    if (row.recovery_key) return text().who.recovery;
    return (row.person || text().who.unknown) + (row.computer ? " on " + row.computer : "");
  }

  function onGithub(value) {
    const label = text().on_github[String(value)] || text().on_github.null;
    return pill(label, value === true ? "serving" : value === false ? "uncertain" : "unknown");
  }

  function served(value) {
    return pill(text().served[value] || text().served.unknown, value === "served" ? "serving" : value === "not-served" ? "uncertain" : "unknown");
  }

  // The rows come newest first from the server (a sequence, SMART-RULE-0027); they are shown in that order.
  function historySection() {
    const found = S.history;
    if (!found) { readHistory(); return h("p", {class: "muted"}, text().reading); }
    if (found.code) return h("p", {class: "bad"}, "Could not read: " + codeText(found.code));
    const asOf = found.as_of || {};
    return [
      found.rows.length ? h("table", {}, h("tr", {}, ["When", "Who", "Where", "What", "On GitHub", "Served"].map((t) => h("th", {}, t))),
        found.rows.map((r) => h("tr", {},
          h("td", {title: text().time_note}, when(r.time)), h("td", {}, who(r)),
          h("td", {}, HOMES[r.repository] + (r.epoch !== null ? ", epoch " + r.epoch : "")),
          h("td", {class: "small"}, r.verified ? r.words.join("; ") : text().unverified),
          h("td", {}, onGithub(r.on_github)), h("td", {}, served(r.served)))))
        : h("p", {class: "muted"}, text().empty),
      (found.cut || []).map((c) => h("p", {class: c === "limit" ? "muted small" : "note"}, text().cut[c] || c)),
      h("p", {class: "muted small"}, text().as_of + "team store " + when(asOf.team) + ", relay " + when(asOf.relay) + "."),
      h("div", {class: "actions"}, h("button", {class: "act", type: "button", onclick: () => { S.history = null; renderActivity(); }}, "Read the history again"))];
  }

  function renderActivity() {
    const jobs = (S.data && S.data.jobs) || [];
    const list = S.job && !jobs.some((j) => j.id === S.job.id) ? [S.job, ...jobs] : jobs.map((j) => (S.job && j.id === S.job.id ? S.job : j));
    fill($("screen-activity"),
      h("h1", {}, "Activity"),
      h("p", {class: "muted"}, text().intro),
      h("h2", {}, "Changes to the team store and the relay"),
      historySection(),
      h("h2", {}, "This session's jobs"),
      h("p", {class: "muted small"}, text().jobs),
      list.length ? h("table", {}, h("tr", {}, ["Started", "Action", "State", "What happened"].map((t) => h("th", {}, t))),
        list.map((j) => h("tr", {}, h("td", {}, when(j.started)), h("td", {}, (form(j.command) || {title: j.command}).title),
          h("td", {}, pill(j.state)), h("td", {class: "small"}, j.codes.map((c) => c.code + (c.exit_code !== undefined ? " " + c.exit_code : "") + (c.reason ? " (" + c.reason + ")" : "")).join(", ")))))
        : h("p", {class: "muted"}, "No jobs yet in this session."),
      h("h2", {}, "The relay's log"),
      h("div", {class: "actions"}, action("relay-log", {}, "Show the relay log in the terminal") || h("p", {class: "muted"}, "Administrators only.")));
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

  return {renderActivity, renderHelp};
};
