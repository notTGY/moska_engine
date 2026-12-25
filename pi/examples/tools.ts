import { fileURLToPath } from "node:url";
import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";
import { Agent } from "@earendil-works/pi-agent-core";
import { createModels } from "@earendil-works/pi-ai";

import { mcpToAgentTools } from "@/mcp/mcpToAgentTool";
import { createProvider, occThinking } from "@/utils/createProvider";

const client = new Client({ name: "Weather client", version: "1.0.0" });

const transport = new StdioClientTransport({
    command: "bun",
    args: ["run", fileURLToPath(new URL("../mcp/weather.ts", import.meta.url))],
});

await client.connect(transport);

try {
    const models = createModels();
    const provider = createProvider([occThinking]);
    models.setProvider(provider);
    const model = models.getModel("router", "occ-4b");
    if (!model) throw new Error("Model not found");

    const agent = new Agent({
        initialState: {
            systemPrompt: "You are a helpful assistant.",
            model,
            tools: await mcpToAgentTools(client),
        },
        streamFn: models.streamSimple.bind(models),
    });

    agent.subscribe((event) => {
        if (event.type === "message_update" && event.assistantMessageEvent.type === "thinking_delta") {
            process.stdout.write("\x1b[32m");
            process.stdout.write(event.assistantMessageEvent.delta);
            process.stdout.write("\x1b[0m");
        }
        if (event.type === "message_update" && event.assistantMessageEvent.type === "text_delta") {
            process.stdout.write(event.assistantMessageEvent.delta);
        }
        if (event.type === "tool_execution_start") {
            process.stdout.write(`\n\x1b[35mTool ${event.toolName}: ${JSON.stringify(event.args)}\x1b[0m\n`);
        }
        if (event.type === "tool_execution_end") {
            process.stdout.write(`\x1b[35mTool result: ${JSON.stringify(event.result)}\x1b[0m\n`);
        }
    });

    const run = agent.prompt("What is the weather in Paris?");
    agent.steer({
        role: "user",
        content: "Actually, what is the weather in Tokyo?",
        timestamp: Date.now(),
    });
    await run;
} finally {
    await client.close();
}
