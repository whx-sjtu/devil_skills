"""Search the frozen review corpus; retrieve complete comment bodies by stable key."""

import argparse
import gzip
import json
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--key', action='append', help='Exact source key, e.g. inline:2563099403')
    parser.add_argument('--pr', type=int, action='append', help='PR number; repeat for alternatives')
    parser.add_argument('--type', choices=['review', 'inline', 'conversation'], action='append')
    parser.add_argument('--contains', action='append', default=[], help='Case-insensitive text; repeat to require all terms')
    parser.add_argument('--path', help='Case-insensitive substring of an inline comment file path')
    parser.add_argument('--offset', type=int, default=0)
    parser.add_argument('--limit', type=int, default=15)
    parser.add_argument('--max-chars', type=int, default=300, help='Preview length; --key or --full returns the whole body')
    parser.add_argument('--full', action='store_true')
    parser.add_argument('--include-hunk', action='store_true', help='Include historical diff context for one exact --key; it may be large')
    parser.add_argument('--json', action='store_true', help='Machine-readable envelope with exact match and return counts')
    args = parser.parse_args()
    if args.offset < 0 or args.limit < 1 or args.max_chars < 1:
        parser.error('offset must be nonnegative; limit and max-chars must be positive')
    if args.include_hunk and (not args.key or len(args.key) != 1):
        parser.error('--include-hunk requires exactly one --key')
    source = Path(__file__).resolve().parents[1] / 'references' / 'history.jsonl.gz'
    matches = []
    with gzip.open(source, 'rt', encoding='utf-8') as stream:
        for line in stream:
            item = json.loads(line)
            if args.key and item['key'] not in args.key:
                continue
            if args.pr and item['pr'] not in args.pr:
                continue
            if args.type and item['type'] not in args.type:
                continue
            if args.path and args.path.casefold() not in (item.get('path') or '').casefold():
                continue
            haystack = '\n'.join(str(item.get(k) or '') for k in ('body', 'path', 'pr_title')).casefold()
            if any(term.casefold() not in haystack for term in args.contains):
                continue
            matches.append(item)
    if args.key:
        missing = set(args.key) - {item['key'] for item in matches}
        if missing:
            parser.error('No matching record for: ' + ', '.join(sorted(missing)))
    selected = matches[args.offset:args.offset + args.limit]
    records = []
    for item in selected:
        record = dict(item)
        record['body_characters'] = len(item['body'])
        record['body_truncated'] = not (args.key or args.full) and len(item['body']) > args.max_chars
        if record['body_truncated']:
            record['body'] = item['body'][:args.max_chars]
        # A comment on a new file can carry an enormous historical hunk.
        record['hunk_omitted'] = bool(item.get('diff_hunk')) and not args.include_hunk
        if not args.include_hunk:
            record.pop('diff_hunk', None)
        records.append(record)
    envelope = {'matched': len(matches), 'returned': len(records), 'offset': args.offset,
                'remaining': max(0, len(matches) - args.offset - len(records)), 'records': records}
    if args.json:
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
    else:
        print(f"Matched {envelope['matched']}; returned {envelope['returned']}; remaining {envelope['remaining']} (offset {args.offset}).")
        for item in records:
            print(f"\n{item['key']} | PR #{item['pr']} | {item['created_at']} | {item.get('state', '')}")
            print(item['url'])
            if item.get('path'):
                print('Path: ' + item['path'])
            print(item['body'] or '[Empty review body; state only]')
            if item['body_truncated']:
                print(f"[PREVIEW ONLY: {item['body_characters']} characters; retrieve with --key {item['key']}]")
            if item.get('diff_hunk'):
                print('Historical diff hunk:\n' + item['diff_hunk'])
            elif item['hunk_omitted'] and (args.key or args.full):
                print('[Historical diff context available with --include-hunk and one --key]')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
