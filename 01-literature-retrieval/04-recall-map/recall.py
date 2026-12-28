"""Recall Map: fixed reference panel, traceable misses and marginal search yield."""
import re
from collections import defaultdict
from kit import check,fold,index,main,text


def term_match(term, value):
    term=fold(term)
    left=r'(?<![a-z0-9])' if re.match('[a-z0-9]',term[0]) else ''
    right=r'(?![a-z0-9])' if re.match('[a-z0-9]',term[-1]) else ''
    return bool(re.search(left+re.escape(term)+right,fold(value)))


def local(q,doc):
    fields=q['fields'];blocks=q['all']
    check(fields and blocks and all(isinstance(b,list) and b and all(map(text,b)) for b in blocks),'empty block')
    check(isinstance(fields,list) and all(map(text,fields)),'fields must be a list')
    ban=q.get('not',[])
    check(isinstance(ban,list) and all(map(text,ban)),'invalid exclusion terms')
    missing=[f for f in fields if not text(doc.get(f))]
    found=[]
    for i,block in enumerate(blocks,1):
        hits=[(f,t) for f in fields if f not in missing for t in block if term_match(t,doc[f])]
        found.append(dict(block=i,matches=hits))
    failed=[x['block'] for x in found if not x['matches']]
    veto=[dict(field=f,term=t) for f in fields if f not in missing for t in ban if term_match(t,doc[f])]
    reasons=[]
    if veto:reasons.append('excluded_term')
    if failed: reasons.append('term_group_miss')
    if missing and failed: reasons.append('missing_fields')
    if 'years' in q:
        lo,hi=q['years'];year=doc.get('year')
        check(type(lo) is int and type(hi) is int and lo<=hi,'invalid year range')
        if type(year)!=int: reasons.append('year_unknown')
        elif not lo<=year<=hi: reasons.append('outside_years')
    return dict(hit=not reasons,reasons=reasons,missing_fields=missing,failed_blocks=failed,tests=found,veto=veto)


def measure(hit,targets):
    n=len(hit & targets); total=len(targets)
    return dict(n=n,d=total,coverage=n/total if total else None,miss_rate=(total-n)/total if total else None,
                hits=sorted(hit&targets),missing=sorted(targets-hit))


