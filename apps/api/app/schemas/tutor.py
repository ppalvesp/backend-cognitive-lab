from typing import Literal

from pydantic import BaseModel, Field

TutorProvider = Literal["ollama_local", "openrouter_rag", "deterministic_rag"]


class TutorChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=3000)


class TutorChatRequest(BaseModel):
    node_slug: str = Field(min_length=1, max_length=120)
    unit_type: str = Field(default="worked_example", max_length=40)
    focus_term: str | None = Field(default=None, max_length=120)
    question: str = Field(min_length=2, max_length=1200)
    history: list[TutorChatTurn] = Field(default_factory=list, max_length=12)


class TutorCitationRead(BaseModel):
    slug: str
    stack: str
    title: str
    source_name: str
    source_url: str
    score: float


class TutorChatResponse(BaseModel):
    answer: str
    provider: TutorProvider
    model_used: str
    socratic_mode: bool
    mcp_tools_used: list[str]
    citations: list[TutorCitationRead]
    follow_up_suggestions: list[str]


class TutorRuntimeStatusResponse(BaseModel):
    ollama_reachable: bool
    ollama_base_url: str
    configured_chat_model: str
    configured_embed_model: str
    installed_ollama_models: list[str]
    active_provider: TutorProvider
    indexed_doc_chunks: int
    mcp_server_name: str
    mcp_tools: list[str]
