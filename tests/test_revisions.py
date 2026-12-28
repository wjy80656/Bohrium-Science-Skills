"""Reproducible comparisons on local fixtures; no network or external dependencies."""
import json
import sys
import unittest
from pathlib import Path

from test_retrieval import atlas, example, merge, watch, recall, grid

screen = Path(__file__).resolve().parents[1] / '01-literature-retrieval' / '01-screen-ledger'
sys.path.insert(0, str(screen / 'scripts'))
from audit import audit


class RankChecks(unittest.TestCase):
    def setUp(self):
        self.base = screen / 'example'
        self.s = json.loads((self.base/'snapshot.json').read_text(encoding='utf8'))
        self.p = json.loads((self.base/'plan.json').read_text(encoding='utf8'))
        self.labels = dict(at='example:held-out grades', grades={'A':2,'B':0,'C':1,'D':0},baseline=list('BDCA'))

    def report(self):
        return audit(self.s,self.p,self.base)

    def test_integer_case_and_no_reference(self):
        self.p['case_id']=0
        report=self.report()
        self.assertEqual(report['protocol']['case_id'],0)
        self.assertIsNone(report['evaluation'])

    def test_uncertainty(self):
        b=self.report()['rank_bounds']
        self.assertEqual(set(b),set('ACD'))
        self.assertTrue(b['D']['conditional'])
        self.assertEqual((b['A']['best'],b['A']['worst']),(1,3))
        self.assertFalse(b['C']['guaranteed'])

    def test_miss(self):
        q=self.report()['queries'][0]
        self.assertEqual(q['miss_diagnostics'][0]['missed_groups'],[2])
        self.assertEqual(q['incremental_excluded'],['B'])
        self.assertEqual(q['incremental_review'],['D'])

    def test_post_ranking(self):
        before=self.report()['top_k']
        self.s['benchmark']=self.labels
        r=self.report();ev=r['evaluation']
        self.assertEqual(before,r['top_k'])
        self.assertEqual(ev['baseline']['recall_at_k'],0)
        self.assertEqual(ev['screened']['ndcg_at_k'],1)
        self.labels['grades']={x:0 for x in 'ABCD'}
        self.assertIsNone(self.report()['evaluation']['screened']['ndcg_at_k'])

    def test_incomplete_judgments(self):
        self.s['benchmark']=self.labels
        del self.labels['grades']['D']
        self.assertRaises(ValueError,self.report)

    def test_empty_slots(self):
        self.p['k']=10
        self.s['benchmark']=self.labels
        m=self.report()['evaluation']['screened']
        self.assertEqual(m['unfilled'],2)
        self.assertEqual(m['precision_at_k'],.5)


class PageChecks(unittest.TestCase):
    def setUp(self):
        self.d=example(2)
        a,b,c=self.d.pop('rows')
        self.d['pages']=[dict(id='x',db='X',at='x.json',status='ok',format='crossref',body={'message':{'items':[a['raw']]}}),
                         dict(id='e',db='E',at='e.json',status='ok',format='europepmc',body={'resultList':{'result':[b['raw'],c['raw']]}})]

    def test_fields(self):
        r=merge(self.d)
        self.assertEqual(r['summary']['clusters'],2)
        self.assertEqual(r['records'][0]['fields']['title']['selected']['at'],'x.json#/message/items/0')
        self.assertEqual(r['databases']['E']['fields_from_other_databases'],{'e:0':['authors']})
        self.assertEqual(r['databases']['X']['additional_ids'],['e:1'])

    def test_single_work(self):
        p=self.d['pages'][0]['body'];p['message']=p['message']['items'][0]
        self.assertEqual(merge(self.d)['summary']['merged'],1)

    def test_failure(self):
        self.d['pages'][0]['status']='timeout'
        r=merge(self.d)
        self.assertEqual(r['summary']['raw'],2)
        self.assertEqual(r['databases']['X']['failed_pages'],['x'])

    def test_structure_not_empty(self):
        self.d['pages'][0]['body']={}
        self.assertEqual(merge(self.d)['summary']['incomplete'],['X'])
        self.d['pages'][0]['body']={'message':{'items':[]}}
        self.assertFalse(merge(self.d)['summary']['incomplete'])

    def test_alias_conflict(self):
        d=example(2);d['rows'][0]['raw']['doi']='10.9999/other'
        r=merge(d)
        self.assertEqual(r['summary']['clusters'],3)
        self.assertEqual(r['review'][0]['reason'],'conflicting_aliases')

    def test_same_tokens_reordered(self):
        d=example(2);d['rows'][0]['raw']['title']=['Light thin coating']
        d['rows'][2]['raw']['title']='Thin light coating'
        self.assertTrue(any(x['reason']=='check_near_title' for x in merge(d)['review']))


