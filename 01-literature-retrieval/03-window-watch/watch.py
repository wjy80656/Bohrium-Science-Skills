"""Window Watch: reconcile local imports, not global publication novelty."""
from datetime import datetime,timezone,timedelta
import json
from kit import check,index,main,text


def instant(value):
    check(text(value),'missing timestamp')
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    check(t.tzinfo is not None,'specify UTC offset: '+value)
    return t.astimezone(timezone.utc)


def signature(topic,event):
    parts=[topic,event['work'],event['kind'],event['revision']]
    check(all(map(text,parts)),'need topic, work, kind and revision')
    return json.dumps(parts,ensure_ascii=False,separators=(',',':'))


def batch_diff(d):
    """Ordered organizer-local batches with no wall-clock assumption."""
    snapshots=index(d['snapshots'],'snapshots')
    topic = d['topic']
    old = d.get('prior', {})
    check(text(topic) and old.get('topic', topic)==topic, 'wrong subscription state')
    check(not old or old.get('clock')=='local_batch_order', 'need batch state, not window state')
    history = dict(old.get('history', {}))
    seen = set(old.get('seen', []))
    prior = set(old.get('baseline', []))
    baseline_id = old.get('baseline_id')
    ever = set(old.get('works', []))
    steps = []
    for name, snap in snapshots.items():
        status = snap['status']
        check(text(status), name+': missing status')
        rows = index(snap['items'], 'items')
        inputs = []
        for rid, event in sorted(rows.items()):
            check(text(event['at']),rid+': missing batch locator')
            inputs.append([rid,signature(topic,event),event['at']])
        stamp = dict(status=status, inputs=inputs)
        if name in history:
            check(history[name]==stamp, name+': batch changed; use a new id or restore prior checkpoint')
            steps.append(dict(batch=name,status=status,replayed=True,new_event_keys=[],rows=[]))
            continue
        if status not in ('ok','partial'):
            steps.append(dict(batch=name,status=status,replayed=False,baseline_id=baseline_id,
                              not_observed=None,new_event_keys=[],quarantined=sorted(rows),rows=[]))
            continue
        keys, works, repeats, detail = {}, set(), [], []
        for rid, key, at in inputs:
            w = rows[rid]['work']
            if key in keys:
                decision = 'duplicate_in_batch'
                repeats.append(rid)
            elif key in seen:
                decision = 'observed_again'
            elif w in ever:
                decision = 'changed_event'
            elif w in works:
                decision = 'additional_event_in_first_batch'
            else:
                decision = 'first_in_series'
            detail.append(dict(row=rid,work=w,key=key,decision=decision,at=at,duplicate_of=keys.get(key)))
            keys.setdefault(key, rid)
            works.add(w)
        steps.append(dict(batch=name,status=status,replayed=False,baseline_id=baseline_id,
                     first_in_series=sorted(works-ever),reappeared=sorted((works-prior)&ever),
                     newly_present=sorted(works-prior),retained=sorted(works & prior),
                     not_observed=sorted(prior-works) if status=='ok' else None,
                     new_event_keys=sorted(set(keys)-seen),duplicates=repeats,rows=detail))
        history[name] = stamp
        seen.update(keys)
        ever.update(works)
        if status=='ok':
            prior, baseline_id = works, name
    state = dict(topic=topic,clock='local_batch_order',history=history,baseline=sorted(prior),
                 baseline_id=baseline_id,works=sorted(ever),seen=sorted(seen))
    return dict(summary=dict(batches=len(steps),works_observed=len(ever),events_observed=len(seen),
                new_events=sum(len(step['new_event_keys']) for step in steps)),next_state=state,
                batches=steps,clock='local_batch_order',delivery='not_sent')


