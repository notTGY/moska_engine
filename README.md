# decomposer-pipeline

Full pipeline for running decomposer Harness + Deep Research + RL and eval on that.

## Setup .env

```
OPENAI_API_KEY=<>
OPENAI_BASE_URL=<>

HOSTED_SEARCH_URL=<optional; if you use hosted backend>
HOSTED_SEARCH_API_KEY=<optional; if you use hosted backend>
```

## Run engine example

```
uv run --env-file .env examples/llm.py
```

## Run search example

```
uv run --env-file .env examples/search.py
```

