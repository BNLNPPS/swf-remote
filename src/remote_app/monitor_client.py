"""
REST client for swf-monitor via SSH tunnel.

Two modes:
- proxy(): forwards a Django request to swf-monitor and returns raw bytes/content-type.
  Used for DataTables AJAX and filter-counts (browser views).
- _get(): fetches clean JSON dicts. Used by MCP tools (future).
"""

import logging
import re
import uuid
from urllib.parse import urlsplit

import httpx
from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, StreamingHttpResponse
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)

TIMEOUT = 30
UPSTREAM_HEADERS = {'Host': 'pandaserver02.sdcc.bnl.gov'}

# Crawlers are denied the entire proxied surface rather than trusted to
# honor robots.txt: every crawler hit costs a full page render on
# swf-monitor through the tunnel (GPTBot alone reached ~80k requests/day,
# July 2026), and a wrong-path Disallow went unnoticed for five days —
# the block must not depend on the disallow list being right.
CRAWLER_UA_TOKENS = (
    'GoogleOther',
    'Googlebot',
    'Google-Extended',
    'Google-CloudVertexBot',
    'bingbot',
    'Applebot',
    'DuckDuckBot',
    'DuckAssistBot',
    'YandexBot',
    'PetalBot',
    'Bytespider',
    'GPTBot',
    'ChatGPT-User',
    'OAI-SearchBot',
    'ClaudeBot',
    'Claude-SearchBot',
    'Claude-User',
    'anthropic-ai',
    'PerplexityBot',
    'Perplexity-User',
    'CCBot',
    'DotBot',
    'SemrushBot',
    'AhrefsBot',
    'MJ12bot',
    'BLEXBot',
    'DataForSeoBot',
    'Baiduspider',
    'Amazonbot',
    'FacebookBot',
    'facebookexternalhit',
    'meta-externalagent',
    'meta-externalfetcher',
    'Twitterbot',
    'LinkedInBot',
    'Slackbot',
    'Discordbot',
    'TelegramBot',
    'archive.org_bot',
    'ia_archiver',
    'Sogou',
    'Exabot',
    'Qwantbot',
    'YouBot',
    'cohere-ai',
    'Diffbot',
    'ImagesiftBot',
    'MauiBot',
    'SeznamBot',
)


def crawler_denial(request):
    """Return a 403 HttpResponse if the request is from a known crawler,
    else None."""
    ua = request.META.get('HTTP_USER_AGENT', '')
    if any(token.lower() in ua.lower() for token in CRAWLER_UA_TOKENS):
        return HttpResponse(
            'Automated crawlers may not access this site.\n',
            status=403,
            content_type='text/plain',
        )
    return None

# Replace upstream's <div class="nav-auth">...</div> block with a locally-
# rendered fragment so account/login/logout actions resolve to swf-remote
# (devcloud) URLs, not upstream BNL URLs. Devcloud has its own user table.
NAV_AUTH_RE = re.compile(rb'<div class="nav-auth">.*?</div>', re.DOTALL)
ABSOLUTE_URL_RE = re.compile(rb'https?://[^\s"\'<>]+')

UPSTREAM_ROOT = settings.SWF_MONITOR_ROOT.encode() + b'/'
PRESERVED_UPSTREAM_ROOT = b'/\x00SWF_MONITOR_ROOT\x00/'

PROXIED_REDIRECT_ROOTS = (
    '/pcs/', '/panda/', '/ai/', '/help/', '/logs/', '/alarms/', '/snapper/',
)


