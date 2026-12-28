"""Replay explicit Boolean concept blocks on a finite field snapshot. No network."""
import argparse
import json
import re
import sys
from pathlib import Path
from ledger import norm, require, text, unique


def fold(value):
    return re.sub(r'[\s\-‐‑–—]+', ' ', norm(value).casefold())


def locate(term, fields):
    # Keep chemical symbols and punctuation literal. Do not match 'ion' inside 'action'.
    t = fold(term)
    word = '[a-z0-9_]'
    left = '(?<!'+word+')' if re.match(word, t[0]) else ''
    right = '(?!'+word+')' if re.match(word, t[-1]) else ''
    pattern = re.compile(left + re.escape(t) + right)
    for field, value in fields.items():
        m = pattern.search(value)
        if m:
            return dict(term=term, field=field, normalized_span=list(m.span()))


def replay(spec):
    docs = spec['docs']
    unique([d['id'] for d in docs], 'docs')
    unique([q['id'] for q in spec['queries']], 'queries')
    results = []
    for q in spec['queries']:
        blocks, fields = q['all'], q['fields']
        ban = q.get('not', [])
        require(unique(fields, 'fields') and text(q['raw']), 'need fields and raw query')
        require(isinstance(blocks, list) and blocks and all(unique(b, 'OR group') for b in blocks), 'need nonempty OR groups')
        unique(ban, 'excluded terms')
        log = []
        for d in docs:
            content = {f: fold(d[f]) for f in fields if text(d.get(f))}
            missing = [f for f in fields if f not in content]
            def matches(terms):
                return [hit for hit in (locate(t, content) for t in terms) if hit]
            hits = [matches(b) for b in blocks]
            prohibited = matches(ban)
            miss = [i+1 for i, group in enumerate(hits) if not group]
            log.append(dict(id=d['id'], match=not miss and not prohibited, hits=hits,
                            missed_groups=miss, veto=prohibited, missing_fields=missing))
        results.append(dict(query=q, retrieved=[r['id'] for r in log if r['match']], log=log))
    return results


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('snapshot', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    try:
        require(args.snapshot.resolve() != args.output.resolve(), 'input and output must differ')
        result = replay(json.loads(args.snapshot.read_text(encoding='utf-8-sig')))
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
        print(json.dumps([[r['query']['id'], r['retrieved']] for r in result]))
    except (KeyError, ValueError, TypeError, OSError, AttributeError) as e:
        sys.exit(f'replay failed; do not use a stale output: {e}')
