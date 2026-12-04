"""The credential admin page: a local web app on 127.0.0.1, started by `brain_secrets.py admin-page`
(design credential-admin-page.md, Stage 1: a thin front end on today's commands).

  codes     registered result codes and typed events; nothing else reaches the browser
  forms     one form per command variant, building today's argv
  jobs      the job runner: one command at a time, hooks routed to the page and the windows
  windows   the window host: tkinter on the main thread, one window at a time
  schemas/  inventory.json, job.json and code.json: what the browser receives

Importing this package imports nothing: launch.py proves the interpreter, the import roots and the
tools before any skill module is loaded.
"""

SCHEMAS = ("inventory.json", "job.json", "code.json")
