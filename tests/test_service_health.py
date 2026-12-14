import agri_studio


def test_health_route_reports_real_components():
    response = agri_studio.app.test_client().get("/api/health")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True
    assert payload["status"] in {"healthy", "degraded"}
    assert set(payload["checks"]) == {
        "service", "content_scheduler", "account_scrape", "post_reviews"
    }
    assert payload["checks"]["service"]["pid"] > 0


def test_content_loop_get_probe_is_available():
    response = agri_studio.app.test_client().get("/api/content_loop/state")

    assert response.status_code == 200
    assert response.get_json()["success"] is True
