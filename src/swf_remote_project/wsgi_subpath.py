"""
WSGI config for swf-remote subpath deployment.

Used when the app is mounted at a subpath: /prod under Apache, which passes the
path with the mount removed, or /dev under gunicorn, which passes it whole.
Sets SCRIPT_NAME so Django generates correct URLs.
"""

import os
from django.conf import settings
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'swf_remote_project.settings')


class ScriptNameFix:
    def __init__(self, app, script_name):
        self.app = app
        self.script_name = script_name

    def __call__(self, environ, start_response):
        environ['SCRIPT_NAME'] = self.script_name
        path_info = environ.get('PATH_INFO', '')
        if path_info == self.script_name or path_info.startswith(self.script_name + '/'):
            environ['PATH_INFO'] = path_info[len(self.script_name):]
        return self.app(environ, start_response)


application = get_wsgi_application()
application = ScriptNameFix(application, settings.FORCE_SCRIPT_NAME or '/prod')