def _local_redirect_location(location):
    """Rewrite an upstream proxied-page redirect to the local mount point."""
    parsed = urlsplit(location or '')
    if parsed.scheme or parsed.netloc:
        return ''
    upstream_prefix = settings.SWF_MONITOR_ROOT
    if not parsed.path.startswith(upstream_prefix + '/'):
        return ''
    proxied_path = parsed.path[len(upstream_prefix):]
    if proxied_path.startswith('/prod/'):
        # The upstream production namespace is the local mount root:
        # /swf-monitor/prod/X -> /prod/X, not /prod/prod/X, and
        # /swf-monitor-dev/prod/X -> /dev/X.
        proxied_path = proxied_path[len('/prod'):]
    elif not proxied_path.startswith(PROXIED_REDIRECT_ROOTS):
        return ''
    target = f"{(settings.FORCE_SCRIPT_NAME or '').rstrip('/')}{proxied_path}"
    if parsed.query:
        target += f'?{parsed.query}'
    if parsed.fragment:
        target += f'#{parsed.fragment}'
    return target


def _rewrite_upstream_paths(body):
    """Map relative swf-monitor paths onto the local devcloud mount.

    The upstream root is the path of the configured monitor URL, so each
    instance rewrites the links of its own monitor alone.

    Absolute URLs are references to their named host and must remain intact;
    in particular, a GitHub repository named ``swf-monitor`` is not an
    upstream application path. The upstream ``prod/`` namespace is already
    represented by devcloud's ``/prod`` mount and is therefore collapsed.
    """
    prefix = (settings.FORCE_SCRIPT_NAME or '').rstrip('/').encode()
    local_root = prefix + b'/'

    def preserve_absolute(match):
        return match.group(0).replace(
            UPSTREAM_ROOT, PRESERVED_UPSTREAM_ROOT)

    body = ABSOLUTE_URL_RE.sub(preserve_absolute, body)
    body = body.replace(UPSTREAM_ROOT + b'prod/', local_root)
    body = body.replace(UPSTREAM_ROOT, local_root)
    # Django's JS-string escaping renders the hyphen as the unicode
    # escape sequence u002D inside <script> contexts (e.g. the schema
    # URL Swagger UI fetches), which the plain byte pattern misses.
    body = body.replace(UPSTREAM_ROOT.replace(b'-', b'\\u002D'), local_root)
    return body.replace(PRESERVED_UPSTREAM_ROOT, UPSTREAM_ROOT)


def _base():
    return settings.SWF_MONITOR_URL.rstrip('/')


def _safe_header(value, limit=512):
    """Return a bounded printable-ASCII value for a tunnel header."""
    return re.sub(r'[^\x20-\x7e]', '?', str(value or ''))[:limit]


def _proxy_headers(request, service_user=None):
    """Build the trusted identity and correlation headers for swf-monitor."""
    headers = dict(UPSTREAM_HEADERS)
    if hasattr(request, 'user') and request.user.is_authenticated:
        headers['X-Remote-User'] = request.user.username
        headers['X-Remote-Access'] = 'user'
    elif service_user:
        # Some read-open APIs require an upstream compatibility identity. It
        # does not turn the originating anonymous browser into an authenticated
        # user for live-data/cache policy decisions.
        headers['X-Remote-User'] = service_user
        headers['X-Remote-Access'] = 'anonymous'
    else:
        headers['X-Remote-Access'] = 'anonymous'

    request_id = getattr(request, 'swf_request_id', '') or uuid.uuid4().hex
    source_id = getattr(request, 'swf_source_id', '')
    headers['X-Remote-Request-ID'] = _safe_header(request_id, 64)
    if source_id:
        headers['X-Remote-Client'] = _safe_header(source_id, 64)
    user_agent = request.META.get('HTTP_USER_AGENT', '')
    if user_agent:
        headers['X-Remote-User-Agent'] = _safe_header(user_agent)
    return headers


