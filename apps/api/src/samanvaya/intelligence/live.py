"""Buyer dictation. First frame {wid, token}, then mono PCM16 LE or text 'stop'.

Binary frames are 16 kHz from the browser and 24 kHz from Gemini. Only the
buyer's input transcription goes to the editor. There are no action tools.
"""
import asyncio
import os
from contextlib import suppress

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, WebSocketException
from fastapi.responses import Response
from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..product.access import authorize, budget, require_role
from .observability import record_model_operation, start_timer

router = APIRouter()
AUTH_SECONDS = 5
SESSION_SECONDS = 120
FLUSH_SECONDS = 2
PCM_BYTES_PER_SECOND = 32_000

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


def _check_access(hello: Hello) -> None:
    ctx = authorize(hello.wid, hello.token)
    require_role(ctx, "buyer")
    budget(ctx, "voice")


async def _microphone(ws: WebSocket, session: genai.live.AsyncSession) -> None:
    # Accommodate network jitter without allowing faster-than-real-time uploads.
    clock = asyncio.get_running_loop().time
    credit = PCM_BYTES_PER_SECOND
    last = clock()
    while True:
        async with asyncio.timeout(10):
            frame = await ws.receive()
        if frame["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        if frame.get("text") == "stop":
            await session.send_realtime_input(audio_stream_end=True)
            # Input transcription arrives independently of turn completion.
            await asyncio.sleep(FLUSH_SECONDS)
            return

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


async def _responses(ws: WebSocket, session: genai.live.AsyncSession) -> None:
    # Each SDK receive() iterator ends at the end of a single turn.
    while True:
        received = False
        async for message in session.receive():
            received = True
            content = message.server_content
            if not content:
                continue
            if content.interrupted:
                await ws.send_json({"type": "interrupted"})
            speech = content.input_transcription
            if speech and (speech.text or speech.finished):
                await ws.send_json({
                    "type": "transcript", "text": speech.text or "", "final": bool(speech.finished),
                })
            if content.interrupted or not content.model_turn:
                continue
            for part in content.model_turn.parts or []:
                blob = part.inline_data
                if (not part.thought and blob and blob.data
                        and (blob.mime_type or "").startswith("audio/pcm")):
                    await ws.send_bytes(blob.data)
        if not received:
            raise WebSocketException(1013)


async def _relay(ws: WebSocket, session: genai.live.AsyncSession) -> None:
    tasks = [asyncio.create_task(fn(ws, session)) for fn in (_microphone, _responses)]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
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
    model = os.getenv("LIVE_MODEL", "").strip()
    if not (project and location and model):
        raise WebSocketException(1013)

    started = None
    try:
        async with asyncio.timeout(20) as deadline:
            await asyncio.to_thread(_check_access, hello)
            started = start_timer()
            config = types.LiveConnectConfig(
                response_modalities=[types.Modality.AUDIO],
                input_audio_transcription=types.AudioTranscriptionConfig(),
                system_instruction=INSTRUCTIONS,
            )
            async with genai.Client(vertexai=True, project=project, location=location).aio as client:
                async with client.live.connect(model=model, config=config) as session:
                    deadline.reschedule(asyncio.get_running_loop().time() + SESSION_SECONDS)
                    await ws.send_json({"type": "ready", "seconds": SESSION_SECONDS})
                    await _relay(ws, session)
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
