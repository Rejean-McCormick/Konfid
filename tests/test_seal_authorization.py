from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from konfid.app import app
from konfid.auth import make_dev_token
from konfid.config import get_settings
from konfid.models import AuditRecord, Grant, IdentityBinding, Principal, ResourceClass, SealAuthorization
from konfid.schemas import SealAuthorizationRequest
from konfid.utils import digest

URL = "/v1/access/seal-authorizations"
BODY = {
    "operation_id": "seal-test-1", "tenant": "demo", "project_ref": "project-1",
    "kristal_ref": "kristal-1", "revision": "rev-1", "commitment": "commitment-1",
    "commitment_profile": "test-profile/1",
}


@pytest.fixture
def pilot(db, monkeypatch, tmp_path):
    key = Ed25519PrivateKey.generate()
    key_path = tmp_path / "seal.pem"
    key_path.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    settings = get_settings()
    monkeypatch.setattr(settings, "seal_key_file", str(key_path))
    monkeypatch.setattr(settings, "seal_key_id", "test-key")
    monkeypatch.setattr(settings, "seal_issuer", "test-konfid")
    db.add(Principal(id="person-1", tenant="demo"))
    db.flush()
    db.add_all([
        IdentityBinding(
            id="binding-1", tenant="demo", principal_id="person-1", provider_type="OIDC",
            issuer="https://idp.example", subject="oidc-123", linked_by="fixture",
        ),
        Grant(
            id="grant-1", tenant="demo", subject_ref="person-1", role_ref="author",
            actions=["katalyst.seal"], resource_classes=["kristal-revision"],
            scope={"organization": "demo", "project": "project-1"}, issued_by="fixture",
        ),
        ResourceClass(
            id="kind-1", tenant="demo", owner_system="katalyst",
            name="kristal-revision", supported_actions=["katalyst.seal"],
        ),
    ])
    db.commit()
    return key.public_key()


def headers(**claims):
    token = make_dev_token("svc:katalyst", "demo", ["access:seal", "directory:write"])
    actor = make_dev_token("person-1", "demo", [], actor=True, extra={
        "azp": "svc:katalyst", "identity_issuer": "https://idp.example",
        "identity_subject": "oidc-123", "assurance": "mfa",
        "auth_time": int(datetime.now(timezone.utc).timestamp()), **claims,
    })
    return {"Authorization": f"Bearer {token}", "X-Konfid-Actor-Token": actor}


def test_proof_binds_request_and_replays_once(db, pilot):
    client = TestClient(app)
    response = client.post(URL, headers=headers(), json=BODY)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["decision"] == "ALLOW", data
    assert jwt.get_unverified_header(data["proof"])["kid"] == "test-key"
    claims = jwt.decode(data["proof"], pilot, algorithms=["EdDSA"], audience="svc:katalyst", issuer="test-konfid")
    assert claims["profile"] == "konfid.seal-authorization/1"
    assert claims["sub"] == "person-1"
    assert claims["environment"] == "development"
    assert claims["request_digest"] == digest(SealAuthorizationRequest(**BODY).model_dump())
    assert 0 < claims["exp"] - claims["iat"] <= 30
    assert client.post(URL, headers=headers(), json=BODY).json() == data
    assert client.post(URL, headers=headers(), json={**BODY, "revision": "rev-2"}).status_code == 409
    assert db.scalar(select(func.count()).select_from(SealAuthorization)) == 1
    assert db.scalar(select(func.count()).select_from(AuditRecord).where(AuditRecord.action == "katalyst.seal")) == 1


def test_requires_identity_and_project_rights(db, pilot):
    client = TestClient(app)
    no_actor = headers()
    del no_actor["X-Konfid-Actor-Token"]
    assert client.post(URL, headers=no_actor, json=BODY).status_code == 401
    assert client.post(URL, headers=headers(azp="svc:other"), json=BODY).status_code == 403
    assert client.post(URL, headers=headers(sub="person-2"), json=BODY).status_code == 403
    assert client.post(URL, headers=headers(), json={**BODY, "tenant": "other"}).status_code == 403
    denied = client.post(URL, headers=headers(), json={**BODY, "project_ref": "project-2"}).json()
    assert denied["decision"] == "DENY" and denied["proof"] is None
    assert db.scalar(select(func.count()).select_from(SealAuthorization)) == 0


def test_revoked_grant_or_binding_blocks_replay(db, pilot):
    client = TestClient(app)
    assert client.post(URL, headers=headers(), json=BODY).json()["decision"] == "ALLOW"
    db.get(Grant, "grant-1").status = "REVOKED"
    db.commit()
    denied = client.post(URL, headers=headers(), json=BODY).json()
    assert denied["decision"] == "DENY" and denied["proof"] is None
    db.get(IdentityBinding, "binding-1").status = "REVOKED"
    db.commit()
    assert client.post(URL, headers=headers(), json=BODY).status_code == 404


def test_suspended_principal_cannot_replay(pilot):
    client = TestClient(app)
    assert client.post(URL, headers=headers(), json=BODY).json()["decision"] == "ALLOW"
    reply = client.put("/v1/principals/person-1/status", headers=headers(), json={"status": "SUSPENDED"})
    assert reply.json() == {"id": "person-1", "status": "SUSPENDED"}
    assert client.post(URL, headers=headers(), json=BODY).status_code == 403


def test_unsupported_obligation_blocks_issuance(db, pilot):
    db.get(Grant, "grant-1").constraints = {"no_export": True}
    db.commit()
    reply = TestClient(app).post(URL, headers=headers(), json=BODY).json()
    assert reply["decision"] == "BLOCKED" and reply["proof"] is None


def test_concurrent_retries_return_same_proof(db, pilot):
    def submit(_):
        return TestClient(app).post(URL, headers=headers(), json=BODY)

    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(submit, range(4)))
    assert all(reply.status_code == 200 for reply in replies)
    assert replies[0].json()["decision"] == "ALLOW"
    assert all(reply.json() == replies[0].json() for reply in replies)
    assert db.scalar(select(func.count()).select_from(SealAuthorization)) == 1


def test_expired_operation_cannot_get_new_proof(db, pilot):
    client = TestClient(app)
    assert client.post(URL, headers=headers(), json=BODY).json()["decision"] == "ALLOW"
    db.scalar(select(SealAuthorization)).expires_at = 1
    db.commit()
    retry = client.post(URL, headers=headers(), json=BODY)
    assert retry.status_code == 409
    assert retry.json()["detail"] == "SEAL_AUTHORIZATION_EXPIRED"
