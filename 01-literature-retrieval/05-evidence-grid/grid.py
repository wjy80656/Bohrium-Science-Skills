"""Evidence Grid: check local evidence spans, rubric coverage and decision consistency."""
from collections import Counter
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


def solve(d):
    """Validate one judgment per applicable checkpoint per paper, retaining uncertainty."""
    rubric=index(d['rubric'],'rubric'); papers=index(d['papers'],'papers')
    check(rubric and text(d['version']),'nonempty rubric and version needed')
    for key,item in rubric.items():
        check(text(item['domain']) and text(item['test']) and type(item['critical']) is bool,key+': incomplete rubric')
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
                page=fold(seg['text']);q=fold(quote);offset=page.find(q)
                check(offset>=0,key+': quote not in specified segment')
                anchors.append(dict(anchor,at=seg['at'],normalized_span=[offset,offset+len(q)],
                                    ambiguous=page.find(q,offset+1)>=0))
            if risk not in ('unclear','na'):check(anchors,key+': positive evidence required')
            if risk=='unclear':check(text(row.get('searched')) and text(row.get('next')),key+': search scope and next action')
            flags=[]
            if risk in ('possible','high','unclear'):flags.append(risk)
            if any(a['ambiguous'] for a in anchors):flags.append('extend_quote')
            if 'second' in row:
                check(row['second'] in LEVELS and text(row.get('review_ref')),key+': second review needs record')
                compared+=1;agreed+=int(row['second']==risk)
                if row['second']!=risk:flags.append('disagreement')
            if flags:queue.append(dict(paper=pid,item=k,critical=spec['critical'],flags=flags,
                                       next=row.get('next',spec['test'])))
            rows.append(dict(row,domain=spec['domain'],test=spec['test'],critical=spec['critical'],anchors=anchors))
            counts[risk]+=1
        reports.append(dict(id=pid,design=paper['design'],access=paper['access'],grade=grade(rows),
            domains={dom:grade([r for r in rows if r['domain']==dom]) for dom in sorted({r['domain'] for r in rows})},
            unresolved=[r['id'] for r in rows if r['risk']=='unclear'],assessments=rows))
    queue.sort(key=lambda r:(not r['critical'],'disagreement' not in r['flags'],r['paper'],r['item']))
    return dict(summary=dict(papers=len(reports),checkpoints=sum(counts.values()),risks=dict(counts),review=len(queue)),
                rubric_version=d['version'],papers=reports,review=queue,agreement=dict(n=agreed,d=compared,
                fraction=agreed/compared if compared else None))


if __name__=='__main__':main(solve)
