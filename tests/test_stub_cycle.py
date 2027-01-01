import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from tools.stub_cycle import empty_module, rejected_stubs

STUB = 'Процедура Имя(Форма) Экспорт\n// комментарий\nКонецПроцедуры'

class Cycle(unittest.TestCase):
    def test_real_edit(self):
        self.assertTrue(empty_module('&НаКлиенте\n'+STUB))
        fn = 'Функция Имя()\nКонецФункции'
        self.assertTrue(empty_module(fn))
        self.assertFalse(empty_module(fn.replace('КонецФункции','КонецПроцедуры')))
        self.assertFalse(empty_module(fn.replace('КонецФункции','Возврат 1;\nКонецФункции')))
        self.assertFalse(empty_module(STUB.replace('//', 'А = 1; //')))
        self.assertFalse(empty_module(''))

    def test_cycle(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            draft = root/'workspace/harness-drafts'
            draft.mkdir(parents=True)
            (root/'metadata-current').write_text('rev')
            (draft/'Form.xml').write_bytes(b'form')
            for i in range(3):
                path = root/'checks'/str(i)
                path.mkdir(parents=True)
                (path/'request.json').write_text('{"revision":"rev"}')
                (path/'Form.xml').write_bytes(b'form')
                for folder in (draft,path):
                    (folder/'FormModule.bsl').write_text(STUB.replace('Имя','Имя'+str(i)),encoding='utf8')
                self.assertFalse(rejected_stubs(root))
                result = path/'result.json'
                result.write_text(json.dumps(dict(stage='gate',accepted=False,errors=['error'])))
            self.assertTrue(rejected_stubs(root))
            (draft/'Form.xml').write_bytes(b'new')
            self.assertFalse(rejected_stubs(root))
            (draft/'Form.xml').write_bytes(b'form')
            result.write_text(json.dumps(dict(stage='gate',accepted=False,errors=['other'])))
            self.assertFalse(rejected_stubs(root))
