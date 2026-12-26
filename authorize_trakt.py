#!/usr/bin/env python3
"""Run locally, never in the public Actions log. Authorize and save a refresh token."""
import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sync_mdblist_trakt import confirm_account, save_refresh, trakt_api
from sync_trakt_mdblist import SyncError


def post(path, body):
    with urlopen(Request('https://auth.trakt.tv' + path,
                         data=json.dumps(body).encode(),
                         headers={'Content-Type': 'application/json',
                                  'User-Agent': 'personal-watched-sync/1.0',
                                  'trakt-api-version': '2'}), timeout=45) as response:
        return json.load(response)


def main():
    client = os.getenv('TRAKT_CLIENT_ID') or input('Client ID de ton application Trakt existante : ').strip()
    username = os.getenv('TRAKT_USERNAME') or input('Nom d’utilisateur Trakt : ').strip()
    if not client or not username:
        raise SyncError('Client ID et nom d’utilisateur requis.')
    device = post('/oauth/device/code', {'client_id': client})
    print('Ouvre', device['verification_url'], 'et saisis le code', device['user_code'], flush=True)
    interval = max(1, int(device['interval']))
    expires = time.monotonic() + int(device['expires_in'])
    body = {'code': device['device_code'], 'client_id': client}
    if os.getenv('TRAKT_CLIENT_SECRET'):
        body['client_secret'] = os.environ['TRAKT_CLIENT_SECRET']
    while time.monotonic() < expires:
        time.sleep(interval)
        if time.monotonic() >= expires:
            break
        try:
            token = post('/oauth/device/token', body)
        except HTTPError as exc:
            if exc.code == 400:
                continue  # authorization pending
            if exc.code == 429:
                interval += 5
                continue
            raise SyncError(f'Trakt : autorisation interrompue (HTTP {exc.code}).') from None
        api = trakt_api(client, token['access_token'])
        confirm_account(api, username)
        save_refresh('RomSom75/Stremio', token['refresh_token'])
        print('Autorisation enregistrée dans le secret GitHub TRAKT_REFRESH_TOKEN.')
        return
    raise SyncError('Autorisation expirée. Relance le script.')


if __name__ == '__main__':
    try:
        main()
    except (SyncError, HTTPError, URLError, OSError, ValueError, KeyError) as exc:
        print('Autorisation non enregistrée. Vérifie les accès Trakt et GitHub, puis réessaie.', file=sys.stderr)
        sys.exit(1)
