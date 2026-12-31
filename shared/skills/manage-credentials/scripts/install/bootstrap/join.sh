#!/bin/bash
# The one-line join on a Mac (design credential-one-line-join.md, 4.2). The pasted line downloads this file at one commit of
# the original into ~/.portable-ai-brain/join, compares its SHA-256 and runs it. It holds and prints no secret. Pasting the
# line again continues: every step looks first at what is there. macOS's own bash 3.2 runs it.
set -euo pipefail

PROTOCOL=1   # brain_vault_join.PROTOCOL: how this line's join talks to the installed vault
HOME_ROOT="$HOME/.portable-ai-brain"; WORK="$HOME_ROOT/join"; ROOT="$HOME_ROOT/vault"; VAULT="$ROOT/brain-vault"
SKILL="shared/skills/manage-credentials"
GH_PKG="https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_macOS_universal.pkg"
GH_SHA="920cd3e771c54a1feebf0e86efd6ed2cec32de72fe6a71d9fcf8a4a5ae2a3ada"

say() { printf '\n%s\n' "$*"; }
stop() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }
part() { printf '%s' "$1" | LC_ALL=C grep -Eqx "$2" || stop "part of the line is missing or changed. Copy the whole line again, or ask for a new one."; }
fetch() { # URL SHA256 FILE
  curl -fsSL --proto '=https' --retry 2 "$1" -o "$3" || stop "a download did not arrive. Check your internet, then paste the line again."
  [ "$(shasum -a 256 "$3" | cut -c1-64)" = "$2" ] || { rm -f "$3"; stop "a download was not the expected file. Paste the line again; if it stays, ask for a new line."; }
}

read_line() {
  ORIGIN=""; COMMIT=""; EXPECT=""; LOGIN=""; TEAM=""; TEAM_FP=""; JOIN=""
  while [ $# -ge 2 ]; do
    case "$1" in
      --origin) ORIGIN="$2" ;; --commit) COMMIT="$2" ;; --expect) EXPECT="$2" ;; --login) LOGIN="$2" ;;
      --team) TEAM="$2" ;; --team-fingerprint) TEAM_FP="$2" ;; --join) JOIN="$2" ;;
      *) stop "part of the line is not known. Copy the whole line again." ;;
    esac
    shift 2
  done
  part "$ORIGIN" "${BRAIN_JOIN_TEST_ORIGIN:-https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+}"
  part "$COMMIT" '[0-9a-f]{40}'; part "$EXPECT" '[0-9]+\.[0-9]+\.[0-9]+:[0-9a-f]{64}'; part "$LOGIN" '[A-Za-z0-9-]{1,39}'
  part "$TEAM" 'https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+'; part "$TEAM_FP" '[0-9a-f]{64}'; part "$JOIN" '[0-9a-f]{16}'
}

need_git() {
  for brew in /opt/homebrew/bin /usr/local/bin; do [ -x "$brew/brew" ] && PATH="$brew:$PATH"; done
  export PATH
  if command -v git >/dev/null && { [ "$(command -v git)" != /usr/bin/git ] || xcode-select -p >/dev/null 2>&1; }; then return; fi
  if command -v brew >/dev/null; then say "Installing Git ..."; brew install --quiet git || stop "Git could not be installed. Paste the line again."; return; fi
  say "Your Mac asks to install Apple's developer tools. Click Install and wait; this window goes on by itself."
  xcode-select --install >/dev/null 2>&1 || true
  for _ in $(seq 1 360); do xcode-select -p >/dev/null 2>&1 && git --version >/dev/null 2>&1 && return; sleep 10; done
  stop "Apple's developer tools were not finished after an hour. When they are, paste the line again."
}

need_gh() {
  command -v gh >/dev/null && return
  say "Installing the GitHub tool ..."
  if command -v brew >/dev/null; then brew install --quiet gh || stop "the GitHub tool could not be installed. Paste the line again."; return; fi
  fetch "$GH_PKG" "$GH_SHA" "$WORK/gh.pkg"
  pkgutil --check-signature "$WORK/gh.pkg" >/dev/null || stop "the GitHub tool's installer is not signed. Ask for a new line."
  say "Your Mac asks for your own password now, to install the GitHub tool. Nothing shows while you type."
  sudo installer -pkg "$WORK/gh.pkg" -target / >/dev/null || stop "the GitHub tool was not installed. Paste the line again."
  PATH="/usr/local/bin:$PATH"; export PATH
}

