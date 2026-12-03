"""v0.5 metadata editor safety and version regression suite."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import capsule
import metadata
from new_project import create


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'capsule'
        create(self.root, 'Test portable project')
        self.manifest = self.root / 'capsule.json'
        self.site = self.root / 'INDEX.html'
        self.item_id = 'bootstrap-ai-bundle'

    def tearDown(self):
        self.temp.cleanup()

    def data(self):
        return json.loads(self.manifest.read_text(encoding='utf-8'))

    def test_preview_does_not_write(self):
        before = self.manifest.read_bytes(), self.site.read_bytes()
        plan = metadata.preview(self.manifest, self.item_id, {'title': 'Обновлённая документация'})
        self.assertIn('title', plan['changed_fields'])
        self.assertEqual(before, (self.manifest.read_bytes(), self.site.read_bytes()))

    def test_commit_changes_catalog_event(self):
        plan = metadata.preview(self.manifest, self.item_id, {'title':'Новый заголовок', 'version':'0.6.1', 'tags':['guide', 'offline']})
        result = metadata.commit(plan)
        item = self.data()['items'][0]
        self.assertEqual(item['version'], '0.6.1')
        self.assertEqual(item['tags'], ['guide', 'offline'])
        self.assertIn('Новый заголовок', self.site.read_text(encoding='utf-8'))
        self.assertEqual(self.data()['events'][-1]['kind'],'metadata_update')
        self.assertEqual(result['item_id'], self.item_id)

    def test_reject_stale_preview(self):
        plan = metadata.preview(self.manifest, self.item_id, {'title':'Второй'})
        metadata.commit(metadata.preview(self.manifest, self.item_id, {'title':'Первый'}))
        with self.assertRaises(metadata.EditRejected):metadata.commit(plan)
        self.assertEqual(self.data()['items'][0]['title'],'Первый')

    def test_reject_unsupported_fields(self):
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest, self.item_id, {'id':'replace-id'})
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest, self.item_id, {'source':{'kind':'fiction'}})

    def test_evidence_for_status_promotion(self):
        for status in [{'channel':'stable'}, {'functional':'passed'}, {'review':'accepted'}]:
            with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest, self.item_id, {'status':status})
        plan=metadata.preview(self.manifest,self.item_id,{'status':{'review':'accepted'}},'Подтверждено приёмкой пользователем 2026-11-08')
        metadata.commit(plan)
        self.assertEqual(self.data()['items'][0]['status']['review'],'accepted')
        self.assertEqual(self.data()['events'][-1]['evidence'],'Подтверждено приёмкой пользователем 2026-11-08')

    def test_hash_verified_rechecks_actual_files(self):
        evidence = 'Все привязанные файлы сверены локальным SHA-256.'
        plan = metadata.preview(self.manifest, self.item_id, {'status':{'integrity':'hash_verified'}}, evidence)
        self.assertEqual(plan['requires_evidence'],['integrity'])
        path = self.root / 'PROJECT_STATE.md'
        path.write_text('MODIFIED', encoding='utf-8')
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest, self.item_id, {'status':{'integrity':'hash_verified'}}, evidence)

    def test_bad_file_id_does_not_change_project(self):
        before=self.manifest.read_bytes()
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest, self.item_id, {'file_ids':['not-a-real-file']})
        self.assertEqual(before,self.manifest.read_bytes())

    def test_rollback_html_generation_error(self):
        plan = metadata.preview(self.manifest,self.item_id,{'title':'Won\'t save'})
        old=self.manifest.read_bytes(),self.site.read_bytes()
        with patch.object(capsule, 'page', side_effect=OSError('injected error')):
            with self.assertRaises(OSError):metadata.commit(plan)
        self.assertEqual((self.manifest.read_bytes(),self.site.read_bytes()),old)

    def test_version_grouping_and_supersedes(self):
        data=self.data()
        old=dict(data['items'][0])
        old['id']='release-older';old['title']='Release A';old['type']='release';old['version']='1.0';old['file_ids']=[]
        new=dict(old);new['id']='release-newer';new['version']='1.1'
        data['items'].extend([old,new])
        self.manifest.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        p=metadata.preview(self.manifest,'release-newer',{'series_id':'a-release', 'supersedes':'release-older'})
        metadata.commit(p)
        item=next(i for i in self.data()['items'] if i['id']=='release-newer')
        self.assertEqual(item['series_id'],'a-release')
        self.assertEqual(item['relations'],[{'type':'supersedes','item_id':'release-older'}])
        # And a loop back must be rejected.
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest,'release-older',{'supersedes':'release-newer'})

    def test_invalid_preview_and_date(self):
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest,self.item_id,{'release_date':'2026-13-99'})
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest,self.item_id,{'preview_file_id':'bootstrap-doc-1'})
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest,self.item_id,{'tags':['dup','DUP']})

    def test_file_links_preview_update(self):
        plan=metadata.preview(self.manifest,self.item_id,{'file_ids':['bootstrap-doc-1']})
        metadata.commit(plan)
        self.assertEqual(self.data()['items'][0]['file_ids'],['bootstrap-doc-1'])

    def test_no_change_rejected(self):
        with self.assertRaises(metadata.EditRejected):metadata.preview(self.manifest,self.item_id,{'title':self.data()['items'][0]['title']})


if __name__=='__main__':unittest.main()
