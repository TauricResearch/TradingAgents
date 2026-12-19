import io
import json

from tradingagents.ui import cf_access


def test_fetch_certs_reads_team_url_and_returns_keys(monkeypatch):
    seen = {}

    def fake_urlopen(url, timeout=None):
        seen["url"] = url
        return io.BytesIO(json.dumps({"keys": [{"kid": "k1"}], "public_cert": {}}).encode())

    monkeypatch.setattr(cf_access.urllib.request, "urlopen", fake_urlopen)
    keys = cf_access._fetch_certs("myteam")()
    assert seen["url"] == "https://myteam.cloudflareaccess.com/cdn-cgi/access/certs"
    assert keys == [{"kid": "k1"}]
