"""Resolve registered names and prepare an edit in memory. No filesystem access."""
import hashlib
import re


def require(ok, why):
    if not ok:
        raise ValueError(why)


def draft_name(path,targets):
    """Only an explicit manifest may map project paths to flat draft names."""
    require(targets,'empty manifest')
    def key(s):
        s=s.replace('\\','/')
        if s.startswith('./'):s=s[2:]
        require(all(re.fullmatch(r'[\w.-]+',x) and x not in ('.','..') for x in s.split('/')),'invalid draft path')
        return s.casefold()
    aliases={}
    for name,paths in targets.items():
        require(name=='Form.xml' or re.fullmatch(r'[\w-]+\.bsl',name,re.I),'invalid manifest')
        for item in [name,'harness-drafts/'+name,*paths]:
            require(aliases.setdefault(key(item),name)==name,'ambiguous draft path')
    found=aliases.get(key(path))
    require(found is not None,'Путь вне состава расширения. Доступные черновики: '+', '.join(targets))
    return found

def replacement(raw, base_sha256, old, new):
    """Callers must recheck the digest under their write lock before saving."""
    require(hashlib.sha256(raw).hexdigest()==base_sha256,'stale draft')
    require(isinstance(old,str) and old and isinstance(new,str) and old!=new,'invalid replacement')
    s=raw.decode('utf8')
    # Tool transports may normalize CRLF. Only adapt uniformly encoded drafts.
    if '\r\n' in s and '\n' not in s.replace('\r\n','') and '\r' not in s.replace('\r\n',''):
        old=old.replace('\r\n','\n').replace('\n','\r\n')
        new=new.replace('\r\n','\n').replace('\n','\r\n')
    elif '\r' not in s:
        old=old.replace('\r\n','\n')
        new=new.replace('\r\n','\n')
    require(old!=new,'invalid replacement')
    at=s.find(old)
    require(at!=-1 and s.find(old,at+1)==-1,'expected one exact match')
    return (s[:at]+new+s[at+len(old):]).encode('utf8')
