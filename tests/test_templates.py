import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from repoctl.config import load, differences
from repoctl.templates import template_source, export_output

EXAMPLE = Path(__file__).resolve().parents[1] / 'example.tar.gz'

class TemplateTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'; source.mkdir()
            template_source(str(EXAMPLE), source)
            cfg = load(source)
            self.assertEqual(differences(cfg, cfg), [])
            directory = root / 'directory'
            archive = root / 'out.tar.gz'
            export_output(source, directory, 'directory')
            export_output(source, archive, 'tarball')
            unpack = root / 'unpack'; unpack.mkdir()
            template_source(str(archive), unpack)
            self.assertEqual(load(directory), load(unpack))
            for path in directory.rglob('*'):
                if path.is_file():
                    self.assertEqual(path.read_bytes(), (unpack / path.relative_to(directory)).read_bytes())
            with self.assertRaises(FileExistsError):
                export_output(source, directory, 'directory')
            with self.assertRaises(FileExistsError):
                export_output(source, archive, 'tarball')

    @patch('repoctl.templates.run')
    @patch('repoctl.templates.api')
    def test_remote(self, api, run):
        import io, tarfile
        sha = 'a' * 40
        api.return_value = {'sha': sha}
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w:gz') as archive:
            archive.add(EXAMPLE.parent / 'example', arcname='owner-repo/java')
        run.return_value = buffer.getvalue()
        for suffix, ref in [('', 'main'), ('@v1.0', 'v1.0'), ('@feature/test', 'feature%2Ftest')]:
            with tempfile.TemporaryDirectory() as tmp:
                result = template_source(f'owner/repo{suffix}:java', Path(tmp))
                self.assertTrue(load(result)['rulesets'])
                api.assert_called_with('repos/owner/repo/commits/' + ref)
                run.assert_called_with('gh', 'api', 'repos/owner/repo/tarball/' + sha)