class Checkpoints(unittest.TestCase):
    def setUp(self):
        self.d=example(3)
        a,b,c,_=self.d['events']
        self.batches=[dict(id='i',items=[a,b],status='ok'),dict(id='j',items=[c],status='partial'),
                      dict(id='k',items=[b,c],status='ok')]

    def run_batch(self, batches, prior=None):
        return watch(dict(topic='desk',snapshots=batches,prior=prior or {}))

    def test_resume(self):
        state=self.run_batch(self.batches[:2])['next_state']
        self.assertEqual(state['baseline_id'],'i')
        self.assertEqual(self.run_batch(self.batches[2:],state)['next_state'],self.run_batch(self.batches)['next_state'])

    def test_replay(self):
        x=self.run_batch(self.batches)
        y=self.run_batch(self.batches,x['next_state'])
        self.assertEqual(y['summary']['new_events'],0)
        self.assertEqual(x['next_state'],y['next_state'])
        self.assertEqual(x['batches'][0]['rows'][1]['duplicate_of'],'a1')

    def test_changed_snapshot(self):
        state=self.run_batch(self.batches)['next_state']
        self.batches[0]['items'][0]['revision']='v2'
        self.assertRaisesRegex(ValueError,'batch changed',self.run_batch,self.batches,state)

    def test_first_work_once(self):
        self.batches[0]['items'][1]['revision']='v2'
        a=self.run_batch(self.batches)['batches'][0]
        self.assertEqual(a['rows'][1]['decision'],'additional_event_in_first_batch')

    def test_failed_batch_not_consumed(self):
        self.batches[0]['status']='timeout'
        a=self.run_batch(self.batches[:1])
        self.assertEqual(a['summary']['new_events'],0)
        self.assertIsNone(a['next_state']['baseline_id'])
        self.batches[0]['status']='ok'
        self.assertEqual(self.run_batch(self.batches[:1],a['next_state'])['summary']['new_events'],1)

    def test_failed_feed_not_consumed(self):
        self.d['feeds'][0]['status']='failed'
        self.d['events']=self.d['events'][:1]
        a=watch(self.d)
        self.assertFalse(a['next_state']['seen'])
        self.assertIn('A',a['resume'])
        self.d['feeds'][0]['status']='ok'
        self.assertEqual(len(watch(dict(self.d,prior=a['next_state']))['proposals']),1)

    def test_revision_unresolved(self):
        self.d['events']=self.d['events'][:1];self.d['events'][0]['kind']='revision'
        a=watch(self.d)
        self.assertEqual(a['gaps']['A'],'pending review')
        self.assertNotIn('W1',a['next_state']['works'])
        self.assertFalse(a['next_state']['seen'])

    def test_separate_clocks(self):
        self.assertRaises(ValueError,self.run_batch,self.batches,watch(self.d)['next_state'])

    def test_urgency(self):
        a=watch(self.d)
        self.assertEqual(a['priority_order'],['a2','a1'])
        self.assertEqual(a['proposals'][0]['id'],'a1')


class ClaimChecks(unittest.TestCase):
    def setUp(self):
        self.d=example(6);self.one,self.two,self.paper=self.d['records']
        self.query=self.d['queries'][1]

    def topic(self):
        return atlas(self.d)['searches'][1]

    def test_word(self):
        self.paper['title']='Geothermal porous shield'
        self.assertFalse(self.topic()['papers'])
        self.query['match']='substring'
        self.assertEqual(self.topic()['papers'],['T1'])

    def test_split_evidence(self):
        r=self.topic()
        self.assertEqual(r['patents'],['P1'])
        self.assertFalse(r['claim_matrix']['P1'][0]['all_in_this_claim'])
        self.assertEqual(r['claim_matrix']['P1'][0]['missing'],[1])
        self.assertEqual(r['partial_hits']['P2'][0]['field'],'title')

    def test_versions(self):
        self.one['claims'].append(dict(at='B/2',no='1',version='B2',text='thermal porous layer'))
        rows=self.topic()['claim_matrix']['P1']
        self.assertEqual([c['all_in_this_claim'] for c in rows],[False,True])
        self.assertEqual(rows[1]['claim']['version'],'B2')

    def test_uncertain(self):
        self.one['claims'][0]['uncertain']=True
        self.assertNotIn('P1',self.topic()['claim_matrix'])
        self.assertEqual(atlas(self.d)['review'][0]['version'],'A1')

    def test_missing_code(self):
        self.d['queries'][0]['value']='XX 001234'
        r=atlas(self.d)['searches'][0]
        self.assertFalse(r['hits'])
        self.assertEqual(r['number_candidates'][0]['ids'],['P1'])

    def test_priority(self):
        for record in (self.one,self.two):
            record['numbers'].append(dict(role='priority',value='AA 0001',at=record['at']))
        self.assertEqual(atlas(self.d)['priority_pairs'][0]['relation'],'shared_priority_only')
        self.one['priority_complete']=self.two['priority_complete']=True
        self.assertTrue(atlas(self.d)['priority_pairs'][0]['same_complete_set'])
        self.two['access']='blocked'
        self.assertFalse(atlas(self.d)['priority_pairs'])

    def test_not_a_string_allowlist(self):
        self.one['allowed_fields']='title,claim'
        self.assertRaises(ValueError,self.topic)


