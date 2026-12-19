"""Verify the Cloudflare Access JWT (RS256) that guards the UI on a public host name.

No web framework is imported here, so the checks run with only the core dependencies.
"""

import base64
import json
import time
import urllib.request
from collections.abc import Callable

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

KEYS_TTL = 3600  # seconds the fetched signing keys are kept


def _b64d(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _fetch_certs(team: str) -> Callable[[], list]:
    def fetch() -> list:
        url = f"https://{team}.cloudflareaccess.com/cdn-cgi/access/certs"
        with urllib.request.urlopen(url, timeout=10) as resp:  # noqa: S310 - fixed https url
            return json.load(resp)["keys"]
    return fetch


class AccessVerifier:
    def __init__(self, team: str, aud: str, fetch_keys: Callable[[], list] | None = None,
                 now: Callable[[], float] = time.time):
        self.team = team
        self.aud = aud
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self._fetch = fetch_keys or _fetch_certs(team)
        self._now = now
        self._keys: list = []
        self._fetched_at: float | None = None

    def _refresh(self) -> None:
        keys = self._fetch()
        if not isinstance(keys, list):
            raise ValueError("keys")
        self._keys = keys
        self._fetched_at = self._now()

    def _key_for(self, kid: object) -> dict | None:
        fetched = False
        if self._fetched_at is None or self._now() - self._fetched_at >= KEYS_TTL:
            self._refresh()
            fetched = True
        for _ in range(2):
            for k in self._keys:
                if isinstance(k, dict) and k.get("kid") == kid:
                    return k
            if fetched:
                return None
            self._refresh()
            fetched = True
        return None

    def verify(self, token: str | None) -> bool:
        try:
            return self._verify(token)
        except Exception:
            return False

    def _verify(self, token: str | None) -> bool:
        if not token or not isinstance(token, str):
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        header = json.loads(_b64d(parts[0]))
        if header.get("alg") != "RS256":
            return False
        key = self._key_for(header.get("kid"))
        if key is None or key.get("kty") != "RSA":
            return False
        pub = rsa.RSAPublicNumbers(
            int.from_bytes(_b64d(key["e"]), "big"), int.from_bytes(_b64d(key["n"]), "big")
        ).public_key()
        pub.verify(_b64d(parts[2]), f"{parts[0]}.{parts[1]}".encode("ascii"),
                   padding.PKCS1v15(), hashes.SHA256())
        claims = json.loads(_b64d(parts[1]))
        aud = claims.get("aud")
        auds = [aud] if isinstance(aud, str) else aud
        if not isinstance(auds, list) or self.aud not in auds:
            return False
        if claims.get("iss") != self.issuer:
            return False
        exp = claims.get("exp")
        if isinstance(exp, bool) or not isinstance(exp, (int, float)):
            return False
        return exp > self._now()


def ui_public_settings(config: dict) -> tuple[tuple[str, ...], AccessVerifier | None]:
    """The public host names the UI accepts and the verifier guarding them; ((), None) when unset."""
    raw = config.get("ui_allowed_hosts") or ""
    hosts = tuple(h.strip().lower() for h in str(raw).split(",") if h.strip())
    if not hosts:
        return (), None
    team = (config.get("cf_access_team") or "").strip()
    aud = (config.get("cf_access_aud") or "").strip()
    missing = [name for name, v in (("TRADINGAGENTS_CF_ACCESS_TEAM", team),
                                    ("TRADINGAGENTS_CF_ACCESS_AUD", aud)) if not v]
    if missing:
        raise ValueError("Đã đặt TRADINGAGENTS_UI_ALLOWED_HOSTS nhưng thiếu " + " và ".join(missing)
                         + ": không thể mở giao diện ra tên miền công khai mà không kiểm Cloudflare Access.")
    return hosts, AccessVerifier(team, aud)
