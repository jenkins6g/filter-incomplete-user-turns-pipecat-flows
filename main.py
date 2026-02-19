import os
import asyncio
import time
import traceback
from dotenv import load_dotenv
import json
from fastapi import FastAPI, WebSocket, Request, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import HTMLResponse, Response, JSONResponse
from starlette.websockets import WebSocketDisconnect, WebSocketState
from twilio.rest import Client
from twilio.twiml.voice_response import Connect, Stream, VoiceResponse
import phonenumbers
from loguru import logger
from typing import Optional

# Import voicemail bot function from bot.py
from incomplete_turn_example_bot import run_incomplete_turn_example_websocket

# Import configuration

# Load environment variables from .env file
load_dotenv()

# Log the environment being used
env = os.getenv("ENV", "local")
logger.info(f"🌍 Application running in {env.upper()} environment")
logger.info(f"📋 Using configuration from config/{env}.py")

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health_check():
    """
    Health check endpoint for Cerebrium deployment.
    Returns service status and basic information.
    """
    env = os.getenv("ENV", "local")
    return JSONResponse(
        status_code=200,
        content={
            "status": "healthy",
            "environment": env,
            "service": "hr-voice-agent"
        }
    )

@app.post("/incoming-call")
async def incoming_call(request: Request):
    logger.info("Incoming call received")
    form = await request.form()
    call_from_number = form.get("From")
    call_to_number = form.get("To")
    call_sid = form.get("CallSid")  # Capture CallSid
    logger.info(f"Call from: {call_from_number}, Call to: {call_to_number}, Call SID: {call_sid}")
    
    # Build TwiML response with stream parameters (reliable in multi-container setups)
    websocket_url = f"wss://{config['websocketHost']}/ws"
    response = VoiceResponse()
    connect = Connect()
    stream = Stream(url=websocket_url)
    
    # Add call metadata as stream parameters (similar to outbound calls)
    if call_from_number:
        stream.parameter(name="from_number", value=call_from_number)
    if call_to_number:
        stream.parameter(name="to_number", value=call_to_number)
    if call_sid:
        stream.parameter(name="call_sid", value=call_sid)
    stream.parameter(name="is_outbound", value="false")
    
    connect.append(stream)
    response.append(connect)
    response.pause(length=60)
    
    return HTMLResponse(content=str(response), media_type="application/xml")


@app.post("/incoming-call-incomplete-example")
async def incoming_call_incomplete_example(request: Request):
    """TwiML webhook to route calls into the standalone incomplete-turns example bot."""
    logger.info("Incoming call received for incomplete-turns example")
    form = await request.form()
    call_from_number = form.get("From")
    call_to_number = form.get("To")
    call_sid = form.get("CallSid")

    websocket_url = f"wss://{os.getenv('WEBSOCKET_HOST')}/ws-incomplete-example"
    response = VoiceResponse()
    connect = Connect()
    stream = Stream(url=websocket_url)

    if call_from_number:
        stream.parameter(name="from_number", value=call_from_number)
    if call_to_number:
        stream.parameter(name="to_number", value=call_to_number)
    if call_sid:
        stream.parameter(name="call_sid", value=call_sid)

    connect.append(stream)
    response.append(connect)
    response.pause(length=60)
    return HTMLResponse(content=str(response), media_type="application/xml")



@app.post("/dialout-incomplete-example")
async def dialout_incomplete_example(request: Request):
    """
    Trigger an outbound call for the standalone incomplete-turns example.
    Accepts JSON body:
    - to_number: Destination phone number in E.164 format
    - from_number: Twilio phone number in E.164 format
    """
    try:
        data = await request.json()
        to_number = (data.get("to_number") or "").strip()
        from_number = (data.get("from_number") or "").strip()

        if not to_number:
            raise HTTPException(status_code=400, detail="to_number is required")
        if not from_number:
            raise HTTPException(status_code=400, detail="from_number is required")

        base_url = os.getenv("WEBSOCKET_HOST", "").replace("wss://", "https://").replace("ws://", "http://")
        if not base_url:
            base_url = os.getenv("BASE_URL", "https://your-server.com")
        if base_url and not base_url.startswith(("http://", "https://")):
            base_url = f"https://{base_url}"

        twiml_url = f"{base_url}/incoming-call-incomplete-example"

        twilio_client = Client(
            os.getenv("TWILIO_ACCOUNT_SID"),
            os.getenv("TWILIO_AUTH_TOKEN"),
        )

        call = twilio_client.calls.create(
            to=to_number,
            from_=from_number,
            url=twiml_url,
            method="POST",
        )

        logger.info(
            f"Successfully initiated incomplete-example call: call_sid={call.sid}, from={from_number}, to={to_number}"
        )
        return JSONResponse(
            status_code=200,
            content={
                "call_sid": call.sid,
                "status": "call_initiated",
                "to_number": to_number,
                "from_number": from_number,
                "twiml_url": twiml_url,
            },
        )
    except Exception as e:
        logger.error(f"Error initiating incomplete-example call: {e}")
        logger.error(f"Exception type: {type(e).__name__}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Failed to initiate incomplete-example call.")