class ReferenceChecks(unittest.TestCase):
    def setUp(self):
        self.d=example(4)
        self.q1,self.q2=self.d['queries']

    def test_directed_recovery(self):
        r=recall(self.d)
        recovered, gap=r['follow_up']
        self.assertEqual(recovered['first_recovery']['hit_ids'],['x2'])
        self.assertEqual(recovered['preceding_gaps'][0]['reasons'],['term_group_miss'])
        self.assertEqual(gap['actions'],['verify_identifier_and_database_coverage'])
        self.assertEqual(r['steps'][1]['new_rows'],['x2'])
        self.assertEqual(r['steps'][1]['new_target_per_new_row'],1)

    def test_ablation(self):
        a,b=recall(self.d)['steps']
        self.assertEqual(a['new_references'],['A'])
        self.assertEqual(a['unique_contribution'],[])
        self.assertEqual(b['unique_contribution'],['B'])
        self.assertEqual(b['without_query']['coverage'],1/3)

    def test_empty_budget(self):
        r=recall(dict(self.d,queries=[]))
        self.assertEqual(r['coverage_basis'],'no_queries')
        self.assertEqual(r['follow_up'][0]['actions'],['run_baseline'])

    def test_redundant(self):
        self.d['queries'].append(dict(self.q2,id='again'))
        r=recall(self.d)
        self.assertFalse(r['steps'][1]['unique_contribution'])
        self.assertIsNone(r['steps'][2]['new_target_per_new_row'])

    def test_partial(self):
        self.q2.update(status='partial',returned=['x2','x2'])
        r=recall(self.d)
        self.assertEqual(r['steps'][1]['duplicate_exports'],1)
        self.assertEqual(r['coverage_basis'],'observed_lower_bound')
        self.assertEqual(r['follow_up'][1]['actions'][0],'retry_incomplete_pages')

    def test_veto(self):
        self.q2['not']=['deposits']
        r=recall(self.d)
        self.assertEqual(r['final']['hits'],['A'])
        self.assertIn('review_exclusion_filter',r['follow_up'][0]['actions'])

    def test_bad_year(self):
        self.q1['years']=[2024,2015]
        self.assertRaises(ValueError,recall,self.d)


class AppraisalChecks(unittest.TestCase):
    def setUp(self):
        self.d=example(5);self.paper=self.d['papers'][0]
        self.item=self.paper['assessments'][0]

    def test_evidence_denominator(self):
        checks=grid(self.d)['papers'][0]['checks']
        self.assertEqual(checks['anchor_fraction'],.75)
        self.assertEqual(checks['critical_flags'],['E'])
        self.assertTrue(checks['provisional'])

    def test_pair_effect(self):
        self.item.update(second='high',review_ref='review:1')
        r=grid(self.d)
        self.assertEqual(r['agreement']['pairs'],[dict(first='low',second='high',count=1)])
        self.assertEqual(r['papers'][0]['grade'],'insufficient')
        self.assertEqual(r['papers'][0]['checks']['sensitivity'][0]['alternative'],'critical_concern')
        self.assertEqual(r['review'][0]['item'],'D')

    def test_zero(self):
        for row in self.paper['assessments']:row['risk']='na'
        self.assertIsNone(grid(self.d)['papers'][0]['checks']['anchor_fraction'])

    def test_duplicate_quote(self):
        self.paper['segments'][0]['text']+=' The unit was one panel.'
        r=grid(self.d)['papers'][0]
        self.assertEqual(r['checks']['ambiguous'],['D'])
        anchor=self.item['evidence'][0]
        anchor['normalized_start']=self.paper['segments'][0]['text'].rfind(anchor['quote'])
        self.assertFalse(grid(self.d)['papers'][0]['checks']['ambiguous'])

    def test_wrong_quote_offset(self):
        self.item['evidence'][0]['normalized_start']=0
        self.assertRaisesRegex(ValueError,'invalid quote position',grid,self.d)

    def test_design_as_string(self):
        self.d['rubric'][0]['designs']='field survey'
        self.assertRaisesRegex(ValueError,'design list',grid,self.d)


if __name__=='__main__':
    unittest.main()
