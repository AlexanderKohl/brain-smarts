#!/bin/bash
# A new person's install, in a throwaway brain (MODE=brain) or with no brain at all (MODE=fresh). Run from the repository; pictures and the lock go to $OUT. See README.md.
set -euo pipefail
OUT="${OUT:-$PWD/mac-out}"; mkdir -p "$OUT"
SOURCE="$PWD"; WORK="$HOME/dev"; BRAIN="$WORK/brain"; ORIGIN="$WORK/origin.git"
ROOT="$HOME/.portable-ai-brain/vault"; SKILL=shared/skills/manage-credentials
step() { echo; echo "== $*"; }
PYTHON="$(brew --prefix python@3.13)/bin/python3.13"  # the one the guide has a person install

MODE="${MODE:-brain}"

step "a throwaway original${MODE:+ ($MODE)}"
git config --global user.name "Rehearsal Person"; git config --global user.email "rehearsal@example.com"  # SETUP.md, B2
mkdir -p "$WORK"; chmod 700 "$WORK"
git clone -q --bare "$SOURCE" "$ORIGIN"
git -C "$ORIGIN" update-ref refs/heads/main "$(git rev-parse HEAD)"
COMMIT="$(git rev-parse HEAD)"
if [ "$MODE" = fresh ]; then
  # A later publish, an earlier vault's folder that must stay as it is, and the temporary checkout at the older commit.
  LATER="$(git -C "$ORIGIN" -c user.name=Rehearsal -c user.email=rehearsal@example.com commit-tree "$COMMIT^{tree}" -p "$COMMIT" -m later)"
  git -C "$ORIGIN" update-ref refs/heads/main "$LATER"
  git init -q "$WORK/brain-secrets"; echo "left alone" > "$WORK/brain-secrets/note.txt"
  BRAIN="$HOME/.portable-ai-brain/join/checkout"; mkdir -p "$BRAIN"; chmod 700 "$HOME/.portable-ai-brain" "$HOME/.portable-ai-brain/join"
  git clone -q "file://$ORIGIN" "$BRAIN"; git -C "$BRAIN" checkout -q --detach "$COMMIT"
else
  git clone -q -b main "file://$ORIGIN" "$BRAIN"
  mkdir -p "$BRAIN/memory"
  printf -- '---\ngithub_account: rehearsal\nproject_repos_root: %s\n---\n' "$WORK" > "$BRAIN/memory/OWNER.md"
fi
cd "$BRAIN"
read -r VERSION FINGERPRINT < <("$PYTHON" -c "import json; d=json.load(open('$SKILL/VERSION-LEDGER.json')); print(d['version'], d['fingerprint'])")
echo "version $VERSION, fingerprint $FINGERPRINT"

step "install"
MORE=(); [ "$MODE" = fresh ] && MORE=(--fresh --commit "$COMMIT")
"$PYTHON" $SKILL/scripts/install/first.py --origin "file://$ORIGIN" --expect "$VERSION:$FINGERPRINT" ${MORE[@]+"${MORE[@]}"} < /dev/null
if [ "$MODE" = fresh ]; then
  [ "$(cat "$WORK/brain-secrets/note.txt")" = "left alone" ] && [ -z "$(ls -A "$ROOT/clones" 2>/dev/null)" ] || { echo "FAILED: an earlier vault was touched"; exit 1; }
  cd "$HOME"; rm -rf "$HOME/.portable-ai-brain/join"  # the vault must run without the checkout it came from
  ls "$ROOT/versions" | grep -q "${COMMIT:0:12}" || { echo "FAILED: another commit was installed"; exit 1; }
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
cp "$ROOT"/versions/"$VERSION"-*/requirements-darwin-*.lock "$OUT/" 2>/dev/null || cp "$SOURCE"/$SKILL/requirements-darwin-*.lock "$OUT/"
ls "$OUT"

step "the login item"
JOB="gui/$(id -u)/com.portableaibrain.vaultagent"
launchctl print "$JOB" | grep -E "state|pid" | head -3 || echo "the job is not loaded"
pgrep -fl "start.py tray" || true
tail -20 "$HOME/.cache/PortableAIBrain/vault-agent/tray.log" || true
[ "$DIALOG" = 0 ] || { echo "FAILED: a new person is asked something they cannot answer"; exit 1; }
