"""Проверка полного перезапуска на временной БД и отдельном порту."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx


def wait_for_server(proc, client):
    for _ in range(100):
        if proc.poll() is not None:
            raise RuntimeError("Не удалось запустить тестовый сервер")
        try:
            return client.get("state").raise_for_status().json()
        except httpx.TransportError:
            time.sleep(.2)
    raise TimeoutError("Сервер не отвечает")


def main():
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
    main()
