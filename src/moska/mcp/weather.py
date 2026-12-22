from mcp.server import MCPServer

weather_mcp = MCPServer("Weather", log_level=None)


@weather_mcp.tool()
def weather(city: str) -> str:
    """Get the weather for a city."""
    return f"The weather in {city} is sunny."
