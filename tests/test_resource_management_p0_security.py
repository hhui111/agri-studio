#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 security regressions for resource management media classification.

Expected guarantees:
1. fileClassifications are persisted into media_files.
2. Sensitive files are not marked public/syncable.
3. Feishu public bitable attachment sync only uploads business media.
4. Supplement upload can persist an explicit sensitive classification.
"""
import copy
import importlib.util
from pathlib import Path
from unittest import mock

ROOT = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts')
MODULE_PATH = ROOT / 'api_resource_management.py'


class _NoNetwork:
    """测试里任何没被 mock 的 requests 调用都直接失败，不会发到真实飞书。"""

    def __getattr__(self, name):
        raise AssertionError(f'P0 测试不允许真实联网：requests.{name}')


def load_module():
    spec = importlib.util.spec_from_file_location('api_resource_management_p0_under_test', MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'Cannot load module from {MODULE_PATH}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # 上传和补充资料的流程结束时会自动同步飞书多维表，测试必须拦住，否则会真实写表。
    mod.requests = _NoNetwork()
    mod._auto_sync_to_feishu = mock.Mock(return_value={'success': False, 'skipped': True, 'error': '测试已拦截飞书同步'})
    return mod


def _assert(condition, message):
    if not condition:
        raise AssertionError(message)


class DummyUpload:
    def __init__(self, filename):
        self.filename = filename


def test_upload_media_batch_persists_file_classifications_and_public_flags():
    mod = load_module()
    files = [DummyUpload('display.jpg'), DummyUpload('chat.png'), DummyUpload('idcard.jpg')]
    saved = [
        {'path': '/tmp/display.jpg', 'original_filename': 'display.jpg', 'media_type': 'image', 'suffix': '.jpg'},
        {'path': '/tmp/chat.png', 'original_filename': 'chat.png', 'media_type': 'image', 'suffix': '.png'},
        {'path': '/tmp/idcard.jpg', 'original_filename': 'idcard.jpg', 'media_type': 'image', 'suffix': '.jpg'},
    ]
    classifications = [
        {'fileName': 'display.jpg', 'category': 'business'},
        {'fileName': 'chat.png', 'category': 'sensitive_chat'},
        {'fileName': 'idcard.jpg', 'category': 'sensitive_id'},
    ]

    def fake_save(file_storage):
        return saved.pop(0)

    def fake_parse(media_info, notes=''):
        return {
            'customer_name': '王总',
            'phone': '13800000005',
            'category': 'facility',
            'title': '测试大棚',
            'intent': '测试意向',
            'raw_chat_text': '测试原文',
            'resource_fields': {},
            'missing_fields': [],
            'confidence': 0.9,
            '_media_info': media_info,
        }

    inserted = {}
    with mock.patch.object(mod, '_save_uploaded_media', side_effect=fake_save), \
         mock.patch.object(mod, '_parse_saved_media', side_effect=fake_parse), \
         mock.patch.object(mod, '_insert_profile', side_effect=lambda profile: inserted.setdefault('profile', copy.deepcopy(profile))), \
         mock.patch.object(mod, '_next_ylh_id', return_value='YLHSS2026062201'):
        res = mod.upload_media_batch(files, notes='测试', category_override='facility', file_classifications=classifications)

    _assert(res.get('success'), res)
    profile = inserted.get('profile') or res.get('profile')
    media = profile.get('media_files') or []
    _assert(len(media) == 3, media)
    by_name = {m['original_filename']: m for m in media}
    _assert(by_name['display.jpg']['classification'] == 'business', by_name)
    _assert(by_name['display.jpg']['is_sensitive'] is False, by_name['display.jpg'])
    _assert(by_name['display.jpg']['public_visible'] is True, by_name['display.jpg'])
    _assert(by_name['display.jpg']['sync_to_public_bitable'] is True, by_name['display.jpg'])
    _assert(by_name['chat.png']['classification'] == 'sensitive_chat', by_name['chat.png'])
    _assert(by_name['chat.png']['is_sensitive'] is True, by_name['chat.png'])
    _assert(by_name['chat.png']['public_visible'] is False, by_name['chat.png'])
    _assert(by_name['chat.png']['sync_to_public_bitable'] is False, by_name['chat.png'])
    _assert(by_name['idcard.jpg']['classification'] == 'sensitive_id', by_name['idcard.jpg'])
    _assert(profile['public_media_count'] == 1, profile)
    _assert(profile['sensitive_media_count'] == 2, profile)


def test_duplicate_original_filenames_keep_per_file_classification_order():
    mod = load_module()
    files = [DummyUpload('image.jpg'), DummyUpload('image.jpg')]
    saved = [
        {'path': '/tmp/public_image.jpg', 'original_filename': 'image.jpg', 'media_type': 'image', 'suffix': '.jpg'},
        {'path': '/tmp/chat_image.jpg', 'original_filename': 'image.jpg', 'media_type': 'image', 'suffix': '.jpg'},
    ]
    classifications = [
        {'fileName': 'image.jpg', 'category': 'business'},
        {'fileName': 'image.jpg', 'category': 'sensitive_chat'},
    ]

    def fake_save(file_storage):
        return saved.pop(0)

    def fake_parse(media_info, notes=''):
        return {
            'customer_name': '王总',
            'phone': '13800000005',
            'category': 'facility',
            'title': '测试大棚',
            'intent': '测试意向',
            'raw_chat_text': '测试原文',
            'resource_fields': {},
            'missing_fields': [],
            'confidence': 0.9,
            '_media_info': media_info,
        }

    with mock.patch.object(mod, '_save_uploaded_media', side_effect=fake_save), \
         mock.patch.object(mod, '_parse_saved_media', side_effect=fake_parse), \
         mock.patch.object(mod, '_insert_profile'), \
         mock.patch.object(mod, '_next_ylh_id', return_value='YLHSS2026062202'):
        res = mod.upload_media_batch(files, notes='测试', category_override='facility', file_classifications=classifications)

    media = res['profile']['media_files']
    _assert(media[0]['path'] == '/tmp/public_image.jpg' and media[0]['classification'] == 'business', media)
    _assert(media[1]['path'] == '/tmp/chat_image.jpg' and media[1]['classification'] == 'sensitive_chat', media)
    _assert(res['profile']['public_media_count'] == 1, res['profile'])
    _assert(res['profile']['sensitive_media_count'] == 1, res['profile'])


def test_profile_media_items_can_filter_public_bitable_sync_only():
    mod = load_module()
    profile = {
        'media_files': [
            {'path': '/tmp/display.jpg', 'original_filename': 'display.jpg', 'classification': 'business', 'is_sensitive': False, 'sync_to_public_bitable': True},
            {'path': '/tmp/chat.png', 'original_filename': 'chat.png', 'classification': 'sensitive_chat', 'is_sensitive': True, 'sync_to_public_bitable': False},
            {'path': '/tmp/contract.pdf', 'original_filename': 'contract.pdf', 'classification': 'sensitive_contract', 'is_sensitive': True, 'sync_to_public_bitable': False},
        ]
    }
    public_items = mod._profile_media_items(profile, public_only=True)
    all_items = mod._profile_media_items(profile, public_only=False)
    _assert([x['original_filename'] for x in public_items] == ['display.jpg'], public_items)
    _assert(len(all_items) == 3, all_items)


def test_sync_profile_media_to_feishu_uploads_only_business_to_bitable():
    mod = load_module()
    profile = {
        'ylh_id': 'YLHSS2026062201',
        'title': '测试资源',
        'media_files': [
            {'path': '/tmp/display.jpg', 'original_filename': 'display.jpg', 'classification': 'business', 'is_sensitive': False, 'sync_to_public_bitable': True},
            {'path': '/tmp/chat.png', 'original_filename': 'chat.png', 'classification': 'sensitive_chat', 'is_sensitive': True, 'sync_to_public_bitable': False},
        ]
    }
    uploaded_bitable = []
    uploaded_drive = []

    def fake_bitable(headers, file_path, app_token, file_name=''):
        uploaded_bitable.append(Path(file_path).name)
        return {'success': True, 'file_token': 'box_' + Path(file_path).stem, 'url': '', 'name': file_name, 'parent_type': 'bitable_image'}

    def fake_drive(headers, file_path, folder_token, file_name=''):
        uploaded_drive.append(Path(file_path).name)
        return {'success': True, 'file_token': 'drv_' + Path(file_path).stem, 'url': '', 'name': file_name}

    with mock.patch.object(Path, 'exists', return_value=True), \
         mock.patch.object(Path, 'is_file', return_value=True), \
         mock.patch.object(Path, 'stat', return_value=type('S', (), {'st_size': 123})()), \
         mock.patch.object(mod, '_create_feishu_folder', return_value={'success': True, 'folder_token': 'fld_test', 'url': 'https://folder'}), \
         mock.patch.object(mod, '_upload_file_to_feishu_bitable', side_effect=fake_bitable), \
         mock.patch.object(mod, '_upload_file_to_feishu_drive', side_effect=fake_drive):
        res = mod._sync_profile_media_to_feishu(profile, {'Authorization': 'Bearer test'}, app_token='app_token')

    _assert(res.get('success'), res)
    _assert(uploaded_bitable == ['display.jpg'], uploaded_bitable)
    _assert(set(uploaded_drive) == {'display.jpg', 'chat.png'}, uploaded_drive)
    _assert(profile['feishu_bitable_media_uploaded_count'] == 1, profile)
    _assert(profile['public_media_count'] == 1, profile)
    _assert(profile['sensitive_media_count'] == 1, profile)


def test_upload_profile_supplement_persists_sensitive_classification():
    mod = load_module()
    rows = [{
        'id': 'p1',
        'ylh_id': 'YLHSS2026062201',
        'category': 'facility',
        'media_paths': [],
        'media_files': [],
        'resource_fields': {},
    }]
    media_info = {'path': '/tmp/contract.jpg', 'original_filename': 'contract.jpg', 'media_type': 'image', 'suffix': '.jpg'}
    parsed = {
        'customer_name': '',
        'phone': '',
        'title': '',
        'intent': '',
        'resource_fields': {},
        'raw_chat_text': '',
        'missing_fields': [],
    }
    written = {}

    def fake_write(path, new_rows):
        written['rows'] = copy.deepcopy(new_rows)

    with mock.patch.object(mod, '_save_uploaded_media', return_value=media_info), \
         mock.patch.object(mod, '_parse_saved_media', return_value=parsed), \
         mock.patch.object(mod, '_read_jsonl', return_value=copy.deepcopy(rows)), \
         mock.patch.object(mod, '_write_jsonl', side_effect=fake_write):
        res = mod.upload_profile_supplement('p1', DummyUpload('contract.jpg'), notes='补充合同', file_classification={'fileName': 'contract.jpg', 'category': 'sensitive_contract'})

    _assert(res.get('success'), res)
    mod._auto_sync_to_feishu.assert_called_once_with('p1')
    profile = res['profile']
    media = profile['media_files'][0]
    _assert(media['classification'] == 'sensitive_contract', media)
    _assert(media['is_sensitive'] is True, media)
    _assert(media['public_visible'] is False, media)
    _assert(media['sync_to_public_bitable'] is False, media)


def test_is_sensitive_media_path_detects_direct_link_bypass():
    mod = load_module()
    rows = [{
        'id': 'p1',
        'media_files': [
            {'path': '/tmp/display.jpg', 'classification': 'business', 'is_sensitive': False},
            {'path': '/tmp/chat.png', 'classification': 'sensitive_chat', 'is_sensitive': True},
        ]
    }]
    with mock.patch.object(mod, '_read_jsonl', return_value=copy.deepcopy(rows)):
        _assert(mod.is_sensitive_media_path('/tmp/chat.png') is True, 'sensitive path must be blocked for direct /image access')
        _assert(mod.is_sensitive_media_path('/tmp/display.jpg') is False, 'business path must stay viewable')


def main():
    test_upload_media_batch_persists_file_classifications_and_public_flags()
    test_duplicate_original_filenames_keep_per_file_classification_order()
    test_profile_media_items_can_filter_public_bitable_sync_only()
    test_sync_profile_media_to_feishu_uploads_only_business_to_bitable()
    test_upload_profile_supplement_persists_sensitive_classification()
    test_is_sensitive_media_path_detects_direct_link_bypass()
    print('OK: P0 resource security regressions passed')


if __name__ == '__main__':
    main()
