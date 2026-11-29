"""The team pages: what has been released, per environment, newest release first.

One page per configured team page and per environment: `<id>.testing.html` shows what has
reached testing, `<id>.production.html` only what has reached production; `<id>.html` is the
production view, the one a team link points at. The pages are derived from the `released/`
folders; nothing on them is edited by hand. The owner's choosing happens on the project's
board (`/shared/skills/owner-board/`, the release-notes section), not here.
"""

from __future__ import annotations

import datetime as dt
import html
import os
import re

CSS = """
:root { --bg:#f6f7f8; --card:#fff; --ink:#15191c; --ink-2:#5a646c; --line:#dde2e6;
  --accent:#1f7a5a; --warn:#b06a00; --sunk:#eef1f3; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg:#14181b; --card:#1b2024; --ink:#eef2f4; --ink-2:#9aa6ae; --line:#2b3238;
  --accent:#4cc39a; --warn:#e0a24b; --sunk:#20262b; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
  font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }
.wrap { max-width:860px; margin:0 auto; padding:34px 16px 60px; }
h1 { font-size:26px; margin:0 0 4px; letter-spacing:-0.01em; }
.sub { color:var(--ink-2); font-size:13px; margin-bottom:26px; }
.foot { color:var(--ink-2); font-size:12px; margin-top:26px; }
.none { color:var(--ink-2); font-size:13px; }
.look { font-size:13.5px; background:var(--sunk); border-radius:7px; padding:8px 11px; margin-bottom:11px; }
.look > b:first-child { color:var(--warn); }
.rel { background:var(--card); border:1px solid var(--line); border-radius:11px; padding:16px 19px; margin-bottom:14px; }
.rel.new { border-left:4px solid var(--accent); }
.rel h2 { font-size:17px; margin:0 0 10px; }
.rel h2 span, details.rel summary span { font-weight:400; color:var(--ink-2); font-size:13px; margin-left:8px; }
details.rel summary { cursor:pointer; font-weight:600; }
details.rel[open] summary { margin-bottom:10px; }
.it { margin:0 0 12px; }
.it h4 { font-size:15px; margin:0 0 3px; }
.it p { margin:0 0 5px; white-space:pre-wrap; }
.it h4, .it p, .look { overflow-wrap:anywhere; }
.it code { font:0.92em/1.4 ui-monospace,SFMono-Regular,Consolas,"Liberation Mono",monospace;
  background:var(--sunk); border:1px solid var(--line); border-radius:4px; padding:0 4px; }
.look code { background:var(--card); }
.tbl { overflow-x:auto; margin:0 0 9px; }
.tbl table { border-collapse:collapse; font-size:13.5px; }
.tbl th, .tbl td { border:1px solid var(--line); padding:5px 9px; text-align:left; vertical-align:top; }
.tbl th { background:var(--sunk); }
.tag { font-size:11px; color:var(--ink-2); background:var(--sunk); border:1px solid var(--line);
  border-radius:5px; padding:1px 7px; margin-right:6px; vertical-align:2px; }
.search { width:100%; font:inherit; padding:8px 12px; border:1px solid var(--line); border-radius:8px;
  background:var(--card); color:var(--ink); margin-bottom:18px; }
"""

TEAM_JS = r"""
document.getElementById('q').addEventListener('input', function(){
  var q = this.value.toLowerCase();
  document.querySelectorAll('.rel').forEach(function(r){
    var any = false;
    r.querySelectorAll('.it').forEach(function(it){
      var hit = !q || it.textContent.toLowerCase().indexOf(q) >= 0; it.style.display = hit ? '' : 'none'; any = any || hit;
    });
    r.style.display = any ? '' : 'none'; if (q && any && r.tagName === 'DETAILS') r.open = true;
  });
});
"""


def esc(v) -> str:
    return html.escape(str(v if v is not None else ""))


CODE = re.compile(r"`([^`\n]+)`")
# Bold may run over a line break, never over a blank line: an unclosed ** stays in its paragraph.
BOLD = re.compile(r"\*\*(?=\S)((?:(?!\n[ \t]*\n).)+?)(?<=\S)\*\*", re.S)
KEPT = re.compile(r"\x00(\d+)\x00")
OURS = re.compile(r"</?(?:b|code)>")
RULE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")


def prose(v) -> str:
    """Note text as HTML: escaped first, then **bold** and `code` – the inline Markdown notes
    use. A marker without its partner stays as the author typed it. Every field that shows a
    note's words goes through here, so nothing an author writes can become markup."""
    spans: list[str] = []

    def keep(m) -> str:   # code is set aside, so ** inside it is not read as bold
        spans.append("<code>" + m.group(1) + "</code>")
        return "\x00%d\x00" % (len(spans) - 1)

    text = BOLD.sub(lambda m: "<b>" + m.group(1) + "</b>", CODE.sub(keep, esc(v).replace("\x00", "")))
    return KEPT.sub(lambda m: spans[int(m.group(1))], text)


