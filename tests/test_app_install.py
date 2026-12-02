"""Feature 006: installable app (manifest, service worker, icons, CSP, Android asset links)."""

import hashlib
import json
from importlib import resources

from conftest import StubBundle, fresh_db_url
from fastapi.testclient import TestClient

from sentinel.api import create_app

WEB = resources.files("sentinel").joinpath("web")


def test_manifest_is_valid_and_linked(client):
    r = client.get("/app/manifest.webmanifest")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/manifest+json")
    m = r.json()
    assert m["name"] and m["short_name"] == "Sentinel"
    assert m["display"] == "standalone" and m["start_url"] == "/app/"
    assert m["scope"] == "/app/" and m["theme_color"] and m["background_color"]
    sizes = {(i["sizes"], i.get("purpose", "any")) for i in m["icons"]}
    assert {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= sizes
    for icon in m["icons"]:
        assert client.get("/app/" + icon["src"]).status_code == 200
    page = client.get("/app/").text
    assert '<link rel="manifest" href="manifest.webmanifest">' in page
    assert 'name="theme-color"' in page


def test_icons_have_the_declared_sizes():
    from PIL import Image

    for name, size in (("icon-192.png", 192), ("icon-512.png", 512),
                       ("icon-maskable-512.png", 512)):
        with Image.open(WEB.joinpath("icons", name)) as im:
            assert im.size == (size, size)


def test_service_worker_is_served_fresh_and_versioned_by_content(client):
    r = client.get("/app/sw.js")
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]
    assert r.headers["cache-control"] == "no-cache"
    app_js = WEB.joinpath("app.js").read_bytes()
    assert hashlib.sha256(app_js).hexdigest()[:8] in r.text  # new release -> new cache name
    assert "/v1/" in r.text  # API requests are explicitly never cached


def test_csp_has_no_third_party_origins_and_allows_the_worker(client):
    csp = client.get("/app/").headers["content-security-policy"]
    assert "https://" not in csp
    assert "worker-src 'self'" in csp and "manifest-src 'self'" in csp
    assert "font-src 'self'" in csp
    page = client.get("/app/").text
    assert "googleapis" not in page and "gstatic" not in page
    css = client.get("/app/app.css").text
    assert "fonts/manrope-variable.woff2" in css
    assert client.get("/app/fonts/manrope-variable.woff2").status_code == 200


def test_assetlinks_absent_unless_configured(client, monkeypatch):
    assert client.get("/.well-known/assetlinks.json").status_code == 404


def test_assetlinks_served_from_configuration(monkeypatch):
    fp = "AB:CD:" + ":".join(["00"] * 30)
    monkeypatch.setenv("SENTINEL_ANDROID_PACKAGE", "io.github.diegotddd.sentinel")
    monkeypatch.setenv("SENTINEL_ANDROID_SHA256", fp)
    with TestClient(create_app(database_url=fresh_db_url(), bundle=StubBundle())) as c:
        r = c.get("/.well-known/assetlinks.json")
        assert r.status_code == 200 and "application/json" in r.headers["content-type"]
        assert json.loads(r.text) == [{
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {"namespace": "android_app", "package_name": "io.github.diegotddd.sentinel",
                       "sha256_cert_fingerprints": [fp]},
        }]


def test_fonts_are_served_with_the_font_type(client):
    r = client.get("/app/fonts/manrope-variable.woff2")
    assert r.status_code == 200 and r.headers["content-type"] == "font/woff2"


def test_assetlinks_accepts_several_fingerprints(monkeypatch):
    """Play App Signing re-signs the app: the upload key and Google's key must both be trusted."""
    upload, google = "AA:" + ":".join(["11"] * 31), "BB:" + ":".join(["22"] * 31)
    monkeypatch.setenv("SENTINEL_ANDROID_PACKAGE", "com.diegotddd.sentinel")
    monkeypatch.setenv("SENTINEL_ANDROID_SHA256", f"{upload}, {google}")
    with TestClient(create_app(database_url=fresh_db_url(), bundle=StubBundle())) as c:
        body = c.get("/.well-known/assetlinks.json").json()
        assert body[0]["target"]["sha256_cert_fingerprints"] == [upload, google]
