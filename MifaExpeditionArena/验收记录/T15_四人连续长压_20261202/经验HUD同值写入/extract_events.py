"""Extract the confirmed progression ledger from one local client of the four-round room."""
import argparse
import hashlib
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('log', type=Path)
    args = ap.parse_args()
    lines = []
    attunes = {}
    sha = hashlib.sha256()
    with args.log.open('rb') as stream:
        for raw in stream:
            sha.update(raw)
            if not any(key in raw for key in (b'event=XP_TEAM ', b'event=CHOICE_APPLIED ', b'event=ATTUNE_QUEUED ')):
                continue
            fields = dict(word.split('=', 1) for word in raw.decode('utf8').split() if '=' in word)
            if fields['event'] == 'XP_TEAM':
                row = [fields['round'], fields['tick'], 'xp', fields['level'], fields['xp'], fields['threshold']]
            elif fields['event'] == 'ATTUNE_QUEUED':
                attunes[fields['reward']] = [fields['spell'], fields['node']]
                continue
            else:
                row = [fields['round'], fields['tick'], 'choice', fields['player'], fields['option']]
                if fields['option'].startswith('EL_'):
                    row += attunes.pop(fields['reward'])
            lines.append('\t'.join(row))
    dest = Path(__file__).resolve().parent
    (dest / 'events.tsv').write_text('\n'.join(lines) + '\n', 'ascii')
    print(f'{args.log.name}: {len(lines)} events; SHA-256 {sha.hexdigest()}')


if __name__ == '__main__':
    main()
