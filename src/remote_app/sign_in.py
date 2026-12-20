"""Sign-in for an instance that shares another instance's accounts.

The development instance (/dev) has the production database and secret key, so
a production session is valid on it, but the browser sends the production
session cookie only to addresses under /prod. settings.LOGIN_URL is therefore
under that mount, /prod/dev-login/, and is served by the development instance:
it reads the production session there and returns the same session in its own
cookie, scoped to /dev. A visitor who is not signed in goes through the
production login page and comes back.

Both cookies name one session: signing out of either instance signs out of
both. See docs/development-instance.md.
"""

from importlib import import_module
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user
from django.http import HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt


def _destination(request):
    """The requested return address if it is a page of this instance, else its front page."""
    home = settings.FORCE_SCRIPT_NAME + '/'
    target = request.GET.get('next', '')
    if (target.startswith(home) and '..' not in target.split('?', 1)[0].split('/')
            and url_has_allowed_host_and_scheme(target, allowed_hosts=None)):
        return target
    return home


def hand_over(request):
    """Take over the signed-in session, or send the visitor to sign in first."""
    target = _destination(request)
    store = import_module(settings.SESSION_ENGINE).SessionStore
    # SessionMiddleware writes request.session to this instance's own cookie.
    request.session = store(request.COOKIES.get(settings.SIGN_IN_COOKIE_NAME))
    if get_user(request).is_authenticated:
        response = HttpResponseRedirect(target)
    else:
        request.session = store()
        back = settings.LOGIN_URL + '?' + urlencode({'next': target})
        response = HttpResponseRedirect(
            f'{settings.SIGN_IN_MOUNT}/accounts/login/?' + urlencode({'next': back}))
    response['Cache-Control'] = 'no-store'
    return response


@csrf_exempt
def to_hand_over(request):
    """Send this instance's own login addresses to the hand-over."""
    return HttpResponseRedirect(
        settings.LOGIN_URL + '?' + urlencode({'next': _destination(request)}))
