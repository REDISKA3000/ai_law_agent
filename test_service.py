"""Регрессионные проверки на отдельной БД. Для проверки модели — evaluate.py."""
import io
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
