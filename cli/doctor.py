"""Check Tradex prerequisites without starting an analysis or printing secrets."""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass
from importlib import metadata
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
PROBE_TIMEOUT = 5
BSE_PACKAGES = {"nse-bse-mcp": "0.1.5", "nse-bse-api": "0.1.3"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


def _requirements() -> tuple[list[str], dict[str, list[str]]]:
    import tomllib

    manifest = ROOT / "pyproject.toml"
    if manifest.is_file():
        project = tomllib.loads(manifest.read_text(encoding="utf-8"))["project"]
        return project["dependencies"], project.get("optional-dependencies", {})
    installed = metadata.requires("tradingagents") or []
    names = ("dev", "indian-market", "bedrock")
    return (
        [req for req in installed if not re.search(r"\bextra\b", req.partition(";")[2])],
        {
            name: [
                req.partition(";")[0]
                for req in installed
                if re.search(rf"""extra\s*==\s*['"]{name}['"]""", req.partition(";")[2])
            ]
            for name in names
        },
    )


def _dependency_check(name: str, entries: list[str], install: str) -> Check:
    try:
        from packaging.requirements import Requirement
    except ImportError:
        return Check(name, "FAIL", "Python packaging tools are missing. Run " + install)

    problems = []
    for entry in entries:
        requirement = Requirement(entry)
        if requirement.marker and not requirement.marker.evaluate():
            continue
        try:
            version = metadata.version(requirement.name)
        except metadata.PackageNotFoundError:
            problems.append(f"{requirement.name} missing")
        else:
            if version not in requirement.specifier:
                problems.append(f"{requirement.name} {version} requires {requirement.specifier}")
    if problems:
        return Check(name, "FAIL", ", ".join(problems) + ". Run " + install)
    return Check(name, "PASS", "Installed versions satisfy the declared requirements.")


def _git_secrets() -> Check:
    if not shutil.which("git") or not (ROOT / ".git").exists():
        return Check("Local secret files", "SKIP", "Git checkout or Git executable unavailable.")
    try:
        tracked = (
            subprocess.run(
                ["git", "ls-files", "-z", "--", ".env", ".env.*"],
                cwd=ROOT,
                capture_output=True,
                check=True,
                timeout=PROBE_TIMEOUT,
            )
            .stdout.decode()
            .split("\0")
        )
        ignored = (
            subprocess.run(
                [
                    "git",
                    "check-ignore",
                    "--no-index",
                    "-z",
                    "--stdin",
                ],
                cwd=ROOT,
                input=b".env\0.env.enterprise\0.env.local\0",
                capture_output=True,
                timeout=PROBE_TIMEOUT,
            )
            .stdout.decode()
            .split("\0")
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return Check("Local secret files", "WARN", "Could not verify Git ignore rules.")
    if any(path and not path.endswith(".example") for path in tracked) or not {
        ".env",
        ".env.enterprise",
        ".env.local",
    }.issubset(ignored):
        return Check(
            "Local secret files", "FAIL", "Check tracking and ignore rules for private .env files."
        )
    return Check("Local secret files", "PASS", "Private .env files are ignored and untracked.")


def _storage_check(config: dict) -> Check:
    blocked = []
    for name in ("results_dir", "data_cache_dir", "memory_log_path"):
        target = Path(config[name]).expanduser()
        directory = target.parent if name == "memory_log_path" else target
        while not directory.exists() and directory != directory.parent:
            directory = directory.parent
        file_blocked = (
            name == "memory_log_path"
            and target.exists()
            and (not target.is_file() or not os.access(target, os.W_OK))
        )
        if not directory.is_dir() or not os.access(directory, os.W_OK) or file_blocked:
            blocked.append(name)
    return Check(
        "Results, cache and memory directories",
        "FAIL" if blocked else "PASS",
        "Check access to " + ", ".join(blocked)
        if blocked
        else "Parent directories pass the write-permission check.",
    )


def _dashboard_port(port: int) -> Check:
    try:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", port))
    except OSError:
        try:
            status = _get_json(f"http://127.0.0.1:{port}/api/status", local=True)
            if {"status", "agent_statuses", "ticker"}.issubset(status):
                return Check(
                    "Dashboard port", "PASS", f"Tradex dashboard is responding on port {port}."
                )
        except Exception:
            pass
        return Check(
            "Dashboard port",
            "WARN",
            f"Port {port} could not be bound. A running dashboard may already own it.",
        )
    return Check("Dashboard port", "PASS", f"Loopback port {port} is available.")


def _http_url(value: str | None):
    try:
        parts = urlsplit(value or "")
        _ = parts.port
    except ValueError:
        return None
    if (
        parts.scheme in {"http", "https"}
        and parts.hostname
        and not parts.username
        and not parts.password
    ):
        return parts
    return None


def _get_json(url: str, *, local: bool, headers: dict | None = None, params: dict | None = None):
    import requests

    with requests.Session() as session:
        session.trust_env = not local
        result = session.get(
            url, headers=headers, params=params, timeout=PROBE_TIMEOUT, allow_redirects=False
        )
        if result.status_code != 200:
            raise ValueError("Health endpoint did not return HTTP 200")
        return result.json()


def _llm_checks(config: dict, online: bool) -> list[Check]:
    from tradingagents.llm_clients.api_key_env import PROVIDER_API_KEY_ENV
    from tradingagents.llm_clients.factory import build_llm_kwargs, tier_provider
    from tradingagents.llm_clients.openai_client import OPENAI_COMPATIBLE_PROVIDERS

    checks = []
    for tier in ("quick", "deep"):
        name = f"{tier.capitalize()} model"
        provider = tier_provider(config, tier)
        model = config.get(f"{tier}_think_llm")
        if provider not in PROVIDER_API_KEY_ENV or not isinstance(model, str) or not model.strip():
            checks.append(
                Check(name, "FAIL", "Set a supported provider and a model for this tier.")
            )
            continue
        try:
            build_llm_kwargs({**config, "llm_provider": provider})
        except (ValueError, TypeError, OverflowError):
            checks.append(
                Check(
                    name,
                    "FAIL",
                    "Check model settings such as temperature, token limits, and retries.",
                )
            )
            continue

        key = PROVIDER_API_KEY_ENV[provider]
        spec = OPENAI_COMPATIBLE_PROVIDERS.get(provider)
        if key and not (spec and spec.key_optional) and not (os.getenv(key) or "").strip():
            checks.append(Check(name, "FAIL", f"{provider} requires {key}."))
            continue
        if provider == "azure":
            missing = [
                key for key in ("AZURE_OPENAI_ENDPOINT", "OPENAI_API_VERSION") if not os.getenv(key)
            ]
            if missing:
                checks.append(
                    Check(name, "FAIL", "Set " + " and ".join(missing) + " for Azure OpenAI.")
                )
                continue
        if provider == "bedrock":
            has_credentials = (
                os.getenv("AWS_BEARER_TOKEN_BEDROCK")
                or (os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"))
                or os.getenv("AWS_PROFILE")
                or Path(os.getenv("AWS_SHARED_CREDENTIALS_FILE") or "~/.aws/credentials")
                .expanduser()
                .is_file()
            )
            checks.append(
                Check(
                    name,
                    "PASS" if has_credentials else "WARN",
                    "Bedrock credentials or profile configured. IAM access is unverified."
                    if has_credentials
                    else "No local AWS credentials found. Verify role or credential chain access.",
                )
            )
            continue

        if provider not in {"ollama", "colab", "openai_compatible"}:
            checks.append(
                Check(
                    name, "PASS", f"{provider} configuration is present. No inference request sent."
                )
            )
            continue
        endpoint = config.get(f"{tier}_think_backend_url")
        if provider == config["llm_provider"].lower():
            endpoint = endpoint or config.get("backend_url")
        if spec:
            endpoint = (
                endpoint
                or (os.getenv(spec.base_url_env) if spec.base_url_env else None)
                or spec.base_url
            )
        parts = _http_url(endpoint)
        if not parts:
            checks.append(
                Check(name, "FAIL", f"Configure a valid HTTP(S) model URL for {provider}.")
            )
            continue
        local = parts.hostname in LOOPBACK_HOSTS
        if not local and not online:
            checks.append(
                Check(
                    name,
                    "SKIP",
                    f"{provider} has a remote endpoint. Run with --online to check it.",
                )
            )
            continue
        path = parts.path.rstrip("/")
        if provider in {"ollama", "colab"} and not path:
            path = "/v1"
        models_url = urlunsplit(parts._replace(path=path + "/models", query="", fragment=""))
        try:
            headers = (
                {"Authorization": f"Bearer {os.environ[key]}"} if key and os.getenv(key) else None
            )
            models = _get_json(models_url, local=local, headers=headers)["data"]
            model_ids = {item["id"] for item in models}
            exists = model in model_ids or (":" not in model and f"{model}:latest" in model_ids)
        except Exception:
            checks.append(
                Check(
                    name,
                    "FAIL",
                    f"{provider} model listing failed. Check server, URL and authentication.",
                )
            )
        else:
            checks.append(
                Check(
                    name,
                    "PASS" if exists else "FAIL",
                    f"{provider} lists the configured model."
                    if exists
                    else f"{provider} did not list the configured model.",
                )
            )
    return checks


async def _list_mcp_tools(endpoint: str) -> set[str]:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with asyncio.timeout(PROBE_TIMEOUT):
        async with (
            streamablehttp_client(endpoint) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            return {tool.name for tool in (await session.list_tools()).tools}


def _market_checks(online: bool, extras: dict[str, list[str]]) -> list[Check]:
    from tradingagents.dataflows.exchange_config import (
        BSE_MCP_CODE_TOOL,
        BSE_MCP_QUOTE_TOOL,
        NSE_HISTORY_TOOL,
        NSE_QUOTE_TOOL,
        exchange_config,
    )

    config = exchange_config()
    checks = []
    endpoints = []
    if config.nse_enabled:
        endpoints.extend(
            [
                ("NSE MCP history", config.nse_history_url, {NSE_HISTORY_TOOL}),
                ("NSE MCP quotes", config.nse_quote_url, {NSE_QUOTE_TOOL}),
            ]
        )
    else:
        checks.append(
            Check("NSE MCP", "SKIP", "Disabled. Yahoo Finance remains available as a fallback.")
        )
    if config.bse_mcp_quote_url:
        endpoints.append(
            ("BSE MCP quotes", config.bse_mcp_quote_url, {BSE_MCP_CODE_TOOL, BSE_MCP_QUOTE_TOOL})
        )
        parts = _http_url(config.bse_mcp_quote_url)
        if parts and parts.hostname in LOOPBACK_HOSTS:
            checks.append(_bse_runtime())
    elif not config.bse_url:
        checks.append(
            Check("BSE primary quote source", "SKIP", "Disabled. BSE uses the existing Yahoo path.")
        )

    if endpoints:
        deps = _dependency_check(
            "Indian market Python extra",
            extras.get("indian-market", []),
            'python -m pip install -e ".[indian-market]"',
        )
        if deps.status == "FAIL":
            deps = Check(deps.name, "WARN", deps.detail)
        checks.append(deps)
        for name, endpoint, expected in endpoints:
            parts = _http_url(endpoint)
            if not parts:
                checks.append(
                    Check(name, "WARN", "The enabled source needs a valid HTTP(S) MCP URL.")
                )
            elif parts.hostname not in LOOPBACK_HOSTS and not online:
                checks.append(
                    Check(
                        name, "SKIP", "Configured. Use --online to verify the remote tool catalog."
                    )
                )
            elif deps.status != "PASS":
                checks.append(
                    Check(name, "SKIP", "Install the Indian market extra to probe this service.")
                )
            else:
                try:
                    found = asyncio.run(_list_mcp_tools(endpoint))
                except Exception:
                    checks.append(
                        Check(
                            name,
                            "WARN",
                            "MCP connection failed. Check service and transport settings.",
                        )
                    )
                else:
                    missing = expected - found
                    checks.append(
                        Check(
                            name,
                            "WARN" if missing else "PASS",
                            "Missing tools: " + ", ".join(sorted(missing))
                            if missing
                            else "Required MCP tools are available. Price freshness is checked during analysis.",
                        )
                    )

    if config.bse_url:
        parts = _http_url(config.bse_url)
        if not parts:
            checks.append(
                Check("Licensed BSE gateway", "WARN", "Configure a valid HTTP(S) gateway URL.")
            )
        else:
            local = parts.hostname in LOOPBACK_HOSTS
            if online or local:
                headers = (
                    {"Authorization": f"Bearer {config.bse_token}"} if config.bse_token else None
                )
                try:
                    quote = _get_json(
                        config.bse_url + "/quote",
                        local=local,
                        headers=headers,
                        params={"symbol": "500325"},
                    )
                    if quote.get("exchange") != "BSE" or not quote.get("observed_at"):
                        raise ValueError("Unusable quote response")
                except Exception:
                    checks.append(
                        Check(
                            "Licensed BSE gateway",
                            "WARN",
                            "Quote check failed. Check the URL, credentials and feed contract.",
                        )
                    )
                else:
                    checks.append(
                        Check("Licensed BSE gateway", "PASS", "Returned a timestamped BSE quote.")
                    )
            else:
                checks.append(
                    Check(
                        "Licensed BSE gateway",
                        "SKIP",
                        "Configured. Use --online to probe the quote route.",
                    )
                )
    return checks


def _optional_data_checks(online: bool) -> list[Check]:
    checks = []
    for name, key in (
        ("FRED macro data", "FRED_API_KEY"),
        ("Alpha Vantage", "ALPHA_VANTAGE_API_KEY"),
        ("TypeSafe social screening", "TYPESAFE_API_KEY"),
        ("SEC EDGAR", "SEC_EDGAR_USER_AGENT"),
    ):
        present = bool((os.getenv(key) or "").strip())
        checks.append(
            Check(
                name,
                "PASS" if present else "SKIP",
                f"{key} is configured." if present else f"{key} is unset. Optional.",
            )
        )
    if online:
        try:
            from tradingagents.dataflows.vendors.yahoo.common import history_probe

            if not history_probe("RELIANCE.NS", PROBE_TIMEOUT):
                raise ValueError("Empty history")
        except Exception:
            checks.append(
                Check("Yahoo Finance", "WARN", "The read-only history probe returned no data.")
            )
        else:
            checks.append(
                Check("Yahoo Finance", "PASS", "The read-only history probe returned data.")
            )
    else:
        checks.append(
            Check("Yahoo Finance", "SKIP", "Use --online to probe the fallback data source.")
        )
    return checks


def _bse_runtime() -> Check:
    try:
        node = subprocess.run(
            ["node", "--version"],
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT,
            check=True,
        ).stdout.strip()
        if int(node.removeprefix("v").split(".")[0]) < 22:
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        return Check(
            "Local BSE wrapper",
            "WARN",
            "Use Node.js 22 or later for the pinned local launcher and its dependencies.",
        )
    for package, expected in BSE_PACKAGES.items():
        try:
            manifest = ROOT / ".tradex" / "bse-mcp" / "node_modules" / package / "package.json"
            if json.loads(manifest.read_text(encoding="utf-8"))["version"] != expected:
                raise ValueError
        except (OSError, ValueError, KeyError):
            return Check(
                "Local BSE wrapper",
                "WARN",
                f"The launcher expects {package}@{expected}. See README setup.",
            )
    return Check(
        "Local BSE wrapper", "PASS", "Node.js and the pinned BSE MCP packages are installed."
    )


def run_checks(args: argparse.Namespace) -> list[Check]:
    if sys.version_info < (3, 11):  # noqa: UP036 - the doctor diagnoses unsupported interpreters.
        return [Check("Python", "FAIL", "Use Python 3.11 or later.")]
    checks = [Check("Python", "PASS", sys.version.split()[0]), _git_secrets()]
    try:
        base, extras = _requirements()
    except (OSError, ValueError, KeyError, metadata.PackageNotFoundError):
        return checks + [
            Check("Dependencies", "FAIL", "Run from this checkout or install the project package.")
        ]
    install = "python -m pip install -e ."
    core = _dependency_check("Core Python dependencies", base, install)
    checks.append(core)
    if args.dev:
        checks.append(
            _dependency_check(
                "Development Python dependencies",
                extras.get("dev", []),
                'python -m pip install -e ".[dev]"',
            )
        )
    if core.status == "FAIL":
        return checks
    try:
        importlib.import_module("cli.main")
        importlib.import_module("cli.web_app")
        from cli.config import dashboard_llm_config

        config = dashboard_llm_config(args.host)
    except Exception as exc:
        return checks + [
            Check(
                "CLI and dashboard imports",
                "FAIL",
                f"Configuration or import failed ({type(exc).__name__}). Check .env and package installation.",
            )
        ]
    checks.append(Check("CLI and dashboard imports", "PASS", "Both entry points imported."))
    checks.extend([_storage_check(config), _dashboard_port(args.port)])
    if any(
        (config.get(f"{tier}_think_provider") or config["llm_provider"]).lower() == "bedrock"
        for tier in ("quick", "deep")
    ):
        checks.append(
            _dependency_check(
                "AWS Bedrock extra",
                extras.get("bedrock", []),
                'python -m pip install -e ".[bedrock]"',
            )
        )
    checks.extend(_llm_checks(config, args.online))
    checks.extend(_market_checks(args.online, extras))
    checks.extend(_optional_data_checks(args.online))
    return checks


def _port_number(value: str) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--host",
        choices=("configured", "local", "colab"),
        default="configured",
        help="Check the configured CLI provider or a dashboard host selection.",
    )
    parser.add_argument("--port", type=_port_number, default=8080)
    parser.add_argument(
        "--online", action="store_true", help="Also probe configured remote services."
    )
    parser.add_argument("--dev", action="store_true", help="Require the development dependencies.")
    parser.add_argument(
        "--strict", action="store_true", help="Return a failure exit code for warnings."
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable results.")
    args = parser.parse_args(argv)
    checks = run_checks(args)
    if args.json:
        print(json.dumps([asdict(check) for check in checks], indent=2))
    else:
        for check in checks:
            print(f"[{check.status}] {check.name} - {check.detail}")
    return int(
        any(check.status == "FAIL" or (args.strict and check.status == "WARN") for check in checks)
    )


if __name__ == "__main__":
    raise SystemExit(main())
