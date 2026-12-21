from mcp.server import MCPServer

mcp = MCPServer("Weather", log_level=None)


@mcp.tool()
def weather(city: str) -> str:
    """Get the weather for a city."""
    return f"The weather in {city} is sunny."
