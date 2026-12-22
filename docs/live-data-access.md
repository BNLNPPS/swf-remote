# Live-data access policy

## Purpose

`epic-devcloud.org` publishes ePIC monitoring information from outside BNL,
while the authoritative monitoring application and its data sources run on
protected infrastructure inside it. Every `/prod/` page is rendered by
swf-monitor and retrieved over the SSH tunnel, so serving a page costs an
upstream page build on `pandaserver02`.

Automated clients conceal their identity, ignore crawler exclusions, and
traverse expensive pages concurrently. One such client enumerated the PCS
physics facet space — tens of thousands of distinct filter combinations, no
two alike — at more than one request per second, exhausting the swf-remote
WSGI pool and, through the shared Apache instance, the unrelated service at
`/doc/`. Address-based blocking did not reach it: the client moved to a
residential proxy network presenting one request per exit address.

Access therefore depends on identity rather than on traffic signatures. A
request that cannot present an account does not reach the tunnel, except
for explicitly open cached records and independently authenticated interfaces.

## Access policy

Signing in is required for proxied surfaces: HTML pages, DataTables
requests, JSON endpoints, filter counts, and the REST proxies. Protecting only
the initial HTML response would be insufficient, because a page issues further
requests after it loads.

These basic paths remain open without an account:

- the login page and the GitHub authorization callback, under `/accounts/`;
- static assets, which are proxied and whose absence leaves the login page
  unstyled;
- the landing page at `/prod/`, which is rendered locally rather than proxied.

The landing page identifies the service and offers sign-in. Because it is
local, an anonymous visitor — including a crawler — costs nothing upstream,
and liveness pollers that watch `/prod/` continue to receive a 200 response.

The computing-centre record at `/prod/panda/comp/snapshot.json` is an open
cached product under `/panda/comp/`. It is read anonymously by the Etaverse
world, with the upstream `Access-Control-Allow-Origin: https://etaverse.com`
header relayed through the proxy. swf-monitor owns the cached snapshot and
its once-a-minute background rebuild (docs/COMP_SNAPSHOT.md); an anonymous
read does not request a page build.

Machine clients that require current information use an authenticated service
identity. Authorization does not depend on a User-Agent allowlist. Signed-in
users are not rate-limited unless observed use shows a need.

## Establishing an account

An account is established either by a local username and password or by
signing in with GitHub, which creates the Django account on first use so that
collaborators need no provisioned credential. Both establish the same identity;
what each may do is settled separately, in *Authority for actions*.

Membership of the `eic` GitHub organization is not a condition of signing in.
Signing in admits a person to the monitoring information, and authentication
alone supplies the protection that requires, because a crawler does not
complete an OAuth flow. Acting on the production system is a separate
question, answered by organization membership — see *Authority for actions*.
Separating the two keeps monitoring readable by collaborators who consume it
without belonging to the GitHub organization, while the operations the monitor
carries are held to the collaboration's own membership.

A GitHub identity whose verified address matches an existing account signs
into that account and links the two, instead of creating a second one. The
match is against verified `EmailAddress` records, with a fallback to the user
record's own address. Two accounts carrying one address are disambiguated by
the verified record. This requires `SOCIALACCOUNT_QUERY_EMAIL`: it otherwise
follows `SOCIALACCOUNT_EMAIL_REQUIRED`, and while off the provider's
`/user/emails` call is skipped, so no address arrives marked verified and no
account can be matched.

### Names

An account carries the person's name, a first and a last name, because
swf-monitor records an approval with the name of the person who gave it. No
signed-in browser session reaches a page on an account without one.

The name comes from the GitHub profile where the profile gives both parts: at
account creation, and at every sign-in while the account has none, so a name
added to a profile later is taken at the next sign-in. A profile with no name,
or with a single word, gives none. A local account takes its name from
swf-monitor when the account sync creates it. Otherwise the person enters it:
`swf_remote_project/name_wall.py` sends every page request of a session whose
account has no name to the name page, `/prod/account/name/`, which returns the
person to where they were going. A name the person entered is never replaced
from GitHub, and the same page corrects it at any time.

