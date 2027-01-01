import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.bsl_audit import audit, files


class TestAudit(unittest.TestCase):
    def test_mixed(self):
        self.assertEqual(audit('Ёж = 1;\n  Кoд = 2;', set()), [dict(line=2, column=3)])

    def test_literals(self):
        self.assertFalse(audit('X = "Кoд ""Кoд""\n|Кoд"; // Кoд\nЕсли Флаг Тогда', set()))

    def test_known_normalized(self):
        self.assertFalse(audit('HTTPКлиент', {'httpклиент'}))

    def test_unchanged(self):
        self.assertFalse(audit('Функция Сумма(Число1, Число2) Экспорт', set()))

    def test_empty_input_is_not_success(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                files(Path(tmp))
