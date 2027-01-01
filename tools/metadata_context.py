"""Context for a second BSL check on trusted Designer XML exports.

Use a fresh temporary output directory. Do not deploy this tree.
Keep the original extension check and validate changed forms separately.
"""
import shutil
from xml.etree import ElementTree as ET

def context(ex,base,out):
    if any(out.iterdir()):
        raise ValueError('expected an empty temporary directory')
    root=base/'Configuration.xml'
    xml=root.read_text('utf-8-sig')
    def children(f):
        return ET.parse(f).getroot().find('./{*}Configuration/{*}ChildObjects')
    known={(x.tag,x.text) for x in children(root)}
    extra=[]
    for x in children(ex/'Configuration.xml'):
        if (x.tag,x.text) not in known:
            extra.append(ET.tostring(x,encoding='unicode'))
    if xml.count('</ChildObjects>') != 1:
        raise ValueError('unexpected Configuration.xml')
    (out/'Configuration.xml').write_text(xml.replace('</ChildObjects>',''.join(extra)+'</ChildObjects>'),encoding='utf-8-sig')
    for src in base.glob('*/*.xml'):
        dst=out/src.relative_to(base)
        dst.parent.mkdir(exist_ok=True)
        shutil.copyfile(src,dst)
    # The platform's form descriptors belong to its root document. Candidate forms
    # must pass the separate XML validator before deployment.
    for src in ex.glob('*/*/Forms/*.xml'):
        parent=base/src.relative_to(ex).parent
        for f in parent.glob('*.xml'):
            dest=out/f.relative_to(base)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dest)
    for src in ex.rglob('*'):
        if not src.is_file():continue
        dst=out/src.relative_to(ex)
        if dst.exists() or src.name=='Form.xml':continue
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,dst)
    for src in ex.rglob('*.bsl'):
        if (out/src.relative_to(ex)).read_bytes()!=src.read_bytes():
            raise ValueError('module mismatch')
