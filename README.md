# 🧪 Odoo MCP — Test Client

A minimal web-based chat UI to test your [Odoo MCP Server](https://github.com/fediltf/odoo-mcp-server) setup.
Built with FastAPI + WebSockets + LangChain + Gemini. No framework, no build step.

---

## Files

```
.
├── app.py        # FastAPI backend — WebSocket chat, session memory, image upload
├── index.html    # Single-page chat UI
├── .env          # Your credentials (see below)
└── requirements.txt
```

---

## Quickstart

### 1. Prerequisites

- Python 3.10+
- The [Odoo MCP Server](https://github.com/fediltf/odoo-mcp-server) running on `localhost:8765`

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Create `.env`

```env
GOOGLE_API_KEY=your_google_api_key_here
LLM_MODEL_NAME=gemini-3.1-flash-lite-preview
API_KEY=your_mcp_server_api_key_here
```

> `API_KEY` must match `MCP_API_KEY` in your MCP server `.env`.

### 4. Run

```bash
python app.py
```

Open **http://localhost:8000** in your browser.

---

## Usage

- Type any natural language question about your Odoo data and press Enter.
- Attach an image (e.g. a product photo) — it will be sent to Gemini alongside your message.
- Each browser tab gets its own isolated session with full conversation memory.
- To reset the conversation: refresh the page.

### Example prompts

```
List the 10 most recent sale orders with their totals
Show all customers in Tunisia
What products have stock below 5 units?
Create a new contact: name "Test Company", email "test@example.com"
```

---

## Notes

- Session history is stored **in memory** — it resets when the server restarts.
- The MCP server must be reachable at `http://localhost:8765/sse` before starting this app.
  If it's on a different host/port, update the URL in `app.py` under `startup()`.
- This is a **test client** — not intended for production use.
