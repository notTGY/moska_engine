import { type Model, type Models } from "@earendil-works/pi-ai";
import { Agent } from "@earendil-works/pi-agent-core";

export class Session {
    private readonly agent: Agent;

    constructor(private readonly model: Model<"openai-completions">, private readonly models: Models) {
        const agent = new Agent({
            initialState: {
                systemPrompt: "You are a helpful assistant.",
                model,
            },
            streamFn: models.streamSimple.bind(models),
        });
        this.agent = agent;
    }
    
    async prompt(prompt: any) {
        await this.agent.prompt(prompt);
    }
}