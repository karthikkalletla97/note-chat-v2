"""The same tools, offered over MCP, so any MCP client can use them: VS Code, Claude and others.

The client starts this program and talks to it through stdin and stdout. There is no agent loop here,
because the client brings its own model. This file only answers two questions: which tools are there,
and what happens when one is called.

Run: uv run python -m app.mcp_server   (normally the client runs this for you)
"""

import asyncio

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from app.db import SessionLocal, create_tables
from app.tools import TOOLS, run_tool


async def list_tools(_ctx, _params) -> types.ListToolsResult:
    tools = [
        types.Tool(
            name=name,
            description=tool.description,
            input_schema=tool.input_model.model_json_schema(),
            # Tells the client which tools are safe, so it can ask the user before the others.
            annotations=types.ToolAnnotations(read_only_hint=not tool.changes_data),
        )
        for name, tool in TOOLS.items()
    ]
    return types.ListToolsResult(tools=tools)


async def call_tool(_ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
    async with SessionLocal() as session:
        output, is_error = await run_tool(session, params.name, params.arguments or {})
    content = [types.TextContent(type="text", text=output)]
    return types.CallToolResult(content=content, is_error=is_error)


server = Server("note-chat", on_list_tools=list_tools, on_call_tool=call_tool)


async def main() -> None:
    await create_tables()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
