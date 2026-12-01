"""The Modelfile setting: a model built in Ollama from FROM <chosen model> plus the operator's prompt, used by the node."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from lorapedia import safety
from lorapedia.api import create_app
from lorapedia.config import Settings
from lorapedia.embed import HashEmbedder
from lorapedia.engine import Engine
from lorapedia.llm.openai_compat import LLMError, OpenAICompatLLM
from lorapedia.ollama import modelfile_name

OLLAMA = "http://ollama.test/v1"


class FakeOllama:
    """Records what it was asked and answers like Ollama: /api/create, /api/delete, /v1/chat/completions."""

    def __init__(self, models=("lorapedia-llama3.2-3b", "llama3.2:3b"), create_error=None, create_status=200):
        self.models, self.create_error, self.create_status = set(models), create_error, create_status
        self.created, self.deleted, self.chats = [], [], []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        if request.url.path == "/api/create":
            self.created.append(body)
            if self.create_status != 200:
                return httpx.Response(self.create_status, json={"error": self.create_error or "boom"})
            self.models.add(body["model"])
            return httpx.Response(200, json={"status": "success"})
        if request.url.path == "/api/delete":
            self.deleted.append(body)
            self.models.discard(body["model"])
            return httpx.Response(200)
        if request.url.path == "/v1/chat/completions":
            self.chats.append(body)
            if body["model"] not in self.models:
                return httpx.Response(404, json={"error": "model not found"})
            return httpx.Response(200, json={"choices": [{"message": {"content": f"answer from {body['model']}"}}]})
        return httpx.Response(404)


def app_with(tmp_path, fake, **settings):
    app = create_app(str(tmp_path), embedder=HashEmbedder(), radio_options={"port_lister": lambda: [], "poll_s": 60, "http_transport": httpx.MockTransport(fake)})
    c = TestClient(app, base_url="http://localhost")
    c.__enter__()
    base = {**c.get("/api/settings").json(), "llm_base_url": OLLAMA, "llm_backend": "openai", "llm_model": "llama3.2:3b", **settings}
    assert c.put("/api/settings", json=base).status_code == 200
    return c


def test_the_name_comes_from_the_base_model():
    assert modelfile_name("llama3.2:3b") == "lorapedia-llama3.2-3b"
    assert modelfile_name("Qwen2.5:7B-Instruct") == "lorapedia-qwen2.5-7b-instruct"
    assert modelfile_name("hf.co/org/Model:Q4") == "lorapedia-hf.co-org-model-q4"
    assert modelfile_name("???") == "lorapedia-model"


def test_building_asks_ollama_for_from_plus_system_with_the_security_rules(tmp_path):
    fake = FakeOllama()
    c = app_with(tmp_path, fake)
    r = c.post("/api/model/modelfile", json={"prompt": "  Answer like a pirate.  "})
    assert r.status_code == 200
    (made,) = fake.created
    assert made["from"] == "llama3.2:3b" and made["model"] == "lorapedia-llama3.2-3b" and made["stream"] is False
    assert made["system"].startswith("Answer like a pirate.") and made["system"].endswith(safety.SECURITY_RULES)
    s = r.json()
    assert (s["modelfile_prompt"], s["modelfile_model"], s["modelfile_base"]) == ("Answer like a pirate.", "lorapedia-llama3.2-3b", "llama3.2:3b")
    assert c.get("/api/settings").json()["modelfile_model"] == "lorapedia-llama3.2-3b"  # saved


def test_a_failed_build_changes_nothing_and_says_why(tmp_path):
    c = app_with(tmp_path, FakeOllama(create_status=400, create_error="unknown model 'nope'"))
    r = c.post("/api/model/modelfile", json={"prompt": "Be brief."})
    assert r.status_code == 502 and "unknown model" in r.json()["detail"]
    assert c.get("/api/settings").json()["modelfile_model"] == ""


def test_bad_prompts_and_the_demo_model_are_refused(tmp_path):
    c = app_with(tmp_path, FakeOllama())
    assert c.post("/api/model/modelfile", json={"prompt": "   "}).status_code == 400
    assert c.post("/api/model/modelfile", json={"prompt": "x" * 4001}).status_code == 400
    c2 = app_with(tmp_path / "2", FakeOllama(), llm_backend="mock")
    assert c2.post("/api/model/modelfile", json={"prompt": "Be brief."}).status_code == 400


def test_removing_goes_back_and_deletes_the_built_model(tmp_path):
    fake = FakeOllama()
    c = app_with(tmp_path, fake)
    c.post("/api/model/modelfile", json={"prompt": "Be brief."})
    s = c.delete("/api/model/modelfile").json()
    assert s["modelfile_model"] == "" and s["modelfile_prompt"] == "" and s["modelfile_base"] == ""
    assert fake.deleted == [{"model": "lorapedia-llama3.2-3b"}]


# ---- the node uses it ------------------------------------------------------------------------------------------------------------------------


def llm_for(fake, **kw):
    s = Settings(llm_base_url=OLLAMA, llm_model="llama3.2:3b", **kw)
    real = OpenAICompatLLM(lambda: s)
    import lorapedia.llm.openai_compat as mod
    orig = mod.httpx.AsyncClient
    mod.httpx.AsyncClient = lambda **kwargs: orig(transport=httpx.MockTransport(fake), **{k: v for k, v in kwargs.items() if k != "transport"})
    return real, s, lambda: setattr(mod.httpx, "AsyncClient", orig)


@pytest.fixture
def restore():
    undo = []
    yield undo
    for u in undo:
        u()


async def test_an_active_built_model_is_asked_with_no_system_message(restore):
    fake = FakeOllama()
    llm, s, undo = llm_for(fake, modelfile_prompt="Be brief.", modelfile_model="lorapedia-llama3.2-3b", modelfile_base="llama3.2:3b")
    restore.append(undo)
    assert s.modelfile_active and Engine._answer_system(s) == ""
    out = await llm.generate(Engine._answer_system(s), "hi", temperature=0.2, max_tokens=50)
    assert out == "answer from lorapedia-llama3.2-3b"
    assert [m["role"] for m in fake.chats[0]["messages"]] == ["user"]


async def test_other_calls_keep_their_own_system_prompt_even_with_a_built_model(restore):
    fake = FakeOllama()
    llm, s, undo = llm_for(fake, modelfile_prompt="Be brief.", modelfile_model="lorapedia-llama3.2-3b", modelfile_base="llama3.2:3b")
    restore.append(undo)
    await llm.generate("Some other prompt", "hi", temperature=0.2, max_tokens=50)
    assert fake.chats[0]["model"] == "llama3.2:3b" and fake.chats[0]["messages"][0] == {"role": "system", "content": "Some other prompt"}


async def test_without_a_built_model_the_prompt_is_sent_as_before(restore):
    fake = FakeOllama()
    llm, s, undo = llm_for(fake)
    restore.append(undo)
    assert not s.modelfile_active
    system = Engine._answer_system(s)
    assert system.startswith(s.system_prompt) and system.endswith(safety.SECURITY_RULES)
    await llm.generate(system, "hi", temperature=0.2, max_tokens=50)
    assert fake.chats[0]["model"] == "llama3.2:3b" and fake.chats[0]["messages"][0]["role"] == "system"


def test_a_built_model_from_another_base_is_not_used():
    assert not Settings(llm_model="qwen2.5:7b", modelfile_model="lorapedia-llama3.2-3b", modelfile_base="llama3.2:3b").modelfile_active
    assert not Settings(llm_backend="mock", modelfile_model="m", modelfile_base="llama3.2:3b").modelfile_active
    assert not Settings(modelfile_model="", modelfile_base="llama3.2:3b").modelfile_active


async def test_a_missing_built_model_falls_back_to_the_base_with_the_same_prompt(restore):
    fake = FakeOllama(models=("llama3.2:3b",))  # the built one is gone
    llm, s, undo = llm_for(fake, modelfile_prompt="Be brief.", modelfile_model="lorapedia-llama3.2-3b", modelfile_base="llama3.2:3b")
    restore.append(undo)
    out = await llm.generate("", "hi", temperature=0.2, max_tokens=50)
    assert out == "answer from llama3.2:3b"
    retry = fake.chats[-1]["messages"][0]
    assert retry["role"] == "system" and retry["content"].startswith("Be brief.") and retry["content"].endswith(safety.SECURITY_RULES)


async def test_a_missing_base_model_still_gives_the_pull_hint(restore):
    llm, s, undo = llm_for(FakeOllama(models=()))
    restore.append(undo)
    with pytest.raises(LLMError, match="ollama pull"):
        await llm.generate("sys", "hi", temperature=0.2, max_tokens=50)
