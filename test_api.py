"""API tests (FastAPI TestClient). Skipped when the web dependencies aren't installed."""
import threading
import time
import unittest

try:
    from fastapi.testclient import TestClient
    import api
except ImportError:  # pragma: no cover
    api = None

LOOP = "int main() { int i = 0; while (1) { i = i + 1; } return 0; }"
HELLO = 'int main() { printf("hi %d", 7); return 0; }'
DIV0 = 'int main() { int z = 0; printf("before\\n"); printf("%d\\n", 10 / z); printf("after\\n"); return 0; }'


@unittest.skipIf(api is None, "fastapi/httpx not installed")
class TestApi(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)

    def start(self, src=HELLO):
        r = self.client.post("/debug/start", json={"source_code": src})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["session_id"]

    def test_run_stops_an_infinite_loop(self):
        body = self.client.post("/run", json={"source_code": LOOP}).json()  # used to never return
        self.assertFalse(body["success"])
        self.assertIn("stopped after", body["error"])

    def test_run_stops_a_squaring_loop_promptly(self):
        # Before ints wrapped to 32 bits, each squaring was a bignum multiply and this froze the whole API.
        start = time.time()
        body = self.client.post("/run", json={"source_code": "int main() { int x = 3; while (1) { x = x * x; } return 0; }"}).json()
        self.assertIn("stopped after", body["error"])
        self.assertLess(time.time() - start, 30)
        # 2 squared 14 times has 4933 digits: once a 500 (JSON cannot render it); with wrapping it is 0.
        src = "int main() { int x = 2; int i = 0; while (i < 14) { x = x * x; i = i + 1; } return x; }"
        self.assertTrue(self.client.post("/run", json={"source_code": src}).json()["success"])

    def test_run_error_keeps_the_output_so_far(self):
        r = TestClient(api.app, raise_server_exceptions=False).post("/run", json={"source_code": DIV0})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertFalse(body["success"])
        self.assertIn("divide by explicit zero", body["error"])
        self.assertEqual(body["stdout"], ["before\n"])  # was []
        self.assertEqual(body["final_stack"][-2:], [10, 0])
        loop = 'int main() { int i = 0; printf("start\\n"); while (1) { i = i + 1; } return 0; }'
        self.assertEqual(self.client.post("/run", json={"source_code": loop}).json()["stdout"], ["start\n"])

    def test_run_caps_the_trace(self):
        src = "int main() { int i = 0; while (i < 5000) { i = i + 1; } printf(\"%d\", i); return 0; }"
        body = self.client.post("/run", json={"source_code": src}).json()
        self.assertTrue(body["success"], body.get("error"))
        self.assertEqual(body["stdout"], ["5000"])
        self.assertEqual(len(body["trace"]), 10_000)
        self.assertTrue(body["trace_truncated"])

    def test_run_trace_does_not_copy_memory_on_every_step(self):
        src = "int main() { int a[3000]; int i = 0; while (i < 3000) { a[i] = i; i++; } printf(\"%d\", a[2999]); return 0; }"
        r = self.client.post("/run", json={"source_code": src})
        body = r.json()
        self.assertEqual(body["stdout"], ["2999"])
        self.assertNotIn("physical_memory", body["trace"][-1])  # was a full copy in each of 10,000 entries
        self.assertGreaterEqual(len(body["physical_memory"]), 3000)  # the final memory, sent once
        self.assertLess(len(r.content), 3_000_000)  # was about 40 MB

    def test_step_reports_halted_with_the_output(self):
        sid = self.start()
        for _ in range(100):
            state = self.client.post("/debug/step", json={"session_id": sid}).json()
            if state["is_halted"]:
                break
        self.assertEqual(state["status"], "HALTED")  # the halting step used to look like any other
        self.assertEqual(state["stdout"], ["hi 7"])
        again = self.client.post("/debug/step", json={"session_id": sid}).json()
        self.assertEqual((again["status"], again["stdout"]), ("HALTED", ["hi 7"]))

    def test_continue_and_state(self):
        sid = self.start()
        body = self.client.post("/debug/continue", json={"session_id": sid}).json()
        self.assertEqual((body["status"], body["stdout"]), ("HALTED", ["hi 7"]))
        self.assertTrue(self.client.get(f"/debug/state/{sid}").json()["is_halted"])

    def test_websocket_step_and_continue(self):
        sid = self.start()
        with self.client.websocket_connect(f"/debug/ws/{sid}") as ws:
            self.assertEqual(ws.receive_json()["status"], "CONNECTED")
            ws.send_json({"action": "step"})
            self.assertEqual(ws.receive_json()["status"], "STEP")
            ws.send_json({"action": "continue"})
            msg = ws.receive_json()
            self.assertEqual((msg["status"], msg["stdout"]), ("HALTED", ["hi 7"]))
            ws.send_json({"action": "step"})
            self.assertEqual(ws.receive_json()["stdout"], ["hi 7"])  # HALTED used to carry no state

    def test_websocket_continue_on_an_infinite_loop_reports_an_error(self):
        with self.client.websocket_connect(f"/debug/ws/{self.start(LOOP)}") as ws:
            ws.receive_json()
            ws.send_json({"action": "continue"})
            msg = ws.receive_json()
            self.assertEqual(msg["status"], "ERROR")
            self.assertIn("stopped after", msg["error"])

    def test_breakpoint_on_the_first_instruction(self):
        sid = self.start()
        self.client.post("/debug/breakpoints/sync", json={"session_id": sid, "breakpoint_ips": [0, 3]})
        stops = [self.client.post("/debug/continue", json={"session_id": sid}).json() for _ in range(3)]
        self.assertEqual([(s["status"], s["ip"]) for s in stops[:2]], [("BREAKPOINT", 0), ("BREAKPOINT", 3)])  # 0 was skipped
        self.assertEqual(stops[2]["status"], "HALTED")

    def test_a_faulted_session_reports_the_fault(self):
        sid = self.start(DIV0)
        with self.client.websocket_connect(f"/debug/ws/{sid}") as ws:
            ws.receive_json()
            for _ in range(2):
                ws.send_json({"action": "continue"})
                msg = ws.receive_json()
                self.assertEqual(msg["status"], "ERROR")
                self.assertIn("divide by explicit zero", msg["error"])  # the 2nd used to be a bogus underflow
        state = self.client.get(f"/debug/state/{sid}").json()
        self.assertEqual((state["status"], state["is_halted"]), ("ERROR", True))  # was STEP, not halted
        self.assertIn("divide by explicit zero", state["error"])

    def test_debug_errors_carry_the_output(self):
        with self.client.websocket_connect(f"/debug/ws/{self.start(DIV0)}") as ws:
            ws.receive_json()
            ws.send_json({"action": "continue"})
            msg = ws.receive_json()
            self.assertEqual((msg["status"], msg["stdout"], msg["is_halted"]), ("ERROR", ["before\n"], True))  # had no stdout
        r = self.client.post("/debug/continue", json={"session_id": self.start(DIV0)})
        self.assertEqual(r.status_code, 400)
        body = r.json()
        self.assertIn("divide by explicit zero", body["detail"])
        self.assertEqual((body["status"], body["stdout"]), ("ERROR", ["before\n"]))

    def test_a_busy_session_is_refused_not_shared(self):
        sid = self.start()
        with api.DEBUG_SESSIONS[sid]["lock"]:  # as if another request were running the program
            for r in (self.client.get(f"/debug/state/{sid}"),
                      self.client.post("/debug/step", json={"session_id": sid}),
                      self.client.post("/debug/continue", json={"session_id": sid}),
                      self.client.post("/debug/break", json={"session_id": sid, "breakpoint_ip": 1}),
                      self.client.post("/debug/breakpoints/sync", json={"session_id": sid, "breakpoint_ips": [1]})):
                self.assertEqual(r.status_code, 409, r.text)
            with self.client.websocket_connect(f"/debug/ws/{sid}") as ws:
                ws.receive_json()
                for action in ("step", "continue", "sync_breakpoints"):
                    ws.send_json({"action": action})
                    self.assertEqual(ws.receive_json(), {"status": "ERROR", "error": "Session is busy", "session_lost": False})
        self.assertEqual(self.client.get(f"/debug/state/{sid}").json()["ip"], 0)  # nothing ran

    def test_concurrent_clients_never_share_a_vm(self):
        src = 'int main() { int a[3000]; int i = 0; int s = 0; while (i < 3000) { a[i] = i; s = s + 1; i++; } printf("%d %d", i, s); return 0; }'
        for _ in range(3):
            sid, replies, codes = self.start(src), [], set()

            def cont():
                with self.client.websocket_connect(f"/debug/ws/{sid}") as ws:
                    ws.receive_json()
                    ws.send_json({"action": "continue"})
                    replies.append(ws.receive_json())

            threads = [threading.Thread(target=cont) for _ in range(2)]
            for t in threads:
                t.start()
            while any(t.is_alive() for t in threads):
                codes.add(self.client.get(f"/debug/state/{sid}").status_code)  # used to 500 mid-run
            self.assertLessEqual(codes, {200, 409})
            self.assertEqual(len(replies), 2)
            # Two continues on one VM used to corrupt it (wrong output, bogus underflows).
            for r in replies:
                got = (r["status"], r["stdout"] if r["status"] == "HALTED" else r["error"])
                self.assertIn(got, [("HALTED", ["3000 3000"]), ("ERROR", "Session is busy")])
            self.assertIn("HALTED", [r["status"] for r in replies])

    def test_debug_sessions_are_evicted(self):
        old = api.MAX_SESSIONS
        api.MAX_SESSIONS = 3
        try:
            first = self.start()
            second = self.start()
            self.client.get(f"/debug/state/{first}")  # touch: `second` is now least recently used
            for _ in range(2):
                self.start()
            self.assertEqual(self.client.get(f"/debug/state/{second}").status_code, 404)
            self.assertEqual(self.client.get(f"/debug/state/{first}").status_code, 200)
            self.assertLessEqual(len(api.DEBUG_SESSIONS), 3)
        finally:
            api.MAX_SESSIONS = old

    def test_cors_allows_only_the_configured_origins(self):
        def preflight(origin):
            return self.client.options("/run", headers={
                "Origin": origin, "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type"})
        allowed = api.CORS_ORIGINS.split(",")[0].strip()  # whatever MINIC_CORS_ORIGINS configured
        ok = preflight(allowed)
        self.assertEqual(ok.headers.get("access-control-allow-origin"), allowed)
        self.assertNotIn("access-control-allow-credentials", ok.headers)
        self.assertNotIn("access-control-allow-origin", preflight("https://evil.example").headers)

    def test_check_endpoint(self):
        body = self.client.post("/debug/check", json={"source_code": "int main() { return 1 / 0; }"}).json()
        self.assertIn("Division by zero", body["explanation"])
        self.assertIn("1 / 1", body["fixed_code"])


@unittest.skipIf(api is None, "fastapi/httpx not installed")
class TestLostSession(unittest.TestCase):
    def test_websocket_says_when_the_session_is_gone(self):
        client = TestClient(api.app)
        sid = client.post("/debug/start", json={"source_code": HELLO}).json()["session_id"]
        with client.websocket_connect(f"/debug/ws/{sid}") as ws:
            ws.receive_json()
            with api.SESSIONS_LOCK:
                api.DEBUG_SESSIONS.pop(sid)  # as LRU eviction would
            ws.send_json({"action": "step"})
            msg = ws.receive_json()
            self.assertEqual((msg["status"], msg["session_lost"]), ("ERROR", True))  # the IDE leaves debug mode


if __name__ == "__main__":
    unittest.main()