def stream_sse(request, path):
    """Stream an SSE endpoint from swf-monitor to the caller without buffering.

    Unlike proxy() — which reads the full body and rewrites URLs, impossible for
    an open-ended text/event-stream — this opens a streaming upstream request and
    relays chunks as they arrive, for the life of the connection. Authenticated by
    a service token (the SSE endpoint honors Authorization: Token, not the
    X-Remote-User the HTML proxy uses). Failures surface as an SSE 'error' event,
    never a silent dead stream. See swf-monitor/docs/SSE_PUSH.md.
    """
    url = f"{_base()}{path}"
    headers = _proxy_headers(request)
    if getattr(settings, 'SWF_MONITOR_TOKEN', ''):
        headers['Authorization'] = f"Token {settings.SWF_MONITOR_TOKEN}"
    # read timeout > the relay's ~30s heartbeat: a healthy stream never trips it,
    # but a dead upstream is reclaimed rather than leaking a mod_wsgi worker.
    timeout = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)

    def event_stream():
        try:
            with httpx.stream('GET', url, params=request.GET.dict(),
                              headers=headers, verify=False, timeout=timeout) as upstream:
                if upstream.status_code != 200:
                    detail = upstream.read().decode('utf-8', 'replace')[:300]
                    logger.error(f"SSE upstream {upstream.status_code} from {url}: {detail}")
                    yield f"event: error\ndata: upstream {upstream.status_code}\n\n".encode()
                    return
                for chunk in upstream.iter_raw():
                    yield chunk
        except Exception as e:
            logger.error(f"SSE stream proxy error for {url}: {e}")
            yield b"event: error\ndata: stream proxy error\n\n"

    resp = StreamingHttpResponse(event_stream(), content_type='text/event-stream')
    resp['Cache-Control'] = 'no-cache'
    resp['X-Accel-Buffering'] = 'no'
    return resp


