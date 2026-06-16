"""Anthropic Claude chat client for the Microsoft Agent Framework."""

import json
import sys
from collections.abc import AsyncIterable, MutableSequence
from typing import Any

import anthropic
from agent_framework._clients import BaseChatClient
from agent_framework._middleware import use_chat_middleware
from agent_framework._tools import AIFunction, use_function_invocation
from agent_framework._types import (
    ChatMessage,
    ChatOptions,
    ChatResponse,
    ChatResponseUpdate,
    Contents,
    FinishReason,
    FunctionCallContent,
    FunctionResultContent,
    Role,
    TextContent,
    TextReasoningContent,
    UsageContent,
    UsageDetails,
)
from agent_framework.observability import use_observability

if sys.version_info >= (3, 12):
    from typing import override
else:
    from typing_extensions import override


@use_function_invocation
@use_observability
@use_chat_middleware
class AnthropicChatClient(BaseChatClient):
    """Anthropic Claude chat client for the Microsoft Agent Framework."""

    OTEL_PROVIDER_NAME = "anthropic"

    def __init__(
        self,
        model_id: str = "claude-sonnet-4-6",
        api_key: str | None = None,
        enable_thinking: bool = False,
        thinking_display: str = "summarized",
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.model_id = model_id
        self.enable_thinking = enable_thinking
        self.thinking_display = thinking_display
        self.client = anthropic.AsyncAnthropic(api_key=api_key)

    @override
    async def _inner_get_response(
        self,
        *,
        messages: MutableSequence[ChatMessage],
        chat_options: ChatOptions,
        **kwargs: Any,
    ) -> ChatResponse:
        api_messages, system_prompt = self._prepare_messages(messages)
        tools = self._prepare_tools(chat_options)
        create_kwargs = self._build_create_kwargs(chat_options, api_messages, system_prompt, tools)

        response = await self.client.messages.create(**create_kwargs)
        return self._create_chat_response(response, chat_options)

    @override
    async def _inner_get_streaming_response(
        self,
        *,
        messages: MutableSequence[ChatMessage],
        chat_options: ChatOptions,
        **kwargs: Any,
    ) -> AsyncIterable[ChatResponseUpdate]:
        api_messages, system_prompt = self._prepare_messages(messages)
        tools = self._prepare_tools(chat_options)
        create_kwargs = self._build_create_kwargs(chat_options, api_messages, system_prompt, tools)
        model = create_kwargs["model"]

        async with self.client.messages.stream(**create_kwargs) as stream:
            # Anthropic streams a thinking block (deltas + signature) fully before
            # the text block, so flushing reasoning at content_block_stop preserves
            # the order the API requires when replaying thinking + tool_use.
            thinking_text = ""
            signature = ""
            async for event in stream:
                etype = event.type
                if etype == "content_block_start":
                    block = event.content_block
                    if getattr(block, "type", None) == "redacted_thinking":
                        yield ChatResponseUpdate(
                            role=Role.ASSISTANT,
                            contents=[
                                TextReasoningContent(
                                    text="",
                                    raw_representation={
                                        "type": "redacted_thinking",
                                        "data": block.data,
                                    },
                                )
                            ],
                            model_id=model,
                        )
                elif etype == "content_block_delta":
                    delta = event.delta
                    dtype = delta.type
                    if dtype == "text_delta":
                        yield ChatResponseUpdate(
                            role=Role.ASSISTANT,
                            contents=[TextContent(text=delta.text)],
                            model_id=model,
                        )
                    elif dtype == "thinking_delta":
                        thinking_text += delta.thinking
                    elif dtype == "signature_delta":
                        signature += delta.signature
                elif etype == "content_block_stop" and (thinking_text or signature):
                    yield ChatResponseUpdate(
                        role=Role.ASSISTANT,
                        contents=[
                            TextReasoningContent(
                                text=thinking_text,
                                raw_representation={
                                    "type": "thinking",
                                    "thinking": thinking_text,
                                    "signature": signature,
                                },
                            )
                        ],
                        model_id=model,
                    )
                    thinking_text = ""
                    signature = ""

            # Final message with usage
            final = await stream.get_final_message()
            if final.usage:
                yield ChatResponseUpdate(
                    role=Role.ASSISTANT,
                    contents=[
                        UsageContent(
                            details=UsageDetails(
                                input_token_count=final.usage.input_tokens,
                                output_token_count=final.usage.output_tokens,
                                total_token_count=final.usage.input_tokens + final.usage.output_tokens,
                            ),
                            raw_representation=final,
                        )
                    ],
                    model_id=final.model,
                    response_id=final.id,
                )

    def _build_create_kwargs(
        self,
        chat_options: ChatOptions,
        api_messages: list[dict[str, Any]],
        system_prompt: str,
        tools: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        """Build the shared kwargs for messages.create / messages.stream."""
        create_kwargs: dict[str, Any] = {
            "model": chat_options.model_id or self.model_id,
            "messages": api_messages,
            "max_tokens": chat_options.max_tokens or 8192,
        }
        if system_prompt:
            create_kwargs["system"] = system_prompt
        if tools:
            create_kwargs["tools"] = tools
        if self.enable_thinking:
            # Adaptive thinking is incompatible with temperature/top_p, so skip them.
            create_kwargs["thinking"] = {"type": "adaptive", "display": self.thinking_display}
        elif chat_options.temperature is not None:
            # Claude 4+ rejects temperature and top_p together; send at most one.
            create_kwargs["temperature"] = chat_options.temperature
        elif chat_options.top_p is not None:
            create_kwargs["top_p"] = chat_options.top_p
        if chat_options.stop:
            create_kwargs["stop_sequences"] = (
                [chat_options.stop] if isinstance(chat_options.stop, str) else list(chat_options.stop)
            )
        return create_kwargs

    @staticmethod
    def _reasoning_block_from_raw(raw: Any) -> dict[str, Any] | None:
        """Rebuild an Anthropic thinking block from a stored reasoning block."""
        if raw is None:
            return None

        def field(key: str) -> Any:
            return raw.get(key) if isinstance(raw, dict) else getattr(raw, key, None)

        rtype = field("type")
        if rtype == "thinking":
            signature = field("signature")
            if not signature:
                # Without the signature the API rejects the replayed block.
                return None
            return {"type": "thinking", "thinking": field("thinking") or "", "signature": signature}
        if rtype == "redacted_thinking":
            return {"type": "redacted_thinking", "data": field("data")}
        return None

    def _prepare_messages(
        self, messages: MutableSequence[ChatMessage]
    ) -> tuple[list[dict[str, Any]], str]:
        """Convert framework messages to Anthropic API format.

        Returns (api_messages, system_prompt).
        """
        system_prompt = ""
        api_messages: list[dict[str, Any]] = []

        for msg in messages:
            role = msg.role.value if isinstance(msg.role, Role) else msg.role

            if role == "system":
                # Anthropic uses a separate system parameter
                for content in msg.contents:
                    if isinstance(content, TextContent):
                        system_prompt += ("\n" if system_prompt else "") + content.text
                continue

            if role == "tool":
                # Convert tool results to Anthropic format
                for content in msg.contents:
                    if isinstance(content, FunctionResultContent):
                        result_text = content.result if content.result is not None else ""
                        if content.exception is not None:
                            result_text = f"Error: {content.exception}"
                        api_messages.append({
                            "role": "user",
                            "content": [
                                {
                                    "type": "tool_result",
                                    "tool_use_id": content.call_id,
                                    "content": str(result_text),
                                }
                            ],
                        })
                continue

            # user or assistant messages
            content_blocks: list[dict[str, Any]] = []
            for content in msg.contents:
                if isinstance(content, TextReasoningContent):
                    # Replay thinking blocks (with signature) so tool_use round-trips
                    # don't 400. Skipped when the original block isn't available.
                    block = self._reasoning_block_from_raw(content.raw_representation)
                    if block:
                        content_blocks.append(block)
                elif isinstance(content, TextContent):
                    content_blocks.append({"type": "text", "text": content.text})
                elif isinstance(content, FunctionCallContent):
                    args = content.arguments
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except (json.JSONDecodeError, TypeError):
                            args = {"input": args}
                    content_blocks.append({
                        "type": "tool_use",
                        "id": content.call_id,
                        "name": content.name,
                        "input": args or {},
                    })

            if content_blocks:
                api_messages.append({"role": role, "content": content_blocks})

        return api_messages, system_prompt

    def _prepare_tools(self, chat_options: ChatOptions) -> list[dict[str, Any]] | None:
        """Convert framework tools to Anthropic tool format."""
        if not chat_options.tools:
            return None

        tools: list[dict[str, Any]] = []
        for tool in chat_options.tools:
            if isinstance(tool, AIFunction):
                params = tool.parameters()
                tools.append({
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": params,
                })
            elif isinstance(tool, dict):
                # Already a dict spec - try to convert from OpenAI format
                if tool.get("type") == "function" and "function" in tool:
                    func = tool["function"]
                    tools.append({
                        "name": func["name"],
                        "description": func.get("description", ""),
                        "input_schema": func.get("parameters", {}),
                    })
                else:
                    tools.append(tool)
        return tools if tools else None

    def _create_chat_response(
        self, response: anthropic.types.Message, chat_options: ChatOptions
    ) -> ChatResponse:
        """Convert an Anthropic response to a ChatResponse."""
        contents: list[Contents] = []

        for block in response.content:
            if block.type in ("thinking", "redacted_thinking"):
                # Keep the raw block (carries the signature) for tool_use replay.
                contents.append(
                    TextReasoningContent(
                        text=getattr(block, "thinking", "") or "",
                        raw_representation=block,
                    )
                )
            elif block.type == "text":
                contents.append(TextContent(text=block.text, raw_representation=block))
            elif block.type == "tool_use":
                contents.append(
                    FunctionCallContent(
                        call_id=block.id,
                        name=block.name,
                        arguments=json.dumps(block.input) if isinstance(block.input, dict) else str(block.input),
                        raw_representation=block,
                    )
                )

        finish_reason_map = {
            "end_turn": "stop",
            "max_tokens": "length",
            "stop_sequence": "stop",
            "tool_use": "tool_calls",
        }
        finish = finish_reason_map.get(response.stop_reason, response.stop_reason or "stop")

        return ChatResponse(
            response_id=response.id,
            messages=[ChatMessage(role="assistant", contents=contents)],
            model_id=response.model,
            finish_reason=FinishReason(value=finish),
            usage_details=UsageDetails(
                input_token_count=response.usage.input_tokens,
                output_token_count=response.usage.output_tokens,
                total_token_count=response.usage.input_tokens + response.usage.output_tokens,
            ),
            response_format=chat_options.response_format,
        )

    @override
    def service_url(self) -> str:
        return "https://api.anthropic.com"
