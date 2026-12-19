import base64
import json
import pathlib

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from tradingagents.default_config import build_default_config
from tradingagents.ui.cf_access import AccessVerifier, ui_public_settings

TEAM, AUD = "acme", "aud123"
ISS = f"https://{TEAM}.cloudflareaccess.com"
NOW = 1_000_000.0


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def make_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk(key, kid):
    n = key.public_key().public_numbers()
    return {"kty": "RSA", "kid": kid, "alg": "RS256",
            "n": b64(n.n.to_bytes(256, "big")), "e": b64(n.e.to_bytes(3, "big"))}


def token(key, kid="k1", alg="RS256", **over):
    claims = {"aud": [AUD], "iss": ISS, "exp": NOW + 600}
    claims.update(over)
    h = b64(json.dumps({"alg": alg, "kid": kid}).encode())
    p = b64(json.dumps(claims).encode())
    sig = key.sign(f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{h}.{p}.{b64(sig)}"


KEY, OTHER = make_key(), make_key()


class Clock:
    t = NOW

    def __call__(self):
        return self.t


def verifier(keys=None, clock=None):
    calls = []
    keys = keys if keys is not None else [jwk(KEY, "k1")]

    def fetch():
        calls.append(1)
        return list(keys)
    return AccessVerifier(TEAM, AUD, fetch, clock or Clock()), calls


def test_valid():
    assert verifier()[0].verify(token(KEY))


def test_aud_string_valid():
    assert verifier()[0].verify(token(KEY, aud=AUD))


@pytest.mark.parametrize("tok", [
    lambda: token(OTHER),
    lambda: token(KEY, aud=["x"]),
    lambda: token(KEY, aud="x"),
    lambda: token(KEY, exp=NOW - 1),
    lambda: token(KEY, iss="https://evil.cloudflareaccess.com"),
    lambda: token(KEY, alg="none"),
    lambda: token(KEY, alg="HS256"),
    lambda: "abc", lambda: "", lambda: None, lambda: "a.b.c",
])
def test_negative(tok):
    assert verifier()[0].verify(tok()) is False


def test_unsigned_none_token():
    h = b64(json.dumps({"alg": "none", "kid": "k1"}).encode())
    p = b64(json.dumps({"aud": [AUD], "iss": ISS, "exp": NOW + 9}).encode())
    assert verifier()[0].verify(f"{h}.{p}.") is False


def test_hs256_garbage_signature():
    v, _ = verifier()
    h = b64(json.dumps({"alg": "HS256", "kid": "k1"}).encode())
    p = b64(json.dumps({"aud": [AUD], "iss": ISS, "exp": NOW + 9}).encode())
    assert v.verify(f"{h}.{p}.{b64(b'x' * 32)}") is False


def test_unknown_kid_refetches_once_and_fails():
    v, calls = verifier()
    assert v.verify(token(KEY, kid="zzz")) is False
    assert len(calls) == 1  # first fetch only (cache was empty)
    assert v.verify(token(KEY, kid="zzz")) is False
    assert len(calls) == 2  # exactly one refetch


def test_unknown_kid_then_found_after_refetch():
    keys = [jwk(KEY, "k1")]
    v, calls = verifier(keys)
    assert v.verify(token(KEY))
    keys.append(jwk(OTHER, "k2"))
    assert v.verify(token(OTHER, kid="k2"))
    assert len(calls) == 2


def test_cache_one_hour():
    c = Clock()
    v, calls = verifier(clock=c)
    v.verify(token(KEY))
    c.t = NOW + 3599
    v.verify(token(KEY, exp=NOW + 9999))
    assert len(calls) == 1
    c.t = NOW + 3600
    v.verify(token(KEY, exp=NOW + 9999))
    assert len(calls) == 2


@pytest.mark.parametrize("keys", [None, "x", [None], [{"kid": "k1"}], [{"kid": "k1", "kty": "RSA", "n": "!", "e": "!"}]])
def test_bad_keys(keys):
    v = AccessVerifier(TEAM, AUD, lambda: keys, Clock())
    assert v.verify(token(KEY)) is False


def test_fetch_raises():
    def boom():
        raise OSError("down")
    assert AccessVerifier(TEAM, AUD, boom, Clock()).verify(token(KEY)) is False


def test_default_fetch_reads_team_certs_url(monkeypatch):
    import io
    import urllib.request

    seen = []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(url, timeout=None):
        seen.append(url)
        return Resp(json.dumps({"keys": [jwk(KEY, "k1")], "public_cert": {}}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    v = AccessVerifier(TEAM, AUD, now=Clock())
    assert v.verify(token(KEY)) is True
    assert seen == [f"https://{TEAM}.cloudflareaccess.com/cdn-cgi/access/certs"]


def test_config_env_mapping(monkeypatch):
    for k in ("UI_ALLOWED_HOSTS", "CF_ACCESS_TEAM", "CF_ACCESS_AUD"):
        monkeypatch.delenv(f"TRADINGAGENTS_{k}", raising=False)
    d = build_default_config()
    assert d["ui_allowed_hosts"] in (None, "")
    assert d["cf_access_team"] in (None, "")
    assert d["cf_access_aud"] in (None, "")
    monkeypatch.setenv("TRADINGAGENTS_UI_ALLOWED_HOSTS", "a.example.com")
    monkeypatch.setenv("TRADINGAGENTS_CF_ACCESS_TEAM", "acme")
    monkeypatch.setenv("TRADINGAGENTS_CF_ACCESS_AUD", "x")
    d = build_default_config()
    assert (d["ui_allowed_hosts"], d["cf_access_team"], d["cf_access_aud"]) == ("a.example.com", "acme", "x")


def test_env_example_lines():
    text = (pathlib.Path(__file__).parent.parent / ".env.example").read_text()
    for k in ("UI_ALLOWED_HOSTS", "CF_ACCESS_TEAM", "CF_ACCESS_AUD"):
        assert f"\n#TRADINGAGENTS_{k}=\n" in text


@pytest.mark.parametrize("cfg", [{}, {"ui_allowed_hosts": ""}, {"ui_allowed_hosts": None}, {"ui_allowed_hosts": " , ,"}])
def test_settings_unset(cfg):
    assert ui_public_settings(cfg) == ((), None)


def test_settings_ok():
    hosts, v = ui_public_settings({"ui_allowed_hosts": " A.Example.com, ,b.example.com,",
                                       "cf_access_team": "acme", "cf_access_aud": "x"})
    assert hosts == ("a.example.com", "b.example.com")
    assert isinstance(v, AccessVerifier) and v.team == "acme" and v.aud == "x"


@pytest.mark.parametrize("cfg,has,hasnt", [
    ({"cf_access_team": "t"}, ["TRADINGAGENTS_CF_ACCESS_AUD"], ["TRADINGAGENTS_CF_ACCESS_TEAM"]),
    ({"cf_access_aud": "a"}, ["TRADINGAGENTS_CF_ACCESS_TEAM"], ["TRADINGAGENTS_CF_ACCESS_AUD"]),
    ({}, ["TRADINGAGENTS_CF_ACCESS_TEAM", "TRADINGAGENTS_CF_ACCESS_AUD"], []),
])
def test_settings_missing(cfg, has, hasnt):
    with pytest.raises(ValueError) as e:
        ui_public_settings({"ui_allowed_hosts": "a.example.com", **cfg})
    for h in has:
        assert h in str(e.value)
    for h in hasnt:
        assert h not in str(e.value)
