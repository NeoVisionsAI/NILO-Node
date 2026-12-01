"""Monitoring health URL builder."""

from nilo_node.setup.monitoring_health import monitoring_health_urls


def test_health_url_with_path_first():
    urls, base = monitoring_health_urls("https://nilomed.eu/health")
    assert urls[0] == "https://nilomed.eu/health"
    assert "https://nilomed.eu/api/health" in urls
    assert base == "https://nilomed.eu"


def test_plain_host_tries_health_and_api():
    urls, base = monitoring_health_urls("nilomed.eu")
    assert urls[0] == "https://nilomed.eu/health"
    assert "https://nilomed.eu/api/health" in urls
    assert base == "https://nilomed.eu"