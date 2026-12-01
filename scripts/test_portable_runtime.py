"""Exercise runtime discovery with installed dependencies and an empty user profile."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import features, __version__ as pillow_version

import endpoint_cycle_contract as endpoint
import generic_sprite_workflow as workflow
from sheet_workflow_state import WorkflowError


class PortableRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='sprite-runtime-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.node = Path(workflow._node_exe())
        self.env = {key: os.environ[key] for key in ('SystemRoot', 'WINDIR', 'TEMP', 'TMP')
                    if key in os.environ}
        self.env.update(HOME=temp.name, USERPROFILE=temp.name, PATH=str(self.node.parent))

    def test_endpoint_digest_uses_node_from_path(self):
        expected = hashlib.sha256(b'{\n  "a": 1,\n  "z": 2\n}\n').hexdigest()
        with patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(endpoint.node_config_sha({'z': 2, 'a': 1}), expected)

    def test_decoder_uses_installed_pillow_and_real_jpeg_codec(self):
        with patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(endpoint.decoder_capabilities(), {
                'pillow_version': pillow_version, 'jpeg_codec_version': features.version_codec('jpg')})

    def test_explicit_invalid_node_does_not_use_path(self):
        self.env['TOWER_SPRITE_NODE_EXE'] = str(self.root / 'missing-node')
        with patch.dict(os.environ, self.env, clear=True), self.assertRaisesRegex(WorkflowError, 'NODE_RUNTIME_REQUIRED'):
            workflow._node_exe()

    def test_configured_existing_file_must_be_node_22_or_newer(self):
        self.env['TOWER_SPRITE_NODE_EXE'] = sys.executable
        with patch.dict(os.environ, self.env, clear=True), self.assertRaisesRegex(WorkflowError, 'NODE_RUNTIME_REQUIRED'):
            workflow._node_exe()

    def test_facade_supplies_its_python_and_filters_injection_variables(self):
        scripts = self.root / 'scripts'
        scripts.mkdir()
        (scripts / 'fal_sheet_transport.mjs').write_text("""
            const forbidden = ['PYTHONPATH', 'PYTHONHOME', 'NODE_PATH', 'NODE_OPTIONS', 'OTHER_SECRET'];
            process.stdout.write(JSON.stringify({state:'CHECKED', python:process.env.TOWER_SPRITE_PYTHON_EXE,
                inherited:forbidden.filter(name => name in process.env)}));
        """, encoding='utf-8')
        self.env.update(FAL_KEY='offline-fixture', PYTHONPATH='untrusted', PYTHONHOME='untrusted',
                        NODE_PATH='untrusted', NODE_OPTIONS='--require untrusted', OTHER_SECRET='fixture')
        with patch.dict(os.environ, self.env, clear=True), patch.object(workflow, 'SKILL_ROOT', self.root):
            result = workflow._transport('pricing', self.root)
        self.assertEqual(result, {'state': 'CHECKED', 'python': sys.executable, 'inherited': []})
