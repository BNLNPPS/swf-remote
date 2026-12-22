#!/usr/bin/env bash
# Sync swf-remote to /var/www/swf-remote, collectstatic, restart its mod_wsgi daemon group
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
TARGET_DIR=/var/www/swf-remote
VENV=$TARGET_DIR/.venv

# Production takes the main checkout on branch main, never another worktree. The development instance runs the
# same main through its own script, deploy/deploy-dev.sh.
if [ "$REPO_ROOT" != /home/admin/github/swf-remote ] || [ "$(git -C "$REPO_ROOT" branch --show-current)" != main ]; then
  echo "Refused: production deploys from /home/admin/github/swf-remote on branch main, not $REPO_ROOT." >&2
  exit 1
fi

rsync -av \
  --exclude '.venv' --exclude '.git' --exclude '__pycache__' --exclude '*.pyc' --exclude '.env' \
  "$REPO_ROOT/" "$TARGET_DIR/"

find "$TARGET_DIR" -path "$TARGET_DIR/.venv" -prune -o -type f -exec sudo chmod a+rw {} \; -o -type d -exec sudo chmod a+rwx {} \;

"$VENV/bin/python" "$TARGET_DIR/src/manage.py" migrate --noinput
"$VENV/bin/python" "$TARGET_DIR/src/manage.py" collectstatic --noinput

# The host root is a static landing page, outside the /prod application.
# Its conventional favicon also supplies /doc pages with the host identity.
install -m 644 "$TARGET_DIR/public/favicon.svg" /var/www/epic-devcloud-landing/favicon.svg
install -m 644 "$TARGET_DIR/public/favicon.ico" /var/www/epic-devcloud-landing/favicon.ico

# Touching the WSGI script restarts swf-remote's mod_wsgi daemon groups (swf-remote and its two TeamComms
# pools, docs/teamcomms.md § Worker pools) and nothing else. Apache is never reloaded: the ePIC instance also
# serves /doc, and a reload restarts every daemon group in it.
touch "$TARGET_DIR/src/swf_remote_project/wsgi_subpath.py"
echo "Deployment complete. swf-remote restarted."
