from __future__ import annotations

import json
import uuid
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
)
log = logging.getLogger(__name__)


import os

OLLAMA_URL  = os.getenv("OLLAMA_URL",  "http://localhost:11434")
MODEL       = os.getenv("MODEL_NAME",  "llama3.2:3b")
OUTPUT_FILE = Path(os.getenv("OUTPUT_FILE", "sub_queries.json"))
MAX_TURNS   = int(os.getenv("MAX_TURNS", "10"))

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": (
                "Search for factual or conceptual information on any topic. "
                "Use this when you need to look up definitions, facts, or background knowledge."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query string",
                    },
                    "topic_area": {
                        "type": "string",
                        "description": "Broad topic area e.g. 'science', 'history', 'finance'",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_database",
            "description": (
                "Query structured data or records. Use when you need numbers, "
                "lists, statistics, or any data that would live in a database."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language description of what data is needed",
                    },
                    "filters": {
                        "type": "object",
                        "description": 'Optional key-value filters e.g. {"year": 2024}',
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_realtime_data",
            "description": (
                "Fetch current or recent data like prices, news, weather, or live stats. "
                "Use when information needs to be up-to-date."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "What real-time data to fetch",
                    },
                    "source": {
                        "type": "string",
                        "description": "Preferred source e.g. 'news', 'market', 'weather'",
                    },
                },
                "required": ["query"],
            },
        },
    },
]


def execute_tool(tool_name: str, args: dict) -> str:
    query = args.get("query", "")
    ts    = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stubs = {
        "search_knowledge_base": (
            f"[KB Result] Found relevant information about: '{query}'. "
            "Multiple sources confirm this topic has significant depth."
        ),
        "query_database": (
            f"[DB Result] Retrieved 42 records matching: '{query}'. "
            "Top results include aggregated statistics and entity details."
        ),
        "fetch_realtime_data": (
            f"[Live Result] Current data for '{query}' fetched successfully. "
            f"Latest timestamp: {ts}. Data appears nominal."
        ),
    }
    return stubs.get(tool_name, f"[Result] Executed {tool_name} with args: {args}")


def load_store() -> dict:
    if OUTPUT_FILE.exists():
        with open(OUTPUT_FILE, "r") as f:
            return json.load(f)
    return {"sessions": []}


def append_session(session: dict) -> None:
    store = load_store()
    store["sessions"].append(session)
    with open(OUTPUT_FILE, "w") as f:
        json.dump(store, f, indent=2, default=str)
    log.info("Saved session %s to %s (total: %d)", session["session_id"], OUTPUT_FILE, len(store["sessions"]))

async def call_ollama(messages: list[dict]) -> dict:
    payload = {"model": MODEL, "messages": messages, "tools": TOOLS, "stream": False}
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Ollama error {resp.status_code}: {resp.text[:300]}")
    return resp.json()


