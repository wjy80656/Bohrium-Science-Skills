"""Screen Ledger 2.1: join all export rows to evidence decisions and replayed queries."""
import argparse
from bisect import bisect_left, bisect_right
from math import log2
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from ledger import norm, require, run, source, text, unique
from replay import replay


def doi_key(value):
    if not text(value):
        return ''
    key = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', norm(value).casefold())
    return key if re.fullmatch(r'10\.\d{4,9}/\S+', key) else ''


def identity_checks(docs, canonical):
    # Exact identifiers trigger review, not automatic deletion of reports.
    groups = defaultdict(list)
    flags = []
    for rid, d in sorted(docs.items()):
        target = canonical[rid]
        if 'copy_of' in d and canonical.get(d['copy_of']) != target:
            flags.append(dict(kind='copy_link_mismatch', ids=[rid, d['copy_of']]))
        doi = doi_key(d.get('doi'))
        other = doi_key(docs[target].get('doi'))
        if doi and other and doi != other:
            flags.append(dict(kind='different_doi_merged', ids=[rid, target]))
        if doi:
            groups['doi', doi].append(rid)
        if text(d.get('title')):
            groups['title', norm(d['title']).casefold()].append(rid)
    for (field, key), members in groups.items():
        if len({canonical[m] for m in members}) > 1:
            flags.append(dict(kind='inspect_shared_'+field, value=key, ids=members))
    return flags


def sensitivity(report):
    # Apply the exact tie rule again after dropping one soft criterion at a time.
    kept = [r for r in report['rows'] if r['decision']=='keep']
    before = report['top_k']
    changes = []
    for key in report['protocol'].get('prefer', []):
        def order(r):
            sign = r['checks'][key][0]
            return (-(r['points'] - (sign == '+')), -r['must_hits'],
                    len(r['unresolved']) - (sign in '?!'), r['id'])
        after = [r['id'] for r in sorted(kept, key=order)[:len(before)]]
        changes.append(dict(omit=key, top_k=after, order_changed=before!=after,
                            entered=sorted(set(after)-set(before)), left=sorted(set(before)-set(after))))
    return changes


def contrast(actual, kept, queue, excluded):
    return dict(unique_hits=sorted(actual), kept_hits=sorted(actual & kept),
                missed_kept=sorted(kept-actual), excluded_hits=sorted(actual & excluded),
                review_hits=sorted(queue & actual), review_not_hit=sorted(queue-actual),
                coverage_n=len(kept & actual), coverage_d=len(kept),
                coverage=len(kept & actual)/len(kept) if kept else None)


def rank_bounds(report):
    """Score-only outer bounds; no assumptions about how ties will resolve."""
    k = report['protocol']['k']
    pool = [r for r in report['rows'] if r['decision'] in ('keep','review')]
    floors = sorted(r['points'] for r in pool if r['decision']=='keep')
    ceilings = sorted(r['ceiling'] for r in pool)
    bounds = {}
    for r in pool:
        # Count only strictly superior confirmed floors in the best case.
        best = 1 + len(floors) - bisect_right(floors, r['ceiling'])
        # Include all contenders tied with the floor, including this record itself.
        worst = len(ceilings) - bisect_left(ceilings, r['points'])
        bounds[r['id']] = dict(best=best, worst=worst, conditional=r['decision']=='review',
            guaranteed=r['decision']=='keep' and worst<=k, outside=best>k,
            needs=r['unresolved'], hold=r.get('hold'))
    return bounds


