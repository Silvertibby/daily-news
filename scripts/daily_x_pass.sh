#!/usr/bin/env bash
# Box-side daily X pass for The Daily Brief.
#
#   scripts/daily_x_pass.sh prepare   sync to origin/main, build an RSS-only edition, write
#                                     data/x_targets.json (today's tech stories to look for on X)
#   scripts/daily_x_pass.sh publish   validate data/x_corroboration.json (+ data/curation.json),
#                                     regenerate with them, commit docs/ + data/, push to main
#
# Run it in the dedicated clone on the box (default /workspace/daily-news-live). `prepare` does a
# hard reset to origin/main, so keep no hand edits in that clone other than the two JSON inputs.
# No API keys: X reads happen in the Grok Bot routine, which writes data/x_corroboration.json.
set -euo pipefail

REPO_DIR="${DAILY_BRIEF_DIR:-/workspace/daily-news-live}"
cd "$REPO_DIR"
PY=".venv/bin/python"
[ -x "$PY" ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }

cmd="${1:-}"
case "$cmd" in
  prepare)
    git fetch -q origin main
    git reset -q --hard origin/main
    git clean -fdq docs data
    "$PY" -m newsgen.generate --x-input /nonexistent --out docs >/dev/null
    echo "targets: $(python3 -c "import json;t=json.load(open('data/x_targets.json'))['targets'];print(len(t),'tech clusters;',sum(1 for x in t if x['status']=='published'),'published')")"
    echo "next: read data/x_targets.json, run the X queries, write data/x_corroboration.json, then: scripts/daily_x_pass.sh publish"
    ;;
  publish)
    "$PY" - <<'PYEOF'
import json, re, sys
doc = json.load(open("data/x_corroboration.json"))
bad = []
for p in doc.get("posts", []):
    if p.get("kind") not in ("official", "reporter"): bad.append((p.get("url"), "kind must be official|reporter"))
    if not re.match(r"https://x\.com/[A-Za-z0-9_]+/status/\d+$", p.get("url", "")): bad.append((p.get("url"), "url must be https://x.com/<handle>/status/<id>"))
    for k in ("handle", "name", "org", "created_at", "text"):
        if not p.get(k): bad.append((p.get("url"), "missing " + k))
    if not (p.get("match_urls") or p.get("match_keywords")): bad.append((p.get("url"), "needs match_urls or match_keywords"))
json.load(open("data/curation.json"))
if bad:
    print("x_corroboration.json problems:"); [print(" ", b) for b in bad]; sys.exit(1)
print("x_corroboration.json ok:", len(doc.get("posts", [])), "posts")
PYEOF
    cp data/x_corroboration.json /tmp/x_corroboration.json.keep
    cp data/curation.json /tmp/curation.json.keep
    build() { "$PY" -m newsgen.generate --out docs --hours 36 | tee /tmp/daily_brief_build.log | grep -E '"(published|x_posts_used|x_sources_on_page|videos_on_page)"' || true; }
    build
    day="$(TZ=America/Vancouver date +%Y-%m-%d)"
    git config user.name  >/dev/null || git config user.name  "Grok Bot"
    git config user.email >/dev/null || git config user.email "grok-bot@users.noreply.github.com"
    for attempt in 1 2 3; do
      git add docs data
      if git diff --cached --quiet; then echo "No changes to publish."; exit 0; fi
      git commit -q -m "Edition $day: X corroboration and curation"
      if git push -q origin HEAD:main; then
        echo "pushed $(git rev-parse --short HEAD)"; exit 0
      fi
      echo "push rejected (the Action probably committed); rebuilding on top of origin/main (attempt $attempt)"
      git fetch -q origin main
      git reset -q --hard origin/main
      cp /tmp/x_corroboration.json.keep data/x_corroboration.json
      cp /tmp/curation.json.keep data/curation.json
      build
    done
    echo "could not push after 3 attempts" >&2; exit 1
    ;;
  *) echo "usage: $0 prepare|publish" >&2; exit 2 ;;
esac
