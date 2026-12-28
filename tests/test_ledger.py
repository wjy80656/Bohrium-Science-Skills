"""Offline regression checks for the local example; not official case outputs."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / '01-literature-retrieval' / '01-screen-ledger'
sys.path.insert(0,str(ROOT / 'scripts'))
from ledger import run
from replay import replay

base = ROOT / 'example'

class Screening(unittest.TestCase):
    def setUp(self):
        self.p = json.loads((base/'plan.json').read_text(encoding='utf8'))
        self.snap = json.loads((base/'snapshot.json').read_text(encoding='utf8'))
        self.a,self.b,self.c,self.d,self.z = self.p['rows']

    def report(self):
        return run(self.p,base)

    def test_demo(self):
        r = self.report()
        self.assertEqual(r['ranked'],['A','C'])
        self.assertEqual(r['possible_cut_challengers'],['D'])
        self.assertEqual([x['decision'] for x in r['rows']],['keep','keep','review','exclude','duplicate'])
        self.assertEqual(replay(self.snap)[0]['retrieved'],['A','B','D','Z'])

    def test_order_invariance(self):
        r = self.report()
        self.p['rows'].reverse()
        self.assertEqual(self.report(),r)

    def test_coverage(self):
        self.p['rows'].pop()
        with self.assertRaisesRegex(ValueError,'missing'): self.report()

    def test_duplicate_id(self):
        self.z['id'] = 'A'
        with self.assertRaisesRegex(ValueError,'repeated'): self.report()

    def test_bad_merge(self):
        self.z['duplicate_of']='Z'
        with self.assertRaisesRegex(ValueError,'canonical'): self.report()

    def test_false_quote(self):
        self.a['evidence'][0][1]='reduced by 80%'
        with self.assertRaisesRegex(ValueError,'quote not found'): self.report()

    def test_wrong_document(self):
        self.a['evidence'][0][2]='snapshot.json#/docs/1/abstract'
        with self.assertRaisesRegex(ValueError,'quote not found'): self.report()

    def test_two_conflicting_sources(self):
        self.a['checks']['field_trial']='!1,2'
        self.a['evidence'].append(['fixture #2','lab only'])
        self.a['next']='check method'
        self.assertEqual(self.report()['ranked'],['C'])
        self.assertIn('A',self.report()['review_order'])

    def test_bad_conflict(self):
        self.a['checks']['mirror']='!1,1'
        with self.assertRaisesRegex(ValueError,'both conflict'): self.report()

    def test_invalid_reference(self):
        self.a['checks']['mirror']='+9'
        with self.assertRaisesRegex(ValueError,'bad evidence'): self.report()

    def test_empty(self):
        self.p.update(universe=[],rows=[])
        self.assertEqual(self.report()['screening_state'],'empty_input')

    def test_no_keep(self):
        self.p.update(universe=['B'],rows=[self.b])
        self.assertEqual(self.report()['screening_state'],'no_keep')

    def test_tie_cut(self):
        self.a['checks']['numeric']='?'
        self.p['k']=1
        r=self.report()
        self.assertEqual((r['top_k'],r['boundary_tie']),(['A'],['A','C']))

    def test_no_padding(self):
        self.p['k']=99
        self.assertEqual(self.report()['top_k'],['A','C'])

    def test_missing_abstract(self):
        self.assertEqual(replay(self.snap)[0]['log'][3]['missing_fields'],['abstract'])

    def test_not(self):
        self.snap['queries'][0]['not']=['review']
        self.assertEqual(replay(self.snap)[0]['retrieved'],['A','D','Z'])

    def test_boundary_and_unicode(self):
        self.snap['docs']=[dict(id='1',title='Dusty mirror'),dict(id='2',title='DUST-MIRROR')]
        self.assertEqual(replay(self.snap)[0]['retrieved'],['2'])

    def test_query_delta(self):
        q=self.snap['queries'][0]
        q['all'][1].append('particulate deposits')
        self.assertEqual(replay(self.snap)[0]['retrieved'],['A','B','C','D','Z'])

if __name__=='__main__': unittest.main(verbosity=2)
