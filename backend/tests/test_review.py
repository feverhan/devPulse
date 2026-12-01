from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest

from app.services.gitplatform import PlatformError
from app.services.review import _normalize_finding, build_issue_body, parse_findings, push_issue


def test_parse_findings_plain_json_array():
    raw = json.dumps(
        [
            {
                "file": "src/a.py",
                "line": 12,
                "severity": "high",
                "category": "异常处理",
                "title": "未处理异常",
                "detail": "调用可能抛错。",
            }
        ],
        ensure_ascii=False,
    )
    findings = parse_findings(raw)
    assert len(findings) == 1
    assert findings[0]["file"] == "src/a.py"
    assert findings[0]["severity"] == "high"
    assert findings[0]["line"] == 12


def test_parse_findings_with_code_fence():
    raw = '```json\n[{"file": "a.py", "title": "问题一", "severity": "low"}]\n```'
    findings = parse_findings(raw)
    assert len(findings) == 1
    assert findings[0]["title"] == "问题一"


def test_parse_findings_with_wrapper_object():
    raw = json.dumps({"findings": [{"title": "问题", "severity": "medium"}]}, ensure_ascii=False)
    assert len(parse_findings(raw)) == 1


def test_parse_findings_empty_array():
    assert parse_findings("[]") == []
    assert parse_findings("") == []
    assert parse_findings("今天天气不错") == []


def test_normalize_finding_maps_severity_aliases():
    assert _normalize_finding({"title": "x", "severity": "critical"})["severity"] == "high"
    assert _normalize_finding({"title": "x", "severity": "警告"})["severity"] == "medium"
    assert _normalize_finding({"title": "x"})["severity"] == "medium"
    assert _normalize_finding({"title": "x", "line": "abc"})["line"] == 0
    assert _normalize_finding({"detail": "no title"}) is None


def test_build_issue_body_contains_location_and_source():
    class _Finding:
        file_path = "src/a.py"
        line = 12
        category = "安全"
        title = "硬编码密钥"
        detail = "密钥写死在代码里。"

    class _Review:
        commit_sha = "abc1234"
        commit_subject = "feat: 某功能"
        commit_url = "https://example.com/commit/abc1234"

    body = build_issue_body(_Finding(), _Review())
    assert "src/a.py" in body
    assert "12" in body
    assert "硬编码密钥" in body or "密钥写死" in body
    assert "abc1234" in body


class _IssueHandler(BaseHTTPRequestHandler):
    created: list = []

    def log_message(self, *_args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) or b"{}"
        content_type = self.headers.get("Content-Type") or ""
        if "application/x-www-form-urlencoded" in content_type:
            body = {key: values[0] for key, values in parse_qs(raw.decode()).items()}
        else:
            body = json.loads(raw)
        type(self).created.append({"path": self.path, "body": body, "content_type": content_type})
        payload = json.dumps({"number": 42, "html_url": "https://example.com/issues/42"}).encode()
        self.send_response(201)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture()
def issue_server():
    _IssueHandler.created = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _IssueHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    yield f"http://{host}:{port}"
    server.shutdown()
    server.server_close()


@pytest.mark.asyncio
async def test_gitea_create_issue(issue_server):
    from app.services.gitplatform import GiteaClient

    client = GiteaClient(issue_server, "token")
    result = await client.create_issue("demo", "repo", "标题", "正文")
    assert result["number"] == 42
    assert result["url"] == "https://example.com/issues/42"
    assert _IssueHandler.created[0]["body"]["title"] == "标题"


@pytest.mark.asyncio
async def test_gitee_create_issue(issue_server):
    from app.services.gitplatform import GiteeClient

    client = GiteeClient(issue_server, "token")
    result = await client.create_issue("demo", "repo", "标题", "正文")
    assert result["number"] == 42
    request = _IssueHandler.created[0]
    assert request["path"] == "/api/v5/repos/demo/issues"
    assert request["body"]["repo"] == "repo"
    assert request["body"]["access_token"] == "token"


@pytest.mark.asyncio
async def test_push_issue_retries_failed_finding():
    class _Finding:
        id = 7
        severity = "high"
        title = "未处理异常"
        file_path = "src/a.py"
        line = 12
        category = "异常处理"
        detail = "调用可能抛错。\n\n推送失败：旧错误"
        status = "failed"
        issue_number = None
        issue_url = ""

    class _Review:
        commit_sha = "abc1234"
        commit_subject = "feat: 某功能"
        commit_url = "https://example.com/commit/abc1234"

    class _Repo:
        owner = "demo"
        repo = "repo"

    class _Client:
        async def create_issue(self, owner, repo, title, body):
            assert "旧错误" not in body
            assert finding.status == "failed"
            return {"number": 43, "url": "https://example.com/issues/43"}

    finding = _Finding()
    ok, error = await push_issue(_Client(), _Repo(), _Review(), finding)
    assert ok is True
    assert error == ""
    assert finding.status == "created"
    assert finding.issue_number == 43
    assert "推送失败" not in finding.detail


@pytest.mark.asyncio
async def test_push_issue_failure_stays_retryable():
    class _Finding:
        id = 8
        severity = "medium"
        title = "资源未释放"
        file_path = "src/b.py"
        line = 20
        category = "资源泄漏"
        detail = "连接未关闭。"
        status = "pending"
        issue_number = None
        issue_url = ""

    class _Review:
        commit_sha = "def5678"
        commit_subject = "fix: 某问题"
        commit_url = ""

    class _Repo:
        owner = "demo"
        repo = "repo"

    class _Client:
        async def create_issue(self, owner, repo, title, body):
            raise PlatformError("令牌缺少权限")

    finding = _Finding()
    ok, error = await push_issue(_Client(), _Repo(), _Review(), finding)
    assert ok is False
    assert error == "令牌缺少权限"
    assert finding.status == "failed"
    assert "推送失败：令牌缺少权限" in finding.detail


def test_reviews_list_is_empty_by_default(client):
    assert client.get("/api/reviews").status_code == 200
