"""The console is static, loads nothing from elsewhere, and previews files without sending them."""
from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from deputyguard import accounts, csvio
from deputyguard import smb_fixture as fx
from deputyguard import synthetic as syn
from deputyguard.catalog import default_catalog
from deputyguard.rest import create_app

from conftest import (CASE_WRITES, COMPLIANCE_WRITES, CONNECTOR_KEYS, CONNECTOR_WRITES, DESTRUCTION_WRITES,
                      RETIREMENT_WRITES, World, only, seeded_world,
                      writable_lab)

APP = Path(__file__).resolve().parents[1]
WEB = APP / "deputyguard" / "web"
WEB_TESTS = APP / "web-tests"
SAMPLES = APP / "samples"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node 20+ is required for the browser-module tests")


def auth(principal: str) -> dict:
    return {"Authorization": f"Bearer {syn.fixture_token(principal)}"}


@pytest.fixture(scope="module")
def client(demo) -> TestClient:
    return TestClient(create_app(demo.store, demo.service))


def test_console_is_served_with_a_policy_that_forbids_other_origins(client):
    page = client.get("/")
    policy = page.headers["content-security-policy"]

    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert "default-src 'self'" in policy and "connect-src 'self'" in policy and "form-action 'none'" in policy
    assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    for asset in ("app.js", "preview.js", "style.css", "catalog.json", "formats.json"):
        assert client.get(f"/ui/{asset}").status_code == 200, asset
    assert client.get("/v1/findings", headers=auth("acct-tech")).headers["cache-control"] == "no-store"


def test_console_files_reference_no_other_origin_and_contain_no_inline_script():
    files = [p for p in WEB.iterdir() if p.suffix in (".html", ".js", ".css", ".json")]
    assert {p.name for p in files} >= {"index.html", "app.js", "preview.js", "style.css", "catalog.json", "formats.json"}
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"https?://", text), path.name
        assert not re.search(r"""(?:src|href)\s*=\s*["']//""", text), path.name
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)
    assert not re.search(r"\son[a-z]+\s*=", html)
    assert "<form" not in html.lower() or 'action=' not in html.lower()


def test_the_preview_module_has_no_way_to_reach_a_network():
    source = (WEB / "preview.js").read_text(encoding="utf-8")
    for token in ("fetch", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "navigator", "import(",
                  "localStorage", "sessionStorage", "indexedDB", "document.", "window."):
        assert token not in source, token
    assert "import " not in source        # self-contained: it cannot pull in something that can


def test_the_console_sends_data_through_one_door_only():
    source = (WEB / "app.js").read_text(encoding="utf-8")

    assert source.count("fetch(") == 1                 # one helper; every call goes through it
    # It reads, and it posts only where send() allows: the short list of a workspace's own records.
    assert source.count('"POST"') == 1 and 'method: body === null ? "GET" : "POST"' in source
    assert not re.search(r"\b(PUT|PATCH|DELETE)\b", source)
    assert source.count("call(path, { body })") == 1 and len(re.findall(r"\bbody\s*:", source)) == 1   # send() is the only writer
    allowed = re.search(r"const WRITES = \[(.*?)\];", source, re.S).group(1)
    wrote = sorted(re.sub(r"\\/", "/", p) for p in re.findall(r"/\^(.*?)\$/", allowed))
    assert wrote == sorted(["/v1/access-requests", "/v1/access-requests/req_[0-9a-f]{20}/decision",
                     "/v1/access-requests/req_[0-9a-f]{20}/submit", "/v1/access-requests/req_[0-9a-f]{20}/withdraw",
                     "/v1/assets/agt_[0-9a-f]{20}/contract", "/v1/assets/agt_[0-9a-f]{20}/keep",
                     "/v1/assets/agt_[0-9a-f]{20}/owner", "/v1/assets/agt_[0-9a-f]{20}/owner/response",
                     "/v1/findings/fnd_[0-9a-f]{20}/approval", "/v1/findings/fnd_[0-9a-f]{20}/route",
                     "/v1/groups", "/v1/groups/grp_[0-9a-f]{20}/remove", "/v1/imports",
                     # Quarantine cases (DG-04): records of this workspace, like the rest.
                     *(path.replace("{case_id}", "qtn_[0-9a-f]{20}") for path in CASE_WRITES),
                     # Retirement cases (DG-05): the same kind of record.
                     *(path.replace("{case_id}", "ret_[0-9a-f]{20}") for path in RETIREMENT_WRITES), "/v1/workspaces",
                     # Destruction cases (DG-06): a draft, a clearance, a task, receipts, a sign-off and a stop.
                     *(path.replace("{case_id}", "dst_[0-9a-f]{20}") for path in DESTRUCTION_WRITES),
                     # Connectors (DG-07): a key spelled out from the fixed catalog, or a case, and nothing else.
                     *(path.replace("{key}", f"({'|'.join(CONNECTOR_KEYS)})").replace(
                         "{case_id}", ("ret" if "retirements" in path else "qtn") + "_[0-9a-f]{20}")
                       for path in CONNECTOR_WRITES),
                     # The regulated extension (DG-02C): matters and holds, simulated routes, an acknowledgement,
                     # examinations, samples, exception cases, document requests and productions.
                     *(re.sub(r"\{([a-z_]+)\}", lambda m: {"matter_id": "mtr", "notice_id": "ntc", "exam_id": "exm",
                                                          "exception_id": "exc", "request_id": "erq",
                                                          "incident_id": "inc", "clock_id": "clk",
                                                          "applicability_id": "apd", "report_id": "rpt"}[m.group(1)]
                              + "_[0-9a-f]{20}", path) for path in COMPLIANCE_WRITES)])
    # What a gap package writes is listed in its own module, through the same door. Together with the core list
    # they are exactly the routes the server accepts a POST on: no more, no fewer.
    added = []
    for module in sorted(WEB.glob("ext-*.js")):
        listed = re.search(r"export const WRITES = \[(.*?)\];", module.read_text(encoding="utf-8"), re.S).group(1)
        added += [re.sub(r"\\/", "/", p) for p in re.findall(r"/\^(.*?)\$/", listed)]
    assert len(set(added)) == len(added) and not set(added) & set(wrote)

    def shape(pattern: str) -> str:
        # A record's identifier, or a practice copy's, which has a form of its own so that no workspace can have it.
        pattern = re.sub(r"[a-z]+_\[0-9a-f\]\{20\}|pc-\[0-9a-f\]\{16\}", "{}", pattern)
        return re.sub(r"\([a-z0-9_|-]+\)", "{}", pattern)

    world = World()
    served = {re.sub(r"\{[a-z_]+\}", "{}", r.path) for r in create_app(world.store, world.service).routes
              if "POST" in getattr(r, "methods", ())}
    assert {shape(p) for p in [*wrote, *added]} == served                                 # no more, no fewer
    assert "PACKAGES.some((m) => m.WRITES.some((pattern) => pattern.test(path)))" in source
    for token in ("sendBeacon", "WebSocket", "XMLHttpRequest", "EventSource", "innerHTML", "outerHTML",
                  "insertAdjacentHTML", "document.write", "eval(", "localStorage"):
        assert token not in source, token


