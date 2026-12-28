from pathlib import Path
import json, sys, unittest, runpy
ROOT=Path(__file__).resolve().parents[1]/'01-literature-retrieval'
folders={i:next(ROOT.glob(f'{i:02d}-*')) for i in range(2,7)}
sys.path.insert(0,str(folders[2]))
from kit import validate
engines={i:runpy.run_path(str(folders[i]/(n+'.py')))['solve'] for i,n in enumerate(['merge','watch','recall','grid','atlas'],2)}
def example(i):return json.loads((folders[i]/'example.json').read_text(encoding='utf8'))
def mutate(d,**extra):return dict(d,**extra)
merge,watch,recall,grid,atlas=engines.values()

class Weave(unittest.TestCase):
    def setUp(self):self.d=example(2)
    def test_choice(self):
        r=merge(self.d);a=r['records'][0];self.assertEqual(a['fields']['year']['selected']['value'],'2025');self.assertIn('year',a['conflicts']);self.assertEqual(r['summary']['clusters'],2)
    def test_title(self):self.assertIn('same_title',merge(self.d)['review'][0]['reason'])
    def test_order(self):
        a=merge(self.d);self.d['rows'].reverse();self.assertEqual(a,merge(self.d))
    def test_bridge(self):
        self.d['rows'][1]['raw']['pmid']='120';self.d['rows'][2]['raw']['doi']='10.1234/different'
        a=merge(self.d);self.assertEqual(a['summary']['clusters'],2);self.assertIn('identifier_conflict',[x['reason'] for x in a['review']])
    def test_partial(self):
        self.d['databases'][0]['status']='timeout';self.assertEqual(merge(self.d)['summary']['incomplete'],['X'])
    def test_missing(self):
        self.d['rows'][0]['raw']={'DOI':'invalid'};self.assertEqual(merge(self.d)['invalid'],{'x1':['DOI']})
    def test_coverage(self):
        r=merge(self.d);self.assertEqual(r['databases']['E']['only_observed_here'],['e9']);self.assertEqual(r['overlap'][0]['shared'],['e7'])
    def test_empty(self):self.assertEqual(merge(mutate(self.d,rows=[]))['records'],[])

class Watch(unittest.TestCase):
    def setUp(self):self.d=example(3)
    def test_replay(self):
        a=watch(self.d);self.assertEqual(a['summary']['proposed'],2);b=watch(mutate(self.d,prior=a['next_state']));self.assertFalse(b['proposals']);self.assertEqual(b['next_state'],a['next_state'])
    def test_endpoints(self):
        r=watch(self.d);self.assertEqual([x['decision'] for x in r['decisions']],['first_local_import','correction','next_window','already_seen'])
    def test_order(self):
        r=watch(self.d);self.d['events'].reverse();self.assertEqual(r,watch(self.d))
    def test_pause(self):
        r=watch(mutate(self.d,paused=True));self.assertFalse(r['proposals']);self.assertEqual(r['next_state']['watermarks'],self.d['prior']['watermarks'])
    def test_retraction(self):
        self.d['events'][2].update(work='W1',kind='retraction',relevant=False);a=watch(self.d);self.assertEqual([r['kind'] for r in a['proposals']],['retraction']);self.assertEqual(len(a['superseded']),1)
    def test_lookback(self):
        self.d['events'][0]['imported']='2026-03-31T02:00:00Z';self.assertEqual(watch(self.d)['proposals'][0]['kind'],'recovered_import')
    def test_gap(self):
        self.d['prior']['watermarks']['A']='2026-03-01T01:00:00Z';self.assertEqual(watch(self.d)['gaps']['A'],'uncovered interval')
    def test_no_timezone(self):
        self.d['events'][0]['imported']='2026-04-01';self.assertIn('A',watch(self.d)['gaps'])
    def test_empty(self):self.assertFalse(watch(mutate(self.d,events=[]))['proposals'])

class Map(unittest.TestCase):
    def setUp(self):self.d=example(4)
    def test_gain(self):
        r=recall(self.d);self.assertEqual(r['recovered'],['B']);self.assertEqual(r['final']['missing'],['C']);self.assertEqual(r['final']['coverage'],2/3)
    def test_zero_gain(self):
        self.d['queries'].append(mutate(self.d['queries'][1],id='Q3'));self.assertEqual(recall(self.d)['steps'][-1]['new_references'],[])
    def test_zero_denominator(self):
        for r in self.d['reference']:r['include']=False
        self.assertIsNone(recall(self.d)['final']['coverage'])
    def test_failure(self):
        self.d['queries'][1]['status']='timeout';a=recall(self.d);self.assertEqual(a['final']['n'],1);self.assertIn('incomplete_return',a['matrix']['B'][1]['reasons'])
    def test_observed(self):
        self.d['queries'][0]['returned']=['x2','x2'];self.assertEqual(recall(self.d)['baseline']['hits'],['B'])
    def test_no_return_id(self):
        self.d['queries'][1]['returned']=['x4'];self.assertRaises(ValueError,recall,self.d)
    def test_time(self):
        self.d['queries'][0]['years']=[2012,2020];self.d['docs'][0]['year']=2021;self.assertIn('outside_years',recall(self.d)['matrix']['A'][0]['reasons'])
    def test_no_cross_word(self):
        self.d['docs'][0]['title']='industry';self.assertEqual(recall(self.d)['baseline']['n'],0)

