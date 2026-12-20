#!/usr/bin/env bash
# Deploy the development instance, https://epic-devcloud.org/dev/ (docs/development-instance.md).
#
#   deploy/deploy-dev.sh            deploy the pushed head of branch dev
#   deploy/deploy-dev.sh rollback   return to the release that ran before this one
#
# Checkout, branch, target and service are fixed, and every check runs before anything changes. The release is
# unpacked from the commit, never copied from the working tree. Production files and services are not touched.
set -euo pipefail

readonly CHECKOUT=/home/admin/github/worktrees/swf-remote-dev
readonly BRANCH=dev
readonly TARGET=/var/www/swf-remote-dev
readonly SERVICE=swf-remote-dev
readonly PROBE=http://127.0.0.1:8006/dev/mcp/

refuse() { echo "Refused; the running release is unchanged: $*" >&2; exit 1; }
setting() { sed -n "s/^$1=//p" "$TARGET/.env"; }
require() { [ "$(setting "$1")" = "$2" ] || refuse "$1 in $TARGET/.env must be $2"; }
running() { curl -s -m 5 -o /dev/null -D - -H 'Host: epic-devcloud.org' -H 'X-Forwarded-Proto: https' "$PROBE" \
  | tr -d '\r' | sed -n 's/^x-swf-remote-revision: //Ip'; }

# Point a link at a release in one step, so it never names nothing.
point() { ln -sfn "$2" "$TARGET/$1.new"; mv -T "$TARGET/$1.new" "$TARGET/$1"; }

# Run a release and confirm that the service answers with its revision.
start() {
  point current "releases/$1"
  sudo systemctl restart "$SERVICE" || return 1
  for _ in $(seq 30); do
    [ "$(running)" != "$1" ] || return 0
    sleep 0.5
  done
  return 1
}

record() { echo "$(TZ=America/New_York date '+%F %T %Z') $*" >> "$TARGET/deployments.log"; }

[ "$#" -eq 0 ] || { [ "$#" -eq 1 ] && [ "$1" = rollback ]; } || refuse "the only argument is 'rollback'"
[ "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)" = "$CHECKOUT" ] || refuse "run from $CHECKOUT"
[ -d "$TARGET/releases" ] && [ "$(realpath "$TARGET")" = "$TARGET" ] || refuse "$TARGET is missing or a link; run deploy/setup-dev-instance.sh"
exec 9> "$TARGET/.deploy.lock"
flock -n 9 || refuse "another deployment is running"

cmp -s "$CHECKOUT/deploy/$SERVICE.service" "/etc/systemd/system/$SERVICE.service" \
  || refuse "the installed $SERVICE.service differs from this checkout; run deploy/setup-dev-instance.sh"
[ "$("$TARGET/.venv/bin/python" -c 'import sys; print(sys.prefix)')" = "$TARGET/.venv" ] || refuse "$TARGET/.venv is not its own environment"
require SWF_REMOTE_FORCE_SCRIPT_NAME /dev
require SWF_REMOTE_STATIC_URL /dev/static/
require SWF_REMOTE_MONITOR_URL https://localhost:18443/swf-monitor-dev
require SWF_REMOTE_SIGN_IN_MOUNT /prod
require SWF_REMOTE_DB_USER swf_remote_dev

before=$(basename "$(readlink "$TARGET/current" 2>/dev/null || true)")

if [ "${1:-}" = rollback ]; then
  [ -L "$TARGET/previous" ] || refuse "no earlier release is recorded"
  revision=$(basename "$(readlink "$TARGET/previous")")
  [ -d "$TARGET/releases/$revision" ] || refuse "release $revision is missing"
else
  [ "$(git -C "$CHECKOUT" branch --show-current)" = "$BRANCH" ] || refuse "$CHECKOUT is not on branch $BRANCH"
  [ -z "$(git -C "$CHECKOUT" status --porcelain)" ] || refuse "$CHECKOUT has uncommitted changes"
  git -C "$CHECKOUT" fetch -q origin "$BRANCH" || refuse "cannot fetch origin/$BRANCH"
  revision=$(git -C "$CHECKOUT" rev-parse HEAD)
  [ "$revision" = "$(git -C "$CHECKOUT" rev-parse FETCH_HEAD)" ] || refuse "$CHECKOUT is not at origin/$BRANCH; push or pull first"

  release=$TARGET/releases/$revision
  if [ ! -d "$release" ]; then
    staging=$(mktemp -d "$TARGET/releases/.staging.XXXXXX")
    chmod 2750 "$staging"
    git -C "$CHECKOUT" archive "$revision" | tar -x -C "$staging"
    echo "$revision" > "$staging/REVISION"
    ln -s ../../../.env "$staging/src/.env"
    mv -T "$staging" "$release"
  fi
  "$TARGET/.venv/bin/python" -m pip install -q --disable-pip-version-check -r "$release/requirements/service.txt"
  "$TARGET/.venv/bin/python" -m compileall -q "$release/src"
  # The database is shared with production: a schema change is applied deliberately, never by this script.
  sudo -u www-data "$TARGET/.venv/bin/python" "$release/src/manage.py" migrate --check > /dev/null \
    || refuse "revision ${revision:0:7} has a migration the shared database does not"
fi

if start "$revision"; then
  [ -z "$before" ] || [ "$before" = "$revision" ] || point previous "releases/$before"
  record "${1:-deploy} $revision (before: ${before:-none})"
  echo "Development instance runs ${revision:0:7}: https://epic-devcloud.org/dev/"
  exit 0
fi

echo "Revision ${revision:0:7} did not start:" >&2
sudo journalctl -u "$SERVICE" -n 25 --no-pager -o cat >&2
record "failed $revision (before: ${before:-none})"
if [ -n "$before" ] && [ "$before" != "$revision" ] && start "$before"; then
  echo "Returned to ${before:0:7}." >&2
fi
exit 1
