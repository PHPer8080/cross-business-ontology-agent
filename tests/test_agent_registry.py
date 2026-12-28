from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import httpx
import pytest
from google.oauth2.credentials import Credentials

from agent_registry import deploy as registry

PARENT = "projects/123/locations/global"
NAME = f"{PARENT}/skills/{registry.RESOURCE}"
REV = NAME + "/revisions/v1"


@pytest.fixture
def payload(monkeypatch):
    files = {
        "SKILL.md": f"---\nname: {registry.SKILL}\ndescription: test\n---\n\nfixture\n".encode(),
        "references/checklist.md": b"test\n",
    }
    monkeypatch.setattr(registry, "HASHES", {k: sha256(v).hexdigest() for k, v in files.items()})
    output = BytesIO()
    with ZipFile(output, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return output.getvalue()


@pytest.fixture
def service(monkeypatch, payload):
    skill = dict(
        name=NAME,
        defaultRevision=REV,
        targetState="TARGET_STATE_ACTIVE",
        state="STATE_ACTIVE",
        scanningConfig={"policy": "ENABLED_BLOCKING"},
    )
    version = dict(name=REV, state="ACTIVE", scanResult={"scanState": "SUCCEEDED"})
    state = SimpleNamespace(
        skill=skill, version=version, creates=0, exists=True, credentials=Credentials(token="fixture")
    )

    def request(session, path, *, body=None, media=False):
        if path == f"/v1/{PARENT}/skills":
            return {"skills": [skill] if state.exists else []}
        if path == f"/v1/{PARENT}/skills?skillId={registry.SKILL}":
            assert body["targetState"] == "TARGET_STATE_ACTIVE"
            assert body["scanningConfig"]["policy"] == "ENABLED_BLOCKING"
            assert not state.exists
            state.creates += 1
            state.exists = True
            return {"done": True, "response": skill}
        if path == "/v1/" + NAME:
            return skill
        if path == "/v1/" + REV:
            return version
        assert media and path == f"/download/v1/{REV}?alt=media"
        return payload

    async def get(req):
        url = req.url.path
        if url.endswith("/" + registry.RESOURCE):
            return httpx.Response(200, json=skill, request=req)
        assert url.endswith(REV) and req.url.params["alt"] == "media"
        return httpx.Response(200, content=payload, request=req)

    monkeypatch.setattr(registry, "registry_request", request)
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(get), **kw))
    return state


def test_create_then_check(service, payload):
    service.exists = False
    for raw in (payload, payload, None):
        registry.deploy(service, "example", "123", "global", raw)
    assert service.creates == 1


def test_refuse_scan_findings(service, payload):
    service.version["scanResult"]["findings"] = ["fixture"]
    with pytest.raises(ValueError, match="スキャン"):
        registry.deploy(service, "example", "123", "global", payload)
    assert not service.creates


def test_wrong_project(service, payload):
    service.skill["defaultRevision"] = REV.replace("123", "456")
    with pytest.raises(ValueError, match="参照先"):
        registry.deploy(service, "example", "123", "global", payload)


def test_wrong_content(service, payload, monkeypatch):
    monkeypatch.setitem(registry.HASHES, "references/checklist.md", "wrong")
    with pytest.raises(ValueError, match="内容"):
        registry.deploy(service, "example", "123", "global", payload)
    assert not service.creates


def test_missing_read_only(service):
    service.exists = False
    with pytest.raises(ValueError, match="未登録"):
        registry.deploy(service, "example", "123", "global")
    assert not service.creates


def test_permission_denied_stops_before_write():
    session = Mock()
    session.request.return_value = SimpleNamespace(ok=False, status_code=403)
    with pytest.raises(ValueError, match="403"):
        registry.deploy(session, "example", "123", "global", b"fixture")
    assert session.request.call_count == 1 and session.request.call_args.args[0] == "GET"


def test_signed_download_does_not_forward_credentials(monkeypatch):
    session = Mock()
    session.request.return_value = SimpleNamespace(
        status_code=302, headers={"Location": "https://storage.googleapis.com/example"}
    )
    get = Mock(return_value=SimpleNamespace(status_code=200, content=b"download"))
    monkeypatch.setattr(registry.requests, "get", get)
    assert registry.registry_request(session, "/download", media=True) == b"download"
    get.assert_called_once_with("https://storage.googleapis.com/example", timeout=60, allow_redirects=False)
    session.request.return_value.headers["Location"] = "https://example.org/download"
    with pytest.raises(ValueError, match="ダウンロード先"):
        registry.registry_request(session, "/download", media=True)
    assert get.call_count == 1
