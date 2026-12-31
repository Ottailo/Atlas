import http.server
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import atlas


class _HealthHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/v1/models":
            body = json.dumps({"object": "list", "data": [{"id": "qwen2.5-7b"}, {"id": "llama-3.2-3b"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/v1/chat/completions":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n')
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


class AtlasTests(unittest.TestCase):
    def test_sandbox_check_reports_python_and_git(self) -> None:
        code, payload = atlas.run_sandbox_check(strict=False)
        self.assertEqual(code, 0)
        self.assertTrue(payload["runtimes"]["python"]["available"])
        self.assertTrue(payload["runtimes"]["git"]["available"])

    def test_env_doctor_catches_unignored_env_and_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("A=1\n", encoding="utf-8")
            (root / ".env.example").write_text("A=1\nB=2\n", encoding="utf-8")
            code, payload = atlas.run_env_doctor(root)
            self.assertEqual(code, 1)
            self.assertEqual(payload["missing_from_env_vs_example"], ["B"])

            (root / ".gitignore").write_text(".env\n", encoding="utf-8")
            code_ok, payload_ok = atlas.run_env_doctor(root)
            self.assertEqual(code_ok, 0)
            self.assertTrue(payload_ok["env_ignored_in_gitignore"])

    def test_service_health_live_http_and_tcp(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            code, payload = atlas.run_service_health(
                urls=[f"http://127.0.0.1:{port}/health"],
                ports=[f"127.0.0.1:{port}"],
                timeout=2.0,
            )
            self.assertEqual(code, 0)
            self.assertTrue(all(c["healthy"] for c in payload["checks"]))
        finally:
            server.shutdown()
            server.server_close()

    def test_budget_check_and_manifest(self) -> None:
        code, payload = atlas.run_budget_check(Path("."), min_disk_gb=0.1, model_gb=0.5)
        self.assertEqual(code, 0)
        self.assertGreater(payload["disk_free_gb"], 0.1)
        self.assertEqual(payload["model_required_gb"], 0.6)

        manifest = json.loads((Path(__file__).resolve().parents[1] / "engine.manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["personal_use"])
        self.assertGreaterEqual(len(manifest["pinnedSources"]), 5)

    def test_compose_lint_docker_compose_and_systemd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_compose = root / "docker-compose.bad.yml"
            bad_compose.write_text(
                "services:\n"
                "  web:\n"
                "    image: nginx:latest\n"
                "    privileged: true\n",
                encoding="utf-8",
            )
            code_bad, payload_bad = atlas.run_compose_lint(bad_compose)
            self.assertEqual(code_bad, 1)
            rules_bad = {f["rule"] for f in payload_bad["findings"]}
            self.assertEqual(
                rules_bad,
                {
                    "compose-latest-tag",
                    "compose-missing-memory-limit",
                    "compose-missing-no-new-privileges",
                    "compose-root-user",
                    "compose-missing-healthcheck",
                    "compose-privileged",
                },
            )

            good_compose = root / "docker-compose.good.yml"
            good_compose.write_text(
                "services:\n"
                "  web:\n"
                "    image: nginx:1.27-alpine\n"
                "    user: '1000:1000'\n"
                "    mem_limit: 512m\n"
                "    security_opt:\n"
                "      - no-new-privileges:true\n"
                "    healthcheck:\n"
                "      test: ['CMD', 'curl', '-f', 'http://localhost']\n",
                encoding="utf-8",
            )
            code_good, payload_good = atlas.run_compose_lint(good_compose)
            self.assertEqual(code_good, 0)
            self.assertTrue(payload_good["passed"])

            bad_svc = root / "app.service"
            bad_svc.write_text("[Unit]\nDescription=Bad\n[Service]\nExecStart=/usr/bin/app\n", encoding="utf-8")
            code_svc, payload_svc = atlas.run_compose_lint(bad_svc)
            self.assertEqual(code_svc, 1)
            self.assertIn("systemd-root-user", {f["rule"] for f in payload_svc["findings"]})

            good_svc = root / "good.service"
            good_svc.write_text(
                "[Unit]\nDescription=Good\n[Service]\n"
                "User=appuser\nNoNewPrivileges=true\nMemoryMax=512M\nProtectSystem=strict\nPrivateTmp=true\n",
                encoding="utf-8",
            )
            self.assertEqual(atlas.main(["compose-lint", str(good_svc), "--json"]), 0)

    def test_llm_probe_live_and_offline_mocked(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            code, payload = atlas.run_llm_probe(f"http://127.0.0.1:{port}", timeout=2.0, probe_chat=True)
            self.assertEqual(code, 0)
            self.assertTrue(payload["healthy"])
            self.assertEqual(payload["models"], ["qwen2.5-7b", "llama-3.2-3b"])
            self.assertGreaterEqual(payload["ttft_ms"], 0.0)
        finally:
            server.shutdown()
            server.server_close()

        def failing_opener(req: object, timeout: float = 1.0) -> None:
            raise TimeoutError("timed out")

        code_fail, payload_fail = atlas.run_llm_probe("http://127.0.0.1:9999", timeout=0.1, opener=failing_opener)
        self.assertEqual(code_fail, 1)
        self.assertFalse(payload_fail["healthy"])

    def test_compose_non_localhost_port_and_dockerfile_and_gha_lint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            compose = root / "docker-compose.yml"
            compose.write_text(
                "services:\n"
                "  api:\n"
                "    image: python:3.13-slim\n"
                "    user: '1000:1000'\n"
                "    mem_limit: 256m\n"
                "    security_opt:\n"
                "      - no-new-privileges:true\n"
                "    healthcheck:\n"
                "      test: ['CMD', 'true']\n"
                "    volumes:\n"
                "      - '1000:1000'\n"
                "    ports:\n"
                "      - '0.0.0.0:8000:8000'\n",
                encoding="utf-8",
            )
            code_c, payload_c = atlas.run_compose_lint(compose)
            self.assertEqual(code_c, 1)
            port_findings = [f for f in payload_c["findings"] if f["rule"] == "compose-non-localhost-port"]
            self.assertEqual(len(port_findings), 1)
            self.assertIn("0.0.0.0:8000:8000", port_findings[0]["message"])

            bad_df = root / "Dockerfile"
            bad_df.write_text(
                "FROM python:latest\n"
                "ENV OPENAI_API_KEY=sk-123\n"
                "RUN apt-get update && apt-get install -y curl\n",
                encoding="utf-8",
            )
            code_df, payload_df = atlas.run_dockerfile_lint(bad_df)
            self.assertEqual(code_df, 1)
            df_rules = {f["rule"] for f in payload_df["findings"]}
            self.assertTrue({"dockerfile-latest-tag", "dockerfile-secret-in-env", "dockerfile-root-user"}.issubset(df_rules))

            wf = root / "ci.yml"
            wf.write_text(
                "on: [pull_request]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
                "      - uses: actions/checkout@main\n"
                "      - run: echo ${{ github.event.pull_request.title }}\n",
                encoding="utf-8",
            )
            code_gha, payload_gha = atlas.run_gha_lint(wf)
            self.assertEqual(code_gha, 1)
            gha_rules = {f["rule"] for f in payload_gha["findings"]}
            self.assertEqual(
                gha_rules,
                {"gha-missing-permissions", "gha-missing-timeout", "gha-unpinned-action", "gha-script-injection"},
            )

    def test_studio_installer_check_json(self) -> None:
        install_py = Path(__file__).resolve().parents[1] / "setup" / "install.py"
        proc = subprocess.run([sys.executable, str(install_py), "--check", "--json"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["studio"], "Atlas")
        self.assertIn("core", payload["profiles"])


if __name__ == "__main__":
    unittest.main()
