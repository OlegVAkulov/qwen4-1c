"""Guard strict managed-form edits before replacing the working draft."""
from pathlib import Path
import hashlib
import json
import re
import tempfile
import xml.etree.ElementTree as ET
from tools.form_bindings import validate_form, form_inventory

NS = '{http://v8.1c.ru/8.3/xcf/logform}'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inspect_form(data):
    if not data or len(data) > 1600000 or re.search(br'<!DOCTYPE|<!ENTITY|\x00', data, re.I):
        raise ValueError('unsafe XML')
    node = ET.fromstring(data)
    if node.tag != NS+'Form':
        raise ValueError(f'Ext/Form.xml: expected {NS}Form, got {node.tag}. MDClasses is a descriptor.')
    if node.find(NS+'AutoCommandBar') is None:
        raise ValueError('Ext/Form.xml: missing logform AutoCommandBar')
    for group in node.iter(NS+'Events'):
        seen=set()
        for event in group.findall(NS+'Event'):
            signature=(event.get('name'),event.get('callType'),(event.text or '').strip())
            if signature in seen:
                raise ValueError('duplicate event binding: '+str(signature))
            seen.add(signature)
    # Ignore indentation only, preserve text, prefix bindings and element order.
    return sha(re.sub(r'>[ \t]*[\r\n]\s*<', '><', data.decode('utf-8-sig')).encode())


def edit(root, path, code, commit):
    before = path.read_bytes() if path.exists() else None
    current = sha(before) if before is not None else None
    def reject(message, **extra):
        return dict(accepted=False, changed=False, executed=False, error=message,
                    path='harness-drafts/Form.xml', base_sha256=current, **extra)
    data = code.encode('utf8')
    try:
        fingerprint = inspect_form(data)
    except (ET.ParseError, ValueError, LookupError) as exc:
        return reject(str(exc))
    pointer = root/'metadata-current'
    revision = pointer.read_bytes()
    history = root/'checks'/'form-history'
    history.mkdir(exist_ok=True)
    record = history/sha(revision+fingerprint.encode())
    # Allow repairing an invalid legacy draft even if the intermediate XML
    # used to lack bindings. Revalidate it and keep acceptance separate.
    repairing = before and 'duplicate_attribute' in (form_inventory(before) or {})
    if record.exists() and not repairing:
        return reject('Repeated rejected XML in same metadata revision', duplicate=True,
                      previous=json.loads(record.read_bytes()), sha256=current,
                      text=before.decode('utf8')[:3200] if before else '')
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)/'Form.xml'
        stage.write_bytes(data)
        result = validate_form(root, stage)
    if result.get('bindings')=='INVALID':
        return reject(result['output'])
    if revision != pointer.read_bytes() or (path.read_bytes() if path.exists() else None) != before:
        return reject('draft or metadata changed')
    commit()
    if path.read_bytes() != data:
        raise ValueError('concurrent XML edit')
    if result['exit']:
        record.write_text(json.dumps(result),encoding='utf8')
    return dict(result, path='harness-drafts/Form.xml', changed=True, mode='form_validation',
                behavior='not_tested', accepted=False)