def test_format_definitions_match_the_server_models():
    formats = {f["id"]: f for f in json.loads((WEB / "formats.json").read_text(encoding="utf-8"))["formats"]}

    assert set(formats) == set(csvio.ROW_MODELS)
    for format_id, model in csvio.ROW_MODELS.items():
        declared = {f["name"]: f.get("required", False) for f in formats[format_id]["fields"]}
        assert declared == {name: field.is_required() for name, field in model.model_fields.items()}, format_id
        # A format names the source it is imported into: one a sample workspace has, or the one an operator
        # workspace gains with the first file of that format.
        assert formats[format_id]["source"] in {s["key"] for s in fx.workspace_scopes()} | {
            accounts.SOURCES[format_id]["key"]}
    assert {f: formats[f]["source"] for f in accounts.SOURCES} == {f: s["key"] for f, s in accounts.SOURCES.items()}


def test_sample_files_on_disk_are_the_generated_ones():
    generated = fx.sample_files()

    assert {p.name for p in SAMPLES.glob("*.csv")} == set(generated)
    for name, text in generated.items():
        assert (SAMPLES / name).read_text(encoding="utf-8") == text, name


@needs_node
def test_browser_module_tests_pass():
    # Named file and reporter: newer Node releases no longer take a directory or default to TAP.
    result = subprocess.run([NODE, "--test", "--test-reporter=tap", str(WEB_TESTS / "preview.test.mjs")],
                            capture_output=True, text=True, timeout=120, cwd=APP)

    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]
    assert re.search(r"# fail 0\b", result.stdout)
    assert int(re.search(r"# pass (\d+)", result.stdout).group(1)) >= 10


@needs_node
def test_browser_and_server_match_products_the_same_way():
    vectors = [["ChatGPT", "OpenAI"], ["chatgpt", ""], ["Cursor 0.48.2 (x64)", "Anysphere Inc."], ["Claude", "Somebody"],
               ["Microsoft Excel", "Microsoft"], ["Ollama (User)", ""], ["copilot", "Microsoft Corporation"],
               ["GitHub Copilot Chat", "GitHub"], ["  LM   Studio  ", ""], ["Otter.ai", "Otter.ai Inc."],
               ["=HYPERLINK(\"x\")", ""], ["Grammarly for Windows 1.2.3", "Grammarly"], ["Jan", ""], ["", ""],
               ["Perplexity [beta] v2.41.0 arm64", "Perplexity AI"], ["Notion", "Notion Labs"], ["CLAUDE CODE", "Anthropic"]]
    result = subprocess.run([NODE, str(WEB_TESTS / "match-cli.mjs")], input=json.dumps(vectors), capture_output=True,
                            text=True, timeout=60, cwd=APP)
    assert result.returncode == 0, result.stderr
    catalog = default_catalog()
    ours = [[m.key, m.status] for m in (catalog.match(name, publisher or None) for name, publisher in vectors)]

    assert json.loads(result.stdout) == ours
    assert ours[0] == ["chatgpt-desktop", "catalog"] and ours[3][1] == "ambiguous" and ours[4][1] == "unmatched"


@needs_node
def test_what_the_browser_builds_is_what_the_server_accepts():
    world = writable_lab(seeded_world())
    client = TestClient(create_app(world.store, world.service))
    built = subprocess.run(
        [NODE, str(WEB_TESTS / "build-request.mjs"), str(SAMPLES / "device-software-week-2.csv"),
         "2026-12-28T08:10:00Z"], capture_output=True, text=True, timeout=60, cwd=APP)
    assert built.returncode == 0, built.stderr
    payload = json.loads(built.stdout)

    response = client.post("/v1/imports", json=payload, headers=auth("lab-tech"))
    products = client.get("/v1/products", headers=auth("lab-tech")).json()["products"]

    assert set(payload) == {"source", "format", "collected_at", "rows"}
    assert (payload["source"], payload["format"], len(payload["rows"])) == ("devices", "device_software", 59)
    assert response.status_code == 200 and response.json()["rejected"] == {}
    assert only(p for p in products if p["name"] == "Perplexity")["installations"]["count"] == 6
