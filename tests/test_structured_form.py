import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools import structured_form as f


class Structural(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        (self.root/'checks').mkdir()
        (self.root/'metadata-current').write_text('a')
        self.draft=self.root/'Form.xml'
        self.data=('<Form xmlns="'+f.NS[1:-1]+'"><AutoCommandBar/><BaseForm/></Form>').encode()
        self.draft.write_bytes(self.data)
        self.args=dict(action='apply',revision='a',base_sha256=f.digest(self.data),elements=[{'input':'Test'}])

    def run_edit(self,after,**kw):
        def generate(cfg,op,p,*args):
            p.write_bytes(after)
            return 'ok'
        with patch.object(f,'native',side_effect=generate),patch.object(f,'validate_form',return_value={'output':'Form.xml structure: PASS','exit':0}),patch('tools.form_edits.validate_form',return_value={'exit':0}):
            return f.operate_form(self.root,{},self.draft,'a',dict(self.args,**kw))

    def test_preview_apply_stale(self):
        after=self.data.replace(b'<BaseForm/>',b'<ChildItems/><BaseForm/>')
        result=self.run_edit(after,action='preview')
        self.assertEqual(self.draft.read_bytes(),self.data)
        self.assertTrue(self.run_edit(after)['changed'])
        self.assertEqual(f.digest(self.draft.read_bytes()),result['preview_sha256'])
        self.assertFalse(self.run_edit(after)['changed'])

    def test_base_preserved(self):
        with self.assertRaises(ValueError):
            self.run_edit(self.data.replace(b'<BaseForm/>',b'<BaseForm version="2"/>'))
        self.assertEqual(self.draft.read_bytes(),self.data)

    def test_markup_disabled(self):
        with self.assertRaises(ValueError):
            self.run_edit(self.data,elements=[{'input':'<Form/>'}])

    def test_event_inventory(self):
        data=self.data.replace(b'<BaseForm/>',b'<Events><Event>Open</Event></Events><BaseForm><Events><Event>Base</Event></Events></BaseForm>')
        module=self.root/'FormModule.bsl'
        self.assertEqual(f.handler_inventory(data,module)['declarations_not_found'],['Open'])
        module.write_text('Процедура OPEN()\nКонецПроцедуры',encoding='utf8')
        self.assertEqual(f.handler_inventory(data,module)['declarations_not_found'],[])