class Grid(unittest.TestCase):
    def setUp(self):self.d=example(5);self.p=self.d['papers'][0];self.rows=self.p['assessments']
    def test_domains(self):
        a=grid(self.d);self.assertEqual(len(a['papers'][0]['domains']),4);self.assertEqual(a['papers'][0]['grade'],'insufficient');self.assertIsNone(a['agreement']['fraction'])
    def test_relocate(self):
        self.rows[0]['evidence'][0]['segment']='T';self.assertRaisesRegex(ValueError,'quote not in',grid,self.d)
    def test_missing(self):self.rows.pop();self.assertRaisesRegex(ValueError,'rubric mismatch',grid,self.d)
    def test_critical(self):self.rows[0]['risk']='high';self.assertEqual(grid(self.d)['papers'][0]['grade'],'critical_concern')
    def test_no_anchor(self):self.rows[0]['evidence']=[];self.assertRaises(ValueError,grid,self.d)
    def test_pair(self):self.rows[0].update(second='high',review_ref='r2');self.assertEqual(grid(self.d)['agreement']['fraction'],0)
    def test_ambiguous(self):self.p['segments'][0]['text']*=2;self.assertEqual(grid(self.d)['summary']['review'],3)
    def test_na(self):
        for r in self.rows:r['risk']='na'
        self.assertEqual(grid(self.d)['papers'][0]['grade'],'not_applicable')

class Atlas(unittest.TestCase):
    def setUp(self):self.d=example(6)
    def test_dual(self):
        n,t=atlas(self.d)['searches'];self.assertEqual(n['patents'],['P1']);self.assertEqual(t['patents'],['P1']);self.assertEqual(t['papers'],['T1'])
    def test_role(self):self.d['queries'][0]['role']='grant';self.assertEqual(atlas(self.d)['searches'][0]['hits'],{})
    def test_ocr(self):self.d['records'][0]['claims'][0]['uncertain']=True;self.assertEqual(atlas(self.d)['searches'][1]['patents'],[])
    def test_boundary(self):self.d['records'][0]['access']='metadata';self.assertEqual(atlas(self.d)['searches'][1]['patents'],[])
    def test_block(self):
        self.d['records'][0]['access']='blocked';r=atlas(self.d);self.assertFalse(r['observed_links']);self.assertNotIn('P1',r['records'])
    def test_date(self):
        self.d['records'][0]['observations']=[dict(date='2010',event='grant',at='p1')];self.assertEqual(atlas(self.d)['records']['P1']['current_status'],'unknown')
    def test_bad_edge(self):self.d['edges'][0]['b']='P3';self.assertRaises(ValueError,atlas,self.d)
    def test_zero(self):self.assertFalse(atlas(mutate(self.d,records=[],edges=[]))['records'])

class Schema(unittest.TestCase):
    def test_wrong_id(self):self.assertRaises(ValueError,validate,{'case_id':1},{'case_id':True})
    def test_nested_missing(self):
        c={'case_id':'x','output_contract':{'properties':{'rows':{'items':{'required':['decision']}}}}}
        self.assertRaises(ValueError,validate,c,{'case_id':'x','rows':[{}]})

class AdditionalChecks(unittest.TestCase):
    def test_batch_clock(self):
        d=example(3); a,b,c,e=d['events'];ss=[dict(id='1',status='ok',items=[a,b]),dict(id='2',status='partial',items=[c]),dict(id='3',status='ok',items=[c,e])]
        r=watch(dict(topic='x',snapshots=ss))['batches']
        self.assertEqual(r[0]['duplicates'],['b1']);self.assertIsNone(r[1]['not_observed']);self.assertEqual(r[2]['not_observed'],['W1']);self.assertEqual(r[2]['first_in_series'],['W2'])
    def test_fuzzy(self):
        d=example(2);d['rows'][0]['raw']['title']=['Thin film thermal coating'];d['rows'][2]['raw']['title']='Thin film thermal coating studies'
        r=merge(d);self.assertTrue(any(x['reason']=='check_near_title' for x in r['review']));self.assertEqual(r['summary']['clusters'],2)
    def test_allowlist(self):
        d=example(6);d['records'][0]['allowed_fields']=['title'];self.assertEqual(atlas(d)['searches'][1]['patents'],[])
if __name__=='__main__':unittest.main(verbosity=2)