@app.post("/")
async def start_call(request: Request):
    logger.info("POST TwiML (root endpoint)")
    form = await request.form()
    call_from_number = form.get("From")
    call_to_number = form.get("To")
    call_sid = form.get("CallSid")
    logger.info(f"Root endpoint - Call from: {call_from_number}, Call to: {call_to_number}, Call SID: {call_sid}")
    
    # Build TwiML response with stream parameters (reliable in multi-container setups)
    websocket_url = f"wss://{config['websocketHost']}/ws"
    response = VoiceResponse()
    connect = Connect()
    stream = Stream(url=websocket_url)
    
    # Add call metadata as stream parameters
    if call_from_number:
        stream.parameter(name="from_number", value=call_from_number)
    if call_to_number:
        stream.parameter(name="to_number", value=call_to_number)
    if call_sid:
        stream.parameter(name="call_sid", value=call_sid)
    stream.parameter(name="is_outbound", value="false")
    
    connect.append(stream)
    response.append(connect)
    response.pause(length=60)
    
    return HTMLResponse(content=str(response), media_type="application/xml")

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    stream_sid = None
    call_sid = None
    connection_start_time = time.monotonic()
    try:
        await websocket.accept()
        logger.info(f"[TIMING] websocket_accepted elapsed={time.monotonic() - connection_start_time:.2f}s")
        start_data = websocket.iter_text()
        await start_data.__anext__()
        call_data = json.loads(await start_data.__anext__())
        logger.info(f"[TIMING] start_event_received elapsed={time.monotonic() - connection_start_time:.2f}s")
        logger.debug(f"WebSocket start event data: {call_data}")
        stream_sid = call_data["start"]["streamSid"]
        
        # Extract stream parameters if available (for both inbound and outbound calls)
        stream_params = call_data.get("start", {}).get("customParameters", {})
        is_outbound = stream_params.get("is_outbound", "false").lower() == "true"
        voiceagentmeetingid = stream_params.get("voiceagentmeetingid")
        
        # Extract phone numbers from stream parameters (required for multi-container deployments)
        call_from_number = stream_params.get("from_number")
        call_to_number = stream_params.get("to_number")
        call_sid = stream_params.get("call_sid")
        
        # Warn if required stream parameters are missing
        if not call_from_number or not call_to_number:
            logger.warning(f"Missing stream parameters for stream {stream_sid}: from_number={call_from_number}, to_number={call_to_number}")
            logger.warning("Stream parameters are required for reliable call handling in multi-container deployments")
        
        # Log what we found for debugging
        logger.info(f"WebSocket connection - stream_sid: {stream_sid}")
        logger.info(f"Extracted from stream_params - from: {call_from_number}, to: {call_to_number}, call_sid: {call_sid}")
        logger.info(f"Stream parameters available: {list(stream_params.keys())}")
        
        logger.info(f"WebSocket connection accepted for stream {stream_sid}")
        logger.info(f"Call from number: {call_from_number}")
        logger.info(f"Call to number: {call_to_number}")
        logger.info(f"Call SID: {call_sid}")
        logger.info(f"Is outbound: {is_outbound}")
        logger.info(f"Meeting ID: {voiceagentmeetingid}")
        
        logger.info(f"[TIMING] calling_bot_main elapsed={time.monotonic() - connection_start_time:.2f}s")
        # Pass the call numbers and is_outbound flag to main
        await main(
            websocket,
            stream_sid,
            call_from_number,
            call_to_number,
            call_sid,
            is_outbound=is_outbound,
            voiceagentmeetingid=voiceagentmeetingid,
            connection_start_time=connection_start_time,
        )
        logger.info(f"WebSocket handler completed normally for stream {stream_sid}")
    except asyncio.CancelledError:
        logger.warning(f"WebSocket cancelled (stream={stream_sid}, call_sid={call_sid}) - task was cancelled externally")
        raise
    except WebSocketDisconnect as e:
        logger.info(f"WebSocket disconnected (stream={stream_sid}, call_sid={call_sid}): code={e.code}")
    except Exception as e:
        logger.error(f"WebSocket error (stream={stream_sid}, call_sid={call_sid}): {type(e).__name__}: {e}")
        logger.exception("Full traceback:")
        raise

@app.websocket("/ws-incomplete-example")
async def websocket_incomplete_example(websocket: WebSocket):
    """Standalone websocket endpoint that runs the filter-incomplete-turns sample bot."""
    stream_sid = None
    call_sid = None
    try:
        await websocket.accept()
        start_data = websocket.iter_text()
        await start_data.__anext__()
        call_data = json.loads(await start_data.__anext__())

        stream_sid = call_data["start"]["streamSid"]
        call_sid = call_data.get("start", {}).get("callSid")
        stream_params = call_data.get("start", {}).get("customParameters", {})
        if not call_sid:
            call_sid = stream_params.get("call_sid")

        logger.info(f"Incomplete-turns example websocket connected for stream {stream_sid}")
        logger.info(f"Incomplete-turns example stream params: {list(stream_params.keys())}")

        await run_incomplete_turn_example_websocket(
            websocket=websocket,
            stream_sid=stream_sid,
            call_sid=call_sid,
        )
    except WebSocketDisconnect as e:
        logger.info(f"Incomplete-turns example websocket disconnected (stream={stream_sid}, call_sid={call_sid}): code={e.code}")
    except Exception as e:
        logger.error(f"Incomplete-turns example websocket error (stream={stream_sid}, call_sid={call_sid}): {type(e).__name__}: {e}")
        logger.exception("Full traceback:")
        raise
    finally:
        if websocket.client_state != WebSocketState.DISCONNECTED:
            try:
                await websocket.close()
            except RuntimeError:
                # Socket may already be closing/closed by peer.
                pass
