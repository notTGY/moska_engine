import { fileURLToPath } from "node:url";
import assert from "node:assert";
import { Client } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";
import { Agent } from "@earendil-works/pi-agent-core";
import { createModels } from "@earendil-works/pi-ai";

import { mcpToAgentTools } from "@/mcp/mcpToAgentTool";
import { createProvider, occ } from "@/utils/createProvider";
import { saveTrace } from "@/utils/saveTrace";

import { NewTool, SendTool, systemPrompt } from "@/presets/decomposer";
import { chat } from '@/cli/chat'

let aborted = false;
const signal = new AbortController();
let wake: (() => void) | null = null;
let agent: Agent | undefined;
const sessionIdToAgent = new Map<string, Agent>();

const quit = () => {
    aborted = true;
    if (!signal.signal.aborted) signal.abort();
    agent?.abort();
    for (const subagent of sessionIdToAgent.values()) subagent.abort();
    const resume = wake;
    wake = null;
    resume?.();
};
process.on("SIGINT", quit);
process.on("SIGTERM", quit);
process.on("SIGQUIT", quit);
process.on("SIGBREAK", quit);

const client = new Client({ name: "Weather client", version: "1.0.0" });

const transport = new StdioClientTransport({
    command: "bun",
    args: ["run", fileURLToPath(new URL("../mcp/weather.ts", import.meta.url))],
});

await client.connect(transport);

let destroy: () => void | Promise<void> = () => {};

try {
    const models = createModels();
    const provider = createProvider([occ]);
    models.setProvider(provider);
    const model = models.getModel("router", "occ-4b");
    if (!model) throw new Error("Model not found");

    const weatherTools = await mcpToAgentTools(client);

    const agentFactories = {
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

    let mainRun: Promise<void> | undefined;
    const { print, startTurn, destroy: destroyChat, increaseCount, decreaseCount } = await chat((input: string) => {
        if (input === "/exit") {
            quit();
            return;
        }
        if (!agent) return;
        if (agent.state.isStreaming) {
            agent.steer({
                role: "user",
                content: input,
                timestamp: Date.now(),
            })
        } else {
            mainRun = agent.prompt(input);
        }
        if (wake) {
            wake();
            wake = null
        }
    }, quit);
    destroy = destroyChat;

    const sessionIdToWork = new Map<string, Promise<void>>();
    const sessionIdToResult = new Map<string, string>();
    const createSession = async (signal?: AbortSignal) => {
        const agentFactory = agentFactories["weather"];
        const sessionId = crypto.randomUUID();
        const _agent = agentFactory();
        sessionIdToResult.set(sessionId, '');
        _agent.subscribe((event) => {
            const result = sessionIdToResult.get(sessionId);
            if (result === undefined) throw new Error(`Result for session ${sessionId} not found`);
            if (event.type === "message_update" && event.assistantMessageEvent.type === "text_delta") {
                sessionIdToResult.set(sessionId, result + event.assistantMessageEvent.delta);
            }
            if (event.type === "agent_end") {
                // console.log(`\n\x1b[35m${result}\x1b[0m`)
                sessionIdToResult.set(sessionId, '');
                if (!agent) throw new Error("Main agent not found");
                const resultMessage = `Result from session ${sessionId}: ${result}`;
                if (agent.state.isStreaming) {
                    agent.steer({
                        role: "user",
                        content: resultMessage,
                        timestamp: Date.now(),
                    })
                } else {
                    mainRun = agent.prompt(resultMessage);
                    if (wake) {
                        wake();
                        wake = null;
                    }
                }
            }
        });
        sessionIdToAgent.set(sessionId, _agent);
        return sessionId;
    }

    const sendMessage = async (sessionId: string, message: string, signal?: AbortSignal) => {
        const _agent = sessionIdToAgent.get(sessionId);
        if (!_agent) throw new Error(`Session ${sessionId} not found`);
        const existingWork = sessionIdToWork.get(sessionId);
        if (existingWork) {
            _agent.steer({
                role: "user",
                content: message,
                timestamp: Date.now(),
            });
        } else {
            increaseCount();
            const work = _agent.prompt(message);
            sessionIdToWork.set(sessionId, work);
            work.finally(() => {
                decreaseCount();
                sessionIdToWork.delete(sessionId);
            });
        }
    }

    agent = new Agent({
        initialState: {
            systemPrompt,
            model,
            tools: [NewTool(createSession), SendTool(sendMessage)],
        },
        streamFn: models.streamSimple.bind(models),
    });

    const formatToolResult = (result: unknown) => {
        if (result && typeof result === "object" && "content" in result) {
            const content = (result as { content?: unknown }).content;
            if (Array.isArray(content)) {
                const texts = content
                    .filter((block): block is { type: string; text: string } =>
                        !!block && typeof block === "object" && (block as { type?: unknown }).type === "text" && typeof (block as { text?: unknown }).text === "string")
                    .map((block) => block.text);
                if (texts.length > 0) return texts.join("\n");
            }
        }
        return JSON.stringify(result);
    };

    agent.subscribe((event) => {
        if (event.type === "agent_start") {
            startTurn();
        }
        if (event.type === "message_start" && event.message.role === "assistant") {
            startTurn();
        }
        // if (event.type === "message_update" && event.assistantMessageEvent.type === "thinking_delta") {
        //     process.stdout.write("\x1b[32m");
        //     process.stdout.write(event.assistantMessageEvent.delta);
        //     process.stdout.write("\x1b[0m");
        // }
        if (event.type === "message_update" && event.assistantMessageEvent.type === "text_delta") {
            print(event.assistantMessageEvent.delta);
        }
        if (event.type === "tool_execution_start") {
            startTurn();
            print(`Tool ${event.toolName}: ${JSON.stringify(event.args)}`, "#c084fc");
            startTurn();
        }
        if (event.type === "tool_execution_end") {
            startTurn();
            print(`Tool result: ${formatToolResult(event.result)}`, "#c084fc");
            startTurn();
        }
    });

    // mainRun = agent.prompt("What is the weather in Paris?");
    const next = () => new Promise<void>((resolve) => {
        if (aborted) {
            resolve();
            return;
        }
        wake = resolve;
    });
    while (!aborted) {
        try {
            await next();
        } catch (error) {
            if (error instanceof AbortSignal) break;
            throw error;
        }
        if (aborted) break;
        while (true) {
            assert(mainRun !== undefined, `resolving a session did not start main run`)
            await mainRun;
            if (aborted) break;
            const allWorks = Array.from(sessionIdToWork.values());
            if (allWorks.length === 0) break;

            await Promise.any(allWorks);
        }
        if (aborted) break;
        assert(sessionIdToWork.size === 0, `some sessions did not finish`)
    }


    if (agent) saveTrace(agent, 'decomposer.trace.json');
    for (const sessionId in sessionIdToResult) {
        const subagent = sessionIdToAgent.get(sessionId);
        assert(subagent !== undefined, `subagent ${sessionId} not found`);
        saveTrace(subagent, `subagent.${sessionId}.trace.json`);
    }
} finally {
    await client.close();
    await destroy();
}
