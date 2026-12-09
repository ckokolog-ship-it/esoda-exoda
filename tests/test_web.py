"""test_web.py -- the pages of ee-api (api/src/main/resources/web) in a real browser: the jar, the little bank and
the users of test_api.py; tests/web_check.js with Playwright (Chromium).

    EE_DSN=ee/<password>@localhost:1521/FREEPDB1 python3 -m pytest -q tests

Without EE_DSN, java, node or Playwright: skipped. The screenshots: EE_WEB_SHOTS=<folder>.
"""
import json
import os
import shutil
import subprocess

import pytest

import test_api  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
pytestmark = [test_api.pytestmark,
              pytest.mark.skipif(not shutil.which('node'), reason='node missing')]
env = test_api.env


def test_the_pages_in_a_browser(env):
    if subprocess.run(['node', '-e', "require('playwright')"], capture_output=True).returncode:
        pytest.skip('no Playwright for node')
    e = dict(os.environ, BASE=env['base'], YEAR=str(test_api.Y), PWS=json.dumps(test_api.PW),
             XSS='<img src=x onerror="window.__xss=1">', SHOTS=os.environ.get('EE_WEB_SHOTS', ''))
    r = subprocess.run(['node', os.path.join(HERE, 'web_check.js')], env=e, capture_output=True, text=True, timeout=180)
    print(r.stdout, r.stderr)
    assert r.returncode == 0, r.stdout + r.stderr
