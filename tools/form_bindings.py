"""Work1C adapter: validate the exact checked-out extension and base owner."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def form_inventory(data):
    """Count references in the active UI separately from the saved BaseForm."""
    from xml.etree import ElementTree as ET
    ns='{http://v8.1c.ru/8.3/xcf/logform}'
    if b'\0' in data or re.search(br'<!DOCTYPE|<!ENTITY', data, re.I):
        return None
    try:
        node=ET.fromstring(data)
    except (ET.ParseError,LookupError,ValueError):
        return None
    if node.tag!=ns+'Form':
        return None
    def counts(nodes):
        tags=[item.tag for child in nodes for item in child.iter()]
        return {n:tags.count(ns+n) for n in ('DataPath','FooterDataPath','Event','Attribute')}
    seen=set()
    for attr in node.findall(ns+'Attributes/'+ns+'Attribute'):
        name=attr.get('name','').strip()
        if name and name.casefold() in seen:
            return dict(duplicate_attribute=name)
        seen.add(name.casefold())
    return dict(active=counts(x for x in node if x.tag!=ns+'BaseForm'),
                base=counts(node.findall(ns+'BaseForm')))


def validate_form(root, draft, metadata=None):
    cfg = json.loads((root / 'metadata-profile.json').read_text('utf8'))
    tool = Path(cfg['form_validator'])
    if not tool.is_absolute() or hashlib.sha256(tool.read_bytes()).hexdigest() != cfg['form_validator_sha256']:
        raise ValueError('validator mismatch')
    owner = Path(cfg['owner'])
    if owner.anchor or '..' in owner.parts or owner.suffix != '.xml':
        raise ValueError('invalid metadata owner')
    if metadata is None:
        rev = (root / 'metadata-current').read_text().strip()
        if not re.fullmatch('[0-9a-f]{64}', rev):
            raise ValueError('invalid metadata revision')
        metadata = root / 'metadata-versions' / rev
    paths = [draft, metadata / owner, root / 'workspace/configuration' / owner]
    def identity(p):
        if not p.is_relative_to(root) or p.resolve() != p or not p.is_file():
            raise ValueError('missing or linked input')
        b = p.read_bytes()
        if b'\0' in b or re.search(b'<!DOCTYPE|<!ENTITY', b, re.I):
            raise ValueError('unsafe XML')
        return hashlib.sha256(b).hexdigest()
    before = list(map(identity, paths))
    proc = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(tool),
                           '-FormPath', str(paths[0]), '-ObjectPath', str(paths[1]),
                           '-BaseObjectPath', str(paths[2])], capture_output=True, stdin=subprocess.DEVNULL)
    if before != list(map(identity, paths)):
        raise ValueError('validation input changed')
    output = (proc.stdout + proc.stderr).decode('utf8', 'replace').replace('\r','').replace(str(root),'workspace')
    status = re.search(r'^=== Metadata bindings: (\w+)', output, re.M)
    state = status[1] if status else 'UNVERIFIED'
    data=draft.read_bytes()
    if hashlib.sha256(data).hexdigest()!=before[0]:
        raise ValueError('form changed after validation')
    inventory=form_inventory(data)
    if inventory and 'duplicate_attribute' in inventory:
        return dict(exit=1, bindings='INVALID', sha256=before[0],
                    output='duplicate active form attribute: '+inventory['duplicate_attribute'])
    if inventory is not None:
        output+='\nXML inventory: '+json.dumps(inventory,ensure_ascii=False)
    return dict(exit=proc.returncode or int(state != 'MATCHED_PATHS_ONLY'),
                bindings=state, output=output.strip(), sha256=before[0])
