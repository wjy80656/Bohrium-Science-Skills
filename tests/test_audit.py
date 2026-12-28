import copy, json, sys, unittest
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'01-literature-retrieval'/'01-screen-ledger'
sys.path.insert(0,str(root/'scripts'))
from audit import audit,review_table
from ledger import run

class AuditTests(unittest.TestCase):
    def setUp(self):
        self.base=root/'example'
        self.s=json.loads((self.base/'snapshot.json').read_text(encoding='utf8'))
        self.p=json.loads((self.base/'plan.json').read_text(encoding='utf8'))
    def run_audit(self):return audit(self.s,self.p,self.base)
    def test_funnel(self):
        r=self.run_audit(); q=r['query_union']
        self.assertEqual((q['coverage'],q['missed_kept'],q['excluded_hits'],q['review_hits']),(.5,['C'],['B'],['D']))
        self.assertEqual(r['rows'][0]['ahead_of_next']['only_here'],['numeric'])
        self.assertIn('| Z | A | duplicate |',review_table(r))
    def test_expansion(self):
        q=copy.deepcopy(self.s['queries'][0]);q['id']='q2';q['raw']='(mirror OR reflector) AND (dust OR particulate deposits)'
        q['all'][1].append('particulate deposits');self.s['queries'].append(q)
        r=self.run_audit();self.assertEqual(r['queries'][1]['incremental_kept'],['C']);self.assertEqual(r['query_union']['coverage'],1)
    def test_duplicate_hit_only(self):
        self.s['docs'][0]['abstract']='';self.s['docs'][0]['title']=''
        self.assertEqual(self.run_audit()['query_union']['kept_hits'],['A'])
    def test_disagreement_across_exports(self):
        self.s['docs'][0]['opinions']=[dict(id='1',label='keep')]
        self.s['docs'][-1]['opinions']=[dict(id='2',label='exclude')]
        with self.assertRaisesRegex(ValueError,'conflicting opinions'):self.run_audit()
        self.p['rows'][0]['adjudication']='A.abstract, field trial confirmed'
        self.assertEqual(self.run_audit()['rows'][0]['disagreement'],['exclude','keep'])
    def test_diff_doi(self):
        self.s['docs'][0]['doi']='https://doi.org/10.1234/a';self.s['docs'][-1]['doi']='10.1234/b'
        self.assertEqual(self.run_audit()['identity_checks'][0]['kind'],'different_doi_merged')
    def test_normalization_no_force_merge(self):
        self.s['docs'][0]['doi']='doi:10.1234/A';self.s['docs'][2]['doi']='https://doi.org/10.1234/a'
        r=self.run_audit();self.assertEqual(r['identity_checks'][0]['ids'],['A','C']);self.assertEqual(r['top_k'],['A','C'])
    def test_both_lists_omit_one(self):
        self.p['universe'].pop();self.p['rows'].pop()
        with self.assertRaisesRegex(ValueError,'snapshot mismatch'):self.run_audit()
    def test_drop_preference(self):
        self.p['k']=1;self.p['rows'][0]['checks']['numeric']='?';self.p['rows'][2]['checks']['numeric']='+1'
        t=self.run_audit()['preference_sensitivity'][0];self.assertEqual((t['entered'],t['left']),(['A'],['C']))
    def test_no_query(self):
        self.s.pop('queries');self.assertIsNone(self.run_audit()['query_union'])
    def test_zero_denominator(self):
        self.s['docs']=[];self.p.update(rows=[],universe=[])
        self.assertIsNone(self.run_audit()['query_union']['coverage'])
    def test_cross_record_quote(self):
        self.p['rows'][0]['evidence'][0]=self.p['rows'][2]['evidence'][0]
        with self.assertRaisesRegex(ValueError,'outside its family'):self.run_audit()
    def test_repeated_evidence_not_conflict(self):
        r=self.p['rows'][0];r['evidence']*=2;r['checks']['numeric']='!1,2'
        with self.assertRaisesRegex(ValueError,'both conflict'):self.run_audit()
    def test_tie_stability(self):
        row=self.p['rows'][0];row['evidence']=[['field','data']];self.p['rows']=[]
        for i in reversed(range(500)):
            self.p['rows'].append(dict(row,id=f'R{i:03d}'))
        self.p['universe']=[r['id'] for r in self.p['rows']];self.s['docs']=[{'id':i} for i in self.p['universe']]
        r=self.run_audit();self.assertEqual(len(r['boundary_tie']),500);self.assertEqual(r['top_k'],['R000','R001'])

if __name__=='__main__':unittest.main()