The name wall is middleware placed after the login wall, for the reason the
login wall is one. It leaves open sign-in and sign-out under `/accounts/`,
static assets and the name page. A request authenticated by a per-user token
passes, since a headless client cannot fill in a form; the account is named in
a browser. A request that is not a page navigation (a script's fetch from a
page already open, an event stream) receives a 403 carrying the name page's
address in place of a redirect.

swf-remote holds the name on its own user record and posts it to swf-monitor
at `/api/user-name/` under the `swf-remote-authority` service identity
(`remote_app/names.py`): when a name is entered or taken from GitHub, and at
every sign-in. A post that fails is logged and does not hold the person up;
the next sign-in posts it again. `manage.py sync_names --apply` takes every
available GitHub name and posts every account's name at once, and lists the
accounts still without one; without `--apply` it reports only.

### Tokens for headless clients

A command-line client such as Claude Code cannot complete a browser sign-in.
A signed-in person creates a token on the account tokens page
(`/prod/account/tokens/`); it is shown once and stored as a hash. A request
to the MCP relay carrying `Authorization: Bearer <token>` is authenticated
as that person before the login wall runs and reaches swf-monitor as that
username through `X-Remote-User`, exactly as a browser request does. Tokens also
authenticate TeamComms and the service-specific stage-out ingest. The token
never crosses the tunnel. Tokens are revoked on the same page.

`scripts/issue_account_token.py --label LABEL --env-file FILE --name VARIABLE`
issues a token for the `claude-ec2dev` service account through the same page
and writes it to a service's env file. It prints the token's record id and
never the token.

The MCP relay at `/prod/mcp/` forwards
JSON-RPC POSTs to swf-monitor's MCP endpoint, accepts a token and not a
browser session, and refuses a call without one with a 401 rather than a
login redirect, so the path is open in the login wall while the view itself
keeps anonymous traffic off the tunnel. A GET on the same
URL returns a self-contained setup page, rendered locally for anyone, so
the endpoint address is the only thing a person or their assistant needs to
be given; the System menu links to it. A GET that accepts
`text/event-stream`, an MCP client's request for a server stream, answers 405,
since the relay offers no stream. swf-monitor's external-access notes
describe the contract from its side.

TeamComms at `/prod/teamcomms/` accepts browser sessions and these tokens.
Cookie mutations require CSRF validation. Its backend introspects short-lived
request references at devcloud for admission and stream revalidation; token
values and session cookies remain here. The token issuance page can bind an AI
identity to the account. See [TeamComms integration](teamcomms.md).

### Mattermost slash commands

Mattermost on `chat.epic-eic.org` posts its slash commands to
`/prod/api/slash/jev/` and `/prod/api/slash/panda/` with no session and cannot
follow a login redirect. The login wall leaves those two exact paths open
(`OPEN_EXACT`), and `views.mattermost_slash` accepts POST only, forwards the
form body unchanged to swf-monitor's `/api/slash/<command>/` over the tunnel as
an anonymous request, and returns its status and JSON unchanged. swf-monitor
authenticates the per-command token in the body and answers 401
`{"text": "Unauthorized."}` without it. It answers at once, within Mattermost's
3 s limit; a slow `/jev` reply is posted later to the `response_url` by the
production operations agent, which does not pass through swf-remote.

### Canary browser controls

The `/canary/` proxy carries the probe page and its JSON controls at
`/canary/probes/api/{config,run-now,payload-canary}/`. Like the PCS API proxy,
the view is CSRF-exempt: swf-monitor authenticates the forwarded user or service
Authorization header and enforces action rights. The devcloud CSRF cookie is
not the monitor's cookie. The view refuses an unauthenticated write without an
Authorization header with JSON 401; the existing login wall still governs the
Canary subtree. Successful controls return JSON rather than a login redirect.

### External tool set

The token-secured relay serves every monitor tool except two:
`ai_decide_proposal`, whose approve executes the proposal, and
`epic_register_ai_assessment`, which belongs to the assessment services.
This includes testbed inspection and control, PCS intake and lifecycle
changes, PanDA crash findings and reproduction, storage, monitoring and
history. MCP access follows the browser UI's identity and authority model:
every state-changing tool is gated upstream in swf-monitor by
`@requires_authority` and its `AUTHORITY_GUARDED_TOOLS` registry, which
includes the two internal tools. The relay forwards the authenticated
caller's identity; reaching a tool does not grant authority to act.

