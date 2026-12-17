"""The staging frontend must target the test API and preserve SWA authentication."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from scripts.build_frontend_zip import build


class StagingPackageTests(unittest.TestCase):
    def setUp(self):
        self.frontend = Path(__file__).resolve().parents[1] / 'frontend'
        self.client = (self.frontend / 'account.js').read_bytes()
        self.prod = re.search(rb'https://[a-z0-9.-]+\.azurewebsites\.net', self.client)[0].decode()
        self.output = Path(self.enterContext(TemporaryDirectory())) / 'site.zip'

    def test_invalid_or_production_target_rejected_before_write(self):
        for origin in (self.prod, self.prod.upper(), self.prod + '.', 'https://a..b',
                       'https://user@example.invalid', 'https://staging.example.invalid?code=private',
                       'https://staging.example.invalid/api', 'http://staging.example.invalid'):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                build(origin, self.output)
            self.assertFalse(self.output.exists())

    def test_staging_package_is_separate_and_preserves_swa(self):
        origin = 'https://staging.example.invalid'
        build(origin, self.output)
        with ZipFile(self.output) as archive:
            self.assertIn((origin + '/api').encode(), archive.read('account.js'))
            self.assertEqual(archive.read('staticwebapp.config.json'),
                             (self.frontend / 'staticwebapp.config.json').read_bytes())
            for name in archive.namelist():
                self.assertNotIn(self.prod.encode(), archive.read(name))
                self.assertNotIn(name, ['host.json', 'function_app.py', 'local.settings.json'])
        self.assertEqual((self.frontend / 'account.js').read_bytes(), self.client)