def evaluate(report, benchmark):
    """Optional post-ranking comparison on a complete, independently judged pool."""
    if benchmark is None:
        return None
    pool = {r['id'] for r in report['rows'] if r['decision']!='duplicate'}
    grades = benchmark['grades']
    require(text(benchmark['at']) and isinstance(grades,dict) and set(grades)==pool,
            'provide anchored grades for all representatives')
    require(all(type(x) is int and 0<=x<=5 for x in grades.values()),'expected integer grades 0..5')
    baseline = benchmark['baseline']
    require(unique(baseline,'baseline')==pool,'baseline must permute the representative pool')
    k = min(report['protocol']['k'],len(pool))
    positive = {rid for rid,v in grades.items() if v>0}
    def dcg(ids):
        return sum((2**grades[rid]-1)/log2(i+2) for i,rid in enumerate(ids[:k]))
    ideal = dcg(sorted(pool,key=grades.get,reverse=True))
    def metrics(ids):
        top = ids[:k]
        found = positive.intersection(top)
        return dict(top=top,hits=sorted(found),missed=sorted(positive-found),unfilled=k-len(top),
                    precision_at_k=len(found)/k if k else None,
                    recall_at_k=len(found)/len(positive) if positive else None,
                    ndcg_at_k=dcg(top)/ideal if ideal else None)
    return dict(at=benchmark['at'],effective_k=k,grades=grades,baseline=metrics(baseline),
                screened=metrics(report['ranked']))


def audit(spec, plan, base=Path('.')):
    raw = spec['docs']
    ids = unique([d['id'] for d in raw], 'snapshot docs')
    planned = unique(plan['universe'], 'universe')
    require(ids==planned, f'snapshot mismatch: missing {sorted(ids-planned)}, extra {sorted(planned-ids)}')
    docs = {d['id']:d for d in raw}
    report = run(plan,base)
    rows = report['rows']
    by_id = {r['id']:r for r in rows}
    canonical = {r['id']:r.get('duplicate_of',r['id']) for r in rows}
    reasons = defaultdict(list)
    families = defaultdict(list)
    votes = defaultdict(list)
    for rid in sorted(ids):
        row = by_id[rid]
        target = canonical[rid]
        families[target].append(rid)
        for e in row.get('evidence',[]):
            if len(e) != 3: continue
            name, _, pointer = e[2].partition('#')
            match = re.match(r'^/docs/(\d+)(?:/|$)',pointer)
            if match:
                cited = source(base / name)['docs'][int(match[1])]
                if isinstance(cited,dict) and 'id' in cited:
                    cid = str(cited['id'])
                    require(canonical.get(cid)==target, f'{rid}: evidence points to {cid} outside its family')
        row['canonical_id'] = target
        row['query_hits'] = []
        row['snapshot_metadata'] = {k:v for k,v in docs[rid].items() if k not in ('abstract','fulltext','text','opinions')}
        for op in docs[rid].get('opinions',[]):
            require(text(op.get('id')) and text(op.get('label')), f'{rid}: need opinion id and label')
            votes[target].append(dict(op, export_id=rid))
    for rid in sorted(families):
        row = by_id[rid]
        row['exports'] = families[rid]
        row['input_opinions'] = votes[rid]
        labels = sorted({op['label'] for op in votes[rid]})
        if len(labels)>1:
            row['disagreement'] = labels
            require(text(row.get('adjudication')), f'{rid}: record how the conflicting opinions were resolved or deferred')
        if row['decision']=='review': reasons[rid].append('pending')
        if row['decision']=='exclude' and len(row['failed'])==1: reasons[rid].append('single_veto')
        if 'manual_check_needed' in row['quote_check']: reasons[rid].append('check_locator')
    kept,queue,excluded = ({r['id'] for r in rows if r['decision']==s} for s in ('keep','review','exclude'))
    queries = replay(dict(docs=raw,queries=spec.get('queries',[])))
    combined = set()
    for q in queries:
        hits = {canonical[r] for r in q['retrieved']}
        for rid in q['retrieved']:
            by_id[rid]['query_hits'].append(q['query']['id'])
        q['audit'] = contrast(hits,kept,queue,excluded)
        q['incremental_kept'] = sorted((hits-combined) & kept)
        q['incremental_review'] = sorted((hits-combined) & queue)
        q['incremental_excluded'] = sorted((hits-combined) & excluded)
        missing = kept - hits
        q['miss_diagnostics'] = [dict(item, representative=canonical[item['id']]) for item in q['log']
                                 if canonical[item['id']] in missing]
        combined |= hits
    union = contrast(combined,kept,queue,excluded) if queries else None
    if union:
        for rid in union['missed_kept']: reasons[rid].append('missed_by_all_queries')
    for rid in report['possible_cut_challengers']: reasons[rid].append('can_reach_cut')
    for rid in report['boundary_tie']: reasons[rid].append('tie_at_cut')
    changes = sensitivity(report)
    for trial in changes:
        for rid in trial['entered']+trial['left']: reasons[rid].append('sensitive_to:'+trial['omit'])
    # Derive an auditable pairwise explanation, not a second independent score.
    ranked = [by_id[i] for i in report['ranked']]
    prefs = plan.get('prefer',[])
    for a,b in zip(ranked,ranked[1:]):
        a['ahead_of_next'] = dict(id=b['id'], margin=a['points']-b['points'],
            rule='points' if a['points']!=b['points'] else 'fewer_unknowns' if len(a['unresolved'])!=len(b['unresolved']) else 'stable_id',
            only_here=[k for k in prefs if a['checks'][k][0]=='+' and b['checks'][k][0]!='+'],
            only_next=[k for k in prefs if b['checks'][k][0]=='+' and a['checks'][k][0]!='+'])
    flags = identity_checks(docs,canonical)
    for flag in flags:
        for rid in flag['ids']:
            if rid in canonical: reasons[canonical[rid]].append(flag['kind'])
    report.update(rank_bounds=rank_bounds(report), evaluation=evaluate(report,spec.get('benchmark')),
                  queries=queries, query_union=union, identity_checks=flags,
                  preference_sensitivity=changes, recheck={k:reasons[k] for k in sorted(reasons)})
    return report