The relay holds no list of the tools it serves. A tool added to the monitor,
or changed there, is served on the external face from the moment the monitor
registers it, so the tool workflow in swf-monitor needs no step on this host
and the two faces cannot fall out of step. `remote_app/mcp_policy.py` names
only the tools ruled internal (`INTERNAL_TOOLS`): a `tools/list` result has
them removed, and a `tools/call` for one receives a JSON-RPC error before
crossing the tunnel. A tool that is to stay internal is named there in the
same work that adds it. A client reads the tool list when its session starts,
so a running session sees a new tool after a restart.

`ai_propose_ping` creates a proposal that becomes a ping only when a person
approves it on the alarm dashboard; the decision tool remains internal.

## Authority for actions

Reading monitoring information requires an account. Acting on the production
system requires authority, carried by two attributes on the account:

    eic      unset | true | false           observed
    rights   unset | read | basic | ops     granted

An account may act when `rights` is not `read` and either `eic` is true or
`rights` is `basic` or `ops`.

The two are separate because they have different owners. `eic` records GitHub
organization membership and is written only by swf-remote's sign-in sweep.
`rights` records a decision and is written only by a person, on the User admin
page. Neither writes the other's field, so provenance needs no marker: a grant
survives every subsequent sign-in, and someone who leaves the organization
loses access at their next sign-in without anyone acting. `rights: read` is an
explicit refusal that outranks membership, and is the way to stop an
organization member from acting.

Each level names what its holder may do rather than what they may not, because
a person reads their own standing on their account page.

An account with no GitHub identity carries no `eic`, there being nothing to
observe; its access is a `rights` grant, established inside the BNL
authentication perimeter through the account sync from `pandaserver02`.

Authority is a property of the account rather than of the request, and it is
held in swf-monitor beside the identity that component already establishes
from `X-Remote-User`. One rule therefore covers both faces: a person reaching
swf-monitor directly inside the perimeter is judged as one arriving through
this proxy.

swf-remote observes and records; it does not enforce. GitHub sign-in happens
here, so this is the only component that can ask GitHub the question. It asks
at every sign-in, using the signed-in person's own token against the
organization membership endpoint, and records the answer together with the
GitHub login it was made against — several accounts carry a Django username
unlike their GitHub login, and the account pages show which identity was
tested. The `read:org` scope is required for that call: organization
membership is private by default, and without the scope a member is
indistinguishable from a non-member.

Every GitHub sign-in ends in one of two writes: the observation, accepted by
swf-monitor, or a report that the check reached no answer (no stored OAuth
token, GitHub unanswered, the write refused). The report leaves the stored
`eic` alone rather than recording a negative and revoking an account that
still holds its access. It is surfaced three ways: a red "membership not
checked" beside the username in the nav, swf-monitor's record (its
`authority_check` alarm, User admin page and the person's account page), and
the log at ERROR. The next completed check clears it.

The username in the nav links to the Account tab of the account page, which
states the GitHub login the account signed in with, whether it is an `eic`
member and when that was checked, a failed check with its reason, and for a
non-member the joining procedure. The nav marker reads the latest check from
`authority_status`, kept here so it costs no call upstream.
OAuth tokens are stored for the check (`SOCIALACCOUNT_STORE_TOKENS`); from the
9/9 backfill to 2026-09-25 they were not, and every sign-in skipped the check
without a word. `scripts/backfill_authority.py --eic-only --apply`
re-observes every GitHub account and writes `eic` alone.

Enforcement belongs to swf-monitor and is described there. It applies to
requests made by a person: a browser session, or a tunnel identity resolving to
a human account. Machine traffic authenticated by a service token is a separate
population, gated already by holding the token, and is not subject to it. That
population is most of the write traffic — agent logging, agent heartbeats and
host reports run to thousands of POSTs a day and carry no person at all — and
subjecting it to an organization requirement would deny it silently. A request
whose authentication cannot be positively recognised as a service is treated as
a person, so the exemption cannot itself become the opening.

