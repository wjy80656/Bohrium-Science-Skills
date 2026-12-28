"""Claim Atlas: typed identifier and technical-topic searches on a bounded collection."""
import re
import unicodedata
from collections import defaultdict
from itertools import combinations
from kit import check,fold,index,main,text


def number(s):
    check(text(s),'empty number')
    key=re.sub(r'[\s.,/\-]','',unicodedata.normalize('NFKC',s).upper())
    check(re.fullmatch('[A-Z0-9]+',key) and re.search('[0-9]',key),'unresolved number '+s)
    return key


def term_match(term, value, mode):
    # ASCII word edges keep short symbols out of unrelated longer terms.
    t = fold(term)
    word = r'[a-z0-9_]'
    left = r'(?<![a-z0-9_])' if mode == 'word' and re.match(word, t[0]) else ''
    right = r'(?![a-z0-9_])' if mode == 'word' and re.match(word, t[-1]) else ''
    match = re.search(left + re.escape(t) + right, fold(value))
    return list(match.span()) if match else None


def topic_search(q, parts, claims):
    mode = q.get('match', 'word')
    check(mode in ('word', 'substring'), 'unknown match policy')
    required = set(range(1, len(q['all']) + 1))
    proof = []
    for field, value, at, ref in parts:
        if field not in q['fields']:
            continue
        for group, terms in enumerate(q['all'], 1):
            for term in terms:
                span = term_match(term, value, mode)
                if span:
                    proof.append(dict(group=group, field=field, at=at, term=term,
                                      normalized_span=span, claim=ref))
    # A topic hit across separate claims is not evidence for any single claim.
    matrix = []
    if 'claim' in q['fields']:
        for ref in claims:
            hits = [h for h in proof if h['claim'] == ref]
            groups = {h['group'] for h in hits}
            matrix.append(dict(claim=ref, hits=hits, missing=sorted(required-groups),
                               all_in_this_claim=groups == required))
    return proof, sorted(required-{h['group'] for h in proof}), matrix


def priority_pairs(records, docs):
    """Compare only directly observed priority numbers, without transitive inference."""
    groups = defaultdict(dict)
    for rid, doc in records.items():
        for ident in doc['identifiers']:
            if ident['role'] == 'priority':
                groups[rid].setdefault(ident['normalized'], []).append(ident['at'])
    pairs = []
    for a, b in combinations(sorted(groups), 2):
        shared = groups[a].keys() & groups[b].keys()
        if not shared:
            continue
        equal = groups[a].keys() == groups[b].keys()
        complete = all(docs[k].get('priority_complete') is True for k in (a, b))
        pairs.append(dict(a=a, b=b, evidence=[dict(number=n, a=groups[a][n], b=groups[b][n])
                         for n in sorted(shared)], same_complete_set=equal and complete,
                         relation='simple_family_candidate' if equal and complete else 'shared_priority_only'))
    return pairs


