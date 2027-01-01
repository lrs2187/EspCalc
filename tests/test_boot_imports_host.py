#!/usr/bin/env python3
"""Host checks for boot import structure and the deploy payload."""
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


class BootImportLayoutTests(unittest.TestCase):
    def run_probe(self, code):
        return subprocess.check_output(
            [sys.executable, '-c',
             'import sys; sys.path.insert(0, %r); %s' % (str(ROOT / 'src'), code)],
            cwd=str(ROOT), text=True).strip()

    def test_views_has_no_eager_package_initializer(self):
        self.assertTrue((ROOT / 'src' / 'views').is_dir())
        self.assertFalse((ROOT / 'src' / 'views' / '__init__.py').exists())
        self.assertEqual(self.run_probe(
            "import views.splash; print(' '.join(str(int(n in sys.modules)) "
            "for n in ('views.home', 'views.menu', 'views.quickapps')))"),
            '0 0 0')

    def test_startup_does_not_import_the_application_before_splash(self):
        self.assertEqual(self.run_probe(
            "import startup; print(' '.join(str(int(n in sys.modules)) "
            "for n in ('app', 'views.home', 'views.menu')))"),
            '0 0 0')

    def test_source_and_tests_use_direct_view_imports(self):
        forbidden = re.compile(r'^\s*(?:from views import|import views\b)')
        offenders = []
        for root in (ROOT / 'src', ROOT / 'tests'):
            for path in root.rglob('*.py'):
                for number, line in enumerate(
                        path.read_text(encoding='utf-8').splitlines(), 1):
                    if forbidden.match(line):
                        offenders.append('%s:%d: %s' % (path, number, line.strip()))
        self.assertEqual(offenders, [])


class DeployPayloadTests(unittest.TestCase):
    def test_payload_uploads_generated_assets_source(self):
        import deploy_ui
        files = deploy_ui.payload_files()
        targets = {target for target, _ in files}
        self.assertIn('/firefly/core/assets.py', targets)
        self.assertNotIn('/firefly/core/assets.mpy', targets)
        self.assertIn('/views/splash.py', targets)
        self.assertIn('/firefly/core/regular16.bin', targets)


if __name__ == '__main__':
    unittest.main()
