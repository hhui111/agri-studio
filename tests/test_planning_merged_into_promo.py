#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression checks for merging planning workflow into promo tab."""
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_planning_content_is_inside_promo_tab():
    promo = _read("web/tabs/promo.html")
    required_ids = [
        'id="promoPlanningWorkflow"',
        'id="plan_photo_desc"',
        'id="plan_distance"',
        'id="plan_nearby"',
        'id="plan_intent"',
        'id="plan_area"',
        'id="plan_land_type"',
        'id="btnGenPlanning"',
        'id="planningResults"',
        'id="financialReport"',
    ]
    for token in required_ids:
        _assert(token in promo, f"missing planning token in promo.html: {token}")
    _assert("农业产业方案策划专家" in promo, "planning title missing from promo tab")
    _assert("generatePlanning()" in promo, "planning action not wired in promo tab")


def test_index_removes_standalone_planning_nav_but_keeps_script():
    index = _read("web/index.html")
    _assert('data-tab="planning-workflow"' not in index, "standalone planning tab button/container should be removed")
    _assert("/tabs/planning.html" not in index, "standalone planning fragment should not be loaded")
    _assert("/static/js/tabs/planning.js" in index, "planning.js must remain loaded for merged promo section")


def test_core_tab_list_no_longer_switches_standalone_planning():
    core = _read("web/static/js/core.js")
    _assert("'planning-workflow'" not in core and '"planning-workflow"' not in core, "core switch list should not include standalone planning tab")


def test_promo_frontend_p0_closure_tokens():
    promo = _read("web/tabs/promo.html")
    js = _read("web/static/js/tabs/promo.js")
    planning = _read("web/static/js/tabs/planning.js")
    for token in [
        'id="promo_btnOwnerSmartMix"',
        'id="promo_batchVideoList"',
        'id="promo_batchVideoItems"',
        'id="promoQualityPanel"',
        'id="promoCompliancePanel"',
        'id="promoCoveragePanel"',
    ]:
        _assert(token in promo, f"missing promo P0 UI token: {token}")
    for token in [
        "function getPromoSharedEl",
        "function promoGoMatrixPublish",
        "function renderPromoResultPanels",
        "function setStatusText",
        "function setMediaPreview",
        "function renderPromoOpsBoard",
    ]:
        _assert(token in js, f"missing promo.js closure helper: {token}")
    for token in [
        "function sendPlanToPromo",
        "function sendPlanToOwnerPromo",
        "function sendPlanToMatrix",
    ]:
        _assert(token in planning, f"missing planning-to-promo action: {token}")


def test_promo_backend_revalidates_client_paths_and_returns_media_ids():
    backend = _read("agri_studio.py")
    matrix = _read("api_matrix_publish.py")
    for token in [
        "def _promo_validate_media_file",
        "def _promo_register_media",
        "def _promo_sanitize_category_pools",
        "_promo_sanitize_category_pools(body, require_under=media_dir)",
        '"media_id"',
        '"url"',
    ]:
        _assert(token in backend, f"missing backend promo safety token: {token}")
    _assert("Path.home() / \"Downloads\"" in matrix, "matrix media roots must include Downloads for promo previews")
    _assert("Path.home() / \"ComfyUI\" / \"input\"" in matrix, "matrix media roots must include ComfyUI/input for promo previews")


def main():
    test_planning_content_is_inside_promo_tab()
    test_index_removes_standalone_planning_nav_but_keeps_script()
    test_core_tab_list_no_longer_switches_standalone_planning()
    test_promo_frontend_p0_closure_tokens()
    test_promo_backend_revalidates_client_paths_and_returns_media_ids()
    print("OK: planning merged into promo regressions passed")


if __name__ == "__main__":
    main()
