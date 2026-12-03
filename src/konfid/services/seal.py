"""Issue a proof for exactly one Katalyst seal operation."""

from datetime import datetime, timezone

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..adapters.audit import AuditSink
from ..auth import CallerContext, verify_actor_assertion
from ..config import _read_secret, get_settings
from ..models import SealAuthorization
from ..schemas import (
    AccessRequest, AuthorizationContext, ResourceRef,
    SealAuthorizationRequest, SealAuthorizationResponse,
)
from ..utils import digest
from . import access, directory

ACTION = "katalyst.seal"
PROFILE = "konfid.seal-authorization/1"
audit = AuditSink()


def _actor(db: Session, ctx: CallerContext, token: str | None):
    claims = verify_actor_assertion(
        token, expected_tenant=ctx.tenant, expected_principal=None, expected_caller=ctx.service,
    )
    if claims is None:
        raise HTTPException(401, "ACTOR_ASSERTION_REQUIRED")
    if (claims.get("azp") or claims.get("client_id")) != ctx.service:
        raise HTTPException(403, "ACTOR_AUTHORIZED_PARTY_MISMATCH")
    for name, limit in (("identity_issuer", 512), ("identity_subject", 512), ("assurance", 64)):
        value = claims.get(name)
        if not isinstance(value, str) or not value or len(value) > limit:
            raise HTTPException(401, "SEAL_ACTOR_CLAIMS_REQUIRED")
    if type(claims.get("auth_time")) is not int or not claims.get("jti"):
        raise HTTPException(401, "SEAL_ACTOR_CLAIMS_REQUIRED")
    principal, _ = directory.resolve_identity(
        db, ctx.tenant, claims["identity_issuer"], claims["identity_subject"],
    )
    if principal.id != claims["sub"] or principal.type != "HUMAN":
        raise HTTPException(403, "ACTOR_ASSERTION_MISMATCH")
    return principal.id, claims


def _sign(settings, payload):
    try:
        pem = _read_secret(None, settings.seal_key_file)
        key = load_pem_private_key(pem.encode(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("expected an Ed25519 key")
    except (OSError, TypeError, ValueError) as exc:
        raise HTTPException(503, "SEAL_SIGNING_KEY_UNAVAILABLE") from exc
    return jwt.encode(payload, key, algorithm="EdDSA", headers={"kid": settings.seal_key_id, "typ": PROFILE})


def _replay(existing, request_digest, expires_at):
    if existing.request_digest != request_digest:
        raise HTTPException(409, "SEAL_OPERATION_CONFLICT")
    if existing.expires_at <= int(datetime.now(timezone.utc).timestamp()) or existing.expires_at > expires_at:
        raise HTTPException(409, "SEAL_AUTHORIZATION_EXPIRED")
    return SealAuthorizationResponse(
        decision="ALLOW", decision_id=existing.decision_id,
        expires_at=existing.expires_at, proof=existing.proof,
    )


def authorize(db: Session, ctx: CallerContext, body: SealAuthorizationRequest, token: str | None):
    if ctx.tenant != body.tenant:
        raise HTTPException(403, "TENANT_MISMATCH")
    settings = get_settings()
    if not settings.seal_key_file:
        raise HTTPException(503, "SEAL_SIGNING_NOT_CONFIGURED")
    actor, claims = _actor(db, ctx, token)
    target = body.model_dump()
    request_digest = digest(target)
    operation_key = digest([PROFILE, ctx.tenant, ctx.service, actor, body.operation_id])
    existing = db.get(SealAuthorization, operation_key)
    if existing and existing.request_digest != request_digest:
        raise HTTPException(409, "SEAL_OPERATION_CONFLICT")

    auth_age = max(0, int(datetime.now(timezone.utc).timestamp()) - claims["auth_time"])
    request = AccessRequest(
        request_id=body.operation_id, tenant=ctx.tenant, actor=actor, action=ACTION,
        resource=ResourceRef(owner="katalyst", class_="kristal-revision", selector=body.kristal_ref),
        scope={"organization": ctx.tenant, "project": body.project_ref},
        context=AuthorizationContext(
            auth_assurance=claims["assurance"],
            auth_age_seconds=auth_age if auth_age <= 604800 else None,
            attributes={"operation_digest": request_digest, "target": target, "caller": ctx.service},
        ),
    )
    result = access.evaluate_access(db, request)
    now = int(datetime.now(timezone.utc).timestamp())
    if result.decision == "ALLOW" and auth_age > 604800:
        result = result.model_copy(update={"decision": "STEP_UP_REQUIRED", "reason_codes": ["AUTH_TOO_OLD"]})
    if result.decision == "ALLOW":
        expiry = result.valid_until
        if settings.policy_mode == "local" and expiry and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if result.obligations or not expiry or expiry.utcoffset() is None:
            result = result.model_copy(update={"decision": "BLOCKED", "reason_codes": ["SEAL_POLICY_UNSUPPORTED"]})
        else:
            expires_at = min(
                int(expiry.timestamp()), now + settings.seal_ttl_seconds,
                int(claims["exp"]), ctx.expires_at or now,
            )
            if expires_at <= now:
                result = result.model_copy(update={"decision": "BLOCKED", "reason_codes": ["SEAL_POLICY_EXPIRED"]})

    if result.decision != "ALLOW":
        audit.record(
            db, tenant=ctx.tenant, actor=actor, caller=ctx.service, action=ACTION,
            target=None, outcome=result.decision, correlation_id=body.operation_id,
            details={"decision_id": result.decision_id, "request_digest": request_digest},
        )
        db.commit()
        return SealAuthorizationResponse(
            decision=result.decision, decision_id=result.decision_id, reason_codes=result.reason_codes,
        )

    if existing:
        return _replay(existing, request_digest, expires_at)
    proof = _sign(settings, {
        "iss": settings.seal_issuer, "aud": ctx.service, "sub": actor,
        "iat": now, "exp": expires_at, "jti": operation_key,
        "profile": PROFILE, "environment": "development" if settings.dev_mode else "production",
        "tenant": ctx.tenant, "action": ACTION, "operation_id": body.operation_id,
        "request_digest": request_digest, "decision_id": result.decision_id, "policy": result.policy,
    })
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = (
        insert(SealAuthorization)
        .values(
            operation_key=operation_key, request_digest=request_digest,
            decision_id=result.decision_id, expires_at=expires_at, proof=proof,
        )
        .on_conflict_do_nothing(index_elements=[SealAuthorization.operation_key])
        .returning(SealAuthorization.operation_key)
    )
    if db.scalar(statement) is None:
        return _replay(db.get(SealAuthorization, operation_key), request_digest, expires_at)
    audit.record(
        db, tenant=ctx.tenant, actor=actor, caller=ctx.service, action=ACTION,
        target=None, outcome="ALLOW", correlation_id=body.operation_id,
        details={"decision_id": result.decision_id, "request_digest": request_digest, "expires_at": expires_at},
    )
    db.commit()
    if expires_at <= int(datetime.now(timezone.utc).timestamp()):
        raise HTTPException(409, "SEAL_AUTHORIZATION_EXPIRED")
    return SealAuthorizationResponse(decision="ALLOW", decision_id=result.decision_id, expires_at=expires_at, proof=proof)
