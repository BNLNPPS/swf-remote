# Development instance

`https://epic-devcloud.org/dev/` is a second swf-remote in front of the
development swf-monitor. It restarts independently of production and has the
same users, database and access rules. It implements the devcloud side of
[Development alongside production](https://github.com/BNLNPPS/swf-analysis/blob/infra/baseline-v50/docs/implementation.md#development-alongside-production).

| | Production | Development |
|---|---|---|
| Public path | `/prod/` | `/dev/` |
| Checkout and branch | `/home/admin/github/swf-remote`, `main` | the same |
| Installed at | `/var/www/swf-remote` | `/var/www/swf-remote-dev` |
| Process | mod_wsgi under `apache2@epic` | gunicorn, `swf-remote-dev.service`, `127.0.0.1:8006` |
| Monitor, through the same tunnel | `/swf-monitor` | `/swf-monitor-dev` |
| Database | `swf_remote`, as its owner | `swf_remote`, as `swf_remote_dev` |
| Deploy | `deploy/update_from_dev.sh` | `deploy/deploy-dev.sh` |

Data written through the development instance is production data.

Both instances run code from `main`. What makes an instance the development one
is its settings file (`SWF_REMOTE_FORCE_SCRIPT_NAME`, `SWF_REMOTE_MONITOR_URL`,
`SWF_REMOTE_SIGN_IN_MOUNT`, `SWF_REMOTE_INSTANCE_LABEL` and its database role);
without them the code is production's.

Every development page has "[DEV]" in its title, and the monitor's navigation
bar shows DEV. Every response names the swf-remote revision in
`X-SWF-Remote-Revision`.

## Deploying

1. Commit to `main` and push.
2. Deploy the development instance and check the change at `/dev/`.
3. Deploy production with `deploy/update_from_dev.sh`. It takes everything on
   `main`, so check what else has arrived since production's last deployment.

```bash
/home/admin/github/swf-remote/deploy/deploy-dev.sh            # the pushed head of main
/home/admin/github/swf-remote/deploy/deploy-dev.sh rollback   # the release that ran before
```

The script has one target. Before changing anything it refuses a different
checkout or branch, uncommitted or unpushed work, a service file or settings
that are not the development ones, and a concurrent deployment. A revision with
a migration that the shared database does not have is refused before the running
release changes. The release is unpacked from the commit into
`releases/<revision>`, and `current` points to the running one. If the service
does not answer with the new revision within about 15 seconds, the script
returns to the previous release and reports failure. `deployments.log` records
each deployment.

`deploy/update_from_dev.sh` is for production. Both scripts refuse any other
checkout or branch.

## Sign-in

The development instance has no login page. A browser sends the production
session cookie only to addresses under `/prod`, so one such address,
`/prod/dev-login/`, is routed to the development service. It reads the
production session and sets a cookie for the same session with path `/dev`. A
signed-out visitor goes to the production login page and returns the same way.
This works because both instances have the same session table and secret key.
GitHub sign-in stays on production, so no second callback address is needed.

Signing out of either instance signs out of both. API tokens work on both.

The relevant settings are `SWF_REMOTE_SIGN_IN_MOUNT=/prod` and
`SWF_REMOTE_FORCE_SCRIPT_NAME=/dev`; the code is `remote_app/sign_in.py`.

## TeamComms

`/dev/teamcomms/` relays to the development monitor's TeamComms, with the
authentication described in [TeamComms integration](teamcomms.md). The
development monitor verifies requests at the production address,
`https://epic-devcloud.org/prod/teamcomms-auth/introspect/`. Reference records
are in the shared database, and production answers the callback from a separate
worker pool. Pointing the callback at `/dev/` would make each relayed request
wait for a second thread of the same service.

## Schema changes

The database role `swf_remote_dev` reads and writes rows. It owns no tables and
cannot record a migration, so a migration cannot be applied from the
development instance. A schema change that running production tolerates is
applied with the production role, after which the revision can be deployed here.
Tables created later by the production role are readable and writable by the
development role through default privileges. Restoring a database dump into a
new PostgreSQL cluster requires this role to exist.

## Setup

1. `deploy/setup-dev-instance.sh` creates the directory, Python environment,
   database role, settings and service. It starts from production's package
   versions and settings, which it only reads.
2. `deploy/deploy-dev.sh` installs and starts the first release.
3. `deploy/dev-route.caddy` is the public route. It goes in the
   `epic-devcloud.org` site of the managed Caddyfile (tjrepo
   `ops/ec2dev/caddy/Caddyfile`), ahead of the existing `reverse_proxy`, and is
   installed with a reload of Caddy alone, by the steps in
   `ops/ec2dev/caddy/README.md`. Apache is not involved.

Requests that arrive while the service restarts wait for it, up to 15 seconds.
