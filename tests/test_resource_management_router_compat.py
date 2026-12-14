#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 regression: security_filter/data_router compatibility for resource safety APIs."""
import importlib.util
import tempfile
from pathlib import Path

ROOT = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts')


def load_module(name, rel):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'Cannot load {path}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _assert(condition, message):
    if not condition:
        raise AssertionError(message)


def test_security_filter_exposes_router_compat_methods():
    security_filter = load_module('security_filter_router_compat', 'security_filter.py')
    sf = security_filter.SecurityFilter()
    for name in ['classify_file', 'scan_directory', 'quarantine_file', 'restore_file', 'list_quarantined']:
        _assert(hasattr(sf, name), f'SecurityFilter missing compatibility method: {name}')

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / 'display.jpg'
        p.write_bytes(b'fake-image-bytes')
        result = sf.classify_file(str(p))
        _assert(hasattr(result, 'security_level'), 'classify_file result must expose security_level')
        _assert(hasattr(result, 'quarantine_path'), 'classify_file result must expose quarantine_path')
        _assert(result.is_safe is True, result)

        secret = Path(td) / 'contract_secret.txt'
        secret.write_text('合同敏感材料', encoding='utf-8')
        scan = sf.scan_directory(td)
        _assert(isinstance(scan, list), scan)
        _assert(any(item.get('file_name') == 'contract_secret.txt' for item in scan), scan)


def test_data_router_route_file_and_summary_do_not_crash():
    security_filter = load_module('security_filter_router_compat2', 'security_filter.py')
    ratio_classifier = load_module('ratio_classifier_router_compat', 'ratio_classifier.py')
    data_router = load_module('data_router_compat', 'data_router.py')

    with tempfile.TemporaryDirectory() as td:
        sf = security_filter.SecurityFilter(str(Path(td) / 'quarantine'))
        rc = ratio_classifier.RatioClassifier()
        router = data_router.DataRouter(sf, rc)
        p = Path(td) / 'display.jpg'
        p.write_bytes(b'fake-image-bytes')
        routed = router.route_file(str(p), force_reclassify=True)
        _assert(hasattr(routed, 'target_tab'), routed)
        summary = router.get_summary()
        _assert(summary.get('total_files', 0) >= 1, summary)
        grouped = router.get_routing_summary()
        _assert(isinstance(grouped, dict), grouped)
        auto = router.auto_route_directory(td)
        _assert(auto.get('success') is True, auto)
        files = router.get_files_by_tab(routed.target_tab)
        _assert(isinstance(files, list), files)


def main():
    test_security_filter_exposes_router_compat_methods()
    test_data_router_route_file_and_summary_do_not_crash()
    print('OK: security filter/data router compatibility regressions passed')


if __name__ == '__main__':
    main()
