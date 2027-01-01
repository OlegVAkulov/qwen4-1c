import io
import json
import unittest
from tools.stream_guard import relay, StreamGuard

def event(**delta):
    return b'data: ' + json.dumps({'choices':[{'delta':delta}]},ensure_ascii=False).encode() + b'\r\n\r\n'

class TestGuard(unittest.TestCase):
    def test_exact(self):
        block = ''.join(f'{n:03d}' for n in range(366))
        records = []
        src = io.BytesIO(event(reasoning_content=block)*10)
        dst = io.BytesIO()
        relay(src,dst,records.append)
        self.assertTrue(src.closed)
        self.assertIn(b'repetition_loop',dst.getvalue())
        self.assertEqual((records[-1]['period'],records[-1]['copies']),(1098,8))
        self.assertNotIn(block,str(records))

    def test_passthrough(self):
        data = (b': keepalive\n\n' + event(reasoning=''.join(str(n) for n in range(50000))) +
                event(content='Строка();\n'*5000) +
                event(tool_calls=[{'function':{'arguments':'абвг'*3000}}]) +
                b'data: [DONE]\n\n')
        records = []
        dst = io.BytesIO()
        relay(io.BytesIO(data),dst,records.append)
        self.assertEqual(data,dst.getvalue())
        self.assertEqual(records[-1]['event'],'end')
        self.assertEqual(records[-1]['tool_chars'],12000)

    def test_partial(self):
        g = StreamGuard(lambda x: None)
        for b in event(reasoning='Пример'*800)+event(content='ответ')+event(reasoning='Пример'*800):
            self.assertFalse(g.feed(bytes([b])))
        self.assertEqual(g.stats['content_chars'],5)

    def test_short_cycle(self):
        g = StreamGuard(lambda x: None)
        self.assertTrue(g.feed(event(reasoning='аб'*5000)))
        self.assertEqual(g.loop[0],2)
