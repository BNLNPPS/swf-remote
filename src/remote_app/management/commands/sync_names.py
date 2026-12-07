"""Bring every account's name into step: here, and in swf-monitor.

For each account without a name, take the one in its stored GitHub profile
where the profile gives a first and a last name. Then post every named
account's name to swf-monitor (remote_app/names.py). The accounts still
without a name are listed; each is asked for it at its next page.

Usage:
    python manage.py sync_names            # report only
    python manage.py sync_names --apply    # take the GitHub names and post
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from remote_app import names


class Command(BaseCommand):
    help = "Take missing names from GitHub profiles and post every name to swf-monitor"

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true',
                            help='write the names and post them; without it, report only')

    def handle(self, *args, **options):
        apply = options['apply']
        users = list(get_user_model().objects.order_by('username')
                     .only('username', 'first_name', 'last_name', 'last_login'))
        taken, lacking, posted, refused = [], [], 0, []
        for user in users:
            if not names.registered(user):
                first, last = names.github_name(user)
                if names.fault(first, last):
                    lacking.append(user)
                    continue
                taken.append(user.username)
                if not apply:
                    continue
                user.first_name, user.last_name = first, last
                user.save(update_fields=['first_name', 'last_name'])
            if apply:
                if names.record_upstream(user):
                    posted += 1
                else:
                    refused.append(user.username)
        named = sum(1 for u in users if names.registered(u))
        self.stdout.write(f"{len(users)} accounts: {named} named, "
                          f"{len(taken)} {'taken' if apply else 'to take'} from GitHub, "
                          f"{len(lacking)} without a name")
        for user in lacking:
            seen = user.last_login.strftime('%Y-%m-%d') if user.last_login else 'never signed in'
            self.stdout.write(f"  no name: {user.username} ({seen})")
        if apply:
            self.stdout.write(f"posted to swf-monitor: {posted}")
            if refused:
                self.stderr.write(self.style.ERROR(
                    f"not accepted by swf-monitor: {', '.join(refused)}"))
        else:
            self.stdout.write("report only; --apply writes and posts")
