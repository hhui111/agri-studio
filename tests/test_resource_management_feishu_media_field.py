#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression: resource uploaded media must sync into Feishu bitable field 资源影像资料."""
import copy
import importlib.util
from pathlib import Path
from unittest import mock

ROOT = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts')
MODULE_PATH = ROOT / 'api_resource_management.py'


def load_module():
    spec = importlib.util.spec_from_file_location('api_resource_management_under_test', MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'Cannot load module from {MODULE_PATH}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _assert(condition, message):
    if not condition:
        raise AssertionError(message)


def test_profile_to_bitable_fields_writes_media_to_resource_image_field_only():
    mod = load_module()
    field_schema_map = {
        '编号': {'field_name': '编号', 'type': 1},
        '资源影像资料': {'field_name': '资源影像资料', 'type': 17},
        '图片视频': {'field_name': '图片视频', 'type': 15},
    }
    profile = {
        'ylh_id': 'TD202606170001',
        'feishu_media_folder_url': 'https://oi4774c8u5.feishu.cn/drive/folder/fld_test',
        'feishu_media_folder_name': 'TD202606170001_测试资源素材',
        'feishu_bitable_media_files': [
            {'path': '/tmp/resource_a.jpg', 'name': 'resource_a.jpg', 'file_token': 'box_resource_a'},
            {'path': '/tmp/resource_b.mp4', 'name': 'resource_b.mp4', 'file_token': 'box_resource_b'},
        ],
    }

    fields = mod._profile_to_bitable_fields(profile, field_schema_map)

    _assert('资源影像资料' in fields, 'must write uploaded resource media file_tokens into 资源影像资料 attachment column')
    _assert(fields['资源影像资料'] == [{'file_token': 'box_resource_a'}, {'file_token': 'box_resource_b'}], fields)
    _assert('图片视频' not in fields, 'must not write uploaded resource media into legacy 图片视频 column')


def test_sync_profile_ensures_resource_image_field_before_building_payload():
    mod = load_module()
    rows = [{
        'id': 'profile_test_1',
        'ylh_id': 'TD202606170001',
        'category': 'land',
        'title': '测试土地资源',
        'media_paths': ['/tmp/resource_a.jpg'],
        'media_files': [{'path': '/tmp/resource_a.jpg', 'original_filename': 'resource_a.jpg', 'media_type': 'image'}],
    }]
    profile_after_media = copy.deepcopy(rows[0])
    profile_after_media.update({
        'feishu_media_folder_url': 'https://oi4774c8u5.feishu.cn/drive/folder/fld_test',
        'feishu_media_folder_name': 'TD202606170001_测试资源素材',
        'feishu_media_uploaded_count': 1,
        'feishu_bitable_media_files': [{'path': '/tmp/resource_a.jpg', 'name': 'resource_a.jpg', 'file_token': 'box_resource_a'}],
    })
    captured = {}

    class FakeResp:
        def json(self):
            return {'code': 0, 'data': {'record': {'record_id': 'rec_test'}}}

    def fake_put(url, headers=None, json=None, timeout=None):
        captured['url'] = url
        captured['payload'] = json
        return FakeResp()

    def fake_sync_media(profile, headers, app_token=''):
        profile.update(profile_after_media)
        return {'success': True, 'folder_url': profile_after_media['feishu_media_folder_url'], 'uploaded_count': 1, 'bitable_uploaded_count': 1}

    with mock.patch.dict(mod.os.environ, {'FEISHU_APP_ID': 'app', 'FEISHU_APP_SECRET': 'secret'}, clear=False), \
         mock.patch.object(mod, '_read_jsonl', return_value=copy.deepcopy(rows)), \
         mock.patch.object(mod, '_write_jsonl'), \
         mock.patch.object(mod, '_append_log'), \
         mock.patch.object(mod, '_pick_table_for_profile', return_value={'table_id': 'tbl_test', 'name': '土地信息表'}), \
         mock.patch.object(mod, 'get_bitable_fields', return_value={'success': True, 'fields': [
             {'field_name': '编号', 'type': 1},
             {'field_name': '资源影像资料', 'type': 17},
             {'field_name': '图片视频', 'type': 15},
         ]}), \
         mock.patch.object(mod, '_bitable_headers', return_value={'Authorization': 'Bearer test'}), \
         mock.patch.object(mod, '_sync_profile_media_to_feishu', side_effect=fake_sync_media), \
         mock.patch.object(mod, '_find_bitable_record_by_ylh', return_value='rec_test'), \
         mock.patch.object(mod.requests, 'put', side_effect=fake_put):
        res = mod.sync_profile('profile_test_1')

    _assert(res.get('success'), f'sync_profile should succeed with mocked Feishu: {res}')
    fields = captured.get('payload', {}).get('fields', {})
    _assert('资源影像资料' in fields, f'payload must include 资源影像资料: {fields}')
    _assert(fields['资源影像资料'] == [{'file_token': 'box_resource_a'}], fields)
    _assert('图片视频' not in fields, f'legacy 图片视频 must not be written: {fields}')
    _assert(res.get('media_field', {}).get('field', {}).get('field_name') == '资源影像资料', res.get('media_field'))


def main():
    test_profile_to_bitable_fields_writes_media_to_resource_image_field_only()
    test_sync_profile_ensures_resource_image_field_before_building_payload()
    print('OK: resource management Feishu media field regressions passed')


if __name__ == '__main__':
    main()
