"""Два провайдера. Бюджет на запрос включает вход и генерацию."""
import json
import os
from functools import lru_cache
from pathlib import Path
from time import perf_counter

import httpx

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text())


def prepare_models():
    """При первом запуске скачиваем только недостающие локальные модели."""
    if CFG["provider"] != "mlx":
        return

    from huggingface_hub import snapshot_download

    for folder, repo, revision in [
        ("qwen4b", "mlx-community/Qwen3-4B-Instruct-2507-4bit", "50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b"),
        ("qwen25", "mlx-community/Qwen2.5-1.5B-Instruct-4bit", "8b403126fc14f14cfc99bb4cfa72ecbc129ea677"),
    ]:
        path = ROOT / "models" / folder
        if not (path / "model.safetensors").is_file():
            snapshot_download(repo, revision=revision, local_dir=path)


class Limit(Exception):
    pass


@lru_cache(maxsize=2)
def load(name):
    from mlx_lm import load as mlx_load
    return mlx_load(str(ROOT / "models" / name))


class Run:
    def __init__(self, config=CFG):
        self.config = config
        self.remaining = config["token_budget"]
        self.trace = []

    def check(self):
        if len(self.trace) >= self.config["max_steps"]:
            raise Limit("Исчерпан лимит шагов")

    def record(self, name, args, output, start, inputs=0, outputs=0, model=None):
        self.check()
        c = self.config
        cost = 0 if c["provider"] == "mlx" else (
            inputs * c["usd_per_million_input"] + outputs * c["usd_per_million_output"]
        ) / 1_000_000
        self.remaining -= inputs + outputs
        self.trace.append(dict(step=len(self.trace)+1, name=name, model=model, args=args,
                               result=output, input_tokens=inputs, output_tokens=outputs,
                               usd=cost, ms=round((perf_counter()-start)*1000)))
        if self.remaining < 0:
            raise Limit("Исчерпан бюджет токенов")

    def llm(self, system, data, name="plan", limit=40):
        self.check()
        start = perf_counter()
        c = self.config
        role = "judge" if name == "judge" else "model"
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(data, ensure_ascii=False).replace("<", "‹")}]
        if c["provider"] == "mlx":
            from mlx_lm import stream_generate
            from mlx_lm.sample_utils import make_sampler
            model_name = c[role]
            model, tok = load(model_name)
            prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                             enable_thinking=False)
            ids = tok.encode(prompt, add_special_tokens=False)
            if len(ids) + limit > self.remaining:
                raise Limit("Недостаточно бюджета токенов")
            parts = []
            for chunk in stream_generate(model, tok, prompt=ids, max_tokens=limit,
                                         sampler=make_sampler(temp=0)):
                parts.append(chunk.text)
            reply = "".join(parts).strip()
            n_in, n_out = chunk.prompt_tokens, chunk.generation_tokens
        elif c["provider"] == "openai":
            model_name = c["openai_" + role]
            # До вызова используем консервативную оценку в байтах для BPE.
            if len(json.dumps(messages, ensure_ascii=False).encode()) + 96 + limit > self.remaining:
                raise Limit("Недостаточно бюджета токенов")
            headers = {}
            if os.getenv("OPENAI_API_KEY"):
                headers["Authorization"] = "Bearer " + os.environ["OPENAI_API_KEY"]
            r = httpx.post(c["openai_url"].rstrip("/") + "/chat/completions", headers=headers,
                           json=dict(model=model_name, messages=messages, temperature=0, max_tokens=limit),
                           timeout=60)
            r.raise_for_status()
            obj = r.json()
            reply = obj["choices"][0]["message"]["content"].strip()
            n_in, n_out = obj["usage"]["prompt_tokens"], obj["usage"]["completion_tokens"]
        else:
            raise ValueError("Неизвестный провайдер")
        self.record(name, {"temperature": 0, "max_tokens": limit, "messages": messages},
                    reply, start, n_in, n_out, model_name)
        return reply


if __name__ == "__main__":
    prepare_models()
