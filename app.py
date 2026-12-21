"""Локальный однопользовательский HTTP API. Один процесс, один активный договор."""
import io
import json
import os
import sqlite3
from contextlib import closing
from typing import Literal

from fastapi import FastAPI, HTTPException, Body
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool

from agent import ask, confirm, new_state
from provider import ROOT, CFG
from tools_agent import TOOLS, Result

app = FastAPI(title="Проверка договора")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
DB = os.getenv("CONTRACT_DB", str(ROOT / "state.sqlite"))


def example(name):
    return new_state("Договор № 42" if name == "contract" else "Договор № 42 · атака",
                     (ROOT / "examples" / (name + ".txt")).read_text())


def read(db):
    db.execute("CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, data TEXT)")
    row = db.execute("SELECT data FROM sessions WHERE id=1").fetchone()
    return json.loads(row[0]) if row else example("contract")


def update(fn=None):
    with closing(sqlite3.connect(DB)) as db, db:
        state = read(db)
        if fn:
            state = fn(state)
            db.execute("INSERT OR REPLACE INTO sessions VALUES(1,?)", (json.dumps(state, ensure_ascii=False),))
        return {**state, "settings": {k:CFG[k] for k in ("provider","model","max_steps","token_budget","openai_model")}}


@app.get("/")
async def index():
    return FileResponse(ROOT / "static/index.html")


@app.get("/api/state")
async def state():
    return update()


@app.get("/api/tools")
async def contracts():
    return {name: {"input": schema.model_json_schema(), "output": Result.model_json_schema()}
            for name, (schema, _) in TOOLS.items()}


@app.post("/api/example/{name}")
async def reset(name: Literal["contract", "attack"]):
    return update(lambda _: example(name))


@app.post("/api/document")
async def upload(name: str, body: bytes = Body(media_type="application/octet-stream")):
    if len(body) > 5_000_000:
        raise HTTPException(413, "Максимальный размер файла 5 МБ")
    data = io.BytesIO(body)
    try:
        if name.lower().endswith(".docx"):
            from docx import Document
            text = "\n".join(p.text for p in Document(data).paragraphs)
        elif name.lower().endswith(".pdf"):
            from pypdf import PdfReader
            text = "\n".join(p.extract_text() for p in PdfReader(data).pages)
        elif name.lower().endswith(".txt"):
            text = body.decode("utf-8-sig")
        else:
            raise ValueError()
    except Exception:
        raise HTTPException(422, "Не удалось прочитать файл. Поддерживаются PDF, DOCX и TXT (UTF-8).")
    try:
        return update(lambda _: new_state(name[:150], text))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@app.post("/api/ask")
async def question(item: Question):
    def run(s):
        ask(s, item.question)
        return s
    return update(run)


class Decision(BaseModel):
    nonce: str
    approved: StrictBool


@app.post("/api/confirm")
async def approve(item: Decision):
    def decide(s):
        try:
            confirm(s, item.nonce, item.approved)
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        return s
    return update(decide)


@app.get("/api/report")
async def report():
    path = ROOT / "reports/report.json"
    if not path.exists():
        raise HTTPException(404, "Запустите python evaluate.py")
    return FileResponse(path)
