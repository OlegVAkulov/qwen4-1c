import hashlib
import unittest
from tools.draft_edit import draft_name, replacement


class DraftTest(unittest.TestCase):
    def test_aliases(self):
        manifest={'ObjectModule.bsl':['Documents/Example/Ext/ObjectModule.bsl']}
        for name in ('ObjectModule.bsl','harness-drafts/ObjectModule.bsl',r'Documents\Example\Ext\OBJECTMODULE.BSL'):
            self.assertEqual(draft_name(name,manifest),'ObjectModule.bsl')
        for path in ('../ObjectModule.bsl','Catalogs/Example/Ext/ObjectModule.bsl'):
            with self.assertRaises(ValueError):
                draft_name(path,manifest)
        with self.assertRaises(ValueError):
            draft_name('ObjectModule.bsl',{})

    def test_preserve(self):
        raw='\ufeff// пример – тест\r\naaa'.encode()
        sha=hashlib.sha256(raw).hexdigest()
        self.assertEqual(replacement(raw,sha,'–','-'),raw.replace('–'.encode(),b'-'))
        for old in ('aa','aaaX','','a'):
            with self.assertRaises(ValueError):
                replacement(raw,sha,old,'-')
        with self.assertRaises(ValueError):
            replacement(raw+b'x',sha,'–','-')
