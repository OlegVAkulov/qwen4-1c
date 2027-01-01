"""Read the verified Work1C skills response from the isolated run directory."""
import json
from pathlib import Path


def contracts(root):
    path=Path(root)/'contract-235'/'catalog.json'
    if not path.is_file():
        return {}
    if path.resolve()!=path:
        raise ValueError('linked contract')
    response=json.loads(path.read_bytes())
    result=response['result']
    if response.get('ok') is not True or result['status']!='AVAILABLE':
        raise ValueError('unavailable contract')
    schema=result['contracts']
    if schema['version']!=result['common_version']:
        raise ValueError('contract version mismatch')
    return schema


def form_preflight(schema, operation, mode, reason):
    if not schema:
        return
    spec=schema['form']
    for key,value in [('operation',operation),('mode',mode)]:
        if value not in spec['properties'][key]['enum']:
            raise ValueError('invalid '+key)
    if mode in spec['if']['properties']['mode']['enum'] and 'reason' in spec['then']['required']:
        if not isinstance(reason,str) or not reason.strip():
            raise ValueError('missing reason: '+json.dumps(spec,ensure_ascii=False))
