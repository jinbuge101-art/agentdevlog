"""brick_devlog_handover v2.3.0 Pro 层回归（unittest，标准库零依赖）。

覆盖：license 签发/校验/篡改/到期、PRO_REQUIRED 门禁、radar-scan 三维冲突、
analytics 指标、watch --once 落盘。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import devlog_pro as P  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
KEY_VALID = (FIX / "license_valid.txt").read_text(encoding="utf-8").strip()
KEY_EXPIRED = (FIX / "license_expired.txt").read_text(encoding="utf-8").strip()

CLI = [sys.executable, "-X", "utf8", str(HERE / "brick_devlog_handover.py")]


def run_cli(*args, env_extra=None):
    env = dict(os.environ)
    env.pop("DEVLOG_LICENSE", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(CLI + list(args), capture_output=True, text=True,
                          encoding="utf-8", env=env)


class ProLicense(unittest.TestCase):
    def test_valid_key_parses(self):
        data = P.parse_license(KEY_VALID)
        self.assertEqual(data["n"], "fixture-valid")
        self.assertEqual(data["t"], "pro")

    def test_tampered_key_rejected(self):
        bad = KEY_VALID[:-4] + ("AAAA" if KEY_VALID[-4:] != "AAAA" else "BBBB")
        with self.assertRaises(P.ProError):
            P.parse_license(bad)

    def test_payload_swap_rejected(self):
        # 换掉 payload、保留原签名 → 签名必须失败（RSA-FDH 防伪造）
        head, body, sig = KEY_VALID.split(".")
        import base64
        forged = base64.urlsafe_b64encode(b'{"e":"never","n":"x","t":"pro"}').decode().rstrip("=")
        with self.assertRaises(P.ProError):
            P.parse_license(head + "." + forged + "." + sig)

    def test_expired_rejected(self):
        with self.assertRaises(P.ProError):
            P.parse_license(KEY_EXPIRED)

    def test_garbage_rejected(self):
        with self.assertRaises(P.ProError):
            P.parse_license("not-a-license")

    def test_no_self_issue_api(self):
        # 非对称方案的验收点：产品模块内不得存在签发能力（私钥不随产品分发）
        self.assertFalse(hasattr(P, "issue_license"))
        import inspect
        src = inspect.getsource(P)
        for needle in ("_ISSUE_SECRET", "ADL1", "hmac.new"):
            self.assertNotIn(needle, src)


class ProGate(unittest.TestCase):
    def test_requires_license(self):
        r = run_cli("pro", "analytics", "--dir", HERE)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("PRO_REQUIRED", r.stdout)

    def test_free_commands_unaffected(self):
        r = run_cli("version")
        self.assertEqual(r.returncode, 0)
        self.assertIn("v2.3", r.stdout)


class ProFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = KEY_VALID
        cls.tmp = tempfile.mkdtemp(prefix="protest_")
        cls.proj = Path(cls.tmp) / "p"
        (cls.proj / "src").mkdir(parents=True)
        (cls.proj / "src" / "auth.py").write_text("x=1\n", encoding="utf-8")
        # git repo with dirty file
        for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                    ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"]):
            subprocess.run(cmd, cwd=str(cls.proj), capture_output=True)
        (cls.proj / "src" / "auth.py").write_text("x=1\ny=2\n", encoding="utf-8")
        run_cli("init", "--dir", str(cls.proj))
        run_cli("claim", "--dir", str(cls.proj), "--agent", "agentA",
                "--files", "src/auth.py", "--ttl", "60")
        run_cli("claim", "--dir", str(cls.proj), "--agent", "agentB",
                "--files", "src", "--ttl", "60", "--force")
        with (cls.proj / "DEVLOG.md").open("a", encoding="utf-8") as f:
            f.write("- [2026-12-20 10:00] [agentA] did x | src/auth.py | n | #9001 | state:GO | next:d | evidence:src/auth.py | h:auto\n")
            f.write("- [2026-12-20 11:00] [agentB] doing y | src | n | #9002 | state:WIP | next:w | evidence: | h:auto\n")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def env(self):
        return {"DEVLOG_LICENSE": self.key}

    def test_radar_scan_detects_collision(self):
        r = run_cli("pro", "radar-scan", "--dir", str(self.proj), "--json", env_extra=self.env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        kinds = {f["kind"] for f in data["findings"]}
        self.assertIn("agent_collision", kinds)
        self.assertIn("claim_dirty_overlap", kinds)
        self.assertIn(data["risk_level"], ("critical", "high"))

    def test_analytics_metrics(self):
        r = run_cli("pro", "analytics", "--dir", str(self.proj), "--json", env_extra=self.env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["entries"], 2)
        self.assertEqual(data["states"].get("GO"), 1)
        self.assertIn("est_saved_min", data)

    def test_watch_once_writes_digest(self):
        out = Path(self.tmp) / "digests"
        r = run_cli("pro", "watch", "--dir", str(self.proj), "--once", "--out", str(out),
                    env_extra=self.env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        files = list(out.glob("watch-*.md"))
        self.assertEqual(len(files), 1)
        self.assertIn("watch", files[0].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
