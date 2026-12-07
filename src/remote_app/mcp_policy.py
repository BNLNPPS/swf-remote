"""The MCP tools kept off the external face (docs/live-data-access.md).

The external face serves every tool the monitor registers except the ones
named here. Access is token-secured, and state-changing tools retain
swf-monitor's upstream @requires_authority / AUTHORITY_GUARDED_TOOLS checks
under the proxied caller's identity.

The relay holds no list of the tools it serves. A tool added to the monitor,
or changed there, is served here from the moment the monitor registers it, so
adding or changing a tool needs no step on this host and the two cannot fall
out of step. A tool that is to stay internal is named in INTERNAL_TOOLS in the
same work that adds it: tools/list results have those removed, and a
tools/call for one is refused before crossing the tunnel.
"""

import json

from django.http import HttpResponse

INTERNAL_TOOLS = frozenset({
    # Its approve executes the proposal: a person's decision, made on the
    # alarm dashboard.
    'ai_decide_proposal',
    # Belongs to the assessment services.
    'epic_register_ai_assessment',
})


def _rpc_error(req_id, message):
    body = {'jsonrpc': '2.0', 'id': req_id,
            'error': {'code': -32602, 'message': message}}
    return HttpResponse(json.dumps(body), content_type='application/json')


def refuse_call(body_bytes):
    """A JSON-RPC error response if the request calls an internal tool, else
    None. Unparseable bodies pass through for the upstream to answer."""
    try:
        req = json.loads(body_bytes or b'')
    except (ValueError, UnicodeDecodeError):
        return None
    reqs = req if isinstance(req, list) else [req]
    for r in reqs:
        if not isinstance(r, dict) or r.get('method') != 'tools/call':
            continue
        name = (r.get('params') or {}).get('name')
        if name in INTERNAL_TOOLS:
            return _rpc_error(r.get('id'),
                              f'tool {name!r} is not served on the external face')
    return None


def filter_tools_list(body_bytes, content_type):
    """Drop the internal tools from a tools/list result."""
    if 'json' not in (content_type or ''):
        return body_bytes
    try:
        resp = json.loads(body_bytes)
    except (ValueError, UnicodeDecodeError):
        return body_bytes
    resps = resp if isinstance(resp, list) else [resp]
    changed = False
    for r in resps:
        tools = (r.get('result') or {}).get('tools') if isinstance(r, dict) else None
        if isinstance(tools, list):
            r['result']['tools'] = [t for t in tools
                                    if not (isinstance(t, dict) and t.get('name') in INTERNAL_TOOLS)]
            changed = True
    return json.dumps(resp).encode() if changed else body_bytes
