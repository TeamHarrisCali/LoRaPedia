"""User-editable settings. Everything here is editable from the UI, not just env vars."""

import os
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# Where Ollama lives on first run. docker-compose sets this to http://ollama:11434. Once settings are saved
# (from the UI) the saved values win.
OLLAMA_URL = os.environ.get("LORAPEDIA_OLLAMA_URL", "http://localhost:11434").rstrip("/")

DEFAULT_SYSTEM_PROMPT = (
    "You answer questions using ONLY the provided context. Be factual and direct. "
    "No preamble, no markdown, no emoji, plain ASCII where possible. "
    "If the context does not support an answer, reply exactly: not found."
)


class Settings(BaseModel):
    # Radio connection. "auto" uses a single USB device if one is plugged in, else the simulator.
    radio_method: Literal["auto", "simulator", "serial", "tcp", "ble"] = "auto"
    radio_address: str = ""  # serial port path, TCP host, or BLE address; empty = auto-detect

    # Trigger. LoRaPedia answers DIRECT MESSAGES ONLY and never posts to a public channel: that is not a setting. (An older settings
    # file may still hold trigger_mode / channel_index; they are ignored.) The prefixes are optional in a direct message and are removed
    # when present ("?what is a quasar", "!wiki quasar").
    trigger_prefixes: list[str] = ["?", "!wiki"]
    hop_limit: int = Field(3, ge=1, le=7)
    allowlist: list[str] = []  # empty = everyone allowed
    blocklist: list[str] = []
    # Extra names the web UI may be opened by (the Host check refuses other names with dots; addresses, localhost and .local/.lan names always work).
    allowed_hosts: list[str] = Field(default_factory=list, max_length=20)
    # Per-node limits (the Limits page): how many questions one node may ask per day, on top of the rate limit. Commands such as ?ping and
    # ?stats do not count. 0 = no limit. A node can have its own number (0 = no limit for that node) in node_daily_limits.
    daily_limit_default: int = Field(0, ge=0, le=1000)
    node_daily_limits: dict[str, int] = {}

    # Byte budget / multi-part
    byte_limit: int = Field(200, ge=50, le=233)
    multipart_enabled: bool = True  # split long answers into "(i/n)" parts when needed
    max_parts: int = Field(3, ge=1, le=9)  # admin cap on parts per answer
    auto_send_parts: bool = True  # False: send part 1, rest on "?more"
    send_delay_s: float = Field(5.0, ge=0, le=120)  # airtime courtesy between sends
    # A split answer goes out one message at a time: the next part is sent only after the radio reports the previous one delivered. If no acknowledgement
    # arrives within ack_wait_s (or it failed), the rest is held for ?more instead of being sent into the void.
    wait_for_ack: bool = True
    ack_wait_s: int = Field(60, ge=5, le=300)
    # A part of a split answer that is not acknowledged is sent again, up to send_retries more times, each time with the hop limit raised by retry_hop_step
    # (never above 7) so a message that could not find its way gets further through the mesh. Only while wait_for_ack is on; 0 = never resend.
    send_retries: int = Field(2, ge=0, le=5)
    retry_hop_step: int = Field(1, ge=0, le=3)
    # When the library has nothing (after a second search with better words), answer from the model's memory, marked as a guess. Also while indexing is unfinished.
    ai_fallback: bool = True
    # When the first search finds little, or the model says the passages do not help, ask the model for better search words ("I broke my arm, what do I
    # do?" -> "fracture bone first aid splint") and look again before giving up on the library. One extra short model call, only when needed.
    query_rewrite: bool = True
    # A question that compares things ("which is smarter: a bird or a fish?") is looked up one topic at a time, and the model weighs what the library says about each
    # and reaches a short reasoned answer, instead of searching the whole sentence and finding nothing.
    reason_across_topics: bool = True
    # Put the article an answer came from at the end of the reply, e.g. "[src:Quasar]" (about 15 bytes of airtime). Off: the source is only in the Live Feed.
    # "?source" always lists the sources of the asker's last answer.
    source_tag: bool = True

    # How the web interface shows temperatures and distances. The data itself is always kept in Celsius and kilometres.
    temperature_unit: Literal["C", "F"] = "C"
    distance_unit: Literal["km", "mi"] = "km"
    # Street-map background on the Map page. Off: a plain offline grid and nothing is ever fetched. On: this server downloads the tiles
    # being looked at from OpenStreetMap (see maptiles.py) and keeps them.
    map_tiles: bool = False

    # Mesh AI. Questions about the mesh itself (nodes nearby, batteries, sensors...) are answered from mesh.db by fixed lookups, not by the model.
    mesh_questions: bool = True
    # Follow-up questions: each person's last few exchanges are kept in memory (never on disk) this long after their last question. 0 = off.
    memory_hours: int = Field(24, ge=0, le=168)

    # Operator messaging (the Messages page): messages you type yourself. After you write to a node, what it sends back (unless it starts with
    # a trigger prefix) is shown to you instead of being answered by the AI, for this many minutes (0 = off). A post to a PUBLIC channel is
    # off until you turn it on; the AI can never post publicly, whatever these say.
    operator_chat_minutes: int = Field(30, ge=0, le=1440)
    operator_public_post: bool = False
    # The Radio settings page can look at the radio's own settings always; CHANGING them (region, role, name, position...) is off until you
    # turn it on, because a wrong value can cut the radio off from the mesh or be illegal where you are.
    operator_radio_config: bool = False

    # What the radio hears of the rest of the mesh (nodes, positions, telemetry, signal), kept in mesh.db. Never message content.
    mesh_record: bool = True
    mesh_retention_days: int = Field(30, ge=1, le=365)

    # Backups of the settings and question log (see backups.py)
    auto_backup: bool = True  # one a day while running
    backup_keep: int = Field(7, ge=1, le=60)  # how many automatic ones to keep

    # Rate limiting / queue
    queue_when_limited: bool = True  # hold a too-soon question and answer it on its turn, not reply "busy"
    max_queued_per_node: int = Field(3, ge=1, le=10)  # most questions one node may have waiting
    ack_queued: bool = True  # send a short "queued, answer in ~Ns" so the asker knows it was received
    # Spam guard. A message that arrives before its sender's timer (the rate limit window) has run out is a "strike" (probable spam). The first strike of a
    # burst is answered with "Slow down"; `spam_strikes` strikes inside `spam_window_s` put the sender on a timeout: they get one notice and are then not answered at all.
    spam_guard: bool = True
    spam_strikes: int = Field(5, ge=2, le=50)
    spam_window_s: int = Field(60, ge=10, le=3600)
    spam_timeout_min: int = Field(10, ge=1, le=1440)
    spam_warn: bool = True
    spam_lift_notice: bool = True  # tell the sender when the timeout is over (once, by direct message)
    rate_limit_queries: int = Field(1, ge=0)
    rate_limit_window_s: int = Field(60, ge=1)
    queue_max: int = Field(20, ge=1)

    # Updates (Settings -> Updates). The checks are the only things LoRaPedia does online without being asked.
    update_channel: Literal["stable", "beta"] = "stable"  # "beta": also receive pre-releases (vX.Y.Z-beta.N) from the beta branch
    update_check: bool = True           # look for a new LoRaPedia release on GitHub about once a day
    auto_update: bool = True            # apply it when the node is quiet (Docker installs with the updater only)
    wikipedia_update_check: bool = True    # look for a newer edition of each installed Wikipedia package
    wikipedia_auto_update: bool = True     # download and index it when the disk allows and the node is quiet

    # Models. Defaults assume a local Ollama; any OpenAI-compatible server works for the LLM.
    llm_backend: Literal["openai", "mock"] = "openai"  # "mock" = no model, for demos/UI testing
    llm_base_url: str = f"{OLLAMA_URL}/v1"
    llm_model: str = "llama3.2:3b"
    embed_backend: Literal["ollama", "hash"] = "ollama"  # "hash" = no model, keyword-style vectors
    embed_base_url: str = OLLAMA_URL
    embed_model: str = "nomic-embed-text"

    # Generation
    top_k: int = Field(4, ge=1, le=20)
    temperature: float = Field(0.2, ge=0, le=2)
    max_tokens: int = Field(160, ge=16, le=1024)
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    # A real Ollama model built from a Modelfile: FROM <llm_model> plus this prompt (the Model page, "Modelfile"). Set by the build button, not typed.
    modelfile_prompt: str = Field("", max_length=4000)
    modelfile_model: str = ""  # the name Ollama knows it by
    modelfile_base: str = ""  # the model it was built from: changing llm_model makes the built one stale, and it is then not used

    @property
    def modelfile_active(self) -> bool:
        return bool(self.modelfile_model) and self.modelfile_base == self.llm_model and self.llm_backend == "openai"

    @field_validator("allowed_hosts")
    @classmethod
    def _clean_hosts(cls, v: list[str]) -> list[str]:
        out = []
        for h in v:
            h = h.strip().lower()
            if h and not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", h):
                raise ValueError(f"{h!r} is not a host name")
            if h and h not in out:
                out.append(h)
        return out

    @field_validator("node_daily_limits")
    @classmethod
    def _node_limits(cls, limits: dict[str, int]) -> dict[str, int]:
        for node, cap in limits.items():
            if not re.fullmatch(r"![0-9a-f]{8}", node):
                raise ValueError(f"'{node[:20]}' is not a node id (like !a1b2c3d4).")
            if not 0 <= cap <= 1000:
                raise ValueError("A daily limit must be between 0 and 1000.")
        return limits

    def daily_cap(self, node_id: str) -> int:
        """The most questions this node may ask today (0 = no limit): its own number if it has one, else the default."""
        return self.node_daily_limits.get(node_id, self.daily_limit_default)

    @property
    def effective_max_parts(self) -> int:
        return self.max_parts if self.multipart_enabled else 1
