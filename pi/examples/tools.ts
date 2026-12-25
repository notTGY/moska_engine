import { Client } from '@modelcontextprotocol/client';
import { StdioClientTransport } from '@modelcontextprotocol/client/stdio';
import { Agent } from "@earendil-works/pi-agent-core";
import { createModels } from "@earendil-works/pi-ai";

import { createProvider, occThinking } from "@/utils/createProvider";

const client = new Client({ name: 'Weather client', version: '1.0.0' });

const transport = new StdioClientTransport({
    command: 'bun',
    args: ['run', 'mcp/weather.ts']
});

await client.connect(transport);

const models = createModels()
const provider = createProvider([occThinking]);
models.setProvider(provider);
const model = models.getModel("router", "occ-4b");
if (!model) throw new Error("Model not found");

const agent = new Agent({
  initialState: {
    systemPrompt: "You are a helpful assistant.",
    model,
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
    // Stream just the new text chunk
    process.stdout.write(event.assistantMessageEvent.delta);
  }
});

await agent.prompt("Hello!");


await client.close()