def solve(d):
    """Compare observed ID lists or replay explicit AND-of-OR field rules in order."""
    refs=index(d['reference'],'reference');docs=index(d['docs'],'docs');queries=index(d['queries'],'queries')
    check(text(d.get('version')) and text(d.get('scope')),'freeze version and scope')
    targets=set();mapped=defaultdict(list)
    for rid,r in refs.items():
        check(type(r['include']) is bool and text(r['why']) and text(r['at']),rid+': reference decision')
        if r['include']:targets.add(rid)
    for key,doc in docs.items():
        check(text(doc.get('at')) and text(doc.get('db')),key+': missing locator or library')
        if doc.get('ref') is not None:
            check(doc['ref'] in refs and text(doc.get('match')),key+': invalid identity or no match rationale')
            mapped[doc['ref']].append(key)
    prior=set();base=set();steps=[];matrix={k:[] for k in refs};partial=[];extra=False
    inspected=set(); contributors=defaultdict(set)
    for qid,q in queries.items():
        check(text(q.get('status')),qid+': need run status')
        check(q['phase'] in ('base','supplement') and text(q['raw']) and text(q['db']),qid+': phase, query or db')
        if q['phase']=='supplement':extra=True
        check(not extra or q['phase']!='base','all baseline queries must precede supplements')
        pool={k for k,v in docs.items() if q['db']==v['db']}
        states={}; mode='observed' if 'returned' in q else 'replay'
        if q['status']!='ok':partial.append(qid)
        if mode=='observed':
            check(isinstance(q['returned'],list) and set(q['returned'])<=pool,qid+': unknown returned id')
            returned=set(q['returned'])
            if q['status'] not in ('ok','partial'):
                check(not returned,qid+': use partial for verified returned rows')
            states={k:dict(hit=k in returned,reasons=[] if k in returned else ['not_in_return']) for k in sorted(pool)}
        elif q['status']=='ok':
            check(q.get('fields') and q.get('all'),qid+': need explicit fields and blocks')
            states={k:local(q,docs[k]) for k in sorted(pool)}
        hits={k for k,v in states.items() if v['hit']}
        found={docs[k].get('ref') for k in hits} & targets
        for rid in sorted(refs):
            ids=sorted(set(mapped[rid]) & pool)
            reasons={reason for k in ids if k in states for reason in states[k]['reasons']}
            if not ids: reasons.add('no_linked_row_in_snapshot')
            if qid in partial: reasons.add('incomplete_return')
            matrix[rid].append(dict(query=qid,linked=ids,hit_ids=sorted(hits & set(ids)),
                                    reasons=sorted(reasons) if not hits.intersection(ids) else []))
        for rid in found:contributors[rid].add(qid)
        fresh=hits-inspected
        inspected.update(hits)
        gained=found-prior
        prior |= found
        if not extra:base |= found
        steps.append(dict(query=q,mode=mode,raw_hits=sorted(hits),new_references=sorted(gained),
            new_rows=sorted(fresh),repeat_rows=sorted(hits-fresh),
            duplicate_exports=len(q.get('returned',hits))-len(hits),
            new_target_per_new_row=len(gained)/len(fresh) if fresh else None,
            coverage_gain_pp=100*len(gained)/len(targets) if targets else None,
            outside_panel=sorted(k for k in hits if docs[k].get('ref') not in targets),
            cumulative=measure(prior,targets),diagnostics=states))
    # Leave one query out, holding the other recorded result sets fixed.
    for step in steps:
        qid=step['query']['id']
        lost={r for r in prior if contributors[r]=={qid}}
        step['unique_contribution']=sorted(lost)
        step['without_query']=measure(prior-lost,targets)
    remedies={
        'incomplete_return':'retry_incomplete_pages',
        'no_linked_row_in_snapshot':'verify_identifier_and_database_coverage',
        'missing_fields':'inspect_missing_metadata',
        'outside_years':'review_date_scope',
        'year_unknown':'check_publication_date',
        'term_group_miss':'review_terms_in_failed_groups',
        'excluded_term':'review_exclusion_filter',
        'not_in_return':'inspect_request_filters_and_pages',
    }
    follow_up=[]
    for rid in sorted(targets-base):
        sequence=matrix[rid]
        first=next((m for m in sequence if m['hit_ids']),None)
        failures=sequence[:sequence.index(first)] if first else sequence
        reasons={code for m in failures for code in m['reasons']}
        follow_up.append(dict(reference=rid,at=refs[rid]['at'],first_recovery=first,
            state='recovered' if first else 'unresolved' if partial or not queries else 'not_observed',
            preceding_gaps=failures,actions=[] if first else
                [action for code,action in remedies.items() if code in reasons] or ['run_baseline']))
    check(len(prior)==len(base)+len(prior-base) and prior<=targets,'coverage invariant')
    groups=defaultdict(set)
    for rid in targets:groups[refs[rid].get('stratum','all')].add(rid)
    return dict(summary=dict(reference=len(targets),baseline=len(base),recovered=len(prior-base),
                residual=len(targets-prior),incomplete=partial),version=d['version'],scope=d['scope'],
                reference=refs,crosswalk=docs,baseline=measure(base,targets),final=measure(prior,targets),
                recovered=sorted(prior-base),follow_up=follow_up,
                coverage_basis='no_queries' if not queries else 'observed_lower_bound' if partial else 'recorded_runs',
                by_stratum={g:dict(before=measure(base,s),after=measure(prior,s))
                for g,s in sorted(groups.items())},steps=steps,matrix=matrix)


if __name__=='__main__':main(solve)
