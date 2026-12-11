import unittest
from unittest.mock import patch, call
from repoctl import github

class OwnershipTests(unittest.TestCase):
    def test_names(self):
        for spec, expected in [('project','alice/project'),('bob/project','bob/project'),('org/project','org/project')]:
            self.assertEqual(github.resolve_repo(spec,'alice'),expected)
        for spec in ['a/b/c','a/..','/repo','a/']:
            with self.assertRaises(ValueError): github.resolve_repo(spec,'alice')
    @patch('repoctl.github.api')
    def test_personal(self, api):
        github.create_repository('Alice/project','alice')
        api.assert_called_once_with('user/repos','POST',{'name':'project','private':True,'auto_init':False})
    @patch('repoctl.github.api')
    def test_org(self, api):
        api.side_effect=[{'type':'Organization'},{}]
        github.create_repository('org/project','alice')
        self.assertEqual(api.call_args_list,[call('users/org'),call('orgs/org/repos','POST',{'name':'project','private':True,'auto_init':False})])
    @patch('repoctl.github.api')
    def test_other_personal(self, api):
        api.return_value={'type':'User'}
        with self.assertRaises(ValueError): github.create_repository('bob/project','alice')
        api.assert_called_once_with('users/bob')

if __name__=='__main__': unittest.main()
