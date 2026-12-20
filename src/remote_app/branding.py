"""Browser-tab identity and instance marking for local and proxied devcloud HTML pages."""
import re

from django.conf import settings
from django.utils.html import escape


FAVICON_LINKS = (
    b'<link rel="icon" type="image/svg+xml" href="/favicon.svg?v=epic-red-e-1">\n'
    b'<link rel="alternate icon" href="/favicon.ico?v=epic-red-e-1">\n'
)
HEAD_END = re.compile(rb'</head\s*>', re.IGNORECASE)
# A title the monitor has not marked itself.
TITLE = re.compile(rb'<title>(?!\s*\[DEV\])', re.IGNORECASE)
BODY = re.compile(rb'<body\b[^>]*>', re.IGNORECASE)


def _marker():
    """The fixed label naming this instance and its revision, or b'' where none is set."""
    if not settings.INSTANCE_LABEL:
        return b''
    detail = f'swf-remote {settings.REVISION[:7]}' if settings.REVISION else 'swf-remote'
    return (
        '<div style="position:fixed;left:8px;bottom:8px;z-index:2147483000;pointer-events:none;'
        'padding:2px 9px;border-radius:4px;background:#b45309;color:#fff;'
        'font:600 12px/1.5 system-ui,sans-serif;">'
        f'{escape(settings.INSTANCE_LABEL)} <span style="font-weight:400;">{escape(detail)}</span></div>'
    ).encode()


class DevcloudBrandingMiddleware:
    """Give locally rendered and tunnel-proxied pages the same favicon.

    An instance with a label (settings.INSTANCE_LABEL) also marks every page's
    title [DEV], as its monitor does, and shows the label in a corner. A release that records its
    revision names it in a header on every response.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.marker = _marker()
        self.title = b'<title>[DEV] '

    def __call__(self, request):
        response = self.get_response(request)
        if settings.REVISION:
            response['X-SWF-Remote-Revision'] = settings.REVISION
        if (response.streaming or
                not response.get('Content-Type', '').lower().startswith('text/html') or
                'attachment' in response.get('Content-Disposition', '').lower()):
            return response
        body = original = response.content
        if not HEAD_END.search(body):
            return response     # a fragment, not a page
        if b'epic-red-e-1' not in body:
            body = HEAD_END.sub(lambda m: FAVICON_LINKS + m.group(0), body, count=1)
        if self.marker:
            body = TITLE.sub(lambda m: self.title, body, count=1)
            body = BODY.sub(lambda m: m.group(0) + self.marker, body, count=1)
        if body is not original:
            response.content = body
            if response.has_header('Content-Length'):
                response['Content-Length'] = str(len(body))
        return response
