"""Ollama model management (list, pull with progress). Local network only, no cloud APIs."""

import asyncio
import json
import re
import time
from typing import Any

import httpx

from .config import Settings


def native_base(s: Settings) -> str:
    """Ollama's native API root, derived from the OpenAI-compatible URL (".../v1")."""
    return s.llm_base_url.rstrip("/").removesuffix("/v1")


async def list_models(base: str, transport: httpx.AsyncBaseTransport | None = None) -> list[dict]:
    async with httpx.AsyncClient(timeout=5.0, transport=transport) as client:
        resp = await client.get(f"{base}/api/tags")
    resp.raise_for_status()
    return [{"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 2),
             "params": (m.get("details") or {}).get("parameter_size", "")} for m in resp.json().get("models", [])]


def modelfile_name(base: str) -> str:
    """The name of the model built from `base` and the operator's prompt: llama3.2:3b -> lorapedia-llama3.2-3b."""
    return "lorapedia-" + (re.sub(r"[^a-z0-9._-]+", "-", base.lower()).strip("-") or "model")


async def create_model(base: str, name: str, from_model: str, system: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Build `name` in Ollama: the Modelfile `FROM from_model` + `SYSTEM system`. Raises RuntimeError with a message fit to show."""
    try:
        async with httpx.AsyncClient(timeout=600.0, transport=transport) as client:
            resp = await client.post(f"{base}/api/create", json={"model": name, "from": from_model, "system": system, "stream": False})
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Cannot reach Ollama at {base}. Is it running? ({exc.__class__.__name__})") from exc
    if resp.status_code != 200:
        try:
            detail = resp.json().get("error", "")
        except Exception:
            detail = ""
        raise RuntimeError(detail or f"Ollama returned {resp.status_code}.")
    last = resp.text.strip().splitlines()[-1] if resp.text.strip() else "{}"
    try:
        msg = json.loads(last)
    except ValueError:
        msg = {}
    if msg.get("error"):
        raise RuntimeError(str(msg["error"]))


async def delete_model(base: str, name: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Best effort: remove a built model from Ollama."""
    try:
        async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
            await client.request("DELETE", f"{base}/api/delete", json={"model": name})
    except httpx.HTTPError:
        pass


class PullManager:
    """Runs `ollama pull` in the background and exposes progress for the UI to poll."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self._transport = transport
        self._tasks: dict[str, asyncio.Task] = {}

    def start(self, base: str, tag: str) -> dict:
        job = self.jobs.get(tag)
        if job and job["state"] == "running":
            return job
        job = self.jobs[tag] = {"tag": tag, "state": "running", "status": "starting", "completed": 0, "total": 0,
                                "error": None, "started": time.time()}
        self._tasks[tag] = asyncio.create_task(self._run(base, tag, job))
        return job

    async def wait(self, tag: str) -> None:
        await self._tasks[tag]

    async def _run(self, base: str, tag: str, job: dict) -> None:
        layers: dict[str, tuple[int, int]] = {}  # digest -> (completed, total)
        try:
            async with httpx.AsyncClient(timeout=None, transport=self._transport) as client:
                async with client.stream("POST", f"{base}/api/pull", json={"model": tag, "stream": True}) as resp:
                    if resp.status_code != 200:
                        raise RuntimeError(f"Ollama returned {resp.status_code}")
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        msg = json.loads(line)
                        if "error" in msg:
                            raise RuntimeError(msg["error"])
                        job["status"] = msg.get("status", job["status"])
                        if msg.get("digest") and msg.get("total"):
                            layers[msg["digest"]] = (msg.get("completed", 0), msg["total"])
                            job["completed"] = sum(c for c, _ in layers.values())
                            job["total"] = sum(t for _, t in layers.values())
            job["state"] = "done"
        except httpx.HTTPError as exc:
            job["state"], job["error"] = "error", f"Cannot reach Ollama at {base}. Is it running? ({exc.__class__.__name__})"
        except Exception as exc:
            job["state"], job["error"] = "error", str(exc)
