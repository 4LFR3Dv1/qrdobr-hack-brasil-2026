from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPCookieProcessor, urlopen
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def call(base, endpoint, body=None, client=None, extra_headers=None):
    hdr = {} if body is None else {"Content-Type": "application/json"}
    hdr.update(extra_headers or {})
    req = Request(base + endpoint, None if body is None else json.dumps(body).encode(), hdr)
    try:
        res = (client.open if client else urlopen)(req, timeout=10)
    except HTTPError as e:
        res = e
    with res:
        raw = res.read()
        return res.status, json.loads(raw) if res.headers.get_content_type()=="application/json" else raw


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.database = str(Path(cls.temp.name) / "db.sqlite3")
        cls.env = {**os.environ, "PORT": str(cls.port), "HOST":"127.0.0.1", "QRDOBR_DB":cls.database, "QRDOBR_ORIGIN":cls.base}
        cls.start()

    @classmethod
    def start(cls):
        cls.proc = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=cls.env, stdout=subprocess.DEVNULL)
        for _ in range(80):
            try:
                if call(cls.base,"/health")[0] == 200:
                    return
            except OSError:
                time.sleep(.05)
        raise RuntimeError("Servidor indisponível")

    @classmethod
    def stop(cls):
        cls.proc.terminate()
        cls.proc.wait(5)

    @classmethod
    def tearDownClass(cls):
        cls.stop()
        cls.temp.cleanup()

    def open(self):
        jar = CookieJar()
        client = build_opener(HTTPCookieProcessor(jar))
        status, d = self.http("/api/sessao",{},client)
        self.assertEqual(status,201)
        return client, d, next(iter(jar)).value

    def http(self,path,payload=None,client=None,extra_headers=None):
        return call(self.base,path,payload,client,extra_headers)

    def guest(self, context):
        jar = CookieJar()
        browser = build_opener(HTTPCookieProcessor(jar))
        self.assertEqual(self.http("/api/visita", {"context":context}, browser), (200, {"visit":None}))
        return browser, next(iter(jar)).value

    def test_mobile_handoff_replay_rotation_and_separation(self):
        c, d, _ = self.open()
        req = {"context":d["contexts"]["parking"]}
        guest, cookie = self.guest(req["context"])
        stranger, _ = self.guest(req["context"])
        self.assertEqual(self.http("/api/pedir",req)[0],401)
        with ThreadPoolExecutor(max_workers=8) as pool:
            replies = list(pool.map(lambda i: self.http("/api/pedir",req,extra_headers={
                "Cookie":"qrdobr_guest="+cookie,"Idempotency-Key":f"guest-concurrency-{i:03}"}),range(12)))
        self.assertEqual([status for status,_ in replies].count(201),1)
        oid = replies[0][1]["id"]
        self.assertEqual({v["id"] for _,v in replies},{oid})
        waiting=self.http("/api/visita",req,guest)[1]["visit"]
        self.assertEqual((waiting["id"],waiting["state"]),(oid,"requested"))
        self.assertNotIn("code",waiting)
        self.assertEqual(self.http("/api/visita",req,stranger),(200,{"visit":None}))
        self.assertEqual(self.http("/api/visita",req,c),(200,{"visit":None}))
        _, other_context, _ = self.open()
        self.assertEqual(self.http("/api/visita",{"context":other_context["contexts"]["parking"]},guest),(200,{"visit":None}))
        body={"kind":"parking","id":oid,"action":"start","expected_revision":1}
        nonce={"Idempotency-Key":"mobile-operator-confirm-1"}
        active=self.http("/api/operar",body,c,nonce)[1]
        self.stop()
        self.start()
        self.assertEqual(self.http("/api/operar",body,c,nonce)[1],active)
        current=self.http("/api/visita",req,guest)[1]["visit"]
        self.assertEqual((current["id"],current["state"],current["code"]),(oid,"active",active["code"]))
        self.assertEqual(self.http("/api/visita",req,stranger),(200,{"visit":None}))
        rotated=self.http("/api/operar",{**body,"action":"replace","expected_revision":2},c)[1]
        self.assertEqual(self.http("/api/visita",req,guest)[1]["visit"]["code"],rotated["code"])
        self.assertEqual(self.http("/api/credencial",{"code":active["code"]})[0],410)
        self.assertEqual(self.http("/api/operar",{"kind":"parking","action":"close","code":rotated["code"]},c)[0],200)
        ended=self.http("/api/visita",req,guest)[1]["visit"]
        self.assertEqual((ended["id"],ended["state"]),(oid,"closed"))
        self.assertNotIn("code",ended)
        with sqlite3.connect(self.database) as sql:
            receipts=' '.join(x[0] for x in sql.execute("SELECT response FROM command_receipts"))
        self.assertNotIn(active["code"],receipts)
        self.assertNotEqual(self.http("/api/pedir",req,guest)[1]["id"],oid)

    def test_finance_quote_is_frozen_received_once_and_isolated(self):
        operator, data, key = self.open()
        other, _, _ = self.open()
        context={"context":data["contexts"]["parking"]}
        customer, _ = self.guest(context["context"])
        visit=self.http("/api/pedir",context,customer)[1]
        active=self.http("/api/operar",{"kind":"parking","action":"start","id":visit["id"]},operator)[1]
        base={"kind":"parking","code":active["code"]}
        self.assertEqual(self.http("/api/operar",{**base,"action":"pay","method":"pix","cents":1200},operator)[0],409)
        self.assertEqual(self.http("/api/operar",{**base,"action":"quote"},other)[0],404)
        q=self.http("/api/operar",{**base,"action":"quote"},operator)[1]
        self.assertEqual(q["finance"]["cents"],1200)
        self.assertEqual(self.http("/api/operar",{**base,"action":"quote"},operator)[1]["finance"],q["finance"])
        self.assertEqual(self.http("/api/visita",context,customer)[1]["visit"]["finance"],q["finance"])
        self.assertEqual(self.http("/api/painel",client=operator)[1]["finance"],{"pending":1200,"received":0,"payments":0})
        self.assertEqual(self.http("/api/operar",{**base,"action":"close"},operator)[0],409)
        self.assertEqual(self.http("/api/operar",{**base,"action":"pay","method":"pix","cents":1},operator)[0],409)
        pay={**base,"action":"pay","method":"pix","cents":1200}
        with ThreadPoolExecutor(max_workers=6) as pool:
            rs=list(pool.map(lambda i: self.http("/api/operar",pay,extra_headers={
                "Cookie":"qrdobr_op="+key,"Idempotency-Key":f"finance-payment-{i:03}"}),range(8)))
        self.assertEqual([status for status,_ in rs].count(200),1)
        idx=next(i for i,(status,_) in enumerate(rs) if status==200)
        paid=rs[idx][1]
        self.assertEqual(paid["state"],"closed")
        self.assertEqual(self.http("/api/operar",pay,operator,{"Idempotency-Key":f"finance-payment-{idx:03}"})[1],paid)
        self.assertEqual(self.http("/api/visita",context,customer)[1]["visit"]["finance"]["receipt"],paid["finance"]["receipt"])
        dashboard=self.http("/api/painel",client=operator)[1]
        self.assertEqual(dashboard["finance"],{"pending":0,"received":1200,"payments":1})
        self.assertEqual(len([h for h in dashboard["history"] if h["action"].startswith("Recebimento")]),1)
        self.assertEqual(self.http("/api/painel",client=other)[1]["finance"]["received"],0)

    def test_fixed_qr_issues_ticket_before_vehicle_and_keeps_it_after_observation(self):
        operator,data,_=self.open()
        other,_,_=self.open()
        context={"context":data["contexts"]["parking"]}
        guest,key=self.guest(context["context"])
        stranger,_=self.guest(context["context"])
        with ThreadPoolExecutor(max_workers=6) as pool:
            issued=list(pool.map(lambda i:self.http("/api/entrar",context,extra_headers={
                "Cookie":"qrdobr_guest="+key,"Idempotency-Key":f"fixed-entrance-{i:03}"}),range(8)))
        self.assertEqual([code for code,_ in issued].count(201),1)
        self.assertEqual(len({row["id"] for _,row in issued}),1)
        visit=self.http("/api/visita",context,guest)[1]["visit"]
        self.assertEqual(visit["state"],"active")
        self.assertIn("code",visit)
        self.assertNotIn("vehicle",visit)
        oid=visit["id"]
        blank=self.http("/api/painel",client=operator)[1]["operations"][0]
        self.assertEqual((blank["id"],blank["plate"]),(oid,None))
        # Tiny opaque JPEG fixture; browser integration verifies an actual compressed image.
        from base64 import b64encode
        photo=b64encode(bytes.fromhex("ffd8ffe000044141ffd9")).decode()
        action={"kind":"parking","action":"vehicle","id":oid,"expected_revision":1,
                "plate":"abc1d23","model":"Hatch compacto","color":"Branco","photo":photo}
        self.assertEqual(self.http("/api/operar",action,other)[0],404)
        self.assertEqual(self.http("/api/operar",{**action,"photo":"not-an-image"},operator)[0],400)
        self.assertEqual(self.http("/api/operar",action,operator)[0],200)
        self.assertEqual(self.http("/api/operar",action,operator)[0],409)
        after=self.http("/api/visita",context,guest)[1]["visit"]
        self.assertEqual((after["id"],after["code"],after["vehicle"]["plate"],after["vehicle"]["photo"]),(oid,visit["code"],"ABC1D23",photo))
        self.assertEqual(self.http("/api/visita",context,stranger),(200,{"visit":None}))
        self.assertNotIn("vehicle",self.http("/api/credencial",{"code":visit["code"]})[1])
        self.assertEqual(self.http("/api/painel",client=operator)[1]["history"][1]["action"],"Ticket retirado no QR fixo")

    def test_park_guest_entry_replacement_exit_and_history(self):
        c, d, _ = self.open()
        guest, _ = self.guest(d["contexts"]["parking"])
        status,p = self.http("/api/pedir",{"context":d["contexts"]["parking"]},guest)
        self.assertEqual(status,201)
        oid=p["id"]
        body={"kind":"parking","id":oid}
        self.assertEqual(self.http("/api/operar",{**body,"action":"start"})[0],401)
        status, active = self.http("/api/operar",{**body,"action":"start"},c)
        self.assertEqual((status,active["state"]),(200,"active"))
        self.assertEqual(self.http("/api/credencial",{"code":active["code"]})[1]["id"],oid)
        self.assertEqual(self.http("/api/operar",{**body,"action":"start"},c)[0],409)
        status, replaced = self.http("/api/operar",{**body,"action":"replace"},c)
        self.assertEqual(status,200)
        self.assertEqual(oid,replaced["id"])
        self.assertEqual(self.http("/api/credencial",{"code":active["code"]})[0],410)
        self.assertEqual(self.http("/api/operar",{**body,"action":"close","code":active["code"]},c)[0],410)
        status,closed=self.http("/api/operar",{**body,"action":"close","code":replaced["code"]},c)
        self.assertEqual((status,closed["state"],closed["id"]),(200,"closed",oid))
        log=self.http("/api/painel",client=c)[1]["history"]
        self.assertEqual([h["action"] for h in log],
                         ["Saída confirmada","Ticket substituído","Entrada confirmada","Entrada solicitada"])
        self.assertEqual({h["operation"] for h in log},{oid})

    def test_event_concurrency_and_isolation(self):
        c, _, key = self.open()
        other, _, _ = self.open()
        status, d = self.http("/api/registrar",{"kind":"event"},c)
        self.assertEqual(status,201)
        payload={"kind":"event","action":"checkin","code":d["code"]}
        self.assertEqual(self.http("/api/operar",payload,other)[0],404)
        self.assertEqual(self.http("/api/operar",{**payload,"kind":"parking"},c)[0],409)
        self.assertEqual(self.http("/api/operar",{**payload,"action":"inspect"},c)[1]["state"],"issued")
        with ThreadPoolExecutor(max_workers=10) as pool:
            rs=list(pool.map(lambda _: self.http("/api/operar",payload,extra_headers={"Cookie":"qrdobr_op="+key}),range(20)))
        self.assertEqual([s for s,_ in rs].count(200),1)
        self.assertEqual([s for s,_ in rs].count(409),19)
        self.assertEqual(self.http("/api/painel",client=other)[1]["operations"],[])
        log=self.http("/api/painel",client=c)[1]["history"]
        self.assertEqual([h["action"] for h in log].count("Check-in confirmado"),1)
        with sqlite3.connect(self.database) as s:
            self.assertNotIn(d["code"], [v for (v,) in s.execute("SELECT hash FROM credentials")])

    def test_transport_origin_and_real_qr(self):
        c, _, _ = self.open()
        self.assertEqual(self.http("/api/registrar",{"kind":"event"},c,{"Origin":"https://other.invalid"})[0],403)
        code=self.http("/api/registrar",{"kind":"event"},c)[1]["code"]
        status, data = self.http("/api/qr",{"value":self.base+"/credencial#"+code})
        self.assertEqual(status,200)
        self.assertIn(b"<svg",data)
        self.assertIn(b"<path",data)
        self.assertEqual(self.http("/api/qr",{"value":"https://other.invalid/credencial#"+code})[0],400)
        self.assertEqual(self.http("/api/operar")[0],404)
        self.assertEqual(self.http("/api/credencial",{"code":123})[0],400)

    def test_replay_after_restart_and_payload_conflict(self):
        c, _, _ = self.open()
        hdr={"Idempotency-Key":"fixture-retry-after-timeout"}
        original=self.http("/api/registrar",{"kind":"event"},c,hdr)
        self.assertEqual(original[0],201)
        self.stop()
        self.start()
        self.assertEqual(self.http("/api/registrar",{"kind":"event"},c,hdr),original)
        conflict=self.http("/api/registrar",{"kind":"parking"},c,hdr)
        self.assertEqual((conflict[0],conflict[1]["code"]),(409,"command_key_conflict"))
        with sqlite3.connect(self.database) as sql:
            receipts=' '.join(x[0] for x in sql.execute("SELECT response FROM command_receipts"))
        self.assertNotIn(original[1]["code"],receipts)
        self.assertEqual(len(self.http("/api/painel",client=c)[1]["history"]),1)

    def test_revision_guards_distinct_ticket_replacements(self):
        c, d, _ = self.open()
        nonce={"Idempotency-Key":"visitor-first-attempt-001"}
        req={"context":d["contexts"]["parking"]}
        guest, _ = self.guest(req["context"])
        first=self.http("/api/pedir",req,guest,nonce)
        self.assertEqual(self.http("/api/pedir",req,guest,nonce),first)
        oid=first[1]["id"]
        start=self.http("/api/operar",{"kind":"parking","id":oid,"action":"start","expected_revision":1},c)
        self.assertEqual(start[1]["revision"],2)
        replace={"kind":"parking","id":oid,"action":"replace","expected_revision":2}
        key={"Idempotency-Key":"parking-ticket-change-first"}
        result=self.http("/api/operar",replace,c,key)
        self.assertEqual(result[1]["revision"],3)
        self.assertEqual(self.http("/api/operar",replace,c,key),result)
        stale=self.http("/api/operar",replace,c,{"Idempotency-Key":"parking-ticket-change-other"})
        self.assertEqual((stale[0],stale[1]["code"]),(409,"stale_revision"))
        self.assertEqual(self.http("/api/credencial",{"code":result[1]["code"]})[0],200)
        self.assertEqual(self.http("/api/credencial",{"code":start[1]["code"]})[0],410)
        changed=self.http("/api/painel",client=c)[1]["history"]
        self.assertEqual([x["action"] for x in changed].count("Ticket substituído"),1)
        self.assertEqual([x["action"] for x in changed].count("Entrada solicitada"),1)

    def test_restart_persists_state(self):
        c, _, _ = self.open()
        d = self.http("/api/registrar",{"kind":"event"},c)[1]
        self.stop()
        self.start()
        self.assertEqual(self.http("/api/credencial",{"code":d["code"]})[1]["state"],"issued")
        self.assertEqual(self.http("/api/painel",client=c)[1]["operations"][0]["id"],d["id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