def plain(v) -> str:
    """A title: the same reading as `prose`, with the markers dropped instead of drawn. The
    text is escaped, so the only tags in it are the ones `prose` made."""
    return OURS.sub("", prose(v))


def cells(line: str) -> list[str]:
    row = line.strip()
    row = row[1:] if row.startswith("|") else row
    row = row[:-1] if row.endswith("|") and not row.endswith("\\|") else row
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row)]


def table_at(lines: list[str], i: int) -> bool:
    """A pipe table starts where a row with a | is followed by a rule row (|---|---|) of as
    many cells. A line that merely contains a | is text."""
    return (i + 1 < len(lines) and "|" in lines[i] and "|" in lines[i + 1]
            and bool(RULE.match(lines[i + 1])) and len(cells(lines[i])) == len(cells(lines[i + 1])))


def table(head: list[str], rows: list[list[str]]) -> str:
    """A real table in a wrapper that scrolls sideways; a row is cut or padded to the header."""
    out = '<div class="tbl" tabindex="0"><table><thead><tr>%s</tr></thead><tbody>' % "".join(
        "<th>%s</th>" % prose(c) for c in head)
    for row in rows:
        out += "<tr>%s</tr>" % "".join("<td>%s</td>" % prose(c) for c in (row + [""] * len(head))[:len(head)])
    return out + "</tbody></table></div>"


def note_body(v) -> str:
    """A note's body: paragraphs of `prose`, and each pipe table as a table."""
    lines = str(v if v is not None else "").splitlines()
    out: list[str] = []
    text: list[str] = []

    def flush() -> None:
        para = "\n".join(text).strip("\n")
        if para.strip():
            out.append("<p>" + prose(para) + "</p>")
        text.clear()

    i = 0
    while i < len(lines):
        if not table_at(lines, i):
            text.append(lines[i])
            i += 1
            continue
        flush()
        head, rows, i = cells(lines[i]), [], i + 2
        while i < len(lines) and "|" in lines[i] and (
                lines[i].lstrip().startswith("|") or len(cells(lines[i])) == len(head)):
            rows.append(cells(lines[i]))
            i += 1
        out.append(table(head, rows))
    flush()
    return "".join(out)


def page(title: str, body: str, script: str = "") -> str:
    return ("<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            "<title>" + esc(title) + "</title><style>" + CSS + "</style></head><body>"
            "<div class=\"wrap\">" + body + "</div>" + (("<script>" + script + "</script>") if script else "")
            + "</body></html>\n")


def day(iso: str) -> str:
    try:
        when = dt.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return esc(iso)
    return when.strftime("%#d %B %Y") if os.name == "nt" else when.strftime("%-d %B %Y")


def build_team(page_cfg: dict, env: str, releases: list) -> str:
    """One team page for one environment. `releases` carry `label`, `version`, `environments`
    and announced `notes`; they are drawn newest first by the date they reached `env`."""
    rels = sorted(releases, key=lambda r: (r["environments"].get(env, ""), r.get("label", "")), reverse=True)
    parts = ['<h1>%s</h1><div class="sub">For %s · released to %s · newest first</div>' % (
        esc(page_cfg["title"]), esc(page_cfg.get("readers", "the team")), esc(env)),
        '<input class="search" id="q" placeholder="Search every release">']
    if not rels:
        parts.append('<p class="none">Nothing released to %s yet.</p>' % esc(env))
    for i, r in enumerate(rels):
        head = '%s %s<span>Released %s · %d change%s</span>' % (
            esc(r["label"]), esc(r["version"]), day(r["environments"][env]), len(r["notes"]), "" if len(r["notes"]) == 1 else "s")
        items = "".join('<div class="it"><h4><span class="tag">%s</span>%s</h4>%s%s</div>' % (
            esc(n["front"].get("kind", "")), plain(n["front"].get("title")), note_body(n["body"]),
            ('<div class="look"><b>Look out for:</b> %s</div>' % prose(n["front"]["look_out_for"]))
            if n["front"].get("look_out_for") else "") for n in r["notes"])
        if i == 0:
            parts.append('<div class="rel new"><h2>%s</h2>%s</div>' % (head, items))
        else:
            parts.append('<details class="rel"><summary>%s</summary>%s</details>' % (head, items))
    parts.append('<div class="foot">Held and internal changes are never shown here.</div>')
    return page(page_cfg["title"], "".join(parts), TEAM_JS)
