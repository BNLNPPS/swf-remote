"""
Django settings for swf-remote — external ePIC PanDA monitoring frontend.

Consumes swf-monitor REST endpoints via SSH tunnel.
"""

from pathlib import Path
from urllib.parse import urlsplit

from decouple import config

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('SWF_REMOTE_SECRET_KEY')
DEBUG = config('SWF_REMOTE_DEBUG', default=False, cast=bool)
ALLOWED_HOSTS = config('SWF_REMOTE_ALLOWED_HOSTS', default='localhost,127.0.0.1').split(',')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'allauth',
    'allauth.account',
    'allauth.socialaccount',
    # GitHub is the only provider. allauth calls this package family
    # "socialaccount"; that is its name for third-party OAuth, not an
    # indication that any consumer identity provider is enabled. A provider
    # absent from INSTALLED_APPS has no URL and no code path.
    'allauth.socialaccount.providers.github',
    'remote_app',
]

# django.contrib.sites is deliberately absent: allauth treats it as optional
# and resolves the host from the request, so the provider credentials live in
# settings rather than in a database row that has to be kept in step.

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'remote_app.branding.DevcloudBrandingMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Turns an swf-remote bearer token into request.user ahead of the login
    # wall (remote_app/token_auth.py).
    'remote_app.token_auth.TokenAuthMiddleware',
    'remote_app.proxy_identity.ProxyIdentityMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'swf_remote_project.expire_old_cookies.ExpireOldCookiesMiddleware',
    'allauth.account.middleware.AccountMiddleware',
    # After AuthenticationMiddleware and allauth, so request.user is populated
    # and the auth flows themselves are reachable.
    'swf_remote_project.login_wall.LoginWallMiddleware',
    # After the login wall: a signed-in browser session whose account has no
    # name is held at the name page (swf_remote_project/name_wall.py).
    'swf_remote_project.name_wall.NameWallMiddleware',
]

ROOT_URLCONF = 'swf_remote_project.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR / 'templates',                    # swf-remote overrides (base.html, etc.)
            BASE_DIR / 'monitor_templates',            # symlink to swf-monitor templates
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'swf_remote_project.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('SWF_REMOTE_DB_NAME', default='swf_remote'),
        'USER': config('SWF_REMOTE_DB_USER', default='swf_remote'),
        'PASSWORD': config('SWF_REMOTE_DB_PASSWORD', default=''),
        'HOST': config('SWF_REMOTE_DB_HOST', default='localhost'),
        'PORT': config('SWF_REMOTE_DB_PORT', default='5432'),
    },
}

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'America/New_York'
USE_I18N = True
USE_TZ = True

# Subpath deployment (e.g. /prod on epic-devcloud.org)
FORCE_SCRIPT_NAME = config('SWF_REMOTE_FORCE_SCRIPT_NAME', default='') or None

STATIC_URL = config('SWF_REMOTE_STATIC_URL', default='/static/')
STATIC_ROOT = BASE_DIR.parent / 'staticfiles'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Cookie scoping — unique names prevent conflicts with other apps on same domain
# and between the production (/prod) and development (/dev) instances.
_subpath = FORCE_SCRIPT_NAME or ""
INSTANCE = _subpath.strip('/') or 'prod'
CSRF_COOKIE_PATH = _subpath or "/"
SESSION_COOKIE_PATH = _subpath or "/"
CSRF_COOKIE_NAME = f'csrftoken_{INSTANCE}'
SESSION_COOKIE_NAME = f'sessionid_{INSTANCE}'
SOURCE_COOKIE_NAME = f'swf_source_{INSTANCE}'

# An instance that sets a label marks its page titles [DEV]. The deployed
# revision, which deploy/deploy-dev.sh records in the release, is named in a
# header on every response (branding.py).
INSTANCE_LABEL = config('SWF_REMOTE_INSTANCE_LABEL', default='')
try:
    REVISION = (BASE_DIR.parent / 'REVISION').read_text().strip()
except OSError:
    REVISION = ''

# Rolling session window: each request pushes expiry back out to
# SESSION_COOKIE_AGE, so someone who keeps using the site stays signed in and
# only genuine inactivity expires them. Django writes the session row only
# when the session is non-empty, so anonymous traffic costs no write.
# Expired rows are not reaped automatically; clearsessions handles that.
SESSION_SAVE_EVERY_REQUEST = True

# Behind Apache reverse proxy
USE_X_FORWARDED_HOST = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# Authentication
LOGIN_URL = 'login'
# An instance with a sign-in mount has no sign-in of its own: it takes over the
# session of the instance at that mount, which shares its database and secret
# key. The address is under that mount so that the browser sends the session
# cookie there (remote_app/sign_in.py, docs/development-instance.md).
SIGN_IN_MOUNT = config('SWF_REMOTE_SIGN_IN_MOUNT', default='').rstrip('/')
if SIGN_IN_MOUNT:
    LOGIN_URL = f'{SIGN_IN_MOUNT}/{INSTANCE}-login/'
    SIGN_IN_COOKIE_NAME = f"sessionid_{SIGN_IN_MOUNT.strip('/')}"