same() { [ "$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')" = "$(printf '%s' "$2" | tr '[:upper:]' '[:lower:]')" ]; }

need_signin() {
  local who; who="$(gh api user --jq .login 2>/dev/null || true)"
  if [ -n "$who" ] && ! same "$who" "$LOGIN"; then
    gh auth switch --hostname github.com --user "$LOGIN" >/dev/null 2>&1 || true
    who="$(gh api user --jq .login 2>/dev/null || true)"
    same "$who" "$LOGIN" || { say "GitHub here is signed in as $who; this line is for $LOGIN. Sign in as $LOGIN now."; who=""; }
  fi
  if [ -z "$who" ]; then
    say "Sign in to GitHub as $LOGIN: copy the code below, press Enter, and approve in your browser."
    gh auth login --web --hostname github.com --git-protocol https --skip-ssh-key || stop "the GitHub sign-in was not finished. Paste the line again."
    who="$(gh api user --jq .login)"
    same "$who" "$LOGIN" || stop "you signed in as $who; this line is for $LOGIN. Paste the line again and sign in as $LOGIN."
  fi
  gh auth setup-git --hostname github.com
  if [ -z "$(git config --global user.name || true)" ]; then git config --global user.name "$who"; say "Your name for Git is set to $who."; fi
  if [ -z "$(git config --global user.email || true)" ]; then
    git config --global user.email "$(gh api user --jq '"\(.id)+\(.login)@users.noreply.github.com"')"
    say "Your address for Git is set to GitHub's private one."
  fi
}

install_vault() {
  local chip key python
  say "Installing the vault. This takes a few minutes."
  rm -rf "$WORK/checkout" "$WORK/python"
  git clone -q "$ORIGIN" "$WORK/checkout" || stop "the vault could not be fetched. Check your internet, then paste the line again."
  git -C "$WORK/checkout" checkout -q --detach "$COMMIT" && [ "$(git -C "$WORK/checkout" rev-parse HEAD)" = "$COMMIT" ] \
    || stop "this line names a version that is no longer there. Ask for a new line."
  chip="$(uname -m)"; key="$WORK/checkout/$SKILL/scripts/install/python-pins.json"
  fetch "$(plutil -extract "darwin.$chip.url" raw -o - "$key")" "$(plutil -extract "darwin.$chip.sha256" raw -o - "$key")" "$WORK/python.tgz"
  tar -xzf "$WORK/python.tgz" -C "$WORK"
  python="$WORK/python/bin/python3.13"
  (cd "$WORK/checkout" && "$python" -B "$SKILL/scripts/install/first.py" --fresh --origin "$ORIGIN" --commit "$COMMIT" --expect "$EXPECT" --python-archive "$WORK/python.tgz" < /dev/null) \
    || stop "the vault was not installed. The lines above say why. Paste the line again, or send them to the person who invited you."
}

main() {
  umask 077
  [ "$(uname -s)" = Darwin ] || stop "this line is for a Mac. Ask for the Windows line."
  [ "$(id -u)" != 0 ] || stop "run this as yourself, without sudo."
  read_line "$@"
  [ -d "$WORK" ] && [ ! -L "$HOME_ROOT" ] && [ ! -L "$WORK" ] && [ -O "$WORK" ] || stop "the folder $WORK is not yours alone. Send this line to the person who invited you."
  chmod 700 "$HOME_ROOT" "$WORK"
  need_git; need_gh; [ -n "${BRAIN_JOIN_TEST_STOP:-}" ] || need_signin
  # an install that stopped half-way is finished by the same command: its journal has no "finished" yet
  if [ ! -x "$VAULT" ] || { [ -f "$ROOT/migration.json" ] && ! grep -q '"finished"' "$ROOT/migration.json"; }; then install_vault; fi
  [ "$("$VAULT" join --protocol 2>/dev/null || true)" = "$PROTOCOL" ] || stop "your vault is a different version from this line. Click the vault icon, Check for updates, Install now; then paste the line again. If it stays, ask for a new line."
  cd "$HOME"; rm -rf "$WORK"
  [ -z "${BRAIN_JOIN_TEST_STOP:-}" ] || { echo "ready to join as $LOGIN"; exit 0; }
  exec "$VAULT" join --login "$LOGIN" --team "$TEAM" --team-fingerprint "$TEAM_FP" --join "$JOIN" --one-line
}

main "$@"
