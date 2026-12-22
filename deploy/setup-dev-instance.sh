#!/usr/bin/env bash
# One-time setup of the development instance (docs/development-instance.md): directory, Python environment,
# database role, settings and service. Safe to run again; existing settings are kept. Production is only read.
# The public route is separate: deploy/dev-route.caddy.
set -euo pipefail

readonly CHECKOUT=/home/admin/github/worktrees/swf-remote-dev
readonly TARGET=/var/www/swf-remote-dev
readonly PRODUCTION=/var/www/swf-remote
readonly DB=swf_remote DB_OWNER=swf_remote DB_ROLE=swf_remote_dev

[ "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)" = "$CHECKOUT" ] || { echo "Refused: run from $CHECKOUT." >&2; exit 1; }

# Group www-data reads everything below; only the deploying account writes.
sudo install -d -o "$USER" -g www-data -m 2750 "$TARGET" "$TARGET/releases"

if [ ! -x "$TARGET/.venv/bin/python" ]; then
  /usr/bin/python3.11 -m venv "$TARGET/.venv"
fi
# Start from the versions production runs.
"$PRODUCTION/.venv/bin/python" -m pip freeze --local > "$TARGET/constraints.txt"
"$TARGET/.venv/bin/python" -m pip install -q --disable-pip-version-check \
  -r "$CHECKOUT/requirements/service.txt" -c "$TARGET/constraints.txt"

if [ ! -e "$TARGET/.env" ]; then
  password=$(/usr/bin/python3 -c 'import secrets; print(secrets.token_hex(32))')
  # The role reads and writes rows. It owns no table and cannot record a migration, so it cannot change the schema.
  sudo -u postgres psql -q -v ON_ERROR_STOP=1 -d "$DB" <<SQL
SET lock_timeout = '5s';
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$DB_ROLE') THEN CREATE ROLE $DB_ROLE LOGIN CONNECTION LIMIT 40; END IF;
END \$\$;
ALTER ROLE $DB_ROLE PASSWORD '$password';
GRANT CONNECT ON DATABASE $DB TO $DB_ROLE;
GRANT USAGE ON SCHEMA public TO $DB_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO $DB_ROLE;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO $DB_ROLE;
REVOKE INSERT, UPDATE, DELETE ON django_migrations FROM $DB_ROLE;
ALTER DEFAULT PRIVILEGES FOR ROLE $DB_OWNER IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO $DB_ROLE;
ALTER DEFAULT PRIVILEGES FOR ROLE $DB_OWNER IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO $DB_ROLE;
SQL
  # Production's settings, with the ones that make this the development instance replaced.
  (umask 027; NEW_USER=$DB_ROLE NEW_PASSWORD=$password /usr/bin/python3 - "$PRODUCTION/src/.env" > "$TARGET/.env.new" <<'PY'
import os, sys
changed = {
    'SWF_REMOTE_FORCE_SCRIPT_NAME': '/dev',
    'SWF_REMOTE_STATIC_URL': '/dev/static/',
    'SWF_REMOTE_MONITOR_URL': 'https://localhost:18443/swf-monitor-dev',
    'SWF_REMOTE_SIGN_IN_MOUNT': '/prod',
    'SWF_REMOTE_INSTANCE_LABEL': 'Development',
    'SWF_REMOTE_DB_USER': os.environ['NEW_USER'],
    'SWF_REMOTE_DB_PASSWORD': os.environ['NEW_PASSWORD'],
}
for line in open(sys.argv[1]):
    if line.split('=', 1)[0].strip() not in changed:
        print(line.rstrip('\n'))
for name, value in changed.items():
    print(f'{name}={value}')
PY
  )
  mv "$TARGET/.env.new" "$TARGET/.env"
fi

sudo install -o root -g root -m 0644 "$CHECKOUT/deploy/swf-remote-dev.service" /etc/systemd/system/swf-remote-dev.service
sudo systemctl daemon-reload
sudo systemctl enable -q swf-remote-dev
echo "Development instance ready. Deploy with $CHECKOUT/deploy/deploy-dev.sh"
