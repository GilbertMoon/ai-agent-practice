import unittest
from fastapi.testclient import TestClient
from lesson25_api import app,TOKENS,SESSIONS,verified_fixture_sources
from lesson25_lab import execute,evaluate,ManifestStore,document_demo,ReleaseGate,release_demo

class ApiTests(unittest.TestCase):
    def setUp(self):
        TOKENS.clear();SESSIONS.clear()
        self.client=TestClient(app)
        a=self.client.post("/api/fixture-session",json={"user":"A"}).json()
        b=self.client.post("/api/fixture-session",json={"user":"B"}).json()
        self.sid=a["session_id"]
        self.a={"Authorization":"Bearer "+a["token"]}
        self.b={"Authorization":"Bearer "+b["token"]}
    def query(self,headers=None,**kw):
        return self.client.post("/api/query",headers=headers or {},json={"question":"안전대 실제 수량","session_id":self.sid,**kw})
    def test_health(self):
        self.assertFalse(self.client.get("/api/health").json()["live_enabled"])
    def test_ui(self):
        self.assertIn("FIXTURE",self.client.get("/").text)
    def test_normal(self):
        r=self.query(self.a)
        self.assertEqual(r.status_code,200)
        self.assertIn("8개",r.json()["answer"])
        self.assertTrue(r.json()["trace_id"])
    def test_unauthorized(self):
        self.assertEqual(self.query().status_code,401)
    def test_cross_query(self):
        self.assertEqual(self.query(self.b).status_code,403)
    def test_cross_read(self):
        self.assertEqual(self.client.get("/api/session/"+self.sid,headers=self.b).status_code,403)
    def test_blank(self):
        self.assertEqual(self.query(self.a,question=" ").status_code,422)
    def test_live(self):
        self.assertEqual(self.query(self.a,live=True).status_code,422)
    def test_turn(self):
        self.query(self.a)
        self.assertEqual(self.client.get("/api/session/"+self.sid,headers=self.a).json()["turns"],1)
    def test_abstain(self):
        self.assertTrue(self.query(self.a,question="날씨").json()["abstained"])
    def test_multi(self):
        r=self.query(self.a,question="안전대 실제 수량과 관리 절차",strategy="parallel").json()
        self.assertEqual({x["document_id"] for x in r["sources"]},{"FALL-01","MGMT-01"})    def test_api_trace_id_is_attached_to_specialist_events(self):
        r=self.query(self.a,question="안전대 실제 수량과 관리 절차",strategy="parallel")
        self.assertEqual(r.status_code,200)
        data=r.json()
        self.assertTrue(data["trace_id"])
        self.assertEqual(len(data["evidence_trace"]),2)
        self.assertTrue(all(x["trace_id"]==data["trace_id"] for x in data["evidence_trace"]))
        self.assertEqual({s["document_id"] for x in data["evidence_trace"] for s in x["sources"]},
                         {"FALL-01","MGMT-01"})
        self.assertTrue(all("text" not in s for x in data["evidence_trace"] for s in x["sources"]))

class LabTests(unittest.TestCase):
    def test_adapters(self):
        for s in ("single","sequential","parallel"):
            self.assertEqual(execute("안전대 실제 수량",s)["status"],"COMPLETED")
    def test_evaluate(self):
        r=evaluate()
        self.assertEqual(len(r["rows"]),15)
        self.assertEqual(r["model_api_calls"],0)
    def test_document_diff(self):
        r=document_demo()
        self.assertEqual(r["diff"],{"new":["C"],"removed":["D"],"changed":["B"],"unchanged":["A"]})
        self.assertEqual(r["before"],r["rollback"])
    def test_approval(self):
        with self.assertRaises(ValueError): ManifestStore({}).stage({},False)
    def test_dimension(self):
        with self.assertRaises(ValueError): ManifestStore({}).stage({"X":{"hash":"x","dimension":8}},True)
    def test_activation(self):
        s=ManifestStore({});s.stage({},True)
        with self.assertRaises(ValueError): s.activate(False)
    def test_release_hold(self):
        g=ReleaseGate()
        self.assertEqual(g.promote("v2",{},True),"HOLD")
        self.assertEqual(g.active,"fixture-v1")
    def test_release_rollback(self):
        self.assertEqual(release_demo()["rollback"],"fixture-v1")

    def test_multi_trace_correlates_request_and_specialist_sources(self):
        r=execute("안전대 실제 수량과 관리 절차","parallel")
        trace=r["evidence_trace"]
        self.assertEqual([x["role"] for x in trace],["fall","management"])
        self.assertTrue(all(x["call_id"]==x["task_id"] for x in trace))
        self.assertTrue(all(x["tool"] in {"search_fall","search_management"} for x in trace))
        docs={s["document_id"] for item in trace for s in item["sources"]}
        self.assertEqual(docs,{"FALL-01","MGMT-01"})
        self.assertTrue(all("text" not in s for item in trace for s in item["sources"]))

    def test_single_harness_has_no_specialist_trace(self):
        self.assertEqual(execute("안전대 실제 수량","single")["evidence_trace"],[])


class ProvenanceBoundaryTests(unittest.TestCase):
    def test_valid_fixture_source(self):
        from lesson25_lab import execute
        self.assertTrue(verified_fixture_sources(execute("안전대 실제 수량")["sources"]))
    def test_reject_missing_and_tampered_page(self):
        from lesson25_lab import execute
        src=execute("안전대 실제 수량")["sources"]
        self.assertTrue(src)
        self.assertFalse(verified_fixture_sources([{**src[0],"page":999}]))
        self.assertFalse(verified_fixture_sources([{k:v for k,v in src[0].items() if k!="page"}]))
