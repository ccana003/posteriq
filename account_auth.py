"""Validate delegated PosterIQ API tokens independently of browser identity headers."""
import os
import uuid
from functools import lru_cache

import jwt
from jwt import PyJWKClient


class AccountAuthError(Exception):
    def __init__(self, message, status=401):
        super().__init__(message)
        self.status = status


def configuration():
    try:
        ids = tuple(str(uuid.UUID(os.environ[name])) for name in (
            "POSTERIQ_TENANT_ID", "POSTERIQ_API_CLIENT_ID", "POSTERIQ_WEB_CLIENT_ID"))
        if any(uuid.UUID(value).int == 0 for value in ids) or ids[1] == ids[2]:
            raise ValueError()
        return ids
    except (KeyError, ValueError) as exc:
        raise AccountAuthError("Account authentication is not configured.", 503) from exc


@lru_cache(maxsize=4)
def signing_keys(tenant, version):
    path = "discovery/keys" if version == "1.0" else "discovery/v2.0/keys"
    return PyJWKClient(
        f"https://login.microsoftonline.com/{tenant}/{path}",
        cache_jwk_set=True, lifespan=3600, timeout=10)


def verified_claims(req):
    tenant, audience, client = configuration()
    header = req.headers.get("Authorization", "")
    if not header.startswith("Bearer ") or len(header) > 16384:
        raise AccountAuthError("Sign in to PosterIQ.")
    token = header[7:]
    try:
        if jwt.get_unverified_header(token).get("alg") != "RS256":
            raise ValueError()
        # Unverified version only selects a fixed validation profile. No URL or
        # identity is accepted from this read. Validate the signed claims below.
        version = jwt.decode(token, options={"verify_signature": False}).get("ver")
        if version == "1.0":
            issuer = f"https://sts.windows.net/{tenant}/"
            expected_audience, client_claim = "api://" + audience, "appid"
        elif version == "2.0":
            issuer = f"https://login.microsoftonline.com/{tenant}/v2.0"
            expected_audience, client_claim = audience, "azp"
        else:
            raise ValueError()
        key = signing_keys(tenant, version).get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=expected_audience,
                            issuer=issuer,
                            options={"strict_aud": True, "require": ["exp", "iat", "nbf", "iss", "aud", "tid", "oid", "ver"]})
        oid = uuid.UUID(claims["oid"])
        if not oid.int:
            raise ValueError()
        claims["oid"] = str(oid)
    except jwt.PyJWKClientConnectionError as exc:
        raise AccountAuthError("Sign-in service temporarily unavailable.", 503) from exc
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError) as exc:
        raise AccountAuthError("Invalid or expired access token.") from exc
    scope = claims.get("scp")
    if (claims["ver"] != version or claims["tid"] != tenant
            or claims.get("idtyp") == "app" or claims.get(client_claim) != client or not isinstance(scope, str)
            or "access_as_user" not in scope.split()):
        raise AccountAuthError("This token is not authorized for PosterIQ.", 403)
    return claims