def unwrap_if_schema(value: Any, field_name: str) -> str | None:
    """
    Ollama schema-echo bug: some model versions return the parameter schema dict
    e.g. {"type": "string", "description": "actual query text", "topic_area": "..."}
    instead of the plain string value. This unwraps it.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        # The real query text is usually in "description" when the schema is echoed
        for key in ("description", "value", "default", "query", "text"):
            candidate = value.get(key)
            if isinstance(candidate, str) and len(candidate) > 3:
                log.warning("Schema-echo bug on field %r — extracted from key %r: %r", field_name, key, candidate)
                return candidate
        # Last resort: any string value longer than 3 chars
        for v in value.values():
            if isinstance(v, str) and len(v) > 3:
                log.warning("Schema-echo bug on field %r — extracted fallback: %r", field_name, v)
                return v
    return None


def extract_query_text(tool_name: str, args: dict) -> str:
    """Pull the human-readable sub-query string from tool arguments."""
    for field in ("query", "q", "search_term"):
        raw = args.get(field)
        if raw is not None:
            result = unwrap_if_schema(raw, field)
            if result:
                return result
    # Fallback: first string value in args
    for v in args.values():
        result = unwrap_if_schema(v, "?")
        if result:
            return result
    return json.dumps(args)


async def run_query(user_query: str, model_override: str | None = None) -> dict:
    """
    ReAct loop:
      1. Send user query to the model with tools available.
      2. Each tool_call -> intercept -> store as a sub-query record.
      3. Execute tool (stub) -> feed result back to model.
      4. Repeat until model returns a final text answer.
      5. Return the full session record.
    """
    session_id   = str(uuid.uuid4())
    parent_qid   = str(uuid.uuid4())
    started_at   = datetime.now(timezone.utc).isoformat()
    messages: list[dict] = [{"role": "user", "content": user_query}]
    sub_queries: list[dict] = []
    call_order   = 0
    log.info("Session %s — query: %r", session_id, user_query[:120])

    messages.insert(0, {
        "role": "system",
        "content": (
            "You are a query decomposition engine. "
            "For the user question, call a SEPARATE tool for EACH distinct sub-topic or entity. "
            "Call all tools now in one response. Do not write any text — only tool calls."
        ),
    })

    log.info("Calling Ollama for sub-query decomposition...")
    response   = await call_ollama(messages)
    msg        = response.get("message", {})
    tool_calls = msg.get("tool_calls", [])

    for tc in tool_calls:
        call_order += 1
        fn        = tc.get("function", {})
        tool_name = fn.get("name", "unknown")
        raw_args  = fn.get("arguments", {})

        if isinstance(raw_args, str):
            try:
                raw_args = json.loads(raw_args)
            except json.JSONDecodeError:
                raw_args = {"raw": raw_args}

        extracted = extract_query_text(tool_name, raw_args)
        sq_id     = str(uuid.uuid4())
        log.info("  [%d] %s -> %r", call_order, tool_name, extracted)

        sub_queries.append({
            "id":              sq_id,
            "parent_query_id": parent_qid,
            "session_id":      session_id,
            "call_order":      call_order,
            "tool_name":       tool_name,
            "tool_arguments":  raw_args,
            "extracted_query": extracted,
            "execution_ms":    0,
            "created_at":      datetime.now(timezone.utc).isoformat(),
        })

    log.info("Decomposed into %d sub-queries.", call_order)

    session = {
        "session_id":        session_id,
        "parent_query_id":   parent_qid,
        "model":             model_override or MODEL,
        "user_query":        user_query,
        "total_sub_queries": len(sub_queries),
        "started_at":        started_at,
        "finished_at":       datetime.now(timezone.utc).isoformat(),
        "sub_queries":       sub_queries,
    }
    return session


#Pydantic models for request/response validation and documentation
class DecomposeRequest(BaseModel):
    query: str
    model: str | None = None


class SubQueryRecord(BaseModel):
    id: str
    call_order: int
    tool_name: str
    extracted_query: str
    execution_ms: int


class DecomposeResponse(BaseModel):
    subqueries: list[str]                            # plain list for the Chrome extension sidebar
    llama_used: str
    session_id: str
    total_sub_queries: int
    sub_query_records: list[SubQueryRecord] | None = None   # full detail (debug)



app = FastAPI(
    title="LLM Fan-Out Query Decomposer",
    version="2.0.0",
    description="Multi-tool ReAct sub-query extractor via Llama tool calling.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "model": MODEL, "ollama_url": OLLAMA_URL}


@app.post("/decompose", response_model=DecomposeResponse)
async def decompose(req: DecomposeRequest) -> DecomposeResponse:
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query must not be empty.")

    session = await run_query(req.query, req.model)

    if not session["sub_queries"]:
        raise HTTPException(
            status_code=500,
            detail="Model produced no sub-queries. Check Ollama logs.",
        )

    append_session(session)

    return DecomposeResponse(
        subqueries=[sq["extracted_query"] for sq in session["sub_queries"]],
        llama_used=session["model"],
        session_id=session["session_id"],
        total_sub_queries=session["total_sub_queries"],
        sub_query_records=[
            SubQueryRecord(
                id=sq["id"],
                call_order=sq["call_order"],
                tool_name=sq["tool_name"],
                extracted_query=sq["extracted_query"],
                execution_ms=sq["execution_ms"],
            )
            for sq in session["sub_queries"]
        ],
    )


@app.get("/sessions")
async def list_sessions() -> dict:
    """Return all stored sessions from sub_queries.json."""
    return load_store()