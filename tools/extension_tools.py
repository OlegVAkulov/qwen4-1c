"""Versioned XML editing for an isolated Work1C extension test view."""
from pathlib import Path as P
from xml.etree import ElementTree as ET
import hashlib,json,os,re,shutil,subprocess,sys,tempfile

skill=P.home()/'.codex/skills/1c-extension-source/scripts'
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(data):return hashlib.sha256(data).hexdigest()
def xml(p):
    b=p.read_bytes()
    require(len(b)<16000000 and b'\0' not in b and not re.search(b'<!DOCTYPE|<!ENTITY',b,re.I),'unsafe XML')
    return ET.fromstring(b)
def files(root):
    result={}
    for p in root.rglob('*'):
        require(not p.is_symlink() and not p.is_junction() and p.resolve().is_relative_to(root.resolve()),'linked entry')
        if p.is_file() and p.suffix=='.xml':
            xml(p)
            result[p.relative_to(root).as_posix()]=sha(p.read_bytes())
    return result
def revision(root):
    return sha(json.dumps(files(root),sort_keys=True).encode())
def command(tool,tree,*args):
    script=skill/tool/(tool+'.py')
    r=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(script),'-ExtensionPath',str(tree),*map(str,args)],capture_output=True)
    msg=(r.stdout+r.stderr).decode('utf8','replace').replace(str(tree),'extension')
    require(r.returncode==0,msg[-1400:])
    return msg.strip()
def fields(p):
    root=xml(p)
    def collect(node):
        result=[]
        for x in node.findall('./{*}ChildObjects/*'):
            kind=x.tag.split('}')[-1]
            if kind in ('Attribute','TabularSection'):
                name=x.findtext('./{*}Properties/{*}Name')
                result.append(name)
                if kind=='TabularSection':result.extend(name+'.'+n for n in collect(x))
        return result
    return collect(root[0])
