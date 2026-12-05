"""SW-09: the package imports no network client or provider SDK and reads no environment variable."""

from __future__ import annotations

import ast
from pathlib import Path

from tests.helpers import ROOT

SRC = ROOT / "src" / "switchyard"
FORBIDDEN_MODULES = {
    "socket",
    "http",
    "urllib",
    "urllib3",
    "requests",
    "httpx",
    "aiohttp",
    "ssl",
    "ftplib",
    "smtplib",
    "websocket",
    "websockets",
    "grpc",
    "openai",
    "anthropic",
    "google",
    "cohere",
    "mistralai",
    "boto3",
    "botocore",
    "vertexai",
    "groq",
    "together",
    "replicate",
    "litellm",
    "dotenv",
    # Phase 2 (PHASE-2-PLAN.md section 10): HTTP servers and frameworks. Only the exception below may use one.
    "werkzeug",
    "flask",
    "fastapi",
    "starlette",
    "uvicorn",
    "wsgiref.simple_server",
    "socketserver",
}
# The one exception (PRD SW-09, PHASE-2-PLAN.md section 10): the local HTTP library in two server files.
HTTP_LIBRARY = "werkzeug"
HTTP_LIBRARY_FILES = {"server/app.py", "server/serve.py"}
FORBIDDEN_NAMES = {"environ", "getenv", "putenv", "environb"}


def _forbidden(module: str) -> bool:
    """A module is forbidden when it or any dotted parent is on the list (``wsgiref.simple_server.x``)."""
    parts = module.split(".")
    return any(".".join(parts[:i]) in FORBIDDEN_MODULES for i in range(1, len(parts) + 1))


def _exempt(path: Path, module: str) -> bool:
    try:
        relative = path.relative_to(SRC).as_posix()
    except ValueError:
        return False
    return relative in HTTP_LIBRARY_FILES and module.split(".")[0] == HTTP_LIBRARY


def _violations(path: Path) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
        for module in modules:
            if _forbidden(module) and not _exempt(path, module):
                found.append(f"{path.name}:{getattr(node, 'lineno', 0)} imports {module}")
                break  # one finding per import statement
        if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_NAMES:
            found.append(f"{path.name}:{getattr(node, 'lineno', 0)} reads {node.attr}")
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            found.append(f"{path.name}:{getattr(node, 'lineno', 0)} uses {node.id}")
        if isinstance(node, ast.alias) and node.name in FORBIDDEN_NAMES:
            found.append(f"{path.name}:{getattr(node, 'lineno', 0)} imports {node.name}")
    return found


def test_source_is_fakes_only() -> None:
    files = sorted(SRC.rglob("*.py"))
    assert len(files) >= 15
    assert [v for f in files for v in _violations(f)] == []


def test_scanner_catches_each_kind(tmp_path: Path) -> None:
    sample = tmp_path / "bad.py"
    sample.write_text(
        "import os\nimport httpx\nfrom urllib import request\nfrom os import getenv\nx = os.environ\n"
    )
    assert len(_violations(sample)) == 4


def test_no_real_time_or_sleep_outside_clock() -> None:
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "clock.py":
            continue
        text = path.read_text()
        for needle in ("time.time", "datetime.now", "sleep(", "import time", "import random", "from random"):
            assert needle not in text, f"{path.name}: {needle}"


# --- Phase 2 additions (PHASE-2-PLAN.md section 10). The checks above are unchanged in force. ------------

# HTTP clients and provider SDKs that must never be installed (PHASE-2-PLAN.md section 10).
LOCK_FORBIDDEN = {
    "httpx",
    "httpx2",
    "requests",
    "aiohttp",
    "urllib3",
    "httpcore",
    "openai",
    "anthropic",
    "cohere",
    "mistralai",
    "boto3",
    "botocore",
    "vertexai",
    "groq",
    "together",
    "replicate",
    "litellm",
    "google-genai",
    "google-generativeai",
    "google-cloud-aiplatform",
}


def _locked_packages() -> set[str]:
    names: set[str] = set()
    for line in (ROOT / "uv.lock").read_text().splitlines():
        if line.startswith("name = "):
            names.add(line.removeprefix("name = ").strip().strip('"').lower())
    return names


def test_lock_file_has_no_http_client_or_provider_sdk() -> None:
    packages = _locked_packages()
    assert "werkzeug" in packages  # the scan really read the lock
    found = sorted(p for p in packages if p in LOCK_FORBIDDEN or p.startswith("google-"))  # any Google SDK
    assert found == []


def test_http_library_only_in_the_two_server_files() -> None:
    importers = set()
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(n.split(".")[0] == HTTP_LIBRARY for n in names):
                importers.add(path.relative_to(SRC).as_posix())
    assert importers == HTTP_LIBRARY_FILES


def test_exemption_does_not_cover_other_files_or_modules(tmp_path: Path) -> None:
    outside = tmp_path / "app.py"
    outside.write_text("import werkzeug\n")
    assert len(_violations(outside)) == 1  # not under src/switchyard/server
    sample = SRC / "server" / "app.py"
    assert _exempt(sample, "werkzeug.serving")
    assert not _exempt(sample, "flask")
    assert not _exempt(SRC / "engine.py", "werkzeug")


def test_scanner_catches_http_servers(tmp_path: Path) -> None:
    sample = tmp_path / "bad.py"
    sample.write_text(
        "import socketserver\nfrom wsgiref import simple_server\nimport wsgiref.simple_server\n"
        "from werkzeug.serving import make_server\nimport fastapi\nimport http.client\n"
    )
    assert len(_violations(sample)) == 6


def test_only_cli_imports_the_server_package() -> None:
    """Outside ``server/``, only ``cli.py`` imports ``switchyard.server``, and only inside ``serve``."""
    for path in sorted(SRC.rglob("*.py")):
        relative = path.relative_to(SRC).as_posix()
        if relative.startswith("server/"):
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            else:
                continue
            if not any(n == "switchyard.server" or n.startswith("switchyard.server.") for n in names):
                continue
            assert relative == "cli.py", f"{relative} imports switchyard.server"
        if relative == "cli.py":
            for top in tree.body:
                for node in ast.walk(top):
                    if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                        "switchyard.server"
                    ):
                        assert isinstance(top, ast.FunctionDef) and top.name == "serve", (
                            "cli.py imports switchyard.server outside the serve command"
                        )
