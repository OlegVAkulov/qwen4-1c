import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools.form_edits import edit, NS


class Forms(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        (self.root/'checks').mkdir()
        self.rev = self.root/'metadata-current'
        self.rev.write_text('a'*64)
        self.path = self.root/'Form.xml'
        self.a = '<Form xmlns="'+NS[1:-1]+'"><AutoCommandBar/></Form>'
        self.b = self.a.replace('/>', ' id="-1"/>')
        mock = patch('tools.form_edits.validate_form',return_value={'exit':1})
        self.validator = mock.start()
        self.addCleanup(mock.stop)

    def apply(self, xml):
        return edit(self.root,self.path,xml,lambda:self.path.write_bytes(xml.encode()))

    def test_repair_legacy_duplicate(self):
        self.apply(self.a)
        group = '<Attributes><Attribute name="X"/><Attribute name="x"/></Attributes>'
        self.path.write_bytes(self.a.replace('</Form>',group+'</Form>').encode())
        result = self.apply(self.a)
        self.assertTrue(result['changed'])
        self.assertFalse(result['accepted'])
        self.assertEqual(self.validator.call_count,2)
        self.assertTrue(self.apply(self.a)['duplicate'])

    def test_aba_and_new_metadata(self):
        self.apply(self.a)
        self.apply(self.b)
        repeated=self.apply(self.a)
        self.assertTrue(repeated['duplicate'])
        self.assertEqual(repeated['text'],self.b)
        self.assertEqual(self.path.read_text(),self.b)
        self.assertEqual(self.validator.call_count,2)
        self.rev.write_text('b'*64)
        self.assertTrue(self.apply(self.a)['changed'])

    def test_bad_root_atomic(self):
        self.apply(self.a)
        for x in ('<Form>',self.a.replace('xcf/logform','MDClasses'),'<MetaDataObject/>',
                  self.a.replace('<AutoCommandBar/>',''),'<!DOCTYPE Form>'+self.a):
            self.assertFalse(self.apply(x)['changed'])
            self.assertEqual(self.path.read_text(),self.a)

    def test_success_not_blacklisted(self):
        self.validator.return_value={'exit':0}
        for xml in (self.a,self.b,self.a):
            self.assertTrue(self.apply(xml)['changed'])

    def test_duplicate_same_event_group_only(self):
        event='<Event name="OnOpen">Test</Event>'
        xml=self.a.replace('</Form>','<Events>'+event+event+'</Events></Form>')
        self.assertIn('duplicate event',self.apply(xml)['error'])
        self.assertFalse(self.path.exists())
        split=xml.replace(event+event,event+'</Events><BaseForm><Events>'+event).replace('</Form>','</BaseForm></Form>')
        self.assertTrue(self.apply(split)['changed'])

class AttributeNames(unittest.TestCase):
    def test_duplicate(self):
        from tools.form_bindings import form_inventory
        group = '<Attributes><Attribute name="Item"/></Attributes>'
        def check(body):
            return form_inventory(('<Form xmlns="'+NS[1:-1]+'">'+body+'</Form>').encode())
        self.assertEqual(check(group+'<BaseForm>'+group+'</BaseForm>')['active']['Attribute'],1)
        self.assertEqual(check(group.replace('</Attributes>','<Attribute name="item"/></Attributes>'))['duplicate_attribute'],'item')
