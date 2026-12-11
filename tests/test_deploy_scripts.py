"""Safety tests for shell delivery scripts using disposable repos and command stubs."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")


class DeployScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        if os.name == "nt":
            self.skipTest("run shell-script integration tests in Linux or WSL")
        if not BASH:
            self.skipTest("Bash is required for shell script tests")
        self.temp = tempfile.TemporaryDirectory(prefix="deploy-script-tests-")
        base = Path(self.temp.name)
        self.repo = base / "repo"
        self.fakebin = base / "bin"
        self.repo.mkdir()
        self.fakebin.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / "deploy").mkdir()
        (self.repo / "frontend").mkdir()
        (self.repo / "deploy/nginx").mkdir()
        (self.repo / "docker-compose.prod.yml").write_text("services: {}\n")
        (self.repo / ".env").write_text("NOT_A_REAL_SECRET=x\n")
        (self.repo / "frontend/.env.production").write_text("VITE_API_BASE_URL=/api\n")
        (self.repo / "deploy/nginx/agentic-public.conf").write_text("server {}\n")
        commands = {
            "docker": '#!/bin/sh\n[ "$1 $2" = "compose version" ] && exit 0\nexit 0\n',
            "curl": "#!/bin/sh\nexit 0\n",
            "jq": "#!/bin/sh\nexit 0\n",
            "df": "#!/bin/sh\necho 'Filesystem 1024-blocks Used Available Capacity Mounted on'; echo '/dev/mock 99999999 1 99999998 1% /'\n",
            "flock": "#!/bin/sh\nexit \"${FLOCK_EXIT:-0}\"\n",
            "sha256sum": "#!/bin/sh\nexit 0\n",
            "npm": "#!/bin/sh\nexit 0\n",
            "node": "#!/bin/sh\nexit 0\n",
            "pg_restore": "#!/bin/sh\nexit \"${RESTORE_EXIT:-0}\"\n",
        }
        for name, body in commands.items():
            path = self.fakebin / name
            path.write_text(body)
            path.chmod(0o755)

    def tearDown(self) -> None:
        if hasattr(self, "temp"):
            self.temp.cleanup()

    def run_script(self, script: str, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update({"PATH": f"{self.fakebin}{os.pathsep}{env['PATH']}", "BACKUP_ROOT": str(self.repo / "outside"), "BACKUP_DIR": str(self.repo / "outside/db"), "FRONTEND_ROOT": str(self.repo / "frontend-live"), **extra})
        return subprocess.run([BASH or "bash", str(ROOT / "deploy" / script), *args], cwd=self.repo, env=env, text=True, capture_output=True)

    def test_preflight_passes_without_touching_application(self) -> None:
        result = self.run_script("deploy.sh", "--preflight")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Preflight passed", result.stdout)
        self.assertFalse((self.repo / "frontend-live").exists())

    def test_preflight_rejects_tracked_edits(self) -> None:
        tracked = self.repo / "docker-compose.prod.yml"
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture"], check=True)
        tracked.write_text("services: {changed: {}}\n")
        result = self.run_script("deploy.sh", "--preflight")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("tracked changes exist", result.stderr)

    def test_backup_removes_archive_when_validation_fails(self) -> None:
        (self.repo / "deploy/backup.sh").write_text(
            (ROOT / "deploy/backup.sh").read_text()
        )
        (self.fakebin / "docker").write_text(
            '#!/bin/sh\n'
            'case "$*" in\n'
            '  *pg_restore*) exit "${RESTORE_EXIT:-0}" ;;\n'
            '  *pg_dump*) printf "mock archive" ;;\n'
            'esac\n'
            'exit 0\n'
        )
        result = self.run_script(
            "backup.sh", "--once", RESTORE_EXIT="1"
        )
        self.assertNotEqual(result.returncode, 0)
        backup_dir = self.repo / "outside/db"
        self.assertEqual(
            list(backup_dir.glob("database-*.dump")), []
        )
        self.assertEqual(
            list(backup_dir.glob("*.partial")), []
        )

    def test_backup_keeps_valid_archive(self) -> None:
        (self.repo / "deploy/backup.sh").write_text(
            (ROOT / "deploy/backup.sh").read_text()
        )
        (self.fakebin / "docker").write_text(
            '#!/bin/sh\n'
            'case "$*" in\n'
            '  *pg_restore*) exit "${RESTORE_EXIT:-0}" ;;\n'
            '  *pg_dump*) printf "mock archive" ;;\n'
            'esac\n'
            'exit 0\n'
        )
        result = self.run_script("backup.sh", "--once")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            len(
                list(
                    (self.repo / "outside/db").glob(
                        "database-*.dump"
                    )
                )
            ),
            1,
        )