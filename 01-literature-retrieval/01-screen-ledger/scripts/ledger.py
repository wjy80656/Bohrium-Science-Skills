"""Screen Ledger 2.1: deterministic accounting for an agent's evidence judgments."""
import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(s):
    return isinstance(s, str) and bool(s.strip())


def unique(xs, label):
    require(isinstance(xs, list) and all(map(text, xs)), f'{label}: expected string list')
    dup = [k for k, n in Counter(xs).items() if n > 1]
    require(not dup, f'{label}: repeated {dup}')
    return set(xs)


def norm(s):
    return ' '.join(unicodedata.normalize('NFKC', s).split())


@lru_cache(maxsize=24)
def source(path):
    data = path.read_text(encoding='utf-8-sig')
    if path.suffix == '.json':
        return json.loads(data)
    return norm(data)


def passage(base, spec):
    name, _, pointer = spec.partition('#')
    path = base / name
    data = source(path)
    if pointer:
        require(path.suffix == '.json' and pointer.startswith('/'), f'bad JSON pointer: {spec}')
        for key in pointer[1:].split('/'):
            key = key.replace('~1', '/').replace('~0', '~')
            if isinstance(data, list):
                require(key.isdigit() and int(key) < len(data), f'bad array index: {spec}')
                data = data[int(key)]
            else:
                require(isinstance(data, dict) and key in data, f'bad field: {spec}')
                data = data[key]
    return norm(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))


def verify(row, base):
    marks = []
    for e in row.get('evidence', []):
        require(isinstance(e, list) and len(e) in (2, 3) and all(map(text, e)),
                f"{row['id']}: use [locator, quote, optional_text_file]")
        if len(e) == 3:
            require(norm(e[1]) in passage(base, e[2]), f"{row['id']}: quote not found at {e[0]}")
        marks.append('text_match' if len(e) == 3 else 'manual_check_needed')
    return marks


def assess(row, must, prefer, base):
    rid = row['id']
    require(text(row.get('reason')), f'{rid}: missing reason')
    marks = verify(row, base)
    require('hold' not in row or text(row['hold']), f'{rid}: hold needs an explanation')
    checks = row['checks']
    require(isinstance(checks, dict), f'{rid}: checks must be an object')
    require(set(checks) == set(must + prefer), f'{rid}: criteria differ: {set(checks)^set(must+prefer)}')
    for key, code in checks.items():
        require(isinstance(code, str) and re.fullmatch(r'(?:\?|[+!\-][1-9]\d*(?:,[1-9]\d*)*)', code),
                f'{rid}/{key}: expected +1, -1, ?, or !1,2')
        if code != '?':
            refs = set(map(int, code[1:].split(',')))
            require(max(refs) <= len(marks), f'{rid}/{key}: bad evidence reference')
            if code[0] == '!':
                distinct = {tuple(norm(s) for s in row['evidence'][j-1][:2]) for j in refs}
                require(len(distinct)>=2, f'{rid}/{key}: give both conflict sources')
    def keys(pool, signs):
        return [k for k in pool if checks[k][0] in signs]
    failed = keys(must, '-')
    gaps = keys(must, '?!')
    issues = keys(must + prefer, '?!')
    decision = 'exclude' if failed else 'review' if gaps or row.get('hold') else 'keep'
    if decision == 'review':
        require(text(row.get('next')), f'{rid}: specify next check')
    # Each mandatory match weighs two preference matches. Unknowns only affect the ceiling.
    lo = 2 * len(keys(must, '+')) + len(keys(prefer, '+'))
    hi = lo + 2 * len(gaps) + len(keys(prefer, '?!'))
    return dict(row, decision=decision, failed=failed, unresolved=issues,
                quote_check=marks, points=lo, ceiling=hi, must_hits=len(keys(must, '+')),
                certainty='unresolved' if decision == 'review' else 'decided_under_rules')


def run(plan, base=Path('.')):
    source.cache_clear()
    require(text(plan.get('question')) and (text(plan.get('case_id')) or type(plan.get('case_id')) is int), 'need question and case_id')
    must, prefer = plan['must'], plan.get('prefer', [])
    require(isinstance(must, list) and must and isinstance(prefer, list), 'need nonempty must list; prefer is a list')
    unique(must + prefer, 'criteria')
    k = plan['k']
    require(type(k) is int and k > 0, 'k must be a positive integer')
    expected = unique(plan['universe'], 'universe')
    ids = unique([r['id'] for r in plan['rows']], 'rows')
    require(ids == expected, f'coverage: missing {sorted(expected-ids)}, unexpected {sorted(ids-expected)}')
    by_id = {r['id']: r for r in plan['rows']}
    reserved = {'rank','top_k','decision','can_reach_cut','points','ceiling','inherits','certainty','quote_check','failed','must_hits','unresolved'}
    for rid, row in by_id.items():
        require(not reserved.intersection(row), f'{rid}: move prior labels and scores into metadata')
    core = {}
    for rid in sorted(ids):
        r = by_id[rid]
        require(text(r.get('source')), f'{rid}: no source locator')
        if 'duplicate_of' not in r:
            core[rid] = assess(r, must, prefer, base)
    duplicates = []
    for rid in sorted(ids - core.keys()):
        r = by_id[rid]
        target = r['duplicate_of']
        require(target in core and text(r.get('basis')), f'{rid}: need canonical id and duplicate basis')
        require(not {'checks','evidence','hold','next'}.intersection(r), f'{rid}: do not discard distinct evidence in duplicate')
        duplicates.append(dict(r, decision='duplicate', inherits=core[target]['decision']))
    def order(r):
        return (-r['points'], -r['must_hits'], len(r['unresolved']), r['id'])
    def group(decision):
        return sorted((r for r in core.values() if r['decision'] == decision), key=order)
    kept, queue, excluded = map(group, ('keep', 'review', 'exclude'))
    top = kept[:k]
    cut = top[-1]['points'] if len(top) == k else None
    for i, row in enumerate(kept, 1):
        row.update(rank=i, top_k=i <= k)
    for row in queue + kept[k:]:
        row['can_reach_cut'] = cut is None or row['ceiling'] >= cut
    queue.sort(key=lambda r: (not r['can_reach_cut'], -r['ceiling'], *order(r)))
    def names(rs):
        return [r['id'] for r in rs]
    ties = [r['id'] for r in kept if r['points'] == cut] if len(kept) > k and kept[k]['points'] == cut else []
    counts = dict(input=len(ids), unique=len(core), keep=len(kept), review=len(queue),
                  exclude=len(excluded), duplicate=len(duplicates))
    return dict(protocol={key: value for key, value in plan.items() if key != 'rows'}, counts=counts,
                screening_state='empty_input' if not ids else 'needs_review' if queue else 'no_keep' if not kept else 'screened',
                max_points=2*len(must)+len(prefer), top_k=names(top), ranked=names(kept),
                boundary_tie=ties, cut_points=cut, review_order=names(queue),
                possible_cut_challengers=names([r for r in queue+kept[k:] if r['can_reach_cut']]),
                rows=kept+queue+excluded+duplicates)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('plan', type=Path)
    ap.add_argument('report', type=Path)
    args = ap.parse_args()
    try:
        require(args.plan.resolve() != args.report.resolve(), 'input and report must differ')
        report = run(json.loads(args.plan.read_text(encoding='utf-8-sig')), args.plan.parent)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        print(json.dumps({k: v for k, v in report.items() if k not in ('rows', 'protocol')}))
    except (KeyError, ValueError, OSError, TypeError, AttributeError) as e:
        sys.exit(f'ledger failed; do not reuse an old report: {e}')
