"""Acceptance controller for the isolated CLI. No database or model access here."""
import hashlib
import json
import re
import uuid
from pathlib import Path

FILES = ('ObjectModule.bsl','ManagerModule.bsl','CommonModule.bsl','FormModule.bsl','Form.xml')


def snapshot(folder):
    out = {}
    for name in FILES:
        p = folder / name
        if p.resolve() != p:
            raise ValueError('linked draft')
        if p.exists():
            out[name] = p.read_bytes()
    return out


def state(root):
    rev = (root/'metadata-current').read_text().strip()
    if not re.fullmatch('[0-9a-f]{64}',rev):
        raise ValueError('invalid metadata revision')
    return rev, snapshot(root/'workspace/harness-drafts')


def fingerprint(current):
    rev, files = current
    hashes = {k:hashlib.sha256(v).hexdigest() for k,v in files.items()}
    return hashlib.sha256(json.dumps([rev,hashes],sort_keys=True).encode()).hexdigest()


def result_for(root,current):
    rev,files = current
    if not {'CommonModule.bsl','Form.xml'} <= files.keys():
        return None
    for p in sorted((root/'checks').glob('*/result.json'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
        d = p.parent
        if json.loads((d/'request.json').read_text('utf8'))['revision'] != rev or snapshot(d) != files:
            continue
        result = json.loads(p.read_text('utf8'))
        if result.get('accepted') is False:
            return result
        if (d/'review').is_file() and result.get('accepted') is True and result.get('rollback') is True and (
                result.get('stage'),result.get('documents'),result.get('forms')) == ('LOCAL',137,57):
            return result
        raise ValueError('invalid acceptance receipt')


def passed(root):
    return (result_for(root,state(root)) or {}).get('accepted') is True


def final_session(log):
    last = None
    with log.open(encoding='utf8') as stream:
        for line in stream:
            if line.startswith('{'):
                last = json.loads(line)
    if not last or last.get('type')!='final' or last.get('reason',{}).get('kind')!='completed':
        raise ValueError('incomplete CLI turn')
    sid = last.get('sessionId','')
    if not re.fullmatch(r'session-[0-9a-f-]+',sid):
        raise ValueError('invalid session')
    return sid


def run(root,invoke,check):
    seen = set()
    sid = None
    payload = (root/'prompt.txt').read_bytes()
    turn = 0
    while True:
        code,log = invoke(turn,sid,payload)
        if code:
            return code
        actual = final_session(log)
        if sid is not None and actual != sid:
            raise ValueError('session changed')
        sid = actual
        current = state(root)
        key = fingerprint(current)
        result = result_for(root,current)
        if result and result.get('accepted') is True:
            if state(root)!=current:
                raise ValueError('draft changed')
            print('ACCEPTED')
            return 0
        if key in seen:
            print('NOT_ACCEPTED: repeated rejected revision',key)
            return 3
        seen.add(key)
        if result is None:
            result = check(root,current)
        if result.get('accepted') is not False or state(root)!=current:
            raise ValueError('unverified verdict or changed draft')
        if result.get('error') in ('BSL analyzer failure','Не удалось загрузить XML метаданных основной конфигурации'):
            raise RuntimeError('analyzer unavailable')
        payload = json.dumps({'work1c_validation':result},ensure_ascii=False).encode()
        turn += 1
        (root/f'validation-{turn}.json').write_bytes(payload)
        print('NOT_ACCEPTED',key,result.get('stage'),'resume same session',flush=True)
