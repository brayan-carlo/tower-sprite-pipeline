"""Keep local installation instructions and linked examples usable in both distributions."""
import re
from pathlib import Path
import unittest
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]


class InstallationTests(unittest.TestCase):
    def test_installer_uses_the_repository_root(self):
        self.assertTrue((ROOT/'SKILL.md').is_file())
        self.assertTrue((ROOT/'scripts'/'generic_sprite_workflow.py').is_file())
        readme = (ROOT/'README.md').read_text(encoding='utf-8')
        self.assertNotIn("`skills/tower-sprite-pipeline", readme)
        self.assertNotIn("-LiteralPath 'skills/tower-sprite-pipeline'", readme)
        if (ROOT/'docs'/'INSTALL.md').exists():
            self.assertIn('git clone ', (ROOT/'docs'/'INSTALL.md').read_text(encoding='utf-8'))

    def test_map_example_is_a_real_section_of_the_distributed_document(self):
        source = ROOT/'references'/'living-backgrounds.md'
        links = re.findall(r'\[ejemplo del puesto lunar\]\(([^)]+)\)', source.read_text(encoding='utf-8'))
        self.assertEqual(len(links), 1)
        target, _, anchor = unquote(links[0]).partition('#')
        text = (source.parent/target).read_text(encoding='utf-8')
        if anchor:
            sections = re.findall(r'^#{1,6}\s+(.+)$', text, re.MULTILINE)
            self.assertIn(anchor, [re.sub(r'[^\w -]', '', s.lower()).replace(' ', '-') for s in sections])

    def test_paid_profiles_use_strict_observations_and_quote_is_read_only(self):
        instructions = (ROOT/'SKILL.md').read_text(encoding='utf-8')
        for token in ('--require-appearance', 'NEEDS_SOURCE_REVIEW', 'subject.appearance', 'quote', 'sin FAL'):
            self.assertIn(token.casefold(), instructions.casefold())
