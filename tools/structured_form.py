"""Run pinned Work1C form tools only against a private staged Form.xml."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from tools.form_edits import edit, inspect_form, NS
from tools.form_bindings import validate_form

HASHES = {
    'form-info':'c6501ab3eca31d3788fc9630b69c0d5eb930e7baa6f17e67abf0a47f730e5901',
    'form-edit':'7dd68efbc45625e7432b19db9d0b0bb5fd93db31c41487030299af795c547ed2',
}
FIELDS={'elements','attributes','commands','formEvents','elementEvents'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def native(config, op, path, *args):
    tool=Path(config['form_scripts'])/op/(op+'.py')
    if tool.resolve()!=tool or digest(tool.read_bytes())!=HASHES[op]:
        raise ValueError('unverified '+op)
    proc=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(tool),'-FormPath',str(path),*args],
                        cwd=path.parent,stdin=subprocess.DEVNULL,capture_output=True)
    output=(proc.stdout+proc.stderr).decode('utf8','replace').replace(str(path.parent),'stage').strip()
    if proc.returncode or '[WARN]' in output or '[ERROR]' in output:
        raise ValueError(output[-1200:])
    return output[:4000]


def base(data):
    inspect_form(data)
    node=ET.fromstring(data)
    children=node.findall(NS+'BaseForm')
    if len(children)!=1:
        raise ValueError('expected one BaseForm')
    return ET.tostring(children[0],encoding='unicode').strip()


def handler_inventory(data, module):
    import re
    node=ET.fromstring(data)
    names=sorted({(e.text or '').strip() for child in node if child.tag!=NS+'BaseForm'
                  for e in child.iter(NS+'Event') if (e.text or '').strip()})
    if module.resolve()!=module:
        raise ValueError('linked form module')
    source=module.read_text('utf-8-sig') if module.is_file() else ''
    declarations={s.casefold() for s in re.findall(r'(?im)^\s*(?:процедура|функция|procedure|function)\s+(\w+)\s*\(',source)}
    return dict(module=module.name,present=module.is_file(),events=names,
                declarations_not_found=[s for s in names if s.casefold() not in declarations],
                scope='draft_declarations_only',platform_verified=False)


def operate_form(root,cfg,draft,revision,args):
    if draft.resolve()!=draft or not draft.is_file():
        raise ValueError('missing or linked form')
    data=draft.read_bytes()
    current=digest(data)
    original=base(data)
    action=args['action']
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage=Path(tmp)/'Form.xml'
        stage.write_bytes(data)
        if action=='info':
            return dict(sha256=current,revision=revision,handlers=handler_inventory(data,draft.with_name('FormModule.bsl')),info=native(cfg,'form-info',stage,'-Limit','80'),
                        check=validate_form(root,stage),accepted=False)
        if action not in ('apply','preview'):
            raise ValueError('invalid operation')
        if args.get('base_sha256')!=current or args.get('revision')!=revision:
            return dict(error='stale form or metadata',sha256=current,revision=revision,changed=False,accepted=False)
        spec={k:v for k,v in args.items() if k in FIELDS|{'into','after'}}
        if not any(spec.get(k) for k in FIELDS):
            raise ValueError('empty form operation')
        for k in FIELDS & spec.keys():
            if not isinstance(spec[k],list) or not all(isinstance(x,dict) for x in spec[k]):
                raise ValueError('expected object array: '+k)
        raw=json.dumps(spec,ensure_ascii=False)
        if any(x in raw for x in ('<','>','&','\x00')):
            raise ValueError('only structured values, no XML markup')
        request=stage.with_suffix('.json')
        request.write_text(raw,encoding='utf8')
        log=native(cfg,'form-edit',stage,'-JsonPath',str(request))
        after=stage.read_bytes()
        if original!=base(after):
            raise ValueError('BaseForm changed')
        if after==data:
            raise ValueError('unchanged form')
        check=validate_form(root,stage)
        result=dict(revision=revision,sha256=current,preview_sha256=digest(after),editor=log,
                    check=check,changed=False,accepted=False)
        if action=='preview' or 'Form.xml structure: PASS' not in check['output']:
            return result
        def commit():
            if draft.read_bytes()!=data or (root/'metadata-current').read_text().strip()!=revision:
                raise ValueError('concurrent form or metadata change')
            os.replace(stage,draft)
        update=edit(root,draft,after.decode('utf8'),commit)
        return dict(update,editor=log,revision=revision)
