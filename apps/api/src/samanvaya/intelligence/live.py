"""Buyer and supplier conversations. PCM16 LE in at 16 kHz, out at 24 kHz."""
import asyncio
import os
from contextlib import nullcontext, suppress
from functools import partial
from typing import Literal

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, WebSocketException
from fastapi.responses import Response
from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..product.access import authorize, require_role
from ..product.ports import RequestContext
from .adapters.gemini import VertexGemini
from .live_scope import LiveScope
from .live_speech import VOICE
from .live_tools import LiveTools
from .observability import record_model_operation, start_timer

router = APIRouter()
AUTH_SECONDS = 5
SESSION_SECONDS = 120
CONVERSATION_SECONDS = 240
FLUSH_SECONDS = 2
PCM_BYTES_PER_SECOND = 32_000

TURN_INSTRUCTIONS = (
    "Talk like a colleague on a call. Mirror the speaker's language and pace, including natural "
    "language switches. Keep one consistent voice. Answer their point first. Ask at most one "
    "useful question if needed. Let them think, change direction or correct you. "
    "Use specialist_checks as background only. Never read tool names, JSON, internal status or field names. "
    "Never assist trading people or weapons. Refuse without calling tools or asking for details. "
    "Keep replies to marketplace sourcing, product listings and app help. For any unrelated "
    "request, ask one short question about their sourcing or listing needs without using tools. "
    "Listen for complete, directed speech. Ignore background sounds and side conversations. "
    "Use short spoken phrases, not bullet lists. Say numbers and units naturally. "
    "Answer once per request. If interrupted, listen and address the new information without "
    "restarting your previous answer. Do not repeat a question, greeting or recap unless asked. "
    "For a correction, focus on what changed. Never treat noise as a request or confirmation."
)

INSTRUCTIONS = (
    "Help a buyer dictate a sourcing request in the language they speak. "
    "Ask one short question at a time for missing product, quantity, unit, "
    "destination or deadline. When clear, ask them to stop and review the text. "
    "You cannot access records, check availability, quote prices, approve, reserve, "
    "substitute or place orders. Never imply that an action has been taken."
)


@router.get("/api/v1/live/microphone.js", include_in_schema=False)
async def microphone_module() -> Response:
    """Static AudioWorklet module, served from self under the application's CSP."""
    return Response(media_type="text/javascript", content="""
// Carry both the fractional sample clock and the partial frame across render
// quanta. This also handles microphones running at 44.1 kHz instead of 48 kHz.
class Microphone extends AudioWorkletProcessor {
  time = 0;
  sum = 0;
  count = 0;
  offset = 0;
  frame = new DataView(new ArrayBuffer(1280));
  process(inputs) {
    const channel = inputs[0][0];
    if (!channel) return true;
    for (const sample of channel) {
      this.sum += sample;
      this.count++;
      this.time += 16000;
      if (this.time < sampleRate) continue;
      this.time -= sampleRate;
      const value = Math.max(-1, Math.min(1, this.sum / this.count));
      this.sum = this.count = 0;
      this.frame.setInt16(this.offset, value * (value < 0 ? 32768 : 32767), true);
      this.offset += 2;
      if (this.offset === this.frame.byteLength) {
        this.port.postMessage(this.frame.buffer, [this.frame.buffer]);
        this.frame = new DataView(new ArrayBuffer(1280));
        this.offset = 0;
      }
    }
    return true;
  }
}
registerProcessor('buyer-mic', Microphone);
""")


