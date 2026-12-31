// The running job of the credential admin page, moved out of page.js so that each file stays under the size
// limit: starting a job, polling it, answering its prompt, cancelling it, and showing it. A job shows in the
// panel at the bottom right, except a job that waits by itself for another person's computer (invite), which
// shows as an overlay across the page in four stages read from the job's own events, codes and state.
// page.js, loaded after this file, calls AdminPageJobs once with the helpers and the state, takes back the
// functions and removes the name again. Text is always set with textContent, never as HTML.
"use strict";

window.AdminPageJobs = function (core) {
  const {$, ACTIVE, S, api, codeText, copyButton, fill, form, h, load, renderActivity} = core;

  // INVITE_STAGES: start. The overlay's parts that touch no page, so tests/test_admin_page_invite_overlay.py runs
  // this block under Node: which jobs show as the overlay, the stage a job is in, and the message to send.
  const INVITE_STAGES = function (active) {
    const OVERLAY = ["invite", "invitation-new", "invitation-continue"];  // the jobs whose command waits by itself for another person's computer
    const WORDS = ["window-open", "approve", "allow"];  // the codes the words and Allow windows add (jobs.py _display, _allow)
    const ENDS = ["cancelled", "finished", "no-window", "refused"];  // the first code a job ends with (jobs.py _run)
    const invitation = (job) => (job.events || []).find((event) => ["invitation", "one-line"].includes(event.kind)) || null;
    // 1 before the command has the invitation; 2 once it waits with the message given; 3 once the words window
    // is open; 4 once the job has ended. Nothing is guessed: each stage is a state, an event or a code.
    function stage(job) {
      if (!active.includes(job.state)) return 4;
      if (job.prompt || (job.codes || []).some((c) => WORDS.includes(c.code))) return 3;
      return invitation(job) || job.command === "invitation-continue" ? 2 : 1;  // continuing: the message was sent before
    }
    return {
      invitation, stage,
      overlay: (job) => !!job && OVERLAY.includes(job.command),
      login: (job) => { const event = invitation(job); return (event && event.params && event.params.login) || (job.fields || {}).login || ""; },
      // the message the command displays, as its terminal prints it: the colleague's one line, with the installed
      // command's path of each system, and the install line for a computer that has no vault yet
      message: (params, texts) => params.sha_mac ? texts.lines.join("\n").replace(/\{(\w+)\}/g, (all, name) => (name in params ? params[name] : all)) : texts.lines.map((line) => line.replace("{words}", (params.command || "").replace(/^brain-vault /, "")).replace("{expect}", params.expect || "")).join("\n") +
        (texts.version ? "\n\n" + texts.version : ""),  // review 1, L4: the version the line needs
      succeeded: (job) => job.state === "done" && job.exit_code === 0,
      ending: (job) => { const codes = job.codes || []; const at = codes.findIndex((c) => ENDS.includes(c.code)); return at < 0 ? [] : codes.slice(at); },
    };
  };
  // INVITE_STAGES: end
  const stages = INVITE_STAGES(ACTIVE);

  async function startJob(id, fields, after) {
    const answer = await api("POST", "/api/run", {form: id, fields});
    if (answer.status !== 200) return {ok: false, code: answer.data.code || "unregistered"};
    S.job = answer.data;
    S.after = after || null;
    S.jobWhole = false;
    renderJob();
    pollJob();
    return {ok: true, job: answer.data};
  }

  // A poll that brings the same job again changes nothing on the page, so a login being typed, a Copied button
  // and the whole-output toggle stay as they are between polls.
  function pollJob() {
    clearTimeout(S.jobTimer);
    if (!S.job || S.ended) return;
    S.jobTimer = setTimeout(async () => {
      const answer = await api("GET", "/api/jobs/" + S.job.id);
      if (answer.status === 200) {
        const before = S.job.state;
        const same = JSON.stringify(answer.data) === JSON.stringify(S.job);
        S.job = answer.data;
        if (!same) renderJob();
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
    if (event.kind === "invitation" || event.kind === "one-line") {
      const own = texts[event.kind];
      const message = stages.message(p, own);
      const printed = own.intro.replace("{login}", p.login) + "\n\n" + message + "\n";
      return h("div", {}, h("pre", {class: "event"}, printed), copyButton(message),
        h("p", {class: "note small"}, own.note));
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

  function codeItems(codes) {
    return codes.map((c) => h("li", {}, codeText(c.code) +
      (c.code === "finished" && typeof c.exit_code === "number" ? " Exit code " + c.exit_code + "." : "") +
      (c.reason ? " (" + c.reason + ")" : "")));
  }

  function head(job) {
    const f = form(job.command) || (S.data.actions || {})[job.command] ||
      {title: job.command === "install-update" ? "Install update" : job.command};
    return h("div", {class: "head"}, h("strong", {}, f.title), h("span", {class: "pill"}, job.state));
  }

  function promptPart(job) {
    if (!job.prompt || job.state !== "needs-input") return null;
    if (job.prompt.kind === "allow") {  // only the Allow window on this computer answers: the text alone, no button
      return h("div", {class: "prompt"}, h("p", {}, job.prompt.text));
    }
    if (job.prompt.kind === "approve") {
      return h("div", {class: "prompt"}, h("p", {}, job.prompt.text),
        h("button", {class: "act primary", type: "button", onclick: () => answerPrompt("approve")}, "Approve"),
        h("button", {class: "act danger", type: "button", onclick: () => answerPrompt("reject")}, "Reject"));
    }
    const input = h("input", {type: "text", autocomplete: "off", spellcheck: "false"});
    const send = () => answerPrompt(input.value);
    input.addEventListener("keydown", (event) => { if (event.key === "Enter") send(); });
    return h("div", {class: "prompt"}, h("p", {}, "The command asks:"), h("pre", {class: "event"}, job.prompt.text), input,
      h("button", {class: "act primary", type: "button", onclick: send}, "Answer"),
      h("button", {class: "act", type: "button", onclick: () => answerPrompt("")}, "Decline"));
  }

  // Cancel while the job runs, with its current rule; Close, and what the form does after, once it has ended.
  function endPart(job) {
    if (ACTIVE.includes(job.state)) {
      return [h("div", {class: "actions"}, h("button", {class: "act", type: "button", disabled: !job.cancellable, onclick: cancelJob}, "Cancel")),
        job.cancellable ? null : h("p", {class: "muted small"}, "Cancel works only while the job waits for this page or a window. While the command waits on its own (for example invite waiting for the person's computer) it is off; stop the page with Ctrl+C in its terminal if you must.")];
    }
    return [job.state === "done" && job.exit_code === 0 && S.after ? S.after(job) : null,
      h("div", {class: "actions"}, h("button", {class: "act", type: "button", onclick: () => { S.job = null; S.after = null; renderJob(); }}, "Close"))];
  }

  function panelParts(job) {
    return [head(job), h("ol", {}, codeItems(job.codes)), job.events.map(renderEvent), promptPart(job), endPart(job)];
  }

  // The overlay: the four stages as steps, the current stage's text, the whole output behind a toggle.
  function overlayParts(job) {
    const t = S.explain.invite_job;
    const at = stages.stage(job);
    const kept = (((S.data || {}).inventory || S.data || {}).invitations || {kept: []}).kept.find((r) => r.id === (job.fields || {}).id);
    const name = (text) => text.replace("{login}", stages.login(job) || (kept || {}).login || "this person");
    const spinner = (text) => h("p", {class: "spin"}, name(text));
    const parts = [head(job),
      h("div", {class: "steps wrap"}, t.steps.map((label, i) => h("span", {class: i + 1 === at ? "on" : i + 1 < at ? "done" : ""}, (i + 1) + ". " + label)))];
    if (at <= 2) {
      const event = stages.invitation(job);
      if (event || at === 1) parts.push(h("h3", {}, name(t.send)));
      if (event) {
        const own = S.explain.events[event.kind];
        const message = stages.message(event.params || {}, own);
        parts.push(h("pre", {class: "event"}, message), copyButton(message), h("p", {class: "note small"}, own.note));
      } else if (at === 1) parts.push(spinner(t.inviting));
    }
    if (at === 2) parts.push(h("h3", {}, name(t.waiting)), spinner(t.waiting_line));
    if (at === 3) parts.push(h("h3", {}, t.compare), h("p", {}, name(t.compare_line)), promptPart(job) || spinner(t.carrying_on));
    if (at === 4) parts.push(h("h3", {}, stages.succeeded(job) ? t.done : t.not_done),
      stages.succeeded(job) ? null : h("ol", {}, codeItems(stages.ending(job))));
    parts.push(endPart(job),
      h("div", {class: "actions"}, h("button", {class: "act", type: "button", "aria-expanded": S.jobWhole ? "true" : "false",
        onclick: () => { S.jobWhole = !S.jobWhole; renderJob(); }}, S.jobWhole ? t.hide : t.whole)),
      S.jobWhole ? h("div", {class: "whole"}, h("ol", {}, codeItems(job.codes)), job.events.map(renderEvent)) : null);
    return parts;
  }

  function renderJob() {
    const job = S.job;
    const overlay = stages.overlay(job);
    if (!job) { $("job").hidden = true; $("job-overlay").hidden = true; return; }
    $(overlay ? "job" : "job-overlay").hidden = true;
    const parts = overlay ? overlayParts(job) : panelParts(job);
    if (S.jobMessage) { parts.push(h("p", {class: "bad"}, S.jobMessage)); S.jobMessage = null; }
    if (overlay) fill($("job-overlay"), h("div", {class: "box job-view"}, parts)).hidden = false;
    else fill($("job"), ...parts).hidden = false;
    if (S.screen === "activity") renderActivity();
  }

  return {pollJob, renderJob, startJob, waitForJob};
};
