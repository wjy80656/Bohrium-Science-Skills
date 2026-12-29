"""Claim Atlas: typed identifier and technical-topic searches on a bounded collection."""
import re
import unicodedata
from collections import defaultdict
from kit import check,fold,index,main,text


def number(s):
    check(text(s),'empty number')
    key=re.sub(r'[\s.,/\-]','',unicodedata.normalize('NFKC',s).upper())
    check(re.fullmatch('[A-Z0-9]+',key) and re.search('[0-9]',key),'unresolved number '+s)
    return key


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
        for f in ('title','abstract','ipc','cpc','applicant','keywords'):
            if f in allowed and text(row.get(f)):parts.append((f,row[f],row['at']+' / '+f))
        if row['access']=='open' and 'claim' in allowed:
            for claim in row.get('claims',[]):
                check(row['kind']=='patent' and all(text(claim.get(k)) for k in ('at','version','no','text')),
                      rid+': claim needs version, number, text and anchor')
                item['claims'].append({k:claim[k] for k in ('at','version','no')})
                if claim.get('uncertain'):
                    pending.append(dict(id=rid,at=claim['at'],reason='check OCR boundary'));continue
                parts.append(('claim',claim['text'],claim['at']))
        else:gaps.append(dict(id=rid,reason='metadata only'))
        records[rid]=item;segments[rid]=parts
    links=[]
    for eid,e in edges.items():
        check(e['a'] in docs and e['b'] in docs and e['a']!=e['b'] and text(e['at']) and text(e['type']),eid+': bad edge')
        if {e['a'],e['b']}<=records.keys():links.append(e)
    results=[]
    for qid,q in queries.items():
        matches={};trace={}
        if q['mode']=='number':
            check(q['role'] in ('publication','grant','application','priority'),'unknown number role')
            key=number(q['value'])
            for rid in sorted(set(keys[q['role'],key])):
                matches[rid]=[i for i in records[rid]['identifiers'] if i['role']==q['role'] and i['normalized']==key]
        else:
            check(q['mode']=='topic' and q['all'] and q['fields'] and all(isinstance(g,list) and g and all(map(text,g)) for g in q['all']),qid+': topic groups')
            for rid,parts in segments.items():
                proof=[];missing=[]
                for n,group in enumerate(q['all'],1):
                    hits=[dict(group=n,field=f,term=w,at=pos) for f,v,pos in parts if f in q['fields']
                          for w in group if fold(w) in fold(v)]
                    if not hits:missing.append(n)
                    proof.extend(hits)
                if not missing:matches[rid]=proof
                else:trace[rid]=missing
        results.append(dict(query=q,hits=matches,unmatched_groups=trace,
            patents=sorted(k for k in matches if docs[k]['kind']=='patent'),
            papers=sorted(k for k in matches if docs[k]['kind']=='paper')))
    collisions=[dict(role=r,key=k,ids=sorted(set(v))) for (r,k),v in sorted(keys.items()) if len(set(v))>1]
    return dict(summary=dict(visible=len(records),queries=len(results),links=len(links),access_flags=len(gaps),
                verify_scan=len(pending)),records=records,searches=results,observed_links=links,
                shared_numbers=collisions,review=pending,gaps=gaps)


if __name__=='__main__':main(solve)
