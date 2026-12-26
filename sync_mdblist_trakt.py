#!/usr/bin/env python3
"""Add the latest MDBList watches to Trakt; never delete from either service."""
import argparse
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

from sync_trakt_mdblist import (
    API, SyncError, chunks, normalize, read_history, required, watched_date,
    watched_snapshot,
)


def precision(date):
    # Trakt's history may round sub-second timestamps. Compare at second precision.
    return date.replace(microsecond=0)


def trakt_api(client_id, token):
    return API('Trakt', 'https://api.trakt.tv', {
        'trakt-api-version': '2', 'trakt-api-key': client_id,
        'Authorization': 'Bearer ' + token,
    })


def confirm_account(api, username):
    data, _ = api.call('/users/settings')
    if not isinstance(data, dict) or not isinstance(data.get('user'), dict):
        raise SyncError('Trakt: compte authentifié non vérifiable.')
    actual = data['user'].get('username')
    if not isinstance(actual, str) or actual.casefold() != username.casefold():
        raise SyncError('Trakt: le compte autorisé ne correspond pas à TRAKT_USERNAME.')


def save_secret(repo, name, value):
    # The GitHub CLI encrypts the value using the repository public key.
    # Supply the token via stdin, not an argument or action log.
    for attempt in range(3):
        try:
            result = subprocess.run(
                ['gh', 'secret', 'set', name, '--repo', repo],
                input=value, text=True, capture_output=True, timeout=30,
            )
            if result.returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
        if attempt < 2:
            time.sleep(2 ** (attempt + 1))
    raise SyncError('GitHub: impossible d’enregistrer un secret OAuth. Vérifier les permissions.')


def save_refresh(repo, token):
    save_secret(repo, 'TRAKT_REFRESH_TOKEN', token)


def refresh_trakt(repo, client_id, refresh_token, client_secret=None):
    # Verify secret-write permission BEFORE spending the single-use token.
    required('GH_TOKEN')
    # A queued run may have received an obsolete secret snapshot. Never
    # overwrite the current refresh token until a new grant succeeds.
    save_secret(repo, 'TRAKT_SECRETS_WRITE_PROBE', 'ok')
    body = {'client_id': client_id, 'refresh_token': refresh_token,
            'grant_type': 'refresh_token'}
    if client_secret:
        body['client_secret'] = client_secret
    auth = API('Trakt OAuth', 'https://auth.trakt.tv', {'trakt-api-version': '2'})
    data, _ = auth.call('/oauth/token', body=body, retry_safe=False)
    if not isinstance(data, dict):
        raise SyncError('Trakt OAuth: réponse invalide.')
    access, refresh = data.get('access_token'), data.get('refresh_token')
    if not all(isinstance(t, str) and t.strip() for t in (access, refresh)):
        raise SyncError('Trakt OAuth: jetons absents.')
    # Persist the new refresh token immediately, before any sync.
    save_refresh(repo, refresh)
    return trakt_api(client_id, access)


def latest_history(api, username, kind, cutoff):
    rows = read_history(api, username, kind + 's', cutoff)
    items, skipped = normalize(rows, kind)
    return {i['ids']['tmdb']: precision(watched_date(i['watched_at'], 'Trakt'))
            for i in items}, skipped


def make_plan(source, destination, cutoff):
    """Use the precise episode TMDB ID, not show ID or season/episode numbering."""
    pending = []
    skipped_dates = newer_in_trakt = 0
    for tmdb, state in source.items():
        date = state['last_watched_at']
        if date is None or date > cutoff:
            skipped_dates += 1
            continue
        date = precision(date)
        current = destination.get(tmdb)
        if current is None or date > current:
            pending.append({'ids': {'tmdb': tmdb},
                            'watched_at': date.isoformat(timespec='seconds')})
        elif current > date:
            # Trakt is an archive: never erase a newer existing play.
            newer_in_trakt += 1
    return pending, skipped_dates, newer_in_trakt


def add_watches(api, kind, items):
    """Never automatically retry non-idempotent POSTs; next run checks history."""
    for batch in chunks(items):
        data, _ = api.call('/sync/history', body={kind + 's': batch}, retry_safe=False)
        if not isinstance(data, dict) or not isinstance(data.get('added'), dict):
            raise SyncError('Trakt: réponse d’écriture inattendue. Relancer après vérification.')
        # The authoritative validation is the fresh history snapshot after all writes.
        if not isinstance(data.get('not_found', {}), dict):
            raise SyncError('Trakt: réponse de correspondances invalide.')


def unconfirmed(items, destination):
    return sum(destination.get(i['ids']['tmdb'], datetime.min.replace(tzinfo=timezone.utc))
               < precision(watched_date(i['watched_at'], 'MDBList')) for i in items)


def synchronize(mdb, trakt, username, apply=False):
    # All source and destination pages must be read successfully before any history write.
    cutoff = datetime.now(timezone.utc)
    confirm_account(trakt, username)
    plans = {}
    out = ['## MDBList → Trakt — ' + ('synchronisation' if apply else 'simulation')]
    for kind, label in [('movie', 'Films'), ('episode', 'Épisodes')]:
        src = watched_snapshot(mdb, kind)
        dst, skipped = latest_history(trakt, username, kind, cutoff.isoformat())
        items, missing, newer = make_plan(src, dst, cutoff)
        plans[kind] = items
        line = (f'{label} : {len(src)} éléments MDBList ; {len(items)} à ajouter ; '
                f'{newer} déjà plus récents dans Trakt ; {missing} dates absentes/futures ; '
                f'{skipped} visionnages Trakt sans ID TMDB.')
        out.append('- ' + line)
        print(line, flush=True)
    failed = 0
    if apply:
        for kind, items in plans.items():
            if not items:
                continue
            add_watches(trakt, kind, items)
            fresh, _ = latest_history(trakt, username, kind, datetime.now(timezone.utc).isoformat())
            remaining = unconfirmed(items, fresh)
            failed += remaining
            line = f'{kind} : {len(items)-remaining}/{len(items)} ajouts confirmés ; {remaining} non confirmés.'
            out.append('- ' + line)
            print(line, flush=True)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            summary.write('\n'.join(out) + '\n')
    if failed:
        raise SyncError(f'Trakt : {failed} ajouts non confirmés ; vérifier les correspondances ou relancer.')
    return plans


def main():
    parser = argparse.ArgumentParser(description='Sauvegarder les visionnages MDBList dans Trakt.')
    parser.add_argument('--apply', action='store_true', help='Appliquer les ajouts (sinon simulation).')
    args = parser.parse_args()
    username = required('TRAKT_USERNAME')
    client_id = required('TRAKT_CLIENT_ID')
    mdb = API('MDBList', 'https://api.mdblist.com', key=required('MDBLIST_API_KEY'))
    # For local use, an already valid short-lived access token can be supplied.
    access = os.getenv('TRAKT_ACCESS_TOKEN', '').strip()
    if access:
        trakt = trakt_api(client_id, access)
    else:
        trakt = refresh_trakt(required('GITHUB_REPOSITORY'), client_id,
                              required('TRAKT_REFRESH_TOKEN'), os.getenv('TRAKT_CLIENT_SECRET'))
    synchronize(mdb, trakt, username, args.apply)


if __name__ == '__main__':
    try:
        main()
    except SyncError as exc:
        print(f'ERREUR : {exc}', file=sys.stderr)
        sys.exit(1)
    except Exception:
        print('ERREUR : réponse inattendue ; arrêt sans afficher de données privées.', file=sys.stderr)
        sys.exit(1)
