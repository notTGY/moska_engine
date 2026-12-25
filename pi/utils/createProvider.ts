import { createProvider as createProviderBase, envApiKeyAuth, type Model } from "@earendil-works/pi-ai";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import dotenv from "dotenv";

dotenv.config();

const baseUrl = process.env.OPENAI_BASE_URL;
console.log(baseUrl);
if (!baseUrl) throw new Error("OPENAI_BASE_URL is not set");


export const occ: Model<"openai-completions"> = {
    id: "occ-4b",
    name: "OCC-4B",
    api: "openai-completions",
    provider: "router",
    baseUrl: baseUrl,
    reasoning: false,
    input: ["text"],
    cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    contextWindow: 128000,
    maxTokens: 32000,
    samplingParams: {
        temperature: 0.7,
        top_p: 0.8,
        presence_penalty: 1.5,
        chat_template_kwargs: {
            enable_thinking: false,
        },
    },
};

export const occThinking: Model<"openai-completions"> = {
    id: "occ-4b",
    name: "OCC-4B Thinking",
    api: "openai-completions",
    provider: "router",
    baseUrl: baseUrl,
    reasoning: true,
    input: ["text"],
    cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    contextWindow: 128000,
    maxTokens: 16384,
    samplingParams: {
        temperature: 1.0,
        top_p: 0.95,
        presence_penalty: 0.0,
        chat_template_kwargs: {
            enable_thinking: true,
        },
        extra_body: {
            top_k: 20,
            min_p: 0.0,
            repetition_penalty: 1.0,
        },
    },
};

export function createProvider(models: Array<Model<"openai-completions">>) {
    const lmrouter = createProviderBase({
        id: "router",
        name: "router",
        baseUrl: baseUrl,
        auth: { apiKey: envApiKeyAuth("LM Router API key", ["OPENAI_API_KEY"]) },
        models,
        api: openAICompletionsApi(),
    });
    return lmrouter;
}