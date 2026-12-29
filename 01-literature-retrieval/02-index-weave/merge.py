"""Index Weave: conservative bibliographic reconciliation over local exports."""
import re
from collections import defaultdict
from itertools import combinations
from kit import check, fold, index, main, text


def doi(v):
    if not text(v): return None
    key = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)','',fold(v))
    return key if re.fullmatch(r'10\.\d{4,9}/\S+',key) else None


def first(v):
    return (v[0] if v else None) if isinstance(v,list) else v


def author(v):
    if isinstance(v,dict):
        return ' '.join(v[k] for k in ('given','family','name') if text(v.get(k)))
    return v


def year(v):
    if isinstance(v,dict):
        v=first(first(v.get('date-parts',[])))
    return str(v) if re.fullmatch(r'[12]\d{3}',str(v)) else None


# Separate online, print and generic dates: no indexing-date fallback.
FIELDS={'title':(['title'],first), 'doi':(['DOI','doi'],doi),
        'authors':(['author','authorString','authors'],lambda v:[author(a) for a in v] if isinstance(v,list) else v),
        'container':(['container-title','journalTitle','journal'],first),
        'year':(['pubYear','issued','year'],year), 'online_year':(['published-online'],year),
        'print_year':(['published-print'],year),'pmid':(['pmid','PMID'],str),
        'kind':(['type','pubType','kind'],first),'status':(['status'],first)}


def mapped(row):
    fields={}; invalid=[]
    for field,(keys,convert) in FIELDS.items():
        for key in keys:
            value=row['raw'].get(key)
            if value in (None,'',[]): continue
            v=convert(value)
            if not (text(v) or (isinstance(v,list) and v and all(map(text,v)))) or (field=='pmid' and not v.isdigit()):
                invalid.append(key);continue
            fields[field]={'value':v,'key':key,'raw':value,'row':row['id'],'at':row['at'],'db':row['db']}
            break
    return fields,invalid


def solve(d):
    """Merge mapped records; retain explicit competing values and per-database gaps."""
    db=index(d['databases'],'databases'); rows=index(d['rows'],'rows')
    fields={};invalid={};review=[]; members={r:{r} for r in rows}
    lookup=defaultdict(list)
    for rid in sorted(rows):
        row=rows[rid]
        check(row['db'] in db and text(row['at']),f'{rid}: unknown database or missing locator')
        fields[rid],invalid[rid]=mapped(row)
        for key in ('doi','pmid','title'):
            if key in fields[rid]:
                val=fold(fields[rid][key]['value'])
                if key=='title': val=' '.join(re.findall(r'\w+',val))
                if val: lookup[key,val].append(rid)
    def values(group,key):
        return {fold(fields[r][key]['value']) for r in group if key in fields[r]}
    links=[]
    for key in ('doi','pmid','title'):
        for (kind,value),ids in sorted(lookup.items()):
            if key!=kind or len(ids)<2:continue
            if key=='title':
                if len({min(members[i]) for i in ids})>1:
                    review.append(dict(reason='same_title_check_author_year_version',rows=ids))
                continue
            group=set().union(*(members[r] for r in ids))
            if any(len(values(group,k))>1 for k in ('doi','pmid')):
                review.append(dict(reason='identifier_conflict',key=key,rows=sorted(group)));continue
            links.append(dict(key=key,value=value,rows=ids))
            for rid in group: members[rid]=group
    # Restrict near-title comparisons to records sharing informative tokens.
    tokens={}; posting=defaultdict(set)
    for rid in sorted(rows):
        title=fields[rid].get('title',{}).get('value','')
        words={w for w in re.findall(r'\w+',fold(title)) if len(w)>2}
        candidates=set().union(*(posting[w] for w in words))
        tokens[rid]=words
        for other in sorted(candidates):
            if other in members[rid] or words==tokens[other]:continue
            common=words & tokens[other]
            score=len(common)/len(words | tokens[other])
            if len(common)>=3 and score>=0.7:
                review.append(dict(reason='check_near_title',rows=[other,rid],jaccard=score,
                                   shared_words=sorted(common)))
        for w in words:posting[w].add(rid)
    priority=d.get('priority',{})
    groups=[]; seen=defaultdict(set)
    for gid in sorted({min(g) for g in members.values()}):
        group=sorted(members[gid]); combined={}; conflicts=[]
        for key in FIELDS:
            prefs=priority.get(key,[])
            def order(x):
                return (prefs.index(x['db']) if x['db'] in prefs else len(prefs),x['db'],x['row'])
            opts=sorted((fields[r][key] for r in group if key in fields[r]),key=order)
            if not opts:continue
            if len({fold(str(x['value'])) for x in opts})>1: conflicts.append(key)
            combined[key]=dict(selected=opts[0],alternatives=opts[1:])
        for r in group:seen[rows[r]['db']].add(gid)
        groups.append(dict(id=gid,rows=group,fields=combined,conflicts=conflicts,
                           missing=sorted(set(FIELDS)-set(combined))))
    coverage={};gaps=[]
    for name,config in db.items():
        check(text(config.get('query')) and text(config.get('status')),name+': query/status required')
        if config['status']!='ok':gaps.append(name)
        exported=[r for r in rows if rows[r]['db']==name]
        others=set().union(*(seen[n] for n in db if n!=name))
        coverage[name]=dict(request=config,raw_count=len(exported),unique_ids=sorted(seen[name]),
            only_observed_here=sorted(seen[name]-others),
            missing_by_field={k:sorted(r for r in exported if k not in fields[r]) for k in FIELDS})
    pairs=[dict(pair=[a,b],shared=sorted(seen[a]&seen[b])) for a,b in combinations(sorted(db),2)]
    return dict(summary=dict(raw=len(rows),clusters=len(groups),merged=len(rows)-len(groups),incomplete=sorted(gaps)),
                records=groups,match_edges=links,review=review,databases=coverage,overlap=pairs,
                invalid={r:v for r,v in invalid.items() if v})


if __name__=='__main__': main(solve)
