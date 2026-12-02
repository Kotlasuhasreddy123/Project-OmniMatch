"""Configure a synthetic-data local Docker installation without overwriting existing settings."""
from __future__ import annotations
import argparse
import json
import secrets
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def configured_workos_ids(content: str) -> bool:
    """Check the documented ID shapes, without claiming provider validation."""
    values = {}
    for line in content.splitlines():
        match = re.match(r'^\s*(WORKOS_CLIENT_ID|WORKOS_ORGANIZATION_ID)\s*=\s*(.*?)\s*$', line)
        if match:
            value = match.group(2).split('#', 1)[0].strip().strip('"\'')
            values[match.group(1)] = value
    return bool(re.fullmatch(r'client_[A-Za-z0-9]+', values.get('WORKOS_CLIENT_ID', ''))
                and re.fullmatch(r'org_[A-Za-z0-9]+', values.get('WORKOS_ORGANIZATION_ID', '')))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", action="store_true", help="Build and start the local Docker services")
    parser.add_argument("--verify", action="store_true", help="Check the already-running frontend and backend")
    parser.add_argument("--advanced", action="store_true", help="Enable and download optional pinned local transformers")
    parser.add_argument("--allow-unconfigured-access", action="store_true", help="Start for public preview without working account access")
    parser.add_argument("--project-name", help="Existing Compose project name when upgrading, to preserve its volumes")
    parser.add_argument("--frontend", default="http://localhost:3000", help="Frontend address for --verify (default: http://localhost:3000)")
    args = parser.parse_args()
    if args.verify:
        try:
            with urllib.request.urlopen("http://localhost:8000/api/v1/health", timeout=15) as response:
                health = json.load(response)
            with urllib.request.urlopen(args.frontend.rstrip("/") + "/preview/", timeout=15) as response:
                frontend_ok = response.status == 200
            with urllib.request.urlopen("http://localhost:8000/api/v1/auth/config", timeout=15) as response:
                auth = json.load(response)
            report = {"backend": health, "frontend_available": frontend_ok,
                      "passwordless_configured": auth.get("configured", False),
                      "frontend_auth_configuration_verified": False,
                      "live_email_sign_in_verified": False, "medical_accuracy_98_validated": False}
            print(json.dumps(report, indent=2))
            print("The backend configuration check does not verify the frontend's built-in sign-in IDs. Rebuild after changing IDs and complete a real email-code sign-in.")
            if not auth.get("configured"):
                print("Services can run, but sign-in needs your WorkOS client and organization IDs. See docs/PASSWORDLESS_ACCESS.md.")
            return int(not (frontend_ok and health.get("qdrant_connected") and health.get("whisper_loaded") and auth.get("configured")))
        except Exception as exc:
            print(f"Verification could not complete: {exc}. Check docker compose ps and docker compose logs --tail=100 backend.")
            return 1
    if args.start:
        required_gib = 25 if args.advanced else 20
        free_bytes = shutil.disk_usage(ROOT).free
        if free_bytes < required_gib * 1024**3:
            print(f"Build stopped before starting Docker: {free_bytes / 1024**3:.1f} GiB free on the project drive. Free at least {required_gib} GiB, preserving project files and Docker volumes, then retry.")
            return 1
    if not shutil.which("docker"):
        print("Install Docker Desktop (Windows/macOS) or Docker Engine with Compose (Linux), then run this command again.")
        return 1
    if subprocess.run(["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        print("Docker is not ready. Start Docker Desktop/Engine, wait until ready, then rerun.")
        return 1
    if subprocess.run(["docker", "compose", "version"], capture_output=True).returncode:
        print("Docker Compose v2 is required.")
        return 1
    target = ROOT / "backend/.env"
    if not target.exists():
        content = (ROOT / "backend/.env.example").read_text(encoding="utf-8")
        content = content.replace("change-me-to-a-random-256-bit-secret", secrets.token_hex(32))
        content = content.replace("change-me-to-another-random-256-bit-secret", secrets.token_hex(32))
        # Exclusive creation protects a concurrently created configuration.
        with target.open("x", encoding="utf-8") as handle:
            handle.write(content)
        print("Created backend/.env with two independent random secrets.")
    else:
        print("Using existing backend/.env.")
    content = target.read_text(encoding="utf-8")
    if "change-me-to-" in content:
        print("The existing backend/.env still contains placeholder secrets. Set APP_SECRET_KEY and JWT_SECRET_KEY to separate random values before starting.")
        return 1
    if args.start and not configured_workos_ids(content):
        if not args.allow_unconfigured_access:
            print("Build not started: add your WorkOS client and organization IDs to backend/.env first. See docs/PASSWORDLESS_ACCESS.md. To start only the public preview, use --start --allow-unconfigured-access; account access will remain unavailable.")
            return 1
        print("Starting the public preview without configured account access. Sign-in will remain unavailable until WorkOS IDs are configured and the frontend is rebuilt.")
    if args.advanced:
        content = target.read_text(encoding="utf-8")
        content = re.sub(r"(?m)^ADVANCED_NLP_ENABLED=.*$", "ADVANCED_NLP_ENABLED=true", content) if re.search(r"(?m)^ADVANCED_NLP_ENABLED=", content) else content.rstrip()+"\nADVANCED_NLP_ENABLED=true\n"
        target.write_text(content, encoding="utf-8")
    # One configuration source supplies BOTH backend settings and frontend build args.
    compose = ["docker", "compose", "--env-file", str(target)]
    if args.project_name:
        compose += ["-p", args.project_name]
    result = subprocess.run(compose+["config", "--quiet"], cwd=ROOT)
    if result.returncode:
        return result.returncode
    if args.start:
        result = subprocess.run(compose+["build"], cwd=ROOT)
        if result.returncode:
            return result.returncode
        if args.advanced:
            result = subprocess.run(compose+["run", "--rm", "--no-deps", "backend", "python", "prepare_advanced_models.py"], cwd=ROOT)
            if result.returncode:
                return result.returncode
        result = subprocess.run(compose+["up", "-d"], cwd=ROOT)
        if result.returncode:
            return result.returncode
        print("Open http://localhost:3000. Allow time for first model downloads, then run this script with --verify.")
    else:
        print("Configuration checked. Run with --start to build and launch the app.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
