"""Small, optional Google Gen AI adapter backed by Vertex AI."""

import asyncio
import json
import os
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Self

from ...product.ports import DocumentContent
from ..observability import record_model_operation, start_timer


@dataclass(frozen=True)
class VertexGemini:
    """Call one configured Gemini model without owning business decisions."""

    project: str
    location: str
    model: str

    @classmethod
    def configured(cls) -> Self | None:
        values = [
            os.getenv(name, "").strip()
            for name in ("GOOGLE_CLOUD_PROJECT", "MODEL_LOCATION", "TEXT_MODEL")
        ]
        return cls(*values) if all(values) else None

    def open_client(self, seconds=8):
        from google import genai
        from google.genai import types

        return genai.Client(
            vertexai=True, project=self.project, location=self.location,
            http_options=types.HttpOptions(
                api_version="v1", timeout=seconds * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        ).aio

    async def generate(
        self, instruction: str, data: str | DocumentContent, schema: dict[str, object],
        *, scope_check: bool = False, session_client=None,
    ) -> object:
        """Generate schema-constrained JSON from authorized text or document data."""
        from google.genai import types

        document = isinstance(data, DocumentContent)
        operation = "scope" if scope_check else "document" if document else "text"
        started = start_timer()
        seconds = 40 if document else 8
        content = (
            types.Part.from_bytes(data=data.content, mime_type=data.media_type)
            if document else data
        )
        try:
            async with asyncio.timeout(seconds):
                connection = (nullcontext(session_client) if session_client is not None
                              else self.open_client(seconds))
                async with connection as client:
                    response = await client.models.generate_content(
                        model=self.model,
                        contents=content,
                        config=types.GenerateContentConfig(
                            system_instruction=instruction,
                            temperature=0,
                            max_output_tokens=128 if scope_check else 4096 if document else 1024,
                            thinking_config=(
                                types.ThinkingConfig(thinking_level="MINIMAL")
                                if scope_check and self.model.startswith("gemini-3") else None
                            ),
                            response_mime_type="application/json",
                            response_json_schema=schema,
                        ),
                    )
                    result = json.loads(response.text)
        except BaseException as exc:
            record_model_operation(operation, started, error=exc)
            raise
        record_model_operation(operation, started, response=response)
        return result
