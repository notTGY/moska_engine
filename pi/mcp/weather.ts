import { McpServer } from '@modelcontextprotocol/server';
import { StdioServerTransport } from '@modelcontextprotocol/server/stdio';
import * as z from 'zod/v4';

const server = new McpServer({ name: 'Weather', version: '1.0.0' });

server.registerTool(
    'weather',
    {
        description: 'Get the weather for a city.',
        inputSchema: z.object({ city: z.string() })
    },
    async ({ city }) => ({
        content: [{ type: 'text', text: `The weather in ${city} is sunny.` }]
    })
);

async function main() {
    const transport = new StdioServerTransport();
    await server.connect(transport);
}

main();