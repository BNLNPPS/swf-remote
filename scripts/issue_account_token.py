#!/usr/bin/env python3
"""Issue an API token for a service account into a service's env file, through the account login and tokens page.

Usage:
    scripts/issue_account_token.py --label corun-ai --env-file /var/www/corun-ai/src/.env --name CORUN_SWF_MCP_TOKEN

The account is the one in the credentials file. The token is written to the env file and never printed; the
output is its record id, which revokes it on the tokens page. A variable that already has a value is refused
unless --replace is given, and the token it held stays valid until it is revoked. The env file keeps its mode.
"""

import argparse
import os
from pathlib import Path
import stat
import sys
import tempfile

import httpx
from check_teamcomms import issue, login


def current_value(lines, name):
    for line in lines:
        if line.removeprefix('export ').startswith(name + '='):
            return line.split('=', 1)[1].strip().strip('\"\'')
    return ''


def write_value(path, name, value):
    lines = path.read_text().splitlines()
    kept = [line for line in lines if not line.removeprefix('export ').startswith(name + '=')]
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name.lstrip('.') + '-')
    with os.fdopen(fd, 'w') as stream:
        stream.write('\n'.join(kept + [f'{name}={value}']) + '\n')
    os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
    os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--label', required=True, help='the label shown on the tokens page')
    parser.add_argument('--env-file', type=Path, required=True)
    parser.add_argument('--name', required=True, help='the variable to set')
    parser.add_argument('--replace', action='store_true', help='set a variable that already has a value')
    parser.add_argument('--base', default='https://epic-devcloud.org/prod')
    parser.add_argument('--credentials', type=Path, default=Path('/home/admin/.swf-remote-claude-ec2dev.env'))
    args = parser.parse_args()

    path = args.env_file.resolve(strict=True)
    if path.stat().st_uid != os.getuid() or not os.access(path.parent, os.W_OK):
        raise SystemExit(f'{path} must be owned by this user, in a directory this user can write')
    if current_value(path.read_text().splitlines(), args.name) and not args.replace:
        raise SystemExit(f'{args.name} already has a value in {path}; --replace sets a new one')

    with httpx.Client(follow_redirects=True, timeout=35) as client:
        login(client, args.base, args.credentials)
        raw, token_id = issue(client, args.base + '/account/tokens/', ai=False, label=args.label)
    try:
        write_value(path, args.name, raw)
    except OSError as error:
        raise SystemExit(f'Token {token_id} was issued but not written ({error}); revoke it on the tokens page')
    print(f'Issued token {token_id}, label {args.label!r}, into {args.name} in {path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
