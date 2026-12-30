"""Connector tests: a fake IBKR gateway and a fake Members server on this machine."""
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from profitell_connect import gateway, members, setup_gateway, snapshot  # noqa: E402


class Fake(BaseHTTPRequestHandler):
    routes = {}
    seen = []

    def log_message(self, *args):
        pass

    def _serve(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        type(self).seen.append((self.command, self.path, dict(self.headers), body))
        status, data = type(self).routes.get((self.command, self.path), (404, {"error": "no route"}))
        out = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_DELETE = _serve


def start(routes):
    handler = type("H", (Fake,), {"routes": routes, "seen": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, handler, "http://127.0.0.1:%d" % server.server_address[1]


def stop(server):
    server.shutdown()
    server.server_close()


def money(v):
    return {"amount": v, "currency": "CAD"}


GATEWAY_ROUTES = {
    ("GET", "/v1/api/portfolio/accounts"): (200, [{"accountId": "DU1234567"}]),
    ("GET", "/v1/api/portfolio/DU1234567/summary"): (200, {
        "netliquidation": money(10500.239), "totalcashvalue": money(500),
        "grosspositionvalue": money(10000), "buyingpower": money(20000)}),
    ("GET", "/v1/api/portfolio/DU1234567/positions/0"): (200, [
        {"conid": 1, "contractDesc": "AAPL", "position": 10, "avgCost": 180.0, "mktPrice": 200.0,
         "mktValue": 2000.0, "unrealizedPnl": 200.0, "currency": "USD", "assetClass": "STK"},
        {"conid": 2, "contractDesc": "GONE", "position": 0}]),
    ("GET", "/v1/api/portfolio/DU1234567/positions/1"): (200, [
        {"conid": 3, "contractDesc": "SPY", "position": -2, "avgCost": 500.0, "mktPrice": 490.0,
         "mktValue": -980.0, "unrealizedPnl": 20.0, "currency": "USD", "assetClass": "STK"}]),
    ("GET", "/v1/api/portfolio/DU1234567/positions/2"): (200, []),
    ("GET", "/v1/api/iserver/accounts"): (200, {"accounts": ["DU1234567"]}),
    ("GET", "/v1/api/iserver/account/trades?days=7"): (200, [
        {"execution_id": "e1", "trade_time_r": 1798000000000, "symbol": "AAPL", "side": "B", "size": 10,
         "price": "180.00", "commission": "1.00", "account": "DU1234567"},
        {"execution_id": "e2", "trade_time_r": 1798000001000, "symbol": "TSLA", "side": "S", "size": 1,
         "price": "300", "commission": "1", "account": "DU7654321"}]),
}


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.server, self.fake, url = start(dict(GATEWAY_ROUTES))
        self.gw = gateway.Gateway(url + "/v1/api", min_gap=0)

    def tearDown(self):
        stop(self.server)

    def test_only_reading_is_possible(self):
        for method, path in [("POST", "/iserver/account/DU1234567/orders"),
                             ("DELETE", "/iserver/account/DU1234567/order/1"),
                             ("POST", "/iserver/reply/abc"),
                             ("POST", "/portfolio/DU1234567/positions/0"),
                             ("GET", "/iserver/account/DU1234567/orders/../../x")]:
            with self.assertRaises(gateway.NotAllowed, msg=path):
                self.gw.call(method, path)
        self.assertEqual(self.fake.seen, [], "a refused call must never leave this program")

    def test_snapshot_is_normalised_and_private(self):
        snap = snapshot.build(self.gw)
        self.assertEqual(snap["account"], "****4567")
        self.assertTrue(snap["paper"])
        self.assertEqual(snap["currency"], "CAD")
        self.assertEqual(snap["summary"]["net_liquidation"], 10500.24)
        self.assertEqual(snap["summary"]["unrealized_pnl"], 220.0)
        self.assertEqual([p["symbol"] for p in snap["positions"]], ["AAPL", "SPY"])
        self.assertEqual(snap["positions"][1]["qty"], -2)
        self.assertEqual([t["id"] for t in snap["trades"]], ["e1"], "only this account's trades")
        self.assertEqual(snap["trades"][0]["price"], 180.0)
        self.assertNotIn("DU1234567", json.dumps(snap))

    def test_not_signed_in(self):
        self.fake.routes[("GET", "/v1/api/portfolio/accounts")] = (401, {"error": "not authenticated"})
        with self.assertRaises(gateway.NotSignedIn):
            snapshot.build(self.gw)

    def test_no_brokerage_session_still_sends_positions(self):
        self.fake.routes[("GET", "/v1/api/iserver/account/trades?days=7")] = (500, {"error": "no bridge"})
        snap = snapshot.build(self.gw)
        self.assertEqual(len(snap["positions"]), 2)
        self.assertEqual(snap["trades"], [])


class MembersTests(unittest.TestCase):
    def test_server_address_must_be_encrypted(self):
        self.assertEqual(members.check_url("https://members.profitell.com/"), "https://members.profitell.com")
        self.assertEqual(members.check_url("http://127.0.0.1:5071"), "http://127.0.0.1:5071")
        for bad in ["http://members.profitell.com", "http://127.0.0.1.evil.com", "ftp://x", "members.profitell.com"]:
            with self.assertRaises(ValueError, msg=bad):
                members.check_url(bad)

    def test_pair_saves_a_private_key_and_send_uses_it(self):
        server, fake, url = start({("POST", "/connect/pair"): (200, {"ok": True, "token": "tok-1"}),
                                   ("POST", "/connect/snapshot"): (200, {"ok": True})})
        try:
            with tempfile.TemporaryDirectory() as home:
                path = os.path.join(home, "config.json")
                members.pair(url, " abcd-efgh ", path)
                self.assertEqual(json.loads(fake.seen[0][3]), {"code": "ABCDEFGH"})
                if os.name == "posix":
                    self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
                link = members.load(path)
                members.send(link, {"v": 1})
                self.assertEqual(fake.seen[1][2]["Authorization"], "Bearer tok-1")
                fake.routes[("POST", "/connect/snapshot")] = (401, {"ok": False})
                with self.assertRaises(members.Unpaired):
                    members.send(link, {"v": 1})
        finally:
            stop(server)

    def test_a_reply_that_is_not_data_does_not_end_the_program(self):
        class Page(Fake):
            def _serve(self):
                self.send_response(200)
                self.send_header("Content-Length", "13")
                self.end_headers()
                self.wfile.write(b"<html></html>")
            do_POST = _serve

        server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            link = {"server": "http://127.0.0.1:%d" % server.server_address[1], "token": "t"}
            with self.assertRaises(members.Refused):
                members.send(link, {"v": 1})
        finally:
            stop(server)

    def test_wrong_code_says_why(self):
        server, _, url = start({("POST", "/connect/pair"): (403, {"ok": False, "error": "That code is not valid."})})
        try:
            with tempfile.TemporaryDirectory() as home:
                with self.assertRaisesRegex(members.Refused, "not valid"):
                    members.pair(url, "ZZZZ", os.path.join(home, "c.json"))
                self.assertFalse(os.path.exists(os.path.join(home, "c.json")))
        finally:
            stop(server)


REAL_CONF = """    ip2loc: "US"
    listenPort: 5000
    listenSsl: true
    cors:
        origin.allowed: "*"
    ips:
      allow:
        - 192.*
        - 131.216.*
        - 127.0.0.1
      deny:
        - 212.90.324.10
"""


class SetupTests(unittest.TestCase):
    def make_zip(self, folder, names):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, text in names.items():
                z.writestr(name, text)
        path = os.path.join(folder, "clientportal.gw.zip")
        with open(path, "wb") as f:
            f.write(buf.getvalue())
        return path

    def test_unpack_sets_port_and_lets_only_this_computer_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            zp = self.make_zip(tmp, {"root/conf.yaml": REAL_CONF, "bin/run.sh": "echo"})
            dest = os.path.join(tmp, "gw")
            setup_gateway.unpack(zp, dest)
            with open(os.path.join(dest, "root", "conf.yaml")) as f:
                conf = f.read()
            self.assertIn("\n    listenPort: 5001\n", conf)
            self.assertIn("      allow:\n        - 127.0.0.1\n      deny:\n", conf)
            self.assertNotIn("192.", conf)
            self.assertEqual(setup_gateway.find_zip(tmp), zp)

    def test_unpack_stops_if_the_settings_look_different(self):
        with tempfile.TemporaryDirectory() as tmp:
            zp = self.make_zip(tmp, {"root/conf.yaml": "somethingElse: 1\n"})
            with self.assertRaises(ValueError):
                setup_gateway.unpack(zp, os.path.join(tmp, "gw"))
            self.assertFalse(os.path.exists(os.path.join(tmp, "gw", "root", "conf.yaml")),
                             "a half set up gateway must not be started next time")

    def test_unpack_refuses_files_outside_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            zp = self.make_zip(tmp, {"../evil.txt": "x", "root/conf.yaml": REAL_CONF})
            with self.assertRaises(ValueError):
                setup_gateway.unpack(zp, os.path.join(tmp, "gw"))
            self.assertFalse(os.path.exists(os.path.join(tmp, "evil.txt")))


    def test_unpack_docker_mode_allows_private_bridge_subnets_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            zp = self.make_zip(tmp, {"root/conf.yaml": REAL_CONF, "bin/run.sh": "echo"})
            dest = os.path.join(tmp, "gw")
            setup_gateway.unpack(zp, dest, allow_docker=True)
            with open(os.path.join(dest, "root", "conf.yaml")) as f:
                conf = f.read()
            self.assertIn("\n    listenPort: 5001\n", conf)
            self.assertIn("- 127.0.0.1\n", conf)
            self.assertIn("- 172.*\n", conf)
            self.assertIn("- 192.168.*\n", conf)
            self.assertIn("- 10.*\n", conf)
            self.assertNotIn("131.216.", conf)

    def test_docker_compose_binds_localhost_only(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        compose = open(os.path.join(root, "docker-compose.yml")).read()
        dockerfile = open(os.path.join(root, "Dockerfile")).read()
        self.assertIn('"127.0.0.1:5001:5001"', compose)
        self.assertNotIn('"5001:5001"', compose)
        self.assertIn("USER connector", dockerfile)
        self.assertIn("PROFITELL_DOCKER=1", dockerfile)


class ProcessTests(unittest.TestCase):
    def test_java_that_does_not_work_is_reported(self):
        self.assertFalse(setup_gateway.java_works("/usr/bin/false"))
        self.assertFalse(setup_gateway.java_works("/no/such/java"))

    @unittest.skipIf(os.name == "nt", "process groups are a Mac and Linux thing")
    def test_stop_also_ends_what_the_start_script_started(self):
        with tempfile.TemporaryDirectory() as tmp:
            flag = os.path.join(tmp, "child.pid")
            process = setup_gateway.spawn(["bash", "-c", "sleep 30 & echo $! > child.pid; wait"], tmp,
                                          subprocess.DEVNULL)
            for _ in range(50):
                if os.path.exists(flag) and os.path.getsize(flag):
                    break
                time.sleep(0.1)
            with open(flag) as f:
                child = int(f.read())
            setup_gateway.stop(process)
            for _ in range(50):
                try:
                    os.kill(child, 0)
                except ProcessLookupError:
                    return
                time.sleep(0.1)
            self.fail("the program the script started is still running")


if __name__ == "__main__":
    unittest.main()
