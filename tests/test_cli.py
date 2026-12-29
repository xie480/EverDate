"""跨进程合成工作流与授权边界回归。"""

import json
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from io import StringIO

from everdate import oauth, google
from everdate.plan import plan
from private_env import isolate


class CliTests(TestCase):
    """通过独立进程验证用户和 Dots 可执行的命令。"""

    def setUp(self):
        """将测试文档复制到独立包外私有目录。"""
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        isolate(self, self.base)
        for f in (Path(__file__).parent / "fixtures").glob("*.json"):
            copyfile(f, self.base / f.name)

    def cli(self, *args, ok=True):
        """运行子进程，断言退出状态，解析 JSON。"""
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "everdate",
                "--db",
                self.base / "private.db",
                *args,
            ],
            capture_output=True,
            encoding="utf8",
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0 if ok else 1, proc.stderr + proc.stdout)
        return json.loads(proc.stdout)

    def test_workflow(self):
        """从新库走完建档、试查、准备、策划、交接和取消。"""
        p = self.base
        self.cli("save", p / "event.json")
        query = ("due", "--at", "2026-12-24T16:00:00Z")
        (row,) = self.cli(*query)
        key = (row["key"], row["date"])
        confirm = "--confirm"
        schedule = self.cli("plan", *key, p / "plan.json", confirm)
        self.assertEqual(schedule["primary"]["time"][0], "2027-01-01T15:00:00+08:00")
        self.assertEqual(schedule["alternative"]["cost"], 80)
        self.cli("prepare", *key, "ready", confirm)
        self.assertEqual(self.cli(*query), [])
        self.cli("import", p / "profile.json", "fixture", confirm)
        self.cli("export", "profiles", "demo-person", p / "out.json", confirm)
        self.assertEqual(
            self.cli("import", p / "out.json", "fixture", confirm), "unchanged"
        )
        self.cli("export", "profiles", "demo-person", p / "out.json", confirm, ok=False)
        self.cli("share", *key, "demo-person", "见面", p / "shared.json", confirm)
        self.assertEqual(
            self.cli("import", p / "shared.json", "fixture", confirm), "created"
        )
        doc = self.cli("show", "occasions", key[0], confirm)["doc"]
        self.assertEqual(doc["preparation_status"], "ready")
        self.assertNotIn("interests", doc)
        self.cli("cancel", "garden", "1", confirm)
        self.assertFalse(self.cli("list", "2027-01-01", "2027-12-31"))
        self.assertFalse(self.cli("claim", confirm))

    def test_limits(self):
        """缺资料时保留未知，时间不足或超预算时排除活动。"""
        row = dict(title="day", timezone="Asia/Shanghai", date="2027-01-01")
        data = json.loads((self.base / "plan.json").read_text(encoding="utf8"))
        self.assertEqual(plan(row, {})["location"], "未知")
        self.assertEqual(plan(row, data | dict(budget=10))["primary"], "未知")
        data["mine"][0][1] = "2027-01-01T15:30+08:00"
        self.assertEqual(plan(row, data)["primary"], "未知")

    @patch("everdate.oauth.request")
    @patch("everdate.oauth.HTTPServer")
    def test_auth(self, server, request):
        """模拟回环回调与换码，检查 PKCE 和授权文件内容。"""
        listener = server.return_value.__enter__.return_value
        listener.server_port = 8080

        def callback():
            """仅向模拟监听器提供合成授权码。"""
            listener.code = "demo"

        listener.handle_request.side_effect = callback
        src = self.base / "desktop.json"
        dest = self.base / "auth.json"
        src.write_text(
            json.dumps(dict(installed=dict(client_id="sample", client_secret="test"))),
            encoding="utf8",
        )
        request.return_value = dict(
            scope=google.SYNC, refresh_token="synthetic", access_token="temporary"
        )
        with patch("sys.stderr", new_callable=StringIO) as stream:
            oauth.authorize(src, dest, google.SYNC)
        params = parse_qs(urlsplit(stream.getvalue().strip()).query)
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertEqual(params["scope"], [google.SYNC])
        self.assertNotIn(b"synthetic", dest.read_bytes())
        self.assertNotIn(b"temporary", dest.read_bytes())
        record = google.read_auth(dest)
        self.assertNotIn("access_token", record)
        self.assertEqual(record["refresh_token"], "synthetic")
        self.assertIn(
            "code_verifier", parse_qs(request.call_args.args[0].data.decode())
        )