def operate(root,a):
    cfg=json.loads((root/'metadata-profile.json').read_text('utf8'))
    view=root/'workspace'
    base=view/'configuration'
    versions=root/'metadata-versions'
    pointer=root/'metadata-current'
    current=pointer.read_text().strip()
    require(re.fullmatch('[0-9a-f]{64}',current),'bad revision')
    old=versions/current
    require(revision(old)==current,'changed metadata')
    action=a['action']
    if action=='snapshot':
        require(re.fullmatch('[0-9a-f]{32}',a['id']),'bad id')
        checks=root/'checks'/a['id']
        require(checks.resolve()==checks and checks.is_dir(),'bad check')
        shutil.copytree(old,checks/'metadata')
        return {'revision':current}
    doc=cfg['owner']
    draft=view/'harness-drafts/Form.xml'
    def summary(tree):
        return dict(revision=revision(tree),objects=sorted(files(tree)),owner=doc,registered_form=cfg.get("form"),
                    extension_fields=fields(tree/doc),base_fields=fields(base/doc))
    if action=='structured_form':
        sys.path.insert(0,str(P(__file__).resolve().parent.parent))
        from tools.structured_form import operate_form
        return operate_form(root,cfg,draft,current,dict(a,action=a['operation']))
    if action=='list':return summary(old)
    if action=='validate':
        result=dict(summary(old),descriptor_check=command('cfe-validate',old),
                    scope='descriptors_and_draft_form',platform_tested=False,accepted=False)
        if not draft.is_file():
            return dict(result,form_check={'status':'missing'})
        require(draft.resolve()==draft,'linked draft')
        xml(draft)
        data=draft.read_bytes()
        if not cfg.get('form_validator'):
            return dict(result,form_check={'status':'unavailable','sha256':sha(data)})
        validator=P(cfg['form_validator'])
        require(validator.is_absolute() and sha(validator.read_bytes())==cfg.get('form_validator_sha256'),'validator mismatch')
        sys.path.insert(0,str(P(__file__).resolve().parent.parent))
        from tools.form_bindings import validate_form
        check=validate_form(root,draft,old)
        require(data==draft.read_bytes() and pointer.read_text().strip()==current,'draft or revision changed')
        return dict(result,form_check=dict(check,status='failed' if check['exit'] else 'passed'))
    if action in ('read','patch'):
        rel=a['path'].replace('\\','/')
        if action=='read' and cfg.get('form'):
            name=cfg['form'].split('.')[-1]
            content=(P(doc).with_suffix('')/'Forms'/name/'Ext/Form.xml').as_posix()
            if rel in (content,'Form.xml','harness-drafts/Form.xml'):
                require(draft.resolve()==draft and draft.is_file(),'missing or linked form draft')
                data=draft.read_bytes()
                text=data.decode('utf-8-sig')
                offset=max(int(a.get('offset',0)),0)
                return dict(revision=current,path=rel,text=text[offset:offset+5000],
                            total=len(text),offset=offset,sha256=sha(data),source='draft')
        require(rel in files(old),'unknown descriptor')
        if action=='read':
            offset=max(int(a.get('offset',0)),0)
            text=(old/rel).read_text('utf-8-sig')
            return dict(revision=current,path=rel,text=text[offset:offset+5000],total=len(text),offset=offset)
    require(action in ('borrow','patch','revert','preview'),'unknown action')
    if action!='preview':require(a.get('revision')==current,'stale revision, read metadata again')
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        tree=P(tmp)/'extension'
        source=old
        if action=='revert':
            key=a['target']
            require(re.fullmatch('[0-9a-f]{64}',key) and (versions/key).is_dir(),'unknown revision')
            source=versions/key
            require(revision(source)==key,'revision mismatch')
        shutil.copytree(source,tree)
        generated=None
        if action in ('borrow','preview'):
            obj=a['object']
            require(re.fullmatch(r'(?:Document|Catalog|Enum|InformationRegister|AccumulationRegister|CommonModule)\.\w+(?:\.Form\.\w+)?',obj),'invalid object')
            mode=a.get('mode','ModuleOnly')
            require(mode in ('ModuleOnly','Form','All'),'invalid mode')
            if '.Form.' in obj:
                sys.path.insert(0,str(P(__file__).resolve().parent.parent))
                from tools.work_contract import contracts,form_preflight
                form_preflight(contracts(root),action,mode,a.get('reason'))
            if '.Form.' not in obj:
                kind,name=obj.split('.')
                rel=P(kind+'s')/(name+'.xml')
                if rel.as_posix() in files(old):
                    source_id=xml(base/rel)[0].get('uuid')
                    linked=xml(old/rel)[0].findtext('./{*}Properties/{*}ExtendedConfigurationObject')
                    require(source_id and source_id==linked,'existing descriptor has different or missing source UUID')
                    return dict(summary(old),already_borrowed=True,changed=[],preview=action=='preview')
            args=['-ConfigPath',base,'-Object',obj]
            if '.Form.' in obj:require(obj==cfg['form'],'form outside registered scope')
            if mode!='ModuleOnly':
                require('.Form.' in obj and a.get('reason','').strip(),'main attribute requires form and reason')
                args+=['-FormBorrowMode','FullUI','-BorrowMainAttribute',mode,'-MainAttributeReason',a['reason']]
            command('cfe-borrow',tree,*args)
            for p in list(tree.rglob('*')):
                if p.is_file() and p.suffix=='.bsl':
                    require(not p.read_text('utf-8-sig').strip(),'unexpected code')
                    p.unlink()
                elif p.name=='Form.xml':
                    xml(p)
                    generated=p.read_bytes()
                    p.unlink()
        if action=='patch':
            require(rel.startswith(('Documents/','Catalogs/','Enums/','InformationRegisters/','AccumulationRegisters/')),'protected descriptor')
            p=tree/rel
            text=p.read_bytes().decode('utf8')
            x,y=a['old_text'],a['new_text']
            at=text.find(x)
            require(x and x!=y and at>=0 and text.find(x,at+1)<0,'expected one exact match')
            before=xml(p)
            p.write_bytes((text[:at]+y+text[at+len(x):]).encode())
            after=xml(p)
            def identity(node):
                return [(i.tag,i.get('uuid'),i.findtext('./{*}Properties/{*}Name'),i.findtext('./{*}Properties/{*}ExtendedConfigurationObject')) for i in node.iter() if i.get('uuid')]
            require(identity(before)==identity(after),'identity changes require borrowing or revert')

        before,after=files(old),files(tree)
        changed=sorted(k for k in before.keys()|after.keys() if before.get(k)!=after.get(k))
        require(not any(k.startswith(('Roles/','Languages/','ScheduledJobs/','HTTPServices/','WebServices/')) for k in changed),'protected metadata')
        for k in set(before)&set(after):
            if k.endswith('.xml'):
                require(xml(old/k)[0].get('uuid')==xml(tree/k)[0].get('uuid'),'object identity changed')
        check=command('cfe-validate',tree)
        result=dict(summary(tree),changed=changed,check=check,platform_tested=False)
        if action=='preview':
            result.update(preview=True,revision=current,generated_form_bytes=len(generated or b''))
            return result
        target=versions/result['revision']
        if not target.exists():shutil.copytree(tree,target)
        require(revision(target)==result['revision'] and pointer.read_text().strip()==current,'revision changed')
        if generated is not None and a.get('create_form') and not draft.exists():
            with draft.open('xb') as f:f.write(generated)
            result['form_created']=True
        new=P(tmp)/'revision'
        new.write_text(result['revision'])
        os.replace(new,pointer)
        return result

if __name__=='__main__':
    try:
        root=P.cwd().resolve()
        request=json.load(sys.stdin)
        import msvcrt
        with (root/'metadata.lock').open('a+b') as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
            answer=operate(root,request)
    except Exception as exc:
        answer={'error':str(exc)[:1400],'accepted':False}
    print(json.dumps(answer,ensure_ascii=False))
