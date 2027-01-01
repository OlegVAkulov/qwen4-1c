from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import json
from tools import extension_tools as ext


class Metadata(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.rel='Documents/Example.xml'
        base=self.root/'workspace/configuration'
        (base/'Documents').mkdir(parents=True)
        self.content='<Root><Document uuid="abc"><Properties><Name>Example</Name><Comment>original</Comment></Properties><ChildObjects/></Document></Root>'
        (base/self.rel).write_text(self.content)
        self.rev=ext.revision(base)
        (self.root/'metadata-current').write_text(self.rev)
        (self.root/'metadata-profile.json').write_text(json.dumps(dict(owner=self.rel)))
        ext.shutil.copytree(base,self.root/'metadata-versions'/self.rev)
        self.req=dict(action='patch',revision=self.rev,path=self.rel,old_text='original',new_text='edit')

    def test_registered_form_read_only(self):
        profile=self.root/'metadata-profile.json'
        profile.write_text(json.dumps(dict(owner=self.rel,form='Document.Example.Form.Item')))
        path='Documents/Example/Forms/Item/Ext/Form.xml'
        draft=self.root/'workspace/harness-drafts/Form.xml'
        draft.parent.mkdir()
        draft.write_bytes(b'<Form/>')
        for alias in (path,path.replace('/','\\'),'Form.xml','harness-drafts/Form.xml'):
            result=ext.operate(self.root,dict(action='read',path=alias,offset=1))
            self.assertEqual(result['text'],'Form/>')
            self.assertEqual(result['sha256'],ext.sha(draft.read_bytes()))
        with self.assertRaises(ValueError):
            ext.operate(self.root,dict(action='read',path=path.replace('Item','Other')))
        with self.assertRaises(ValueError):
            ext.operate(self.root,dict(self.req,path=path))

    def test_descriptor_success_is_not_acceptance(self):
        with patch.object(ext,'command',return_value='OK'):
            check=lambda:ext.operate(self.root,dict(action='validate'))
            self.assertEqual(check()['form_check']['status'],'missing')
            draft=self.root/'workspace/harness-drafts/Form.xml'
            draft.parent.mkdir()
            draft.write_text('<MetaDataObject/>')
            self.assertEqual(check()['form_check']['status'],'unavailable')
            tool=self.root/'validate.py'
            tool.write_text('print("bad root"); raise SystemExit(1)')
            profile=self.root/'metadata-profile.json'
            profile.write_text(json.dumps(dict(owner=self.rel,form_validator=str(tool),form_validator_sha256=ext.sha(tool.read_bytes()))))
            result=check()
            self.assertFalse(result['accepted'])
            self.assertEqual(result['form_check']['status'],'failed')
            tool.write_text('pass')
            with self.assertRaisesRegex(ValueError,'validator mismatch'):
                check()

    def test_reborrow(self):
        req=dict(action='preview',object='Document.Example')
        with patch.object(ext,'command',side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,'source UUID'):
                ext.operate(self.root,req)
            tree=self.root/'metadata-versions'/self.rev
            (tree/self.rel).write_text(self.content.replace('<Properties>','<Properties><ExtendedConfigurationObject>abc</ExtendedConfigurationObject>'))
            rev=ext.revision(tree)
            tree.rename(tree.with_name(rev))
            (self.root/'metadata-current').write_text(rev)
            for action in ('preview','borrow'):
                result=ext.operate(self.root,dict(req,action=action,revision=rev))
                self.assertTrue(result['already_borrowed'])
                self.assertEqual(result['changed'],[])
                self.assertEqual(result['revision'],rev)

    def test_validate_revert_stale(self):
        with patch.object(ext,'command',return_value='verified'):
            edited=ext.operate(self.root,self.req)
            self.assertNotEqual(edited['revision'],self.rev)
            with self.assertRaises(ValueError):
                ext.operate(self.root,self.req)
            result=ext.operate(self.root,dict(action='revert',target=self.rev,revision=edited['revision']))
            self.assertEqual(result['revision'],self.rev)

    def test_reject(self):
        for change in (dict(path='../Example.xml'),dict(old_text='abc'),dict(old_text='Example'),dict(new_text='<broken>')):
            with self.assertRaises((ValueError,ext.ET.ParseError)):
                ext.operate(self.root,{**self.req,**change})
        with patch.object(ext,'command',side_effect=ValueError('invalid')):
            with self.assertRaises(ValueError):
                ext.operate(self.root,self.req)
        self.assertEqual((self.root/'metadata-current').read_text(),self.rev)

    def test_snapshot(self):
        key='1'*32
        d=self.root/'checks'/key
        d.mkdir(parents=True)
        self.assertEqual(ext.operate(self.root,dict(action='snapshot',id=key))['revision'],ext.revision(d/'metadata'))
        with self.assertRaises(ValueError):
            ext.operate(self.root,dict(action='snapshot',id='../'))
