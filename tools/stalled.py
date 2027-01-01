"""Detect repeated cached refusals with identical failed edits and no intervening progress."""
import json
import hashlib


def stalled(events):
    requests={}
    last=None
    duplicates=0
    attempts=set()
    repeated=False
    for event in events:
        if event.get('type')=='tool_call':
            requests[event['callId']]=event
            continue
        if event.get('type')!='tool_result':
            continue
        call=requests.pop(event['callId'],None)
        if not call:
            continue
        tool=call['tool']
        args=call['input']
        try:
            out=json.loads(event['result'])
        except (ValueError,TypeError):
            return False
        if not isinstance(out,dict):
            continue
        if tool=='work1c_test_extension':
            signature=(out.get('stage'),out.get('errors'),out.get('error'))
            if out.get('accepted') is False and out.get('duplicate') is True and out.get('executed') is False and signature==last:
                duplicates+=1
                continue
            last=signature if out.get('accepted') is False else None
        elif tool=='work1c_form' and args.get('action')=='apply' and out.get('changed'):
            last=None
        elif tool in ('work1c_create','work1c_edit','work1c_patch','work1c_borrow','work1c_metadata_revert','work1c_metadata_patch'):
            if args.get('action')=='preview':
                continue
            if out.get('error') and out.get('changed') is not True:
                if tool=='work1c_patch' and out.get('changed') is False:
                    key=hashlib.sha256(json.dumps([args,out.get('sha256'),out['error']],sort_keys=True).encode()).digest()
                    repeated |= key in attempts
                    attempts.add(key)
                continue
            last=None
        else:
            continue
        attempts.clear()
        repeated=False
        duplicates=0
    return duplicates>=3 and repeated and not requests


def frozen_form(root, events):
    """A repeated static XML-only refusal cannot be repaired by changing BSL alone."""
    checks=sorted((root/'checks').glob('*/request.json'),key=lambda p:p.stat().st_mtime_ns)
    if len(checks)<2:
        return False
    draft=root/'workspace/harness-drafts/Form.xml'
    if not draft.is_file() or not (root/'metadata-current').is_file():return False
    xml=draft.read_bytes()
    rev=(root/'metadata-current').read_text().strip()
    for req in checks[-2:]:
        result=req.parent/'result.json'
        if not result.exists() or json.loads(req.read_bytes())['revision']!=rev:
            return False
        r=json.loads(result.read_bytes())
        if r.get('stage')!='gate' or r.get('accepted') is not False or len(r.get('errors',[]))!=1:
            return False
        if r['errors'][0][:3]!=['Form.xml',0,'form'] or (req.parent/'Form.xml').read_bytes()!=xml:
            return False
    relevant=set()
    filtered=[]
    for e in events:
        if e.get('type')=='tool_call' and e['tool']=='work1c_patch' and e['input'].get('path','').lower().endswith('.bsl'):
            relevant.add(e['callId'])
        if e.get('callId') not in relevant:
            filtered.append(e)
    return stalled(filtered)


def repeated_form_failures(events):
    """Stop only after five identical failed applies with no intervening write."""
    since_write = 0
    calls = {}
    failures = {}
    for event in events:
        key = event.get('callId')
        if event.get('type') == 'tool_call':
            calls[key] = event
        elif event.get('type') == 'tool_result' and key in calls:
            since_write += 1
            call = calls.pop(key)
            tool = call['tool']
            args = call.get('input', {})
            try:
                out = json.loads(event['result'])
            except (TypeError, ValueError):
                since_write = 0
                failures.clear()
                continue
            if not isinstance(out, dict):
                continue
            if out.get('changed') or out.get('accepted') or (
                tool in ('work1c_edit','work1c_patch','work1c_create','work1c_borrow',
                         'work1c_metadata_patch','work1c_metadata_revert')
                and not out.get('error') and args.get('action') != 'preview'
            ):
                since_write = 0
                failures.clear()
            elif (tool == 'work1c_form' and args.get('action') == 'apply'
                  and args.get('base_sha256') and args.get('revision') and out.get('error')):
                signature = json.dumps([args, out['error']], sort_keys=True)
                failures[signature] = failures.get(signature, 0) + 1
    return since_write >= 40 and not calls and max(failures.values(), default=0) >= 5
