#!/bin/bash
# A new person's install in a throwaway brain. Run from the repository; pictures and the lock go to $OUT. See README.md.
set -euo pipefail
OUT="${OUT:-$PWD/mac-out}"; mkdir -p "$OUT"
SOURCE="$PWD"; WORK="$HOME/dev"; BRAIN="$WORK/brain"; ORIGIN="$WORK/origin.git"
ROOT="$HOME/.portable-ai-brain/vault"; SKILL=shared/skills/manage-credentials
step() { echo; echo "== $*"; }
PYTHON="$(brew --prefix python@3.13)/bin/python3.13"  # the one the guide has a person install

step "a throwaway brain"
git config --global user.name "Rehearsal Person"; git config --global user.email "rehearsal@example.com"  # SETUP.md, B2
mkdir -p "$WORK"; chmod 700 "$WORK"
git clone -q --bare "$SOURCE" "$ORIGIN"
git -C "$ORIGIN" update-ref refs/heads/main "$(git rev-parse HEAD)"
git clone -q -b main "file://$ORIGIN" "$BRAIN"
mkdir -p "$BRAIN/memory"
printf -- '---\ngithub_account: rehearsal\nproject_repos_root: %s\n---\n' "$WORK" > "$BRAIN/memory/OWNER.md"
cd "$BRAIN"
read -r VERSION FINGERPRINT < <("$PYTHON" -c "import json; d=json.load(open('$SKILL/VERSION-LEDGER.json')); print(d['version'], d['fingerprint'])")
echo "version $VERSION, fingerprint $FINGERPRINT"

step "install"
if grep -q -- '"--expect"' $SKILL/scripts/install/first.py; then
  "$PYTHON" $SKILL/scripts/install/first.py --origin "file://$ORIGIN" --expect "$VERSION:$FINGERPRINT" < /dev/null
else
  printf 'file://%s\n%s\nyes\n' "$ORIGIN" "$VERSION" | "$PYTHON" $SKILL/scripts/install/first.py --origin "file://$ORIGIN"
fi

step "what stands on the screen after the install"
sleep 6
screencapture -x "$OUT/after-install.png"
DIALOG=0
if pgrep -fl osascript; then echo "a dialog is up: see after-install.png"; DIALOG=1; else echo "no dialog"; fi

step "the installed command"
"$ROOT/brain-vault" version | tee "$OUT/version.txt"
grep -q "$VERSION" "$OUT/version.txt"
"$ROOT/brain-vault" vaultctl.py status || true
"$ROOT/brain-vault" check --fix > "$OUT/check.txt" 2>&1 || true  # its last items need a store and a team
cat "$OUT/check.txt"; "$ROOT/brain-vault" check > "$OUT/check.txt" 2>&1 || true
grep -E "^Packages the connectors need: yes" "$OUT/check.txt"

step "the lock of this chip"
cp "$ROOT"/versions/"$VERSION"-*/requirements-darwin-*.lock "$OUT/" 2>/dev/null || cp $SKILL/requirements-darwin-*.lock "$OUT/"
ls "$OUT"

step "the login item"
JOB="gui/$(id -u)/com.portableaibrain.vaultagent"
launchctl print "$JOB" | grep -E "state|pid" | head -3 || echo "the job is not loaded"
pgrep -fl "start.py tray" || true
tail -20 "$HOME/.cache/PortableAIBrain/vault-agent/tray.log" || true
[ "$DIALOG" = 0 ] || { echo "FAILED: a new person is asked something they cannot answer"; exit 1; }
