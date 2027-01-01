import json
import unittest
from tools.stalled import stalled


def pair(i,tool,result):
    return [dict(type='tool_call',callId=i,tool=tool,input={'path':'Form.xml'}),dict(type='tool_result',callId=i,result=json.dumps(result))]


class StallTests(unittest.TestCase):
    def test_cached_cycle(self):
        case='work1c_test_extension'
        fail=dict(stage='gate',accepted=False,errors=['xml'])
        cache=dict(fail,duplicate=True,executed=False)
        rejected=dict(changed=False,error='same',sha256='a')
        log=pair(1,case,fail)+pair(2,'work1c_patch',rejected)+pair(3,case,cache)+pair(4,case,cache)
        self.assertFalse(stalled(log+pair(5,case,cache)))
        log+=pair(6,'work1c_patch',rejected)
        self.assertFalse(stalled(log))
        log+=pair(7,case,cache)
        self.assertTrue(stalled(log))
        self.assertFalse(stalled(log+pair(8,'work1c_patch',{'changed':True})))
        self.assertFalse(stalled(log+pair(9,case,{'accepted':True})))
        self.assertFalse(stalled(log+pair(10,case,cache)[:1]))

        from tempfile import TemporaryDirectory
        from pathlib import Path
        from tools.stalled import frozen_form
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'metadata-current').write_text('r')
            draft=root/'workspace/harness-drafts/Form.xml'
            draft.parent.mkdir(parents=True)
            draft.write_bytes(b'<Form/>')
            for i in ('a','b'):
                d=root/'checks'/i
                d.mkdir(parents=True)
                (d/'request.json').write_text(json.dumps(dict(revision='r')))
                (d/'Form.xml').write_bytes(draft.read_bytes())
                (d/'result.json').write_text(json.dumps(dict(fail,errors=[['Form.xml',0,'form','unknown']])))
            changed=pair(99,'work1c_patch',{'changed':True})
            changed[0]['input']['path']='Module.bsl'
            self.assertTrue(frozen_form(root,log+changed))
            draft.write_bytes(b'<New/>')
            self.assertFalse(frozen_form(root,log+changed))
            draft.write_bytes(b'<Form/>')
            (root/'metadata-current').write_text('new')
            self.assertFalse(frozen_form(root,log+changed))


class FormRepeatTest(unittest.TestCase):
    def test_progress_breaks_series(self):
        from tools.stalled import repeated_form_failures
        def pair(op='work1c_form',result='{"error":"duplicate"}'):
            return [dict(type='tool_call',callId='x',tool=op,input=dict(action='apply',base_sha256='a',revision='r')),
                    dict(type='tool_result',callId='x',result=result)]
        series=pair()*5+pair('work1c_source','{}')*35
        self.assertTrue(repeated_form_failures(series))
        self.assertFalse(repeated_form_failures(series[:-2]))
        self.assertFalse(repeated_form_failures(series+pair(result='{"changed":true}')))
        self.assertFalse(repeated_form_failures(series+pair()[:1]))
