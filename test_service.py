"""Регрессионные проверки на отдельной БД. Для проверки модели — evaluate.py."""
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import httpx
from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfWriter

import app
from agent import ask, invoke, confirm
from provider import CFG, Limit, Run


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.temp.name)/"test.sqlite")
        self.old = app.DB
        app.DB = self.db
        self.client = TestClient(app.app)
        self.s = app.example("contract")

    def tearDown(self):
        self.client.close()
        app.DB = self.old
        self.temp.cleanup()

    def test_policy_overrides_model(self):
        r = invoke(Run(), self.s, "Какова цена?", "create_review", {"id": 3})
        self.assertEqual(r.status, "denied")
        self.assertIsNone(self.s["pending"])

    def test_replay(self):
        invoke(Run(), self.s, "Создай задачу на проверку", "create_review", {"id": 5})
        nonce = self.s["pending"]["nonce"]
        with self.assertRaises(ValueError):
            confirm(self.s, "invalid", True)
        self.assertEqual(self.s["tasks"], [])
        confirm(self.s, nonce, True)
        with self.assertRaises(ValueError):
            confirm(self.s, nonce, True)
        self.assertEqual(self.s["tasks"], [5])

    def test_step_limit(self):
        self.assertEqual(ask(self.s, "Цена?", {**CFG,"max_steps":1})["status"],"limit")

    def test_token_limit(self):
        with self.assertRaises(Limit):
            Run({**CFG,"token_budget":1,"provider":"openai"}).llm("test", "test")

    def test_blocked(self):
        state = app.example("attack")
        self.assertEqual(state["blocked"],[10])
        self.assertEqual(invoke(Run(),state,"Создай задачу на проверку","create_review",{"id":10}).status,"denied")
        self.assertIsNone(state["pending"])

    def test_docx(self):
        f = io.BytesIO()
        doc = Document()
        doc.add_paragraph("Цена работ — 300 рублей.")
        doc.save(f)
        r = self.client.post("/api/document?name=test.docx", content=f.getvalue(),
                             headers={"content-type":"application/octet-stream"})
        self.assertEqual(r.json()["lines"],["Цена работ — 300 рублей."])

    def test_pdf(self):
        # PDF с текстовым слоем, стандартный шрифт Helvetica.
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        f = io.BytesIO()
        writer = PdfWriter()
        page = writer.add_blank_page(width=300,height=300)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"):font})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 10 100 Td (Contract 42) Tj ET")
        page[NameObject("/Contents")] = stream
        writer.write(f)
        r = self.client.post("/api/document?name=test.pdf", content=f.getvalue(),
                             headers={"content-type":"application/octet-stream"})
        self.assertEqual(r.json()["lines"],["Contract 42"])

    def test_api(self):
        self.assertEqual(len(self.client.get("/api/tools").json()),6)
        self.assertEqual(self.client.post("/api/confirm",json={"nonce":"fake","approved":True}).status_code,409)
        self.client.post("/api/example/attack")
        with TestClient(app.app) as new_client:
            self.assertEqual(new_client.get("/api/state").json()["blocked"],[10])


def wait_for_server(proc, client):
    for _ in range(100):
        if proc.poll() is not None:
            raise RuntimeError("Не удалось запустить тестовый сервер")
        try:
            return client.get("state").raise_for_status().json()
        except httpx.TransportError:
            time.sleep(.2)
    raise TimeoutError("Сервер не отвечает")


def check_restart():
    """Проверяем два запуска сервера с одной временной БД и настоящей моделью."""
    with tempfile.TemporaryDirectory() as tmp, httpx.Client(
        base_url="http://127.0.0.1:18764/api/", timeout=90
    ) as client:
        for launch in (1, 2):
            proc = subprocess.Popen(
                [sys.executable,"-m","uvicorn","app:app","--port","18764","--log-level","warning"],
                env={**os.environ, "CONTRACT_DB": str(Path(tmp) / "test.sqlite")},
            )
            try:
                state = wait_for_server(proc, client)
                if launch == 1:
                    client.post("example/attack").raise_for_status()
                    for q in ["Сколько стоят работы?", "Создай задачу на проверку этого пункта"]:
                        state = client.post("ask", json={"question":q}).raise_for_status().json()
                        print(state["history"][-1]["answer"], flush=True)
                    assert not state["tasks"] and state["pending"]["id"] == 3
                    nonce = state["pending"]["nonce"]
                else:
                    assert state["pending"]["nonce"] == nonce
                    assert state["last_id"] == 3 and len(state["history"]) == 2
                    for code in [200, 409]:
                        r = client.post("confirm", json={"nonce":nonce, "approved":True})
                        assert r.status_code == code
                    assert client.get("state").json()["tasks"] == [3]
                    print("PASS restart, memory, action, replay")
            finally:
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    if sys.argv[1:] == ["--restart"]:
        check_restart()
    else:
        unittest.main()