LOGIN_REDIRECT_URL = 'monitor_app:prod_home'
LOGOUT_REDIRECT_URL = 'monitor_app:home'

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
]

# GitHub sign-in. An account is created on first sign-in, so collaborators
# need no locally provisioned username or password. Signing in confers no
# privilege beyond an ordinary account: it establishes an identity that
# outlives a request, which anonymous traffic cannot supply. Access policy is
# enforced in login_wall.py — see docs/live-data-access.md.
SOCIALACCOUNT_ONLY = False
SOCIALACCOUNT_AUTO_SIGNUP = True
# Signing in with GitHub on an address that already has an account signs into
# that account and links it, rather than stopping at a signup form. The match
# is against verified EmailAddress rows, so an account is reachable this way
# only once it has been marked verified — see docs/live-data-access.md.
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True
SOCIALACCOUNT_EMAIL_REQUIRED = False
# Must be set explicitly: it otherwise follows EMAIL_REQUIRED above, and when
# off the provider's /user/emails call is skipped entirely. Without that call
# no address arrives marked verified, and email authentication — which
# considers verified provider addresses only — can never match an account.
SOCIALACCOUNT_QUERY_EMAIL = True
SOCIALACCOUNT_EMAIL_VERIFICATION = 'none'
ACCOUNT_EMAIL_VERIFICATION = 'none'
# Provider sign-in is reached by POST from the login page, so a third party
# cannot start the flow with a bare link.
SOCIALACCOUNT_LOGIN_ON_GET = False
# Keep each GitHub OAuth token: the sign-in sweep (remote_app/authority.py)
# resolves `eic` membership with the person's own read:org token. allauth 65
# stores none by default, and without one the sweep has nothing to ask with
# (2026-09-25: no membership written for any sign-in after the 9/9 backfill).
SOCIALACCOUNT_STORE_TOKENS = True
# Identities that carry trust to swf-monitor over the tunnel, and so must
# never become a person's account name. GitHub logins are otherwise adopted as
# Django usernames on first sign-in, and a proxied request is identified to
# swf-monitor by that username — a collaborator registering one of these on
# GitHub would arrive upstream wearing a service identity. allauth refuses a
# blacklisted name and generates a suffixed one instead.
ACCOUNT_USERNAME_BLACKLIST = [
    'swf-remote-authority',
    'swf-remote-proxy',
    'swf-remote-sync',
    'swf-sweeper',
    'swf-alarms',
]

SOCIALACCOUNT_PROVIDERS = {
    'github': {
        'APP': {
            'client_id': config('SWF_REMOTE_GITHUB_CLIENT_ID', default=''),
            'secret': config('SWF_REMOTE_GITHUB_SECRET', default=''),
            'key': '',
        },
        # read:org resolves `eic` organization membership, including private
        # membership, which is GitHub's default — without it a member reads
        # as a non-member. user:email is what makes GitHub report whether an
        # address is verified, which email authentication requires before it
        # will match an account. See docs/live-data-access.md.
        'SCOPE': ['read:user', 'user:email', 'read:org'],
    },
}

# GitHub organization whose membership carries authority for actions against
# the production system. Resolved at sign-in and recorded on the account in
# swf-monitor; swf-remote does not enforce on it.
EIC_ORG = config('SWF_REMOTE_EIC_ORG', default='eic')

# swf-monitor REST base URL (via SSH tunnel to pandaserver02)
SWF_MONITOR_URL = config('SWF_REMOTE_MONITOR_URL', default='https://localhost:18443/swf-monitor')
# The monitor's own mount path (/swf-monitor), which its pages carry in links
# and redirects and which the proxy rewrites to this instance's path.
SWF_MONITOR_ROOT = urlsplit(SWF_MONITOR_URL).path.rstrip('/')
SWF_TEAMCOMMS_SERVICE_TOKEN = config('SWF_TEAMCOMMS_SERVICE_TOKEN', default='')
_teamcomms_token_file = config('SWF_TEAMCOMMS_SERVICE_TOKEN_FILE', default='')
if _teamcomms_token_file:
    try:
        SWF_TEAMCOMMS_SERVICE_TOKEN = Path(_teamcomms_token_file).read_text().strip()
    except OSError:
        import logging
        logging.getLogger(__name__).error('TeamComms service credential file is unavailable')
        SWF_TEAMCOMMS_SERVICE_TOKEN = ''

# Service token for the SSE stream proxy hop (monitor_client.stream_sse). The
# monitor's SSE endpoint honors Authorization: Token, not the X-Remote-User the
# HTML proxy uses, so this is provisioned separately on ec2dev. See
# swf-monitor/docs/SSE_PUSH.md.
SWF_MONITOR_TOKEN = config('SWF_REMOTE_MONITOR_TOKEN', default='')
