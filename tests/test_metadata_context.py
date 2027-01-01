from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from xml.etree import ElementTree as ET

from tools.metadata_context import context


class MetadataContext(TestCase):
    def test_context_preserves_modules_and_separates_forms(self):
        with TemporaryDirectory() as root:
            base, ext, out = [Path(root) / x for x in ('base', 'ext', 'out')]
            out.mkdir()
            doc = Path('Documents/Example.xml')
            form = Path('Documents/Example/Forms/Main/Ext/Form.xml')
            module = form.with_suffix('') / 'Module.bsl'
            for tree in (base, ext):
                (tree / module.parent).mkdir(parents=True)
                extra = '<CommonModule>New</CommonModule>' if tree == ext else ''
                (tree / 'Configuration.xml').write_text(
                    '<Root><Configuration><ChildObjects><Document>Example</Document>'
                    + extra + '</ChildObjects></Configuration></Root>')
                (tree / doc).write_text(tree.name)
                (tree / 'Documents/Example/Forms/Main.xml').write_text(tree.name)
                (tree / form).write_text('<bad/>')
                (tree / module).write_bytes(tree.name.encode())
            context(ext, base, out)
            self.assertEqual((out / doc).read_text(), 'base')
            self.assertEqual((out / module).read_bytes(), b'ext')
            self.assertFalse((out / form).exists())
            self.assertTrue((ext / form).exists())
            children = ET.parse(out / 'Configuration.xml').find('./Configuration/ChildObjects')
            self.assertEqual([e.text for e in children], ['Example', 'New'])
            with self.assertRaises(ValueError):
                context(ext, base, out)
