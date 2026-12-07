"""Hold a signed-in person at the name page until the account has a name.

An approval is recorded with the approver's name, so no browser session acts,
or reads, on an account without one (remote_app/names.py). The name comes from
the GitHub profile where it gives one; otherwise the person enters it, once.

Like the login wall this is middleware, and for the same reason: the catch-all
proxy routes would escape a per-view rule. It runs after the login wall and
touches only an authenticated session:

- A request authenticated by a per-user token is a headless client, which
  cannot fill in a form; it passes. The person named the account, or will, in
  a browser.
- An anonymous request on an open path has no account to name; it passes.
- Signing in and out, and static assets, stay reachable, as does the name
  page itself.

A page navigation is redirected to the name page and returns to where it was
going. Any other request (a script's fetch, a form post) gets a 403 with the
address of the name page, since a redirect would hand it HTML it cannot use.
"""

from urllib.parse import quote

from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

from remote_app import names


class NameWallMiddleware:

    OPEN_PREFIXES = ('/accounts/', '/static/')
    NAME_PAGE = '/' + names.PAGE

    def __init__(self, get_response):
        self.get_response = get_response

    def is_open(self, path):
        return path == self.NAME_PAGE or path.startswith(self.OPEN_PREFIXES)

    def __call__(self, request):
        user = request.user
        if (user.is_authenticated
                and not getattr(request, 'token_auth', False)
                and not self.is_open(request.path_info)
                and not names.registered(user)
                and not names.adopt_github(user)):
            return self.ask(request)
        return self.get_response(request)

    def ask(self, request):
        page = reverse('monitor_app:account_name')
        from_page = (request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                     or 'text/html' not in request.headers.get('Accept', ''))
        if from_page:
            # A script's request from a page already open: HTML is no use to it.
            return JsonResponse({
                'error': 'Your account has no name on record. Enter it to continue.',
                'name_url': request.build_absolute_uri(page),
            }, status=403)
        if request.method in ('GET', 'HEAD'):
            return redirect(f'{page}?next={quote(request.get_full_path())}')
        return redirect(page)   # a form post: its page is reached again from the hub