def review_table(report):
    def cell(v):
        return ' '.join(str(v).split()).replace('|','\\|')
    lines=['# '+cell(report['protocol']['question']), '',
           'Top-k: '+', '.join(map(cell,report['top_k'])), '',
           '|ID|Representative|Decision|Rank [bounds]|Points / ceiling|Evidence & reason|Check next|',
           '|---|---|---|---|---|---|---|']
    for r in report['rows']:
        cites='; '.join(e[0]+': '+e[1] for e in r.get('evidence',[]))
        evidence=r.get('reason',r.get('basis',''))+' '+cites
        points=f"{r['points']} / {r['ceiling']}" if 'points' in r else '-'
        flags=report['recheck'].get(r['id'],[])
        bound=report['rank_bounds'].get(r['id'])
        rank=str(r.get('rank','-'))
        if bound:rank+=f" [{bound['best']},{bound['worst']}]"
        fields=[r['id'],r['canonical_id'],r['decision'],rank,points,evidence,
                ' '.join(flags+[r.get('next','')])]
        lines.append('| '+' | '.join(map(cell,fields))+' |')
    return '\n'.join(lines)+'\n'


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('snapshot',type=Path)
    p.add_argument('plan',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--table',type=Path)
    args=p.parse_args()
    try:
        inputs=[args.snapshot,args.plan,args.output]+([args.table] if args.table else [])
        require(len(set(f.resolve() for f in inputs))==len(inputs),'use distinct paths')
        data=audit(json.loads(args.snapshot.read_text(encoding='utf-8-sig')),
                   json.loads(args.plan.read_text(encoding='utf-8-sig')),args.plan.parent)
        args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        if args.table: args.table.write_text(review_table(data),encoding='utf-8')
        print(json.dumps({k:data[k] for k in ('counts','top_k','query_union','identity_checks','recheck')}))
    except (OSError,ValueError,KeyError,AttributeError,TypeError) as exc:
        sys.exit(f'audit failed; correct inputs before using reports: {exc}')
