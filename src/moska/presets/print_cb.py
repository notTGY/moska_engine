def print_cb(x):
    if "session_update" in x and x["session_update"] == "agent_message_chunk":
        event = x["content"]
        if event.type == "content.delta":
            print(f"\033[96m{event.delta}\033[0m", end="", flush=True)
        elif event.type == "content.done":
            print()
            print()
    elif "update" in x:
        if x["update"]["session_update"] == "tool_results":
            print("\033[35mTool result:", x["update"]["content"], "\033[0m")
        elif x["update"]["session_update"] == "agent_message_chunk":
            content = x["update"]["content"]
            text = getattr(getattr(content, "content", None), "text", None)
            if text:
                print(f"\033[96m{text}\033[0m", end="", flush=True)
            else:
                print("\033[33mFrom worker:", x, "\033[0m")
        elif x["update"]["session_update"] == "error":
            print("\033[31mError:", x["update"]["content"], "\033[0m")