def proxy(request, path, service_user=None):
    """Proxy a request to swf-monitor, return an HttpResponse.

    Forwards HTTP method, query parameters, request body, and authenticated
    user identity (via X-Remote-User header). Returns the upstream response
    as-is (content-type, status code, body) with URL rewriting.

    service_user: fallback identity injected as X-Remote-User when no Django
    user is authenticated. Use for service-to-service endpoints that the
    upstream requires IsAuthenticated on (e.g. /api/panda/* viewsets).
    """
    denial = crawler_denial(request)
    if denial is not None:
        return denial
    url = f"{_base()}{path}"
    params = request.GET.dict()
    headers = _proxy_headers(request, service_user=service_user)
    # Pass a client bearer/token Authorization through for upstream
    # validation (the validation-results POST authenticates by DRF token
    # at swf-monitor, not by swf-remote session).
    auth = request.headers.get('Authorization')
    if auth:
        headers['Authorization'] = auth

    method = request.method.upper()
    try:
        if method == 'GET':
            resp = httpx.get(url, params=params, timeout=TIMEOUT,
                             verify=False, headers=headers)
        elif method in ('POST', 'PATCH', 'PUT'):
            ct = request.content_type or 'application/octet-stream'
            headers['Content-Type'] = ct
            resp = httpx.request(method, url, params=params, content=request.body,
                                 timeout=TIMEOUT, verify=False, headers=headers)
        elif method == 'DELETE':
            resp = httpx.delete(url, params=params, timeout=TIMEOUT,
                                verify=False, headers=headers)
        else:
            return HttpResponse(
                f'{{"error": "Method {method} not supported"}}',
                status=405, content_type='application/json',
            )

        # Normal form POSTs redirect back to another proxied page. Rewrite
        # those known local paths across the mount boundary. Authentication
        # and foreign redirects remain unforwardable: swf-monitor's login and
        # auth domains have no devcloud analogue.
        if 300 <= resp.status_code < 400:
            loc = resp.headers.get('location', '<no Location>')
            local_loc = _local_redirect_location(loc)
            if local_loc:
                logger.info(
                    f"Rewriting upstream redirect {resp.status_code} from "
                    f"{url}: {loc} → {local_loc}"
                )
                redirected = HttpResponse(status=resp.status_code)
                redirected['Location'] = local_loc
                return redirected
            logger.warning(
                f"Unforwardable upstream redirect {resp.status_code} from "
                f"{url} → {loc}"
            )
            return HttpResponse(
                f"Upstream swf-monitor returned {resp.status_code} redirecting "
                f"to {loc}. swf-remote cannot relay this redirect across the "
                f"proxy boundary. If this was a protected view, ensure you are "
                f"logged in; otherwise this is a swf-remote bug — please report.",
                status=502, content_type='text/plain',
            )
        body = resp.content
        ct = resp.headers.get('content-type', 'application/json')
        # Rewrite upstream paths to match our mount point.
        # /swf-monitor/X → {SCRIPT_NAME}/X (e.g. /prod/X)
        # Preserve absolute URLs to external hosts (e.g. pandaserver02).
        prefix = (settings.FORCE_SCRIPT_NAME or '').encode()
        if UPSTREAM_ROOT in body:
            body = _rewrite_upstream_paths(body)
        # Force production mode — devcloud has no testbed toggle
        if b'navMode' in body:
            body = body.replace(
                b"localStorage.getItem('navMode')",
                b"'production'",
            )
        # Replace upstream's nav-auth section with a locally-rendered fragment.
        # Account management is autonomous on devcloud — login/logout/account
        # all resolve to local URLs against the local user table.
        if b'<div class="nav-auth">' in body:
            local_auth = render_to_string(
                'monitor_app/_nav_auth.html', request=request,
            ).encode('utf-8')
            body = NAV_AUTH_RE.sub(lambda m: local_auth, body, count=1)
        # Rewrite pandaserver-doma.cern.ch trf links through our text proxy
        if b'pandaserver-doma.cern.ch/trf/' in body:
            body = body.replace(b'href="https://pandaserver-doma.cern.ch/trf/', b'href="' + prefix + b'/panda/view-text/?url=https://pandaserver-doma.cern.ch/trf/')
            body = body.replace(b'href=\\"https://pandaserver-doma.cern.ch/trf/', b'href=\\"' + prefix + b'/panda/view-text/?url=https://pandaserver-doma.cern.ch/trf/')
        response = HttpResponse(body, status=resp.status_code, content_type=ct)
        # Downloads keep their upstream filename and attachment disposition.
        if 'content-disposition' in resp.headers:
            response['Content-Disposition'] = resp.headers['content-disposition']
        # A swf-monitor view that may be read cross-origin says so itself.
        if 'access-control-allow-origin' in resp.headers:
            response['Access-Control-Allow-Origin'] = resp.headers['access-control-allow-origin']
        return response
    except httpx.ConnectError as e:
        logger.error(f"Cannot reach swf-monitor at {url}: {e}")
        return HttpResponse(
            '{"error": "Cannot reach swf-monitor (tunnel down?)"}',
            status=502, content_type='application/json',
        )
    except Exception as e:
        logger.error(f"Proxy to {url} failed: {e}")
        return HttpResponse(
            f'{{"error": "{e}"}}',
            status=502, content_type='application/json',
        )


# ── The monitor's nav for natively rendered pages ───────────────────────────
#
# swf-remote holds no nav markup of its own. A page it renders itself
# (base.html) takes the nav element from the monitor's production hub,
# fetched through the tunnel with no identity, rewritten like every proxied
# page, and cached for NAV_TTL seconds. The last fetched copy is kept so a
# tunnel outage leaves the nav in place. See README, Local vs proxied pages.

NAV_RE = re.compile(rb'<nav>.*?</nav>', re.DOTALL)
NAV_ACTIVE_RE = re.compile(rb'\s*\bnav-active\b')
NAV_ONCLICK_RE = re.compile(rb'\s*onclick="[^"]*"')
NAV_CACHE_KEY = 'monitor_nav'
NAV_LAST_KEY = 'monitor_nav_last'
NAV_TTL = 60


