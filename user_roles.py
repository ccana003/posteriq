"""Provider-independent role policy. Only call with server-verified identities."""
from dataclasses import dataclass
import hmac
import os

ROLES = frozenset({"researcher", "guidance_manager", "administrator", "super_administrator"})

@dataclass(frozen=True)
class VerifiedIdentity:
    provider: str
    subject: str
    email: str
    name: str = ""

def bootstrap_role(identity: VerifiedIdentity) -> str:
    """Require an exact configured provider, subject and email; never email alone."""
    expected = (
        os.getenv("POSTERIQ_BOOTSTRAP_PROVIDER", ""),
        os.getenv("POSTERIQ_BOOTSTRAP_SUBJECT", ""),
        os.getenv("POSTERIQ_BOOTSTRAP_EMAIL", "").strip().casefold(),
    )
    actual = (identity.provider, identity.subject, identity.email.strip().casefold())
    if all(expected) and all(hmac.compare_digest(a.encode(), b.encode()) for a,b in zip(actual, expected)):
        return "super_administrator"
    return "researcher"

def can_manage_guidance(role: str) -> bool:
    return role in {"guidance_manager", "administrator", "super_administrator"}

def can_assign_role(actor: str, current: str, requested: str) -> bool:
    if current not in ROLES or requested not in ROLES:
        return False
    # Bootstrap super administrator is protected from application-level changes.
    if current == "super_administrator" or requested == "super_administrator":
        return False
    if actor == "super_administrator":
        return True
    return actor == "administrator" and current in {"researcher", "guidance_manager"} and requested in {"researcher", "guidance_manager"}
