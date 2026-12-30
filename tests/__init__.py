"""The offline tests, in the same folders as ``app``. Run them all from the repository's root::

    python -m unittest discover -s tests -t .

No test may read the live shop directory (AGENTS.md). Its default source is the catalogue database, so a developer's
login would let a test that forgets its made-up directory read the real one. The settings are cleared here, before any
test module loads, however the tests are started.
"""
import os

for _name in ('TECHSCOUT_CATALOG_URL', 'TECHSCOUT_SHOPS_WRITER_URL', 'TECHSCOUT_SHOPS_SOURCE',
              'TECHSCOUT_SHOPS_DIR', 'TECHSCOUT_SHOPS_FILE'):
    os.environ.pop(_name, None)