def _fetch_nav():
    """Return the monitor hub's nav element with local URLs, or None."""
    url = f"{_base()}/prod/"
    headers = dict(UPSTREAM_HEADERS)
    headers['X-Remote-Access'] = 'anonymous'
    try:
        resp = httpx.get(url, timeout=TIMEOUT, verify=False, headers=headers)
    except Exception as e:
        logger.error(f"Monitor nav fetch from {url} failed: {e}")
        return None
    if resp.status_code != 200:
        logger.error(f"Monitor nav fetch from {url}: HTTP {resp.status_code}")
        return None
    match = NAV_RE.search(resp.content)
    if not match:
        logger.error(f"Monitor nav fetch from {url}: no nav element in "
                     f"{len(resp.content)} bytes")
        return None
    nav = _rewrite_upstream_paths(match.group(0))
    # Active-item marks belong to the hub, and the mode-flip handlers to the
    # monitor's page script; neither applies on a natively rendered page.
    nav = NAV_ACTIVE_RE.sub(b'', nav)
    return NAV_ONCLICK_RE.sub(b'', nav)


def nav_html(request):
    """The nav for a natively rendered page, as bytes: the monitor's nav with
    swf-remote's auth controls, the same substitution proxied pages get."""
    nav = cache.get(NAV_CACHE_KEY)
    if nav is None:
        nav = _fetch_nav()
        if nav is not None:
            cache.set(NAV_CACHE_KEY, nav, NAV_TTL)
            cache.set(NAV_LAST_KEY, nav, None)
        else:
            nav = cache.get(NAV_LAST_KEY)
    local_auth = render_to_string(
        'monitor_app/_nav_auth.html', request=request).encode('utf-8')
    if nav is None:
        logger.error("Monitor nav unavailable and no earlier copy held; "
                     "rendering the auth controls alone")
        return b'<nav><span class="nav-spacer"></span>' + local_auth + b'</nav>'
    return NAV_AUTH_RE.sub(lambda m: local_auth, nav, count=1)


def _get(path, params=None, as_user=None):
    """GET request to swf-monitor, return parsed JSON dict.

    `as_user` sets X-Remote-User for TunnelAuthentication on endpoints that
    require auth (e.g. /api/users/). Pass a service username like
    'swf-remote-sync' when running from management commands without a
    Django request context.
    """
    url = f"{_base()}{path}"
    headers = dict(UPSTREAM_HEADERS)
    if as_user:
        headers['X-Remote-User'] = as_user
    try:
        resp = httpx.get(url, params=params, timeout=TIMEOUT, verify=False, headers=headers)
        resp.raise_for_status()
        return resp.json()
    except httpx.ConnectError as e:
        logger.error(f"Cannot reach swf-monitor at {url}: {e}")
        return {'error': 'Cannot reach swf-monitor (tunnel down?)'}
    except httpx.HTTPStatusError as e:
        logger.error(f"swf-monitor {e.response.status_code} for {url}")
        return {'error': f'Upstream error: {e.response.status_code}'}
    except Exception as e:
        logger.error(f"Request to {url} failed: {e}")
        return {'error': str(e)}


def _post(path, payload, as_user=None):
    """POST JSON to swf-monitor, return parsed JSON dict.

    `as_user` sets X-Remote-User for TunnelAuthentication, the same trust the
    proxy gives the tunnel. Used without a Django request context (sign-in
    hooks, the backfill), so it carries no correlation headers.
    """
    url = f"{_base()}{path}"
    headers = dict(UPSTREAM_HEADERS)
    headers['Content-Type'] = 'application/json'
    if as_user:
        headers['X-Remote-User'] = as_user
    try:
        resp = httpx.post(url, json=payload, timeout=TIMEOUT, verify=False,
                          headers=headers)
        resp.raise_for_status()
        return resp.json() if resp.content else {}
    except httpx.ConnectError as e:
        logger.error(f"Cannot reach swf-monitor at {url}: {e}")
        return {'error': 'Cannot reach swf-monitor (tunnel down?)'}
    except httpx.HTTPStatusError as e:
        logger.error(f"swf-monitor {e.response.status_code} for {url}: "
                     f"{e.response.text[:300]}")
        return {'error': f'Upstream error: {e.response.status_code}'}
    except Exception as e:
        logger.error(f"POST to {url} failed: {e}")
        return {'error': str(e)}


