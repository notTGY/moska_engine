import type { Client, CallToolResult, ContentBlock, Tool } from "@modelcontextprotocol/client";
import type { AgentTool } from "@earendil-works/pi-agent-core";
import type { ImageContent, TextContent } from "@earendil-works/pi-ai";

function toParameters(inputSchema: Tool["inputSchema"]): object {
    return {
        ...inputSchema,
        type: "object",
        properties: inputSchema.properties ?? {},
    };
}

function toAgentContent(result: CallToolResult): (TextContent | ImageContent)[] {
    const content: (TextContent | ImageContent)[] = [];
    for (const block of result.content ?? []) {
        content.push(toAgentBlock(block));
    }
    if (content.length === 0 && result.structuredContent !== undefined) {
        content.push({ type: "text", text: JSON.stringify(result.structuredContent) });
    }
    return content;
}

function toAgentBlock(block: ContentBlock): TextContent | ImageContent {
    if (block.type === "text") {
        return { type: "text", text: block.text };
    }
    if (block.type === "image") {
        return { type: "image", data: block.data, mimeType: block.mimeType };
    }
    return { type: "text", text: JSON.stringify(block) };
}

export function mcpToAgentTool(client: Client, tool: Tool): AgentTool {
    return {
        name: tool.name,
        label: tool.title ?? tool.name,
        description: tool.description ?? tool.name,
        parameters: toParameters(tool.inputSchema),
        execute: async (_toolCallId, params, signal) => {
            const args =
                params !== null && typeof params === "object"
                    ? (params as Record<string, unknown>)
                    : {};
            const result = await client.callTool(
                { name: tool.name, arguments: args },
                { signal, toolDefinition: tool },
            );
            return {
                content: toAgentContent(result),
                details: result,
                isError: result.isError === true,
            };
        },
    };
}

export async function mcpToAgentTools(client: Client): Promise<AgentTool[]> {
    const { tools } = await client.listTools();
    return tools.map((tool) => mcpToAgentTool(client, tool));
}
