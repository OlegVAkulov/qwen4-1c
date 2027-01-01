import json
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess
from tools.form_bindings import validate_form, form_inventory


class BindingTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=root=Path(tmp.name).resolve()
        owner='Documents/D.xml'
        rev='f'*64
        (root/'metadata-current').write_text(rev)
        self.obj=root/'metadata-versions'/rev/owner
        self.base=root/'workspace/configuration'/owner
        self.form=root/'Form.xml'
        for p in (self.obj,self.base,self.form):
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(b'<root/>')
        tool=root/'validator.py'
        tool.write_bytes(b'pass')
        (root/'metadata-profile.json').write_text(json.dumps(dict(owner=owner,form_validator=str(tool),
            form_validator_sha256=hashlib.sha256(tool.read_bytes()).hexdigest())))

    def test_status(self):
        for status, ok in [('MATCHED_PATHS_ONLY',True),('FAIL',False),('INDETERMINATE',False),('',False)]:
            response=CompletedProcess([],0,('=== Metadata bindings: '+status).encode(),b'')
            with patch('subprocess.run',return_value=response) as call:
                result=validate_form(self.root,self.form)
                self.assertEqual(result['exit']==0,ok)
                self.assertEqual(call.call_args.args[0][-6:],['-FormPath',str(self.form),'-ObjectPath',str(self.obj),'-BaseObjectPath',str(self.base)])

    def test_missing(self):
        self.obj.unlink()
        with self.assertRaises(ValueError):validate_form(self.root,self.form)

    def test_inventory_separates_base(self):
        data=b'<Form xmlns="http://v8.1c.ru/8.3/xcf/logform"><Events><Event/></Events><BaseForm><Event/><DataPath/></BaseForm></Form>'
        inv=form_inventory(data)
        self.assertEqual(inv['active']['DataPath'],0)
        self.assertEqual(inv['active']['Event'],1)
        self.assertEqual(inv['base']['DataPath'],1)
        self.assertIsNone(form_inventory(b'<Form/>'))
