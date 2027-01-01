"""Recognize repeated rejected sets of empty BSL procedures. No platform verdict."""
import json
import re


def empty_module(text):
    lines = [line.split('//', 1)[0].strip() for line in text.splitlines()]
    lines = [line for line in lines if line and not re.fullmatch(
        r'(?:#(?:Область\s+\w+|КонецОбласти)|&(?:НаКлиенте|НаСервере|НаСервереБезКонтекста))', line, re.I)]
    if not lines or len(lines) % 2:
        return False
    for start, end in zip(lines[::2], lines[1::2]):
        match = re.fullmatch(r'(Процедура|Функция)\s+\w+\s*\([\w,\s]*\)\s*(?:Экспорт)?', start, re.I)
        if not match:
            return False
        closing = 'конецфункции' if match[1].casefold() == 'функция' else 'конецпроцедуры'
        if end.casefold() != closing:
            return False
    return True


def rejected_stubs(root):
    requests = sorted((root/'checks').glob('*/request.json'), key=lambda p: p.stat().st_mtime_ns)
    if len(requests) < 3:
        return False
    draft = root/'workspace/harness-drafts'
    revision = (root/'metadata-current').read_text().strip()
    xml = (draft/'Form.xml').read_bytes()
    current = {p.name:p.read_bytes() for p in draft.glob('*.bsl')}
    signature = None
    for req in reversed(requests[-3:]):
        path = req.parent
        if not (path/'result.json').is_file():
            return False
        result = json.loads((path/'result.json').read_bytes())
        if result.get('stage') != 'gate' or result.get('accepted') is not False or not result.get('errors'):
            return False
        if json.loads(req.read_bytes())['revision'] != revision or (path/'Form.xml').read_bytes() != xml:
            return False
        files = {p.name:p.read_bytes() for p in path.glob('*.bsl')}
        if not files or not all(empty_module(data.decode('utf-8-sig')) for data in files.values()):
            return False
        if signature is None:
            if current != files:
                return False
            signature = result['errors']
        if result['errors'] != signature:
            return False
    return True