Within that population two rules apply: requests that change state — POST,
PATCH, PUT, DELETE — require authority, while the safe methods do not; and
reaching the production operations agent requires authority whatever method
triggered it, since that agent's documented trigger pattern includes a GET that
publishes a message. Both default to refusing, so a capability nobody has
classified is protected rather than exposed.

Someone who signs in without authority reaches all the monitoring information
and is refused the actions, with the organization's joining procedure given in
the refusal.

## Sessions

A session lasts 14 days and the window rolls: each request extends expiry, so
continued use keeps a person signed in and only inactivity ends the session.
Django writes the session record only when the session is non-empty, so
anonymous traffic adds no database write. Expired records are not reaped
automatically; `manage.py clearsessions` removes them.

## Component responsibilities

### swf-remote

- Enforces the policy, in `swf_remote_project/login_wall.py`. Enforcement
  belongs here because a request refused at this boundary never crosses the
  tunnel, whereas the same rule applied upstream would admit the traffic
  before rejecting it.
- Runs the check as middleware. `remote_app/urls.py` ends in catch-all proxy
  routes so that new swf-monitor pages need no route definition here; a
  per-view decorator would leave each of them unprotected.
- Authenticates Django users, by local credential or GitHub sign-in, and
  forwards only locally established user identity to swf-monitor.
- Requires a name of every signed-in browser session, in
  `swf_remote_project/name_wall.py`, and posts each account's name to
  swf-monitor (`remote_app/names.py`).
- Authenticates headless clients by per-user token
  (`remote_app/token_auth.py`), resolving the token to the same user
  identity before the wall runs.
- Adds trusted tunnel metadata for traffic correlation: `X-Remote-Access`,
  `X-Remote-Request-ID`, `X-Remote-Client`, and `X-Remote-User-Agent`. The
  anonymous client identifier is a signed observability cookie and grants no
  access.

### swf-monitor

- Owns the expensive page and data construction paths.
- Establishes user identity from `X-Remote-User`, through
  `TunnelAuthMiddleware`, and treats a request without that header as
  anonymous. Tunnel metadata is trusted only on localhost requests arriving
  through the SSH tunnel. `X-Remote-Access` carries the classification;
  `X-Remote-User` alone establishes identity.
- Needs no change for this policy. Its own users, reaching it directly inside
  the firewall, are unaffected.

## Observability

A Snapper `traffic` scope records anonymous and authenticated request rates,
policy denials, upstream concurrency, response size, route-family fan-out, and
crawler exclusions. Time cuts provide source, account or anonymous identity,
User-Agent, route family, and requested-path drilldown.

A CAPCOM `swf-traffic` state reports whether the policy is operating normally,
linking to the Snapper traffic report. The policy is healthy when no anonymous
request reaches a proxied surface and upstream concurrency stays below the
capacity signed-in users require.

## Public cached access

Anonymous access to cached monitoring information, rather than to nothing, is
a possible later relaxation. It would return an existing cached result to an
anonymous request while reserving live computation and cache refreshes to
signed-in users, and would restore public visibility of monitoring
information without restoring the load that made sign-in necessary.

It depends on conditions that do not hold today. The cache would have to cover
the expensive surfaces rather than selected products, cache keys would have to
be bounded and canonical so that arbitrary query parameters cannot create
entries or turn a miss into live work, expiry would have to retain the last
usable public result for stale service, and no authenticated or personalized
content could enter a public cached representation. Enforcement would move to
swf-monitor, which owns the caches, at the cost of admitting the traffic to
the tunnel before answering it.

## Contingency for anonymous load

The landing page is local and inexpensive, so anonymous traffic no longer
reaches the tunnel regardless of volume. If anonymous request volume later
burdens swf-remote or the ingress itself,
[Anubis](https://github.com/TecharoHQ/anubis) is the preferred contingency at
the public ingress. It applies an automatic JavaScript proof-of-work challenge
and a signed pass cookie, requiring little user interaction but adding an
ingress service, policy, signing key, state, and monitoring burden. It would
apply to anonymous traffic only; signed-in users and service identities bypass
it, and static assets, health endpoints, crawler policy files, and the login
path remain reachable without the challenge.
