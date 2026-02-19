import os
import time
import wave
from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import EndTaskFrame, LLMMessagesAppendFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    AssistantTurnStoppedMessage,
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
    UserTurnStoppedMessage,
)
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
from pipecat.serializers.twilio import TwilioFrameSerializer
from pipecat.services.cartesia.tts import CartesiaTTSService, GenerationConfig
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
from pipecat.turns.user_turn_completion_mixin import UserTurnCompletionConfig
from starlette.websockets import WebSocket
from pipecat.turns.user_mute import AlwaysUserMuteStrategy
from pipecat.processors.frame_processor import FrameDirection
from pipecat_flows import FlowManager
from pipecat.frames.frames import LLMRunFrame
load_dotenv(override=True)


class IdleHandler:
    """Helper class to manage user idle retry logic."""

    def __init__(self):
        self._retry_count = 0

    def reset(self):
        """Reset retry count when user becomes active."""
        self._retry_count = 0

    async def handle_idle(self, aggregator):
        """Handle idle with escalating responses, then end task."""
        self._retry_count += 1

        if self._retry_count == 1:
            message = {
                "role": "system",
                "content": "The user has been quiet. Politely and briefly ask if they're still there.",
            }
            await aggregator.push_frame(LLMMessagesAppendFrame([message], run_llm=True))
        elif self._retry_count == 2:
            message = {
                "role": "system",
                "content": "The user is still inactive. Ask if they'd like to continue our conversation.",
            }
            await aggregator.push_frame(LLMMessagesAppendFrame([message], run_llm=True))
        else:
            await aggregator.push_frame(
                TTSSpeakFrame("It seems like you're busy right now. Have a nice day!")
            )
            await aggregator.push_frame(EndTaskFrame(), FrameDirection.UPSTREAM)


