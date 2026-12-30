"""
tests/conformance_server.py
Proofcrow's connection for AI assistants, as it really runs, for the official
conformance suite:

    uv run python -m tests.conformance_server 8931
    npx @modelcontextprotocol/conformance server --url http://127.0.0.1:8931/mcp --requirements 2026-07-28

Most of the suite calls tools, prompts and resources of its own by name, so
they are added to Proofcrow's three. They stand here and never in Proofcrow.
"""

import base64
import json
import shutil
import sys
import tempfile
from pathlib import Path

import mcp.types as t
import uvicorn
from mcp import MCPError
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.prompts.base import UserMessage

from app import assistants
from config import settings

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
WAV = base64.b64encode(b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00@\x1f\x00\x00@\x1f\x00\x00\x01\x00\x08\x00data\x00\x00\x00\x00").decode()


def _embedded(uri: str, text: str, kind: str = "text/plain") -> t.EmbeddedResource:
    return t.EmbeddedResource(type="resource", resource=t.TextResourceContents(uri=uri, mime_type=kind, text=text))


def _text(text: str) -> t.TextContent:
    return t.TextContent(type="text", text=text)


def _form(message: str, **fields: str) -> t.ElicitRequest:
    return t.ElicitRequest(params=t.ElicitRequestFormParams(message=message, requested_schema={
        "type": "object", "properties": {name: {"type": kind} for name, kind in fields.items()}, "required": list(fields)}))


def _to_the_model(words: str, most: int) -> t.CreateMessageRequest:
    return t.CreateMessageRequest(params=t.CreateMessageRequestParams(messages=[t.SamplingMessage(role="user", content=_text(words))], max_tokens=most))


def _asks(state: str | None = None, **requests) -> t.InputRequiredResult:
    return t.InputRequiredResult(input_requests=requests, request_state=state)


def that_ask_back(made) -> None:
    """Tools that need something from the person first. Proofcrow has none, and the library is tried with these."""
    name = _form("What is your name?", name="string")
    joke, roots = _to_the_model("What is the capital of France?", 100), t.ListRootsRequest(params=t.RequestParams())

    def answered(ctx: Context, *keys: str) -> bool:
        return all(key in (ctx.input_responses or {}) for key in keys)

    @made.tool()
    def test_input_required_result_elicitation(ctx: Context) -> str | t.InputRequiredResult:
        """Asks for a name."""
        if not answered(ctx, "user_name"):
            return _asks(user_name=name)
        given = ctx.input_responses["user_name"]
        said = (getattr(given, "content", None) or {}).get("name")
        return f"Hello, {said}!" if said else _asks(user_name=name)

    @made.tool()
    def test_input_required_result_sampling(ctx: Context) -> str | t.InputRequiredResult:
        """Asks the model of the assistant."""
        return f"It said: {ctx.input_responses['capital_question'].content}" if answered(ctx, "capital_question") else _asks(capital_question=joke)

    @made.tool()
    def test_input_required_result_list_roots(ctx: Context) -> str | t.InputRequiredResult:
        """Asks for folders."""
        if not answered(ctx, "client_roots"):
            return _asks(client_roots=roots)
        return f"Folders: {', '.join(str(root.uri) for root in ctx.input_responses['client_roots'].roots)}"

    @made.tool()
    def test_input_required_result_request_state(ctx: Context) -> str | t.InputRequiredResult:
        """Asks and keeps a note."""
        if answered(ctx, "confirm") and ctx.request_state == "asked":
            return "state-ok"
        return _asks("asked", confirm=_form("Please confirm", ok="boolean"))

    @made.tool()
    def test_input_required_result_tampered_state(ctx: Context) -> str | t.InputRequiredResult:
        """Asks and keeps a note that nobody may change."""
        return "state-ok" if answered(ctx, "confirm") else _asks("asked", confirm=_form("Please confirm", ok="boolean"))

    @made.tool()
    def test_input_required_result_multiple_inputs(ctx: Context) -> str | t.InputRequiredResult:
        """Asks three things."""
        if answered(ctx, "user_name", "greeting", "client_roots"):
            return "All three are there"
        return _asks("asked", user_name=name, greeting=_to_the_model("Generate a greeting", 50), client_roots=roots)

    @made.tool()
    def test_input_required_result_multi_round(ctx: Context) -> str | t.InputRequiredResult:
        """Asks twice."""
        if answered(ctx, "step2") and ctx.request_state == "two":
            return "Both are there"
        if answered(ctx, "step1") and ctx.request_state == "one":
            return _asks("two", step2=_form("Step 2: What is your favorite color?", color="string"))
        return _asks("one", step1=_form("Step 1: What is your name?", name="string"))

    @made.tool()
    def test_input_required_result_capabilities(ctx: Context) -> str | t.InputRequiredResult:
        """Asks only for what the assistant can do."""
        can = ctx.client_capabilities
        asks = {"greeting": joke} if can and can.sampling else {}
        if can and can.elicitation:
            asks["user_name"] = name
        return _asks(**asks) if asks else "It can do neither"

    @made.tool()
    def test_missing_capability(ctx: Context) -> str:
        """Only works for an assistant whose model can be asked."""
        if not (ctx.client_capabilities and ctx.client_capabilities.sampling):
            needs = t.MissingRequiredClientCapabilityErrorData(required_capabilities=t.ClientCapabilities(sampling=t.SamplingCapability()))
            raise MCPError(t.MISSING_REQUIRED_CLIENT_CAPABILITY, "This needs sampling", needs.model_dump(by_alias=True, exclude_none=True))
        return "It can"

    @made.prompt()
    def test_input_required_result_prompt(ctx: Context) -> str | t.InputRequiredResult:
        """Asks before it gives a prompt."""
        if not answered(ctx, "user_context"):
            return _asks(user_context=_form("What context should the prompt use?", context="string"))
        return f"Use this: {(ctx.input_responses['user_context'].content or {}).get('context')}"


def with_the_suites_own(made):
    """Proofcrow's server, and beside its tools the ones that the suite asks for."""
    picture = t.ImageContent(type="image", data=PNG, mime_type="image/png")

    @made.tool()
    def test_simple_text() -> str:
        """Gives a text."""
        return "This is a simple text response for testing."

    @made.tool()
    def test_image_content() -> list[t.ImageContent]:
        """Gives a picture."""
        return [picture]

    @made.tool()
    def test_audio_content() -> list[t.AudioContent]:
        """Gives a sound."""
        return [t.AudioContent(type="audio", data=WAV, mime_type="audio/wav")]

    @made.tool()
    def test_embedded_resource() -> list[t.EmbeddedResource]:
        """Gives a resource."""
        return [_embedded("test://embedded-resource", "This is an embedded resource content.")]

    @made.tool()
    def test_multiple_content_types() -> list[t.TextContent | t.ImageContent | t.EmbeddedResource]:
        """Gives one of each."""
        return [_text("Multiple content types test:"), picture,
                _embedded("test://mixed-content-resource", '{"test":"data","value":123}', "application/json")]

    @made.tool()
    def test_error_handling() -> str:
        """Always fails."""
        raise ToolError("This tool intentionally returns an error for testing")

    @made.tool()
    async def test_tool_with_progress(ctx: Context) -> str:
        """Tells how far it is."""
        for done in (0, 50, 100):
            await ctx.report_progress(done, 100)
        return "Done"

    @made.resource("test://static-text", mime_type="text/plain")
    def static_text() -> str:
        return "This is the content of the static text resource."

    @made.resource("test://static-binary", mime_type="image/png")
    def static_binary() -> bytes:
        return base64.b64decode(PNG)

    @made.resource("test://template/{id}/data", mime_type="application/json")
    def template(id: str) -> str:
        return json.dumps({"id": id, "templateTest": True, "data": f"Data for ID: {id}"})

    @made.prompt()
    def test_simple_prompt() -> str:
        """Gives a prompt."""
        return "This is a simple prompt for testing."

    @made.prompt()
    def test_prompt_with_arguments(arg1: str, arg2: str) -> str:
        """Gives a prompt with two words in it."""
        return f"Prompt with arguments: arg1='{arg1}', arg2='{arg2}'"

    @made.prompt()
    def test_prompt_with_embedded_resource(resourceUri: str) -> list[UserMessage]:
        """Gives a prompt and a resource."""
        return [UserMessage(_embedded(resourceUri, "Embedded resource content for testing.")), UserMessage("Please process the embedded resource above.")]

    @made.prompt()
    def test_prompt_with_image() -> list[UserMessage]:
        """Gives a prompt and a picture."""
        return [UserMessage(picture), UserMessage("Please analyze the image above.")]

    @made.completion()
    async def complete(ref, argument, context) -> t.Completion:
        return t.Completion(values=[word for word in ("paris", "park", "party") if word.startswith(argument.value)], has_more=False)

    that_ask_back(made)
    return made


def main(port: int, own: bool) -> None:
    settings.DATA_DIR = Path(tempfile.mkdtemp())
    settings.RAW_DIR = settings.DATA_DIR / "raw"
    settings.RAW_DIR.mkdir()
    if own:
        plain = assistants.server
        assistants.server = lambda *given: with_the_suites_own(plain(*given))
    from app import api

    try:
        uvicorn.run(api.app, host="127.0.0.1", port=port, log_level="warning")
    finally:
        shutil.rmtree(settings.DATA_DIR, ignore_errors=True)


if __name__ == "__main__":
    main(int(sys.argv[1]), "--as-it-is" not in sys.argv)