# ── Clean data accessors (for MCP, future) ──────────────────────────────────

def get_activity(**kwargs):
    return _get('/api/panda/activity/', kwargs)

def list_jobs(**kwargs):
    return _get('/api/panda/jobs/', kwargs)

def study_job(pandaid):
    return _get(f'/api/panda/jobs/{pandaid}/')

def diagnose_jobs(**kwargs):
    return _get('/api/panda/jobs/diagnose/', kwargs)

def error_summary(**kwargs):
    return _get('/api/panda/jobs/errors/', kwargs)

def list_tasks(**kwargs):
    return _get('/api/panda/tasks/', kwargs)

def get_task(jeditaskid):
    return _get(f'/api/panda/tasks/{jeditaskid}/')


# ── PCS data accessors ────────────────────────────────────────────────────

TAG_TYPE_MAP = {'p': 'physics-tags', 'e': 'evgen-tags', 's': 'simu-tags', 'r': 'reco-tags'}


def list_tags(tag_type, **kwargs):
    endpoint = TAG_TYPE_MAP.get(tag_type, f'{tag_type}-tags')
    return _get(f'/pcs/api/{endpoint}/', kwargs)


def get_tag(tag_type, tag_number):
    endpoint = TAG_TYPE_MAP.get(tag_type, f'{tag_type}-tags')
    return _get(f'/pcs/api/{endpoint}/{tag_number}/')


def list_datasets(**kwargs):
    return _get('/pcs/api/datasets/', kwargs)


def get_dataset(pk):
    return _get(f'/pcs/api/datasets/{pk}/')


def list_prod_configs(**kwargs):
    return _get('/pcs/api/prod-configs/', kwargs)


def get_prod_config(pk):
    return _get(f'/pcs/api/prod-configs/{pk}/')


# ── MCP relay ───────────────────────────────────────────────────────────────

MCP_TIMEOUT = 120


def proxy_mcp(request, subpath=''):
    """Relay one MCP JSON-RPC POST to swf-monitor's MCP endpoint as the
    signed-in user (docs/live-data-access.md, Tokens).

    The upstream headers are built here rather than copied from the request:
    the identity and correlation set from _proxy_headers, plus Accept and
    Content-Type. The caller's Authorization never crosses the tunnel; the
    monitor accepts the tunnel hop by X-Remote-User. Every tool the monitor
    registers is served except mcp_policy.INTERNAL_TOOLS: a tools/call for
    one of those is refused here and tools/list results have them removed.
    Otherwise status and body are
    returned untouched; the monitor emits external-face URLs for proxied
    callers, so nothing is rewritten.
    """
    from . import mcp_policy
    refused = mcp_policy.refuse_call(request.body)
    if refused is not None:
        return refused
    url = f"{_base()}/mcp/{subpath}"
    headers = _proxy_headers(request)
    headers['Accept'] = request.headers.get('Accept') or 'application/json, text/event-stream'
    headers['Content-Type'] = request.content_type or 'application/json'
    try:
        resp = httpx.post(url, params=request.GET.dict(), content=request.body,
                          headers=headers, timeout=MCP_TIMEOUT, verify=False)
    except httpx.ConnectError as e:
        logger.error(f"Cannot reach swf-monitor MCP at {url}: {e}")
        return HttpResponse(
            '{"error": "Cannot reach swf-monitor (tunnel down?)"}',
            status=502, content_type='application/json',
        )
    except Exception as e:
        logger.error(f"MCP relay to {url} failed: {e}")
        return HttpResponse(
            f'{{"error": "{e}"}}', status=502, content_type='application/json',
        )
    content_type = resp.headers.get('content-type', 'application/json')
    body = mcp_policy.filter_tools_list(resp.content, content_type)
    return HttpResponse(body, status=resp.status_code, content_type=content_type)
