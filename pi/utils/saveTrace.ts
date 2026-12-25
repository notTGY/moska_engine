import fs from "node:fs";
import { Agent } from "@earendil-works/pi-agent-core";

export function saveTrace(agent: Agent, filename: string) {
    const trace = agent.state.messages;
    fs.writeFileSync(filename, JSON.stringify(trace, null, 2));
}