def solve(d):
    """Search permit-listed fields; keep observed links separate from adjudicated families."""
    docs=index(d['records'],'records');queries=index(d['queries'],'queries');edges=index(d.get('edges',[]),'edges')
    keys=defaultdict(list);records={};gaps=[];segments={};pending=[]
    for rid,row in docs.items():
        check(row['access'] in ('open','metadata','blocked') and text(row['at']),rid+': access or locator')
        if row['access']=='blocked':
            gaps.append(dict(id=rid,reason='blocked'));continue
        check(row['kind'] in ('patent','paper'),rid+': document kind')
        item=dict(id=rid,at=row['at'],kind=row['kind'],access=row['access'],identifiers=[],claims=[])
        if row['kind']=='patent':
            item.update(current_status='unknown',dated_observations=row.get('observations',[]))
            for obs in item['dated_observations']:
                check(all(text(obs.get(k)) for k in ['at','date','event']),rid+': dated event needs anchor')
        for ident in row.get('numbers',[]):
            check(row['kind']=='patent' and ident['role'] in ('publication','grant','application','priority') and
                  text(ident['at']),rid+': identifier role or locator')
            key=number(ident['value']);keys[ident['role'],key].append(rid)
            item['identifiers'].append(dict(ident,normalized=key))
        parts=[]
        allowed=row.get('allowed_fields',['title','abstract','ipc','cpc','applicant','keywords','claim'])
        check(isinstance(allowed,list) and all(map(text,allowed)),rid+': expected field list')
        for f in ('title','abstract','ipc','cpc','applicant','keywords'):
            if f in allowed and text(row.get(f)):parts.append((f,row[f],row['at']+' / '+f,None))
        if row['access']=='open' and 'claim' in allowed:
            for claim in row.get('claims',[]):
                check(row['kind']=='patent' and all(text(claim.get(k)) for k in ('at','version','no','text')),
                      rid+': claim needs version, number, text and anchor')
                ref={k:claim[k] for k in ('at','version','no')}
                if claim.get('uncertain'):
                    pending.append(dict(id=rid,**ref,reason='check OCR boundary'));continue
                check(ref not in item['claims'],rid+': duplicate claim locator')
                item['claims'].append(ref)
                parts.append(('claim',claim['text'],claim['at'],ref))
        elif row['access']=='metadata':gaps.append(dict(id=rid,reason='metadata only'))
        elif row['kind']=='patent':gaps.append(dict(id=rid,reason='claim field not permitted'))
        records[rid]=item;segments[rid]=parts
    links=[]
    for eid,e in edges.items():
        check(e['a'] in docs and e['b'] in docs and e['a']!=e['b'] and text(e['at']) and text(e['type']),eid+': bad edge')
        if {e['a'],e['b']}<=records.keys():links.append(e)
    results=[]
    for qid,q in queries.items():
        matches={};trace={};matrix={};partial={};candidates=[]
        if q['mode']=='number':
            check(q['role'] in ('publication','grant','application','priority'),'unknown number role')
            key=number(q['value'])
            if q['role'] in ('publication','grant') and not keys.get((q['role'],key)) and key[-1].isdigit():
                for (role,candidate), ids in sorted(keys.items()):
                    if role==q['role'] and re.fullmatch(re.escape(key)+r'[A-Z][0-9]?',candidate):
                        candidates.append(dict(normalized=candidate,ids=sorted(set(ids)),reason='check_kind_code'))
            for rid in sorted(set(keys[q['role'],key])):
                matches[rid]=[i for i in records[rid]['identifiers'] if i['role']==q['role'] and i['normalized']==key]
        else:
            check(q['mode']=='topic' and q['all'] and q['fields'] and all(isinstance(g,list) and g and all(map(text,g)) for g in q['all']),qid+': topic groups')
            check(isinstance(q['fields'],list) and all(map(text,q['fields'])),qid+': expected field list')
            for rid,parts in segments.items():
                proof,missing,claim_rows=topic_search(q,parts,records[rid]['claims'])
                if claim_rows:matrix[rid]=claim_rows
                if not missing:matches[rid]=proof
                else:
                    trace[rid]=missing
                    if proof:partial[rid]=proof
        results.append(dict(query=q,hits=matches,unmatched_groups=trace,
            number_candidates=candidates,partial_hits=partial,claim_matrix=matrix,
            patents=sorted(k for k in matches if docs[k]['kind']=='patent'),
            papers=sorted(k for k in matches if docs[k]['kind']=='paper')))
    collisions=[dict(role=r,key=k,ids=sorted(set(v))) for (r,k),v in sorted(keys.items()) if len(set(v))>1]
    return dict(summary=dict(visible=len(records),queries=len(results),links=len(links),access_flags=len(gaps),
                verify_scan=len(pending)),records=records,searches=results,observed_links=links,
                priority_pairs=priority_pairs(records,docs),shared_numbers=collisions,review=pending,gaps=gaps)


if __name__=='__main__':main(solve)
