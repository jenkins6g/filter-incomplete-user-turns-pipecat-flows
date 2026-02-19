# Filter Incomplete User Turns (Pipecat Flows Example)

Small FastAPI + Twilio Media Streams example showing how to use Pipecat turn-completion to filter incomplete user turns in a live voice call.

## What this project does

- Exposes Twilio webhook endpoints that return TwiML and connect calls to WebSocket audio streams.
- Runs a Pipecat pipeline with:
  - Deepgram STT
  - OpenAI LLM
  - Cartesia TTS
  - `filter_incomplete_user_turns=True` with short/long completion timeouts
- Handles user idleness with escalating prompts, then ends the task.
- Saves call artifacts locally:
  - `recordings/recording_<timestamp>.wav`
  - `transcripts/transcript_<timestamp>.txt`

Core files:

- `main.py`: FastAPI app + Twilio HTTP/WebSocket routes
- `incomplete_turn_example_bot.py`: Pipecat pipeline for the incomplete-turn demo
- `food_order_flow_nodes.py`: Pipecat Flows node definitions (pizza/sushi ordering flow)
- `run.py`: local runner for uvicorn
- `example.env`: env var template

## Requirements

- Python 3.10+
- Twilio account + voice-capable number
- API keys:
  - OpenAI
  - Deepgram
  - Cartesia

Install dependencies:

```bash
pip install -r requirements.txt
```

## Configuration

Copy `example.env` to `.env` and fill values:

```bash
cp example.env .env
```

Required values:

- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `DEEPGRAM_API_KEY`
- `OPENAI_API_KEY`
- `CARTESIA_API_KEY`
- `WEBSOCKET_HOST` (public host only, no scheme, e.g. `abc123.ngrok-free.app`)

## Run locally

```bash
python run.py --local --host 0.0.0.0 --port 8000
```

If using ngrok:

```bash
ngrok http 8000
```

Set `WEBSOCKET_HOST` to the ngrok domain (for example `abc123.ngrok-free.app`).

## Twilio wiring

### Inbound test call (incomplete-turn demo)

Set your Twilio phone number Voice webhook to:

- `POST https://<your-public-host>/incoming-call-incomplete-example`

When a call arrives, Twilio is instructed to open:

- `wss://<WEBSOCKET_HOST>/ws-incomplete-example`

### Outbound test call (incomplete-turn demo)

Call this endpoint:

```bash
curl -X POST "https://<your-public-host>/dialout-incomplete-example" \
  -H "Content-Type: application/json" \
  -d '{"to_number":"+1XXXXXXXXXX","from_number":"+1YYYYYYYYYY"}'
```

## Main endpoints

- `GET /health`
- `POST /incoming-call-incomplete-example`
- `POST /dialout-incomplete-example`
- `WS /ws-incomplete-example`

Additional routes exist in `main.py` for broader HR voice-agent flows (`/ws`, `/dialout`, `/outbound-twiml`, `/voicemail-ws`), but this repository only includes the standalone incomplete-turn bot implementation.

## Notes

- This example is focused on the incomplete-turn pipeline. Some non-example endpoints in `main.py` reference symbols not included in this repo.
- Artifacts are written to local `recordings/` and `transcripts/` directories during calls.