async def run_incomplete_turn_example_websocket(
    websocket: WebSocket,
    stream_sid: str,
    call_sid: str = None,
):
    """Run a standalone filter-incomplete-turns demo over Twilio WebSocket transport."""
    logger.info(f"Starting incomplete-turns example for stream {stream_sid}")

    stt = DeepgramSTTService(api_key=os.getenv("DEEPGRAM_API_KEY"))
    llm = OpenAILLMService(api_key=os.getenv("OPENAI_API_KEY"), model="gpt-4.1")
    
    cartesia_params = CartesiaTTSService.InputParams(
        generation_config=GenerationConfig(
            speed=0.90,  # Speed multiplier: valid range [0.6, 1.5], default is 1.0
            volume=1.0,  # Volume multiplier: valid range [0.5, 2.0], default is 1.0
        )
    )
    cartesia_tts = CartesiaTTSService(
        api_key=os.getenv('CARTESIA_API_KEY'),
        voice_id="f786b574-daa5-4673-aa0c-cbe3e8534c02",  # British| change back to Lady 11labs-Kate
        audio_format="mulaw",  # Use mulaw to match Twilio
        sample_rate=8000,      # Use 8kHz to match Twilio
        params=cartesia_params,  # Add speed and volume configuration
    )
    tts = cartesia_tts
    logger.info("Using Cartesia TTS service")

    messages = [
        {
            "role": "system",
            "content": f"""You are a helpful LLM in a WebRTC call. Your goal is to demonstrate your capabilities in a succinct way. Your output will be spoken aloud, so avoid special characters that can't easily be spoken, such as emojis or bullet points. Respond to what the user said in a creative and helpful way.""",
        }
    ]

    context = LLMContext(messages)
    conversation_log = []
    merged_audio = bytearray()
    audio_meta = {"sample_rate": 8000, "num_channels": 1}
    persistence_done = {"done": False}

    
    context_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            # Keep this above turn-completion thresholds so incomplete turns settle first.
            user_idle_timeout=15.0,
            user_mute_strategies=[
                AlwaysUserMuteStrategy(),  # Mute whenever the bot is speaking
            ],
            vad_analyzer=SileroVADAnalyzer(),
            filter_incomplete_user_turns=True,
            user_turn_completion_config=UserTurnCompletionConfig(
                incomplete_short_timeout=5.0,
                incomplete_long_timeout=10.0,
            ),
        ),
    )
    idle_handler = IdleHandler()
    audiobuffer = AudioBufferProcessor(
        num_channels=1,
        enable_turn_audio=True,
        buffer_size=16000,
        save_interval=None,
        save_on_disconnect=True,
        sample_rate=8000,
        audio_format="mulaw",
    )

    serializer = None
    if call_sid and os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN"):
        serializer = TwilioFrameSerializer(
            call_sid=call_sid,
            stream_sid=stream_sid,
            account_sid=os.getenv("TWILIO_ACCOUNT_SID"),
            auth_token=os.getenv("TWILIO_AUTH_TOKEN"),
        )

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            serializer=serializer,
        ),
    )

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            context_aggregator.user(),
            llm,
            tts,
            transport.output(),
            audiobuffer,
            context_aggregator.assistant(),
        ]
    )

    task = PipelineTask(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        idle_timeout_secs=300,
    )
    flow_manager = FlowManager(
        task=task,
        llm=llm,
        context_aggregator=context_aggregator,
        transport=transport,
    )

    async def persist_local_artifacts():
        if persistence_done["done"]:
            return
        persistence_done["done"] = True

        try:
            await audiobuffer.stop_recording()
        except Exception as e:
            logger.warning(f"Error stopping audio recording: {e}")

        timestamp = time.strftime("%Y%m%d_%H%M%S", time.localtime())

        if len(merged_audio) > 0:
            os.makedirs("recordings", exist_ok=True)
            audio_path = os.path.join("recordings", f"recording_{timestamp}.wav")
            try:
                with wave.open(audio_path, "wb") as wf:
                    wf.setsampwidth(2)
                    wf.setnchannels(audio_meta["num_channels"])
                    wf.setframerate(audio_meta["sample_rate"])
                    wf.writeframes(bytes(merged_audio))
                logger.info(f"Audio saved locally: {os.path.abspath(audio_path)}")
            except Exception as e:
                logger.warning(f"Failed to save local audio recording: {e}")

        transcript_content = "\n".join(conversation_log).strip()
        if transcript_content:
            os.makedirs("transcripts", exist_ok=True)
            transcript_path = os.path.join("transcripts", f"transcript_{timestamp}.txt")
            try:
                with open(transcript_path, "w", encoding="utf-8") as f:
                    f.write(transcript_content)
                logger.info(f"Transcript saved locally: {os.path.abspath(transcript_path)}")
            except Exception as e:
                logger.warning(f"Failed to save local transcript: {e}")

    def _append_to_conversation_log(speaker: str, content: str):
        cleaned = (content or "").strip()
        if not cleaned:
            return
        if conversation_log:
            last = conversation_log[-1]
            last_speaker = last.split(": ")[0] if ": " in last else None
            if last_speaker == speaker:
                conversation_log[-1] = f"{last} {cleaned}"
                return
        conversation_log.append(f"{speaker}: {cleaned}")

    @transport.event_handler("on_client_connected")
    async def on_client_connected(_transport, _client):
        logger.info("Incomplete-turns example client connected")
        try:
            await audiobuffer.start_recording()
            logger.info("Audio recording started")
        except Exception as e:
            logger.warning(f"Failed to start audio recording: {e}")
        
        messages.append(
            {
                "role": "system",
                "content": "Please introduce yourself to the user, asking them a question that will require a complete response. To start, say 'Let me start with a fun one. If you could travel anywhere in the world right now, where would you go and why?'",
            }
        )
        await task.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _client):
        logger.info("Incomplete-turns example client disconnected")
        await persist_local_artifacts()
        await task.cancel()

    @context_aggregator.user().event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(_aggregator, _strategy, message: UserTurnStoppedMessage):
        ts = f"[{message.timestamp}] " if message.timestamp else ""
        logger.info(f"Example transcript user: {ts}{message.content}")
        _append_to_conversation_log("User", message.content)

    @context_aggregator.user().event_handler("on_user_turn_started")
    async def on_user_turn_started(_aggregator, _strategy):
        idle_handler.reset()

    @context_aggregator.user().event_handler("on_user_turn_idle")
    async def on_user_turn_idle(aggregator):
        await idle_handler.handle_idle(aggregator)

    @context_aggregator.assistant().event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(_aggregator, message: AssistantTurnStoppedMessage):
        ts = f"[{message.timestamp}] " if message.timestamp else ""
        logger.info(f"Example transcript assistant: {ts}{message.content}")
        _append_to_conversation_log("Assistant", message.content)

    @audiobuffer.event_handler("on_audio_data")
    async def on_audio_data(_buffer, audio, sample_rate, num_channels):
        if len(audio) > 0:
            merged_audio.extend(audio)
            audio_meta["sample_rate"] = sample_rate
            audio_meta["num_channels"] = num_channels

    runner = PipelineRunner(handle_sigint=False)
    start = time.monotonic()
    logger.info("Running incomplete-turns example pipeline")
    try:
        await runner.run(task)
    finally:
        await persist_local_artifacts()
        logger.info(f"Incomplete-turns example pipeline finished in {time.monotonic() - start:.2f}s")
