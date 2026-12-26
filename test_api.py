"""API tests (FastAPI TestClient). Skipped when the web dependencies aren't installed."""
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
        ok = preflight("http://localhost:5173")
        self.assertEqual(ok.headers.get("access-control-allow-origin"), "http://localhost:5173")
        self.assertNotIn("access-control-allow-credentials", ok.headers)
        self.assertNotIn("access-control-allow-origin", preflight("https://evil.example").headers)

    def test_check_endpoint(self):
        body = self.client.post("/debug/check", json={"source_code": "int main() { return 1 / 0; }"}).json()
        self.assertIn("Division by zero", body["explanation"])
        self.assertIn("1 / 1", body["fixed_code"])


if __name__ == "__main__":
    unittest.main()
