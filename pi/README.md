# Pi version

## Setup .env

```
OPENAI_API_KEY=<>
OPENAI_BASE_URL=<>
```

## install packages

(install bun first if you don't have it)

```
curl -fsSL https://bun.sh/install | bash
```

```
bun i
```

## Run cli with weather subagents

```
bun cli
```





## Lines of Code

square bracket indicate relative complexity out of 3.

```
.  835
├── cli  313
│   ├── chat.ts  102  [2]
│   └── index.ts  211  [3]
├── examples  201
│   ├── decomposer.ts  122  [3]
│   ├── llm.ts  26  [1]
│   └── tools.ts  53  [1]
├── mcp  75
│   ├── mcpToAgentTool.ts  56  [1]
│   └── weather.ts  19  [1]
├── presets  82
│   └── decomposer  82
│       └── index.ts  82  [2]
├── utils  69
│   ├── createProvider.ts  63  [2]
│   └── saveTrace.ts  6  [1]
├── README.md  42  [1]
├── package.json  23  [1]
└── tsconfig.json  31  [1]
```
