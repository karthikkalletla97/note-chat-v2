# Note Chat v2

A CRM assistant. You ask a question in plain English, and Claude decides which tools to call to
read notes, look up contacts, update a deal or create a task.

Three agents share the work: one plans, one looks things up, and one prepares changes. Nothing is saved until you approve it.

Built with Python, FastAPI, LangGraph, SQLAlchemy, Postgres with pgvector, Redis and the Claude API. The search models run locally.

## Run it in the browser

On GitHub, choose Code, then Codespaces, then "Create codespace on main". Enter your Claude API key
when asked. Setup installs everything and adds sample customers. When it finishes, run this in the
terminal:

```
uv run uvicorn app.main:app --reload --host 0.0.0.0
```

Open the link it offers for port 8000 to see the chat page. Keep the port private, because there is no
login. Stop the codespace
when you are done, so it doesn't use up your free hours.

## Run it on your own computer

You need [uv](https://docs.astral.sh/uv/), Docker and a Claude API key. Copy `.env.example` to
`.env` and put your key in it. Then:

```
docker compose up -d --wait
uv run python -m app.seed
uv run uvicorn app.main:app --reload
```

Open http://localhost:8000 for the chat page, or http://localhost:8000/docs for the API.

## Try it

Ask on the chat page:

- What is John's budget?
- Compare John and Jane.
- Move Jane to negotiation and remind me to send her pricing on Friday.

A change waits for you with Approve and Cancel buttons. "How it got there" shows the plan and every
tool call. Through the API it's the same: `POST /chat` returns an `approval_id`, and
`POST /approvals/{approval_id}` takes `{"approve": true}` or `false`.

The default model is Claude Opus 5.6, which requires 30 day data retention on your Claude account.
Set `CLAUDE_MODEL` in `.env` to use another one.

## Use it from another AI app (MCP)

The same tools are available over MCP, so an AI app such as VS Code Copilot or Claude Code can use
them. See it work without any AI:

```
uv run python examples/mcp_client.py
```

`.mcp.json` tells those apps how to start the server. In VS Code, open the Command Palette, run
"Chat: Open Customizations", choose MCP Servers and start `note-chat`. Then ask the chat "Use
note-chat to find Jane's company". The app brings its own model, so this doesn't use your Claude
API key.

## See what the agents did (LangSmith)

Add `LANGSMITH_API_KEY=...` to `.env` and restart. Each question then shows up in the `note-chat-v2`
project on smith.langchain.com, with every agent and Claude call. Card numbers, SSNs, emails and
phone numbers are removed first. Names and the rest of the note text are not, so use sample data.

## After pulling new code

If the tables changed, rebuild the sample data. This deletes everything in the database:

```
uv sync
uv run python -m app.seed --reset
```

The first run downloads two small search models, about 150 MB.

## Test it

```
uv run pytest
```

Tests use a real Postgres, a fake Claude and fake search models, so they cost nothing.

## Evaluate it

```
uv run python -m evals.run            # compares four kinds of search, free
uv run python -m evals.run --answers  # full answers, calls Claude 100+ times and costs money
```

## Not built yet

Login, memory between messages, and AWS deployment. Changes made through the MCP server are saved right away, because
there the app that connects is the one that asks you.

How it works and why: [WALKTHROUGH.md](WALKTHROUGH.md)
