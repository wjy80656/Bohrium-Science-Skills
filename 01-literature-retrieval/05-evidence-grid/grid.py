"""Evidence Grid: check local evidence spans, rubric coverage and decision consistency."""
from collections import Counter
import re
from kit import check,fold,index,main,text


LEVELS=('low','possible','high','unclear','na')


def grade(rows):
    active=[r for r in rows if r['risk']!='na']
    if not active: return 'not_applicable'
    if any(r['critical'] and r['risk']=='high' for r in active): return 'critical_concern'
    if any(r['critical'] and r['risk']=='unclear' for r in active): return 'insufficient'
    if any(r['risk'] in ('possible','high') for r in active): return 'review'
    if any(r['risk']=='unclear' for r in active): return 'insufficient'
    return 'supported_on_assessed_items'


def appraisal(rows):
    """Report evidence location, unresolved decisions and sensitivity, separately."""
    applicable=[r for r in rows if r['risk']!='na']
    located=[r['id'] for r in applicable if r['anchors'] and not any(a['ambiguous'] for a in r['anchors'])]
    missing=[r['id'] for r in applicable if r['risk']=='unclear']
    disputed=[r['id'] for r in rows if r.get('second',r['risk'])!=r['risk']]
    ambiguous=[r['id'] for r in applicable if any(a['ambiguous'] for a in r['anchors'])]
    critical=[r['id'] for r in applicable if r['critical'] and r['risk'] in ('high','unclear')]
    sensitivity=[]
    for row in rows:
        if row['id'] not in disputed:continue
        alt=grade([dict(r,risk=r['second']) if r is row else r for r in rows])
        sensitivity.append(dict(item=row['id'],alternative=alt,changes_grade=alt!=grade(rows)))
    return dict(applicable=len(applicable),anchored=located,
                anchor_fraction=len(located)/len(applicable) if applicable else None,
                missing=missing,disputed=disputed,ambiguous=ambiguous,critical_flags=critical,
                sensitivity=sensitivity,provisional=bool(disputed or missing or ambiguous))


def solve(d):
    """Validate one judgment per applicable checkpoint per paper, retaining uncertainty."""
    rubric=index(d['rubric'],'rubric'); papers=index(d['papers'],'papers')
    check(rubric and text(d['version']),'nonempty rubric and version needed')
    for key,item in rubric.items():
        designs=item.get('designs',[])
        check(isinstance(designs,list) and all(map(text,designs)),key+': expected design list')
        check(text(item['domain']) and text(item['test']) and type(item['critical']) is bool,key+': incomplete rubric')
    pairs=Counter()
    reports=[];queue=[];counts=Counter(); compared=agreed=0
    for pid,paper in papers.items():
        check(text(paper['design']) and text(paper['access']),pid+': design/access needed')
        segments=index(paper['segments'],'segments'); assessments=index(paper['assessments'],'assessments')
        required={k for k,v in rubric.items() if not v.get('designs') or paper['design'] in v['designs']}
        check(required and set(assessments)==required,f'{pid}: rubric mismatch {sorted(required ^ set(assessments))}')
        rows=[]
        for sid,seg in segments.items():
            check(text(seg.get('text')) and text(seg.get('at')),sid+': incomplete segment')
        for k in sorted(required):
            row=assessments[k]; risk=row['risk']; spec=rubric[k]; key=pid+'/'+k
            check(risk in LEVELS and text(row['why']) and text(row['impact']),key+': risk, why, impact needed')
            anchors=[]
            for anchor in row.get('evidence',[]):
                seg=segments[anchor['segment']]; quote=anchor['quote']
                check(text(quote) and text(seg['at']) and text(seg['text']),key+': incomplete anchor')
                page=fold(seg['text']);q=fold(quote)
                starts=[m.start() for m in re.finditer('(?='+re.escape(q)+')',page)]
                check(starts,key+': quote not in specified segment')
                offset=anchor.get('normalized_start',starts[0])
                check(type(offset) is int and offset in starts,key+': invalid quote position')
                anchors.append(dict(anchor,at=seg['at'],normalized_span=[offset,offset+len(q)],
                                    occurrences=len(starts),
                                    ambiguous=len(starts)>1 and 'normalized_start' not in anchor))
            if risk not in ('unclear','na'):check(anchors,key+': positive evidence required')
            if risk=='unclear':check(text(row.get('searched')) and text(row.get('next')),key+': search scope and next action')
            flags=[]
            if risk in ('possible','high','unclear'):flags.append(risk)
            if any(a['ambiguous'] for a in anchors):flags.append('extend_quote')
            if 'second' in row:
                check(row['second'] in LEVELS and text(row.get('review_ref')),key+': second review needs record')
                pairs[risk,row['second']]+=1
                compared+=1;agreed+=int(row['second']==risk)
                if row['second']!=risk:flags.append('disagreement')
            if flags:queue.append(dict(paper=pid,item=k,critical=spec['critical'],flags=flags,
                                       next=row.get('next',spec['test'])))
            rows.append(dict(row,domain=spec['domain'],test=spec['test'],critical=spec['critical'],anchors=anchors))
            counts[risk]+=1
        checks=appraisal(rows)
        reports.append(dict(id=pid,checks=checks,design=paper['design'],access=paper['access'],grade=grade(rows),
            domains={dom:grade([r for r in rows if r['domain']==dom]) for dom in sorted({r['domain'] for r in rows})},
            unresolved=[r['id'] for r in rows if r['risk']=='unclear'],assessments=rows))
    changes={(r['id'],s['item']) for r in reports for s in r['checks']['sensitivity'] if s['changes_grade']}
    queue.sort(key=lambda r:(not r['critical'],(r['paper'],r['item']) not in changes,'disagreement' not in r['flags'],r['paper'],r['item']))
    return dict(summary=dict(papers=len(reports),checkpoints=sum(counts.values()),risks=dict(counts),review=len(queue)),
                rubric_version=d['version'],papers=reports,review=queue,agreement=dict(n=agreed,d=compared,
                pairs=[dict(first=k[0],second=k[1],count=v) for k,v in sorted(pairs.items())],
                fraction=agreed/compared if compared else None))


if __name__=='__main__':main(solve)
