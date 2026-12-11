import tempfile
import unittest
from pathlib import Path
from repoctl.config import load, input_values, differences
from repoctl.state import apply
from unittest.mock import patch

class ValuesTests(unittest.TestCase):
    def setUp(self):
        self.cfg=load(Path(__file__).resolve().parents[1]/'example')
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.env=Path(self.tmp.name)/'values.env'
        self.env.write_text('DEPLOY_ENABLED=false\nDEPLOY_TOKEN=abc\n')
    def test_values(self):
        values=input_values(self.cfg,self.env)
        self.assertEqual(values['DEPLOY_ENABLED'],'false')
        live={**self.cfg,'variables':{'repository':{},'environments':{'production':{'DEPLOY_ENABLED':'true'}}}}
        self.assertEqual(differences(self.cfg,live),[])
        self.assertEqual(differences(self.cfg,live,values),['variables: production/DEPLOY_ENABLED'])
    def test_missing(self):
        self.env.write_text('DEPLOY_TOKEN=abc\n')
        with self.assertRaisesRegex(ValueError,'Missing variables: DEPLOY_ENABLED'):
            input_values(self.cfg,self.env)
    @patch('repoctl.state.run')
    @patch('repoctl.state.pages',return_value=[])
    @patch('repoctl.state.api')
    def test_apply(self,api,pages,run):
        apply('repos/a/b','a/b',self.cfg,input_values(self.cfg,self.env))
        run.assert_any_call('gh','variable','set','DEPLOY_ENABLED','--repo','a/b','--env','production',data=b'false')
