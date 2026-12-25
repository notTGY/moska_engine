import { fileURLToPath } from "node:url";
import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";
import { Agent } from "@earendil-works/pi-agent-core";
import { createModels } from "@earendil-works/pi-ai";

import { mcpToAgentTools } from "@/mcp/mcpToAgentTool";
import { createProvider, occ } from "@/utils/createProvider";

import { NewTool, SendTool, systemPrompt } from "@/presets/decomposer";

const client = new Client({ name: "Weather client", version: "1.0.0" });

const transport = new StdioClientTransport({
    command: "bun",
    args: ["run", fileURLToPath(new URL("../mcp/weather.ts", import.meta.url))],
});

await client.connect(transport);

try {
    const models = createModels();
    const provider = createProvider([occ]);
    models.setProvider(provider);
    const model = models.getModel("router", "occ-4b");
    if (!model) throw new Error("Model not found");

    const weatherTools = await mcpToAgentTools(client);

    const agents = {
        "weather": () => {
            const weatherAgent = new Agent({
                initialState: {
                    systemPrompt: "You are a helpful assistant.",
                    model,
                    tools: weatherTools,
                },
                streamFn: models.streamSimple.bind(models),
            });
            return weatherAgent;
        }
    }

    const sessionIdToAgent = new Map<string, Agent>();
    const sessionIdToWork = new Map<string, Promise<void>>();
    const sessionIdToResult = new Map<string, string>();
    const createSession = async (signal?: AbortSignal) => {
        const agentFactory = agents["weather"];
        const sessionId = crypto.randomUUID();
        const _agent = agentFactory();
        sessionIdToResult.set(sessionId, '');
        _agent.subscribe((event) => {
            const result = sessionIdToResult.get(sessionId);
            if (!result) throw new Error(`Result for session ${sessionId} not found`);
            if (event.type === "message_update" && event.assistantMessageEvent.type === "text_delta") {
                sessionIdToResult.set(sessionId, result + event.assistantMessageEvent.delta);
            }
            if (event.type === "agent_end") {
                console.log({result})
                sessionIdToResult.set(sessionId, '');
                agent.steer({
                    role: "user",
                    content: `Result from session ${sessionId}: ${result}`,
                    timestamp: Date.now(),
                })
            }
        });
        sessionIdToAgent.set(sessionId, _agent);
        return sessionId;
    }
    const sendMessage = async (sessionId: string, message: string, signal?: AbortSignal) => {
        const session = sessionIdToAgent.get(sessionId);
        if (!session) throw new Error(`Session ${sessionId} not found`);
        const existingWork = sessionIdToWork.get(sessionId);
        if (existingWork) {
            session.steer({
                role: "user",
                content: message,
                timestamp: Date.now(),
            });
        } else {
            const work = session.prompt(message);
            sessionIdToWork.set(sessionId, work);
            work.then((result) => {
                console.log({result})
            }).finally(() => {
                sessionIdToWork.delete(sessionId);
            });
        }
    }

    const agent = new Agent({
        initialState: {
            systemPrompt,
            model,
            tools: [NewTool(createSession), SendTool(sendMessage)],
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
    await run;
} finally {
    await client.close();
}