class Hello(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    wid: str = Field(min_length=1, max_length=240)
    token: str = Field(min_length=1, max_length=8192)
    conversation: bool = Field(default=False, strict=True)
    audio_output: bool = Field(default=True, strict=True)
    activity: bool = Field(default=False, strict=True)
    side: Literal["buyer", "supplier"] = "buyer"


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    type: Literal["message"]
    text: str = Field(min_length=1, max_length=1000)


def _check_access(hello: Hello) -> RequestContext:
    ctx = authorize(hello.wid, hello.token)
    require_role(ctx, hello.side)
    if hello.side == "supplier" and not hello.conversation:
        raise HTTPException(403)
    return ctx


async def _microphone(ws: WebSocket, session: genai.live.AsyncSession, scope: LiveScope, conversation=False) -> None:
    # Accommodate network jitter without allowing faster-than-real-time uploads.
    clock = asyncio.get_running_loop().time
    credit = PCM_BYTES_PER_SECOND
    last = clock()
    messages = 0
    while True:
        async with asyncio.timeout(90 if conversation else 10):
            frame = await ws.receive()
        if frame["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        if frame.get("text") == "stop":
            await session.send_realtime_input(audio_stream_end=True)
            # Input transcription arrives independently of turn completion.
            await asyncio.sleep(FLUSH_SECONDS)
            if scope.streaming and scope.user and not scope.blocked:
                # A final draft or tool verdict may still be coming. Bound the
                # drain below the client's four-second stop deadline.
                until = clock() + 1.3
                while scope.user and not scope.blocked and clock() < until:
                    await asyncio.sleep(.05)
            return

        if conversation and frame.get("text") is not None:
            raw = frame["text"]
            messages += 1
            if messages > 30 or len(raw) > 6500:
                raise WebSocketException(4429)
            try:
                message = Message.model_validate_json(raw)
            except ValidationError:
                raise WebSocketException(1008) from None
            if await scope.typed(message.text):
                await session.send_realtime_input(text=message.text)
            continue

        data = frame.get("bytes")
        if not data or len(data) % 2 or not 640 <= len(data) <= 3200:
            raise WebSocketException(1008)
        now = clock()
        credit = min(PCM_BYTES_PER_SECOND, credit + (now - last) * PCM_BYTES_PER_SECOND)
        last = now
        credit -= len(data)
        if credit < 0:
            raise WebSocketException(4429)
        await session.send_realtime_input(audio=types.Blob(
            data=data, mime_type="audio/pcm;rate=16000",
        ))


async def _screen_tools(scope, version, user, proposal):
    if scope.version != version or scope.user != user:
        return False
    if not scope.blocked:
        await scope.status("safety", "check_request", "started", "Checking the request and proposed action")
    try:
        approved = await scope.permits({"tools": proposal})
    except asyncio.CancelledError:
        await scope.status("safety", "check_request", "failed", "Paused for your correction")
        raise
    if approved and scope.version == version and scope.user == user:
        await scope.status("safety", "check_request", "completed", "Request in scope")
        return scope.version == version
    return False


async def _responses(ws: WebSocket, session: genai.live.AsyncSession, scope: LiveScope,
                     tools: LiveTools | None = None) -> None:
    # Each SDK receive() iterator ends at the end of a single turn.
    while True:
        received = False
        async for message in session.receive():
            received = True
            if tools and message.tool_call_cancellation:
                tools.cancel(message.tool_call_cancellation.ids or [])
            content = message.server_content
            if content and content.interrupted:
                if tools and scope.streaming:
                    tools.cancel(tuple(tools.pending))
                scope.interrupt()
                await ws.send_json({"type": "interrupted"})
            speech = content.input_transcription if content else None
            if speech and (speech.text or speech.finished):
                await ws.send_json({
                    "type": "transcript", "text": speech.text or "", "final": bool(speech.finished),
                })
                await scope.receive_user(speech.text, transcribed=True)
            if content and content.interrupted:
                continue
            if tools and message.tool_call and message.tool_call.function_calls:
                scope.saw_tool = True
                scope.cancel_recovery()
                calls = message.tool_call.function_calls
                proposal = [{"name": c.name, "args": c.args} for c in calls]
                check = partial(_screen_tools, scope, scope.version, scope.user, proposal)
                if scope.streaming and all(c.id for c in calls):
                    # Read interruption events immediately, including while the
                    # independent scope model is still evaluating a tool request.
                    tools.enqueue(calls, scope.on_result(), guard=check)
                elif await check():
                    tools.enqueue(calls, scope.on_result())
                else:
                    await session.send_tool_response(function_responses=[
                        types.FunctionResponse(id=c.id, name=c.name or "unavailable",
                                               response={"error": "Outside marketplace scope."})
                        for c in calls
                    ])
            if not content:
                continue
            text = content.output_transcription.text if content.output_transcription else ""
            pcm = bytearray()
            for part in (content.model_turn.parts or []) if content.model_turn else ():
                blob = part.inline_data
                if (not part.thought and blob and blob.data
                        and (blob.mime_type or "").startswith("audio/pcm")):
                    pcm.extend(blob.data)
            if text and tools and not tools.batch_active:
                scope.start_recovery()
            if text or pcm:
                await scope.part(ws, text or "", pcm, tools is not None)
            if content.turn_complete:
                await scope.release(ws, tools is not None, tools)
            elif scope.sent:
                await scope.deliver_recovery(tools)
        if not received:
            raise WebSocketException(1013)


async def _relay(ws: WebSocket, session: genai.live.AsyncSession, tools: LiveTools | None,
                 scope: LiveScope) -> None:
    tasks = [asyncio.create_task(_microphone(ws, session, scope, tools is not None)),
             asyncio.create_task(_responses(ws, session, scope, tools))]
    if tools:
        tasks.append(asyncio.create_task(tools.run(session)))
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        tasks.extend(task for _, _, task in scope.pending)
        if scope.recovery is not None:
            tasks.append(scope.recovery)
        if scope.read_ahead is not None:
            tasks.append(scope.read_ahead)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _connect(ws: WebSocket) -> None:
    async with asyncio.timeout(AUTH_SECONDS):
        frame = await ws.receive()
        if frame["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        raw = frame.get("text")
        if not raw or len(raw) > 10_000:
            raise WebSocketException(4401)
        try:
            hello = Hello.model_validate_json(raw)
        except ValidationError:
            raise WebSocketException(4401) from None

    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    location = os.getenv("LIVE_LOCATION", "").strip()
    model_id = os.getenv("LIVE_MODEL", "").strip()
    if not (project and location and model_id):
        raise WebSocketException(1013)

    started = None
    try:
        async with asyncio.timeout(20) as deadline:
            ctx = await asyncio.to_thread(_check_access, hello)
            started = start_timer()
            tools = None
            seconds = SESSION_SECONDS
            prompt, functions = INSTRUCTIONS, None
            if hello.conversation:
                seconds = CONVERSATION_SECONDS
                async def emit(event):
                    if event["type"] != "activity" or hello.activity:
                        await ws.send_json(event)

                tools = LiveTools(ctx, lambda: authorize(hello.wid, hello.token), emit,
                                  side=hello.side)
                prompt, functions = tools.prompt, [tools.declaration]
                if model_id == "gemini-3.8-live":
                    # Each of these results determines the next spoken fact or question.
                    # Live can cancel a blocking call when a new user turn supersedes it.
                    for fn in tools.declaration.function_declarations:
                        fn.behavior = types.Behavior.BLOCKING
            config = types.LiveConnectConfig(
                response_modalities=[types.Modality.AUDIO],
                speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE))),
                realtime_input_config=types.RealtimeInputConfig(
                    activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
                    automatic_activity_detection=types.AutomaticActivityDetection(
                        start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                        end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                        prefix_padding_ms=220,
                        # Native Live also understands pauses from acoustic context.
                        # Legacy dictation retains the longer collection window.
                        silence_duration_ms=420 if hello.conversation and model_id == "gemini-3.8-live" else 930,
                    ),
                ),
                input_audio_transcription=types.AudioTranscriptionConfig(),
                output_audio_transcription=types.AudioTranscriptionConfig(),
                system_instruction=prompt + "\n" + TURN_INSTRUCTIONS,
                tools=functions,
            )
            async with genai.Client(vertexai=True, project=project, location=location).aio as client:
                async with client.live.connect(model=model_id, config=config) as session:
                    deadline.reschedule(asyncio.get_running_loop().time() + seconds)
                    # Reuse TLS connections and credentials within this socket, never verdicts.
                    model = VertexGemini.configured()
                    async with (model.open_client() if model else nullcontext()) as checker:
                        scope = LiveScope(hello.side, ws.send_json, checker, hello.audio_output,
                                          streaming=model_id == "gemini-3.8-live" and hello.conversation,
                                          activity=hello.activity,
                                          send_audio=ws.send_bytes if hello.activity else None)
                        await ws.send_json({"type": "ready", "seconds": seconds})
                        await _relay(ws, session, tools, scope)
    except WebSocketDisconnect:
        if started is not None:
            record_model_operation("live", started)
        raise
    except BaseException as exc:
        if started is not None:
            record_model_operation("live", started, error=exc)
        raise
    assert started is not None
    record_model_operation("live", started)


@router.websocket("/ws/v1/live")
async def live(ws: WebSocket) -> None:
    allowed = {item.strip().rstrip("/") for item in os.getenv("ALLOWED_ORIGINS", "").split(",")}
    origins = ws.headers.getlist("origin")
    if (len(origins) != 1 or not origins[0].startswith(("https://", "http://"))
            or origins[0] not in allowed):
        await ws.close(1008)
        return

    await ws.accept()
    code = 1000
    try:
        await _connect(ws)
    except WebSocketDisconnect:
        return
    except WebSocketException as exc:
        code = exc.code
    except HTTPException as exc:
        code = {401: 4401, 403: 4403, 404: 4403, 429: 4429}.get(exc.status_code, 1013)
    except TimeoutError:
        code = 4408
    except Exception:
        # Provider and auth errors can contain credentials or private data.
        code = 1013
    with suppress(WebSocketDisconnect, RuntimeError, OSError):
        await ws.close(code)
