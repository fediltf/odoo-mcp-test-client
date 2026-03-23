import base64
import json
import os
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from langchain_classic.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.messages import HumanMessage, AIMessage, BaseMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_mcp_adapters.client import MultiServerMCPClient

load_dotenv(override=True)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── In-memory session store: session_id → list of LangChain messages ──────────
sessions: dict[str, list[BaseMessage]] = {}

# ── Shared MCP client & tools (initialized on startup) ───────────────────────
mcp_client: Optional[MultiServerMCPClient] = None
tools: list = []
llm: Optional[ChatGoogleGenerativeAI] = None


@app.on_event("startup")
async def startup():
    global mcp_client, tools, llm

    mcp_client = MultiServerMCPClient({
        "odoo": {
            "url": "http://localhost:8765/sse",
            "transport": "sse",
            "headers": {"Authorization": f"Bearer {os.environ.get('API_KEY', '')}"},
        }
    })

    tools = await mcp_client.get_tools()
    print(f"[startup] Tools loaded: {[t.name for t in tools]}")

    llm = ChatGoogleGenerativeAI(model=os.environ.get('LLM_MODEL_NAME', 'gemini-3.1-flash-lite-preview'))


def build_executor() -> AgentExecutor:
    """Build a fresh AgentExecutor (prompt is stateless; memory injected per call)."""
    prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            """You are a helpful Odoo ERP assistant.
            ## CRITICAL SAFETY RULES:
            Before calling `odoo_unlink`, `odoo_write`, or `odoo_execute_method`, YOU MUST ASK THE USER FOR PERMISSION first. 
            Explain exactly what you are about to do (e.g., "I am going to delete partner ID 5. Should I proceed?").
            Do NOT call the tool until the user replies with a clear "yes" or "proceed" in their next message.
            ## When creating records:
              1. Call odoo_get_fields to discover the model's fields.
              2. Call odoo_create with the correct values.
              3. Report the newly created record ID.
            Never stop after step 1. Always complete all three steps.
            "When passing 'values' to odoo_create, use a proper JSON object.""",
        ),
        MessagesPlaceholder("chat_history"),  # ← injected memory
        MessagesPlaceholder("input"),
        ("placeholder", "{agent_scratchpad}"),
    ])

    agent = create_tool_calling_agent(llm, tools, prompt)
    return AgentExecutor(
        agent=agent,
        tools=tools,
        verbose=False,
        handle_parsing_errors=True,
        max_iterations=10,
        max_execution_time=30
    )


# ── Image upload endpoint ─────────────────────────────────────────────────────
@app.post("/upload-image")
async def upload_image(file: UploadFile = File(...)):
    data = await file.read()
    b64 = base64.b64encode(data).decode("utf-8")
    media_type = file.content_type or "image/jpeg"
    return {"base64": b64, "media_type": media_type, "filename": file.filename}


# ── WebSocket chat endpoint ───────────────────────────────────────────────────
@app.websocket("/ws/{session_id}")
async def websocket_chat(websocket: WebSocket, session_id: str):
    await websocket.accept()

    if session_id not in sessions:
        sessions[session_id] = []

    executor = build_executor()

    try:
        while True:
            raw = await websocket.receive_text()
            payload = json.loads(raw)

            text: str = payload.get("text", "")
            image_b64: str | None = payload.get("image_base64")
            image_type: str = payload.get("image_media_type", "image/jpeg")

            # Build human message content
            if image_b64:
                human_content = [
                    {"type": "text", "text": text},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{image_type};base64,{image_b64}"
                        },
                    },
                ]
            else:
                human_content = text

            # Signal typing
            await websocket.send_text(json.dumps({"type": "typing"}))

            try:
                user_message = HumanMessage(content=human_content)
                result = await executor.ainvoke({
                    "input": [user_message],
                    "chat_history": sessions[session_id],
                })

                raw_output = result["output"]
                if isinstance(raw_output, list):
                    answer = "".join(
                        b if isinstance(b, str) else b.get("text", "")
                        for b in raw_output
                    )
                else:
                    answer = str(raw_output)

                # Persist to session memory
                sessions[session_id].append(HumanMessage(content=human_content))
                sessions[session_id].append(AIMessage(content=answer))

                await websocket.send_text(json.dumps({
                    "type": "message",
                    "text": answer,
                }))

            except Exception as e:
                await websocket.send_text(json.dumps({
                    "type": "error",
                    "text": f"Error: {str(e)}",
                }))

    except WebSocketDisconnect:
        print(f"[ws] Session {session_id} disconnected")


# ── Clear session history ─────────────────────────────────────────────────────
@app.delete("/session/{session_id}")
async def clear_session(session_id: str):
    sessions.pop(session_id, None)
    return {"cleared": True}


# ── Serve frontend ────────────────────────────────────────────────────────────
@app.get("/")
async def serve_ui():
    return FileResponse("index.html")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
