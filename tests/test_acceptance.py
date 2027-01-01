import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools import acceptance as receipt


class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.d=self.root/'workspace/harness-drafts'
        self.d.mkdir(parents=True)
        (self.root/'prompt.txt').write_bytes(b'original')
        (self.root/'metadata-current').write_text('a'*64)
        (self.d/'CommonModule.bsl').write_bytes(b'x')
        (self.d/'Form.xml').write_bytes(b'y')
        self.log=self.root/'log'
        self.log.write_text(json.dumps(dict(type='final',sessionId='session-abc',reason=dict(kind='completed'))))
        self.err=dict(accepted=False,stage='gate',errors=['demo'])
        self.calls=[]

    def invoke(self,i,sid,data):
        self.calls.append((sid,data))
        return 0,self.log

    def save(self,**override):
        d=self.root/'checks/one'
        d.mkdir(parents=True)
        rev,files=receipt.state(self.root)
        for k,v in files.items():(d/k).write_bytes(v)
        (d/'request.json').write_text(json.dumps(dict(revision=rev)))
        (d/'review').write_text('fixture')
        r=dict(accepted=True,stage='LOCAL',documents=137,forms=57,rollback=True)
        (d/'result.json').write_text(json.dumps({**r,**override}))

    def test_stop_duplicate(self):
        self.assertEqual(receipt.run(self.root,self.invoke,lambda *_:self.err),3)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.calls[0],(None,b'original'))
        self.assertEqual(self.calls[1][0],'session-abc')
        self.assertEqual(json.loads(self.calls[1][1]),dict(work1c_validation=self.err))

    def test_cycle(self):
        def invoke(i,sid,data):
            (self.d/'Form.xml').write_text(['a','b','a'][i])
            return self.invoke(i,sid,data)
        self.assertEqual(receipt.run(self.root,invoke,lambda *_:self.err),3)
        self.assertEqual(len(self.calls),3)

    def test_success_after_fix(self):
        def invoke(i,sid,data):
            if i:
                (self.d/'Form.xml').write_text('new')
                self.save()
            return self.invoke(i,sid,data)
        self.assertEqual(receipt.run(self.root,invoke,lambda *_:self.err),0)
        (self.root/'metadata-current').write_text('b'*64)
        self.assertFalse(receipt.passed(self.root))

    def test_receipt(self):
        self.save(forms=56)
        with self.assertRaises(ValueError):receipt.passed(self.root)

    def test_changed_files(self):
        self.save()
        (self.d/'Form.xml').write_text('different')
        self.assertFalse(receipt.passed(self.root))

    def test_interrupted(self):
        self.assertEqual(receipt.run(self.root,lambda *_:(1,self.log),None),1)
        self.log.write_text('{}')
        with self.assertRaises(ValueError):receipt.run(self.root,self.invoke,None)
