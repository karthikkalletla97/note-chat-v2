"""A tiny MCP client, to see the protocol work without any AI.  Run: uv run python examples/mcp_client.py

It starts our server the same way an AI app does, asks what tools it has and calls one.
"""

import asyncio
import sys

from mcp import Client, StdioServerParameters

SERVER = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"])


async def main() -> None:
    async with Client(SERVER) as client:
        print("Tools the server offers:")
        for tool in (await client.list_tools()).tools:
            kind = "reads" if tool.annotations.read_only_hint else "CHANGES DATA"
            print(f"  {tool.name:<15} {kind}")

        print("\nCalling find_contacts with text = Jane:")
        result = await client.call_tool("find_contacts", {"text": "Jane"})
        print(f"  {result.content[0].text}")


if __name__ == "__main__":
    asyncio.run(main())
