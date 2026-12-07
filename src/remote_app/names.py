"""A person's name on the account: taken from GitHub, else entered by the person.

A convener's approval of a production request is recorded with the approver's
name, so an account that acts must carry one. The name is the Django user's
first and last name, both required. It reaches an account three ways:

    GitHub profile   read from the stored profile at account creation (allauth)
                     and again at every sign-in while the account has none
    the person       entered on the name page, to which the name wall
                     (swf_remote_project/name_wall.py) sends every signed-in
                     browser session whose account has none
    swf-monitor      the names of an account provisioned by sync_users

A name a person entered is never overwritten from GitHub.

swf-monitor records approvals, so each name is posted there: when it is
entered or taken from GitHub, at every sign-in, and by `manage.py sync_names`
for every account at once. The post is made as the authority service identity,
like the membership write, and a refused or failed post never holds the person
up: the name is kept here and posted again at the next sign-in.

See docs/live-data-access.md, Names.
"""
from __future__ import annotations

import logging

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from . import monitor_client

logger = logging.getLogger(__name__)

# The name page, relative to the application root: routed in urls.py and left
# open by the name wall.
PAGE = 'account/name/'

NAME_PATH = '/api/user-name/'
MAX_LENGTH = 150   # auth.User first_name and last_name


def clean(value) -> str:
    """A name as stored: surrounding and repeated whitespace removed."""
    return ' '.join(str(value or '').split())


def registered(user) -> bool:
    """Whether the account carries both a first and a last name."""
    return bool(clean(user.first_name) and clean(user.last_name))


def fault(first: str, last: str) -> str:
    """Why an entered name is refused, or '' when it is accepted."""
    for label, value in (('first', first), ('last', last)):
        if not value:
            return f'Enter your {label} name.'
        if len(value) > MAX_LENGTH:
            return f'Your {label} name is longer than {MAX_LENGTH} characters.'
        if not any(c.isalpha() for c in value):
            return f'Your {label} name must contain letters.'
    return ''


def github_name(user) -> tuple[str, str]:
    """The first and last name in the account's stored GitHub profile.

    Split at the first space, as allauth splits it at account creation. Either
    part may be empty: a profile with no name, or with a single word.
    """
    try:
        from allauth.socialaccount.models import SocialAccount
        account = (SocialAccount.objects
                   .filter(user=user, provider='github')
                   .order_by('-id')
                   .first())
    except Exception as e:
        logger.error(f"names: reading the GitHub profile of {user}: {e}")
        return '', ''
    name = clean((account.extra_data or {}).get('name')) if account else ''
    first, _, last = name.partition(' ')
    return first[:MAX_LENGTH], last[:MAX_LENGTH]


def record_upstream(user) -> bool:
    """Post the account's name to swf-monitor, which records approvals."""
    from .authority import SERVICE_USER
    result = monitor_client._post(
        NAME_PATH,
        {'username': user.username,
         'first_name': clean(user.first_name),
         'last_name': clean(user.last_name)},
        as_user=SERVICE_USER,
    )
    if not isinstance(result, dict) or result.get('error'):
        logger.error(f"names: posting the name of {user.username} to swf-monitor "
                     f"failed: {result.get('error') if isinstance(result, dict) else result!r}")
        return False
    return True


def enter(user, first: str, last: str, source: str) -> None:
    """Set the account's name and post it upstream. The caller has checked it."""
    user.first_name, user.last_name = first, last
    user.save(update_fields=['first_name', 'last_name'])
    logger.info(f"names: {user.username} named from {source}")
    record_upstream(user)


def adopt_github(user) -> bool:
    """Give an account without a name the one in its GitHub profile, if whole."""
    first, last = github_name(user)
    if fault(first, last):
        return False
    enter(user, first, last, 'the GitHub profile')
    return True


@receiver(user_logged_in)
def name_on_sign_in(sender, request, user, **kwargs):
    """At every sign-in, local or GitHub: take a missing name from GitHub, and
    post the name the account holds. An account still without one meets the
    name wall at its first page."""
    try:
        if registered(user):
            record_upstream(user)
        else:
            adopt_github(user)
    except Exception as e:
        # Sign-in must not fail because this did; the wall still asks.
        logger.error(f"names: on sign-in of {user}: {type(e).__name__}: {e}")
