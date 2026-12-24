# Backend

FastAPI service behind the chat UI. It proxies chat requests to the NVIDIA NeMo
API and relays streaming responses as server-sent events.

## Run

```bash
cd backend
pip install -r requirements.txt
export NVIDIA_API_KEY=your_key_here
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`NVIDIA_API_KEY` is required at import time: without it the app raises instead of
starting, so set it before launching (the root README's backend section and
`render.yaml` both do this).

## Configuration

| Variable | Default | What it does |
| --- | --- | --- |
| `NVIDIA_API_KEY` | none | Required. Sent as the bearer token upstream. |
| `NVIDIA_API_URL` | `https://integrate.api.nvidia.com/v1/chat/completions` | Upstream endpoint. |
| `MODEL_NAME` | `meta/llama-3.3-70b-instruct` | Model used when a request does not name one. |
| `MAX_TOKENS` | `1024` | Token cap when a request does not set one. |
| `TEMPERATURE` | `0.7` | Sampling temperature when a request does not set one. |

## Endpoints

| Route | What it does |
| --- | --- |
| `POST /api/chat` | Sends the message list upstream and returns `content`, `model`, `finish_reason` and `usage`. |
| `POST /api/chat/stream` | Same request with `stream: true`; relays the upstream SSE lines and stops at `[DONE]`. |
| `GET /health` | `{"status": "healthy", "model": <configured model>}`. |
| `GET /models` | Short static list of model ids for the UI picker. |

Upstream errors keep their status: a 429 from NVIDIA comes back as a 429 with the
upstream body in `detail`. Anything unexpected becomes a 500.

## Tests

```bash
python -m unittest discover -s tests
```

Offline: `httpx` is replaced with fakes, so no network and no real key are
needed. The suite covers request mapping and defaults, the 60s timeout, request
validation, reply field mapping, upstream error handling, the helper routes, and
the streaming relay (data lines only, stopping at `[DONE]`).