def solve(d):
    """Calculate a window diff; persist keys for replay, not a delivery receipt."""
    if 'snapshots' in d:
        return batch_diff(d)
    topic=d['topic'];start=instant(d['start']);end=instant(d['end'])
    check(start<end and text(topic),'need a topic and positive window')
    hours=d.get('lookback_hours',0)
    check(type(hours) is int and hours>=0,'lookback_hours must be nonnegative integer')
    lower=start-timedelta(hours=hours)
    db=index(d['feeds'],'feeds');events=index(d['events'],'events');old=d.get('prior',{})
    check(old.get('topic',topic)==topic,'wrong subscription state')
    check(old.get('clock','utc_window')=='utc_window', 'need window state, not batch state')
    seen=set(old.get('seen',[]));works=set(old.get('works',[]));blocked=set(old.get('blocked',[]))
    marks=dict(old.get('watermarks',{}));gaps={};queue=[];log=[];alerts=[];initial=set(works)
    for name,x in db.items():
        if x.get('status')!='ok' or d.get('paused'):gaps[name]='paused' if d.get('paused') else x.get('status','unknown')
        elif name in marks and instant(marks[name])<lower:gaps[name]='uncovered interval'
        check(text(x.get('query')),name+': missing query')
    for eid,e in events.items():
        feed=e['feed'];check(feed in db and text(e.get('at')),eid+': missing feed or locator')
        record=dict(id=eid,feed=feed,at=e['at'],observed=e)
        if d.get('paused'):
            log.append(dict(record,decision='paused'));continue
        if db[feed].get('status') not in ('ok','partial'):
            log.append(dict(record,decision='unavailable_feed'));continue
        try:
            t=instant(e.get('imported'))
            key=signature(topic,e)
            check(e['kind'] in ('paper','preprint','published','revision','correction','retraction'),'unmapped kind')
            check(type(e['relevant']) is bool and text(e.get('reason')),'check topic and evidence')
        except (ValueError,KeyError,TypeError) as err:
            log.append(dict(record,decision='review',reason=str(err)));gaps.setdefault(feed,'pending review');continue
        if not lower<=t<end:
            log.append(dict(record,decision='before_lookback' if t<lower else 'next_window'));continue
        queue.append((t,key,eid,record))
    # Work state is evaluated in temporal order. The same event may arrive via multiple feeds.
    # At identical timestamps, ordinary events establish a work before safety updates.
    def order(item):
        t,key,eid,_=item
        kind=events[eid]['kind']
        return (t, {'published':1,'revision':2,'correction':3,'retraction':4}.get(kind,0),key,eid)
    for t,key,eid,record in sorted(queue,key=order):
        e=events[eid];work=e['work'];kind=e['kind'];record.update(key=key,backfill=t<start)
        safety=kind in ('correction','retraction') and work in works
        if not e['relevant'] and not safety:
            log.append(dict(record,decision='off_topic'));continue
        if key in seen:
            log.append(dict(record,decision='already_seen'));continue
        if kind in ('correction','retraction'):
            code=kind
            if kind=='retraction': blocked.add(work)
        elif work in blocked:code='review_after_retraction'
        elif kind=='revision':code='revision' if work in works else 'revision_without_baseline'
        elif work in works:code='publication_update' if kind=='published' else 'review_version'
        elif t<start:code='recovered_import'
        else:code='first_local_import'
        log.append(dict(record,decision=code))
        if code in ('review_version','review_after_retraction','revision_without_baseline'):
            gaps.setdefault(record['feed'],'pending review')
            continue
        seen.add(key)
        works.add(work)
        alerts.append(dict(work=work,id=eid,key=key,kind=code,at=e['at'],imported=t.isoformat()))
    # A retraction supersedes ordinary reminders for the same work in this batch.
    suppressed=[a for a in alerts if a['work'] in blocked and a['kind'] not in ('correction','retraction')]
    alerts=[a for a in alerts if a not in suppressed]
    prioritized=sorted(alerts,key=lambda a:({'retraction':0,'correction':1}.get(a['kind'],2),a['imported'],a['key']))
    resume={}
    for feed in db:
        if feed in gaps:
            resume[feed]=dict(reason=gaps[feed],since=min(lower,instant(marks[feed])).isoformat()
                              if feed in marks else lower.isoformat(),before=end.isoformat())
        if feed not in gaps and (feed not in marks or instant(marks[feed])<end):marks[feed]=end.isoformat()
    check(len(log)==len(events),'unaccounted event')
    return dict(summary=dict(events=len(events),new_local_works=len(works-initial),proposed=len(alerts),
                duplicates=sum(r['decision']=='already_seen' for r in log),held_feeds=sorted(gaps)),
                window=[lower.isoformat(),start.isoformat(),end.isoformat()],feeds=db,
                decisions=sorted(log,key=lambda r:r['id']),proposals=alerts,superseded=suppressed,
                priority_order=[a['id'] for a in prioritized],
                gaps=gaps,resume=resume,delivery='not_sent',next_state=dict(topic=topic,clock='utc_window',watermarks=marks,
                works=sorted(works),seen=sorted(seen),blocked=sorted(blocked)))


if __name__=='__main__':main(solve)
