import sys
import os
import pytest
import pytest_asyncio
from mcp.types import Tool as McpTool

from utcp_mcp.mcp_communication_protocol import McpCommunicationProtocol
from utcp_mcp.mcp_call_template import McpCallTemplate, McpConfig

SERVER_NAME = "mock_stdio_server"


@pytest_asyncio.fixture
def mcp_manual() -> McpCallTemplate:
    """Provides an McpCallTemplate configured to run the mock stdio server."""
    server_path = os.path.join(os.path.dirname(__file__), "mock_mcp_server.py")
    server_config = {
        "command": sys.executable,
        "args": [server_path],
    }
    return McpCallTemplate(
        name="mock_mcp_manual",
        call_template_type="mcp",
        config=McpConfig(mcpServers={SERVER_NAME: server_config})
    )


@pytest_asyncio.fixture
def mcp_manual_with_resources() -> McpCallTemplate:
    """Provides an McpCallTemplate with resources enabled."""
    server_path = os.path.join(os.path.dirname(__file__), "mock_mcp_server.py")
    server_config = {
        "command": sys.executable,
        "args": [server_path],
    }
    return McpCallTemplate(
        name="mock_mcp_manual_with_resources",
        call_template_type="mcp",
        config=McpConfig(mcpServers={SERVER_NAME: server_config}),
        register_resources_as_tools=True
    )


@pytest_asyncio.fixture
async def transport() -> McpCommunicationProtocol:
    """Provides a clean McpCommunicationProtocol instance."""
    t = McpCommunicationProtocol()
    yield t


@pytest.mark.asyncio
async def test_register_manual_discovers_tools(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Verify that registering a manual discovers the correct tools."""
    register_result = await transport.register_manual(None, mcp_manual)
    assert register_result.success
    assert len(register_result.manual.tools) == 4

    # Find the echo tool
    echo_tool = next((tool for tool in register_result.manual.tools if tool.name == f"{SERVER_NAME}.echo"), None)
    assert echo_tool is not None
    assert "echoes back its input" in echo_tool.description

    # Check for other tools
    tool_names = [tool.name for tool in register_result.manual.tools]
    assert f"{SERVER_NAME}.greet" in tool_names
    assert f"{SERVER_NAME}.list_items" in tool_names
    assert f"{SERVER_NAME}.add_numbers" in tool_names


@pytest.mark.asyncio
async def test_register_manual_accepts_tools_without_optional_fields(
    transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate, monkeypatch
):
    """MCP makes a tool's description and outputSchema optional."""

    async def list_tools(server_name, manual_call_template):
        return [
            McpTool(name="no_output", description="No output schema", inputSchema={"type": "object"}),
            McpTool(name="no_description", inputSchema={"type": "object"}, outputSchema={"type": "object"}),
        ]

    monkeypatch.setattr(transport, "_list_tools_with_session", list_tools)

    result = await transport.register_manual(None, mcp_manual)

    assert result.success, result.errors
    no_output, no_description = result.manual.tools
    assert no_output.outputs.type is None
    assert no_description.description == ""
    assert no_description.outputs.type == "object"


@pytest.mark.asyncio
async def test_call_tool_succeeds(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Verify a successful tool call after registration."""
    await transport.register_manual(None, mcp_manual)

    result = await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "test"}, mcp_manual)

    assert result == {"reply": "you said: test"}


@pytest.mark.asyncio
async def test_call_tool_works_without_register(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Verify that calling a tool works without prior registration in session-per-operation mode."""
    result = await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "test"}, mcp_manual)
    assert result == {"reply": "you said: test"}


@pytest.mark.asyncio
async def test_structured_output_tool(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Test that tools with structured output (TypedDict) work correctly."""
    await transport.register_manual(None, mcp_manual)

    result = await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "test"}, mcp_manual)
    assert result == {"reply": "you said: test"}


@pytest.mark.asyncio
async def test_unstructured_string_output(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Test that tools returning plain strings work correctly."""
    await transport.register_manual(None, mcp_manual)

    result = await transport.call_tool(None, f"{SERVER_NAME}.greet", {"name": "Alice"}, mcp_manual)
    assert result == "Hello, Alice!"


@pytest.mark.asyncio
async def test_list_output(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Test that tools returning lists work correctly."""
    await transport.register_manual(None, mcp_manual)

    result = await transport.call_tool(None, f"{SERVER_NAME}.list_items", {"count": 3}, mcp_manual)

    assert isinstance(result, list)
    assert len(result) == 3
    assert result == ["item_0", "item_1", "item_2"]


@pytest.mark.asyncio
async def test_numeric_output(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Test that tools returning numeric values work correctly."""
    await transport.register_manual(None, mcp_manual)

    result = await transport.call_tool(None, f"{SERVER_NAME}.add_numbers", {"a": 5, "b": 7}, mcp_manual)

    assert result == 12


@pytest.mark.asyncio
async def test_deregister_manual(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Verify that deregistering a manual works (no-op in session-per-operation mode)."""
    register_result = await transport.register_manual(None, mcp_manual)
    assert register_result.success
    assert len(register_result.manual.tools) == 4

    await transport.deregister_manual(None, mcp_manual)

    result = await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "test"}, mcp_manual)
    assert result == {"reply": "you said: test"}


@pytest.mark.asyncio
async def test_register_resources_as_tools_disabled(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Verify that resources are NOT registered as tools when flag is False (default)."""
    register_result = await transport.register_manual(None, mcp_manual)
    assert register_result.success
    assert len(register_result.manual.tools) == 4  # Only the regular tools

    # Check that no resource tools are present
    tool_names = [tool.name for tool in register_result.manual.tools]
    resource_tools = [name for name in tool_names if name.startswith(f"{SERVER_NAME}.resource_")]
    assert len(resource_tools) == 0


@pytest.mark.asyncio
async def test_register_resources_as_tools_enabled(transport: McpCommunicationProtocol, mcp_manual_with_resources: McpCallTemplate):
    """Verify that resources are registered as tools when flag is True."""
    register_result = await transport.register_manual(None, mcp_manual_with_resources)
    assert register_result.success
    
    # Should have 4 regular tools + 2 resource tools = 6 total
    assert len(register_result.manual.tools) >= 6

    # Check that resource tools are present
    tool_names = [tool.name for tool in register_result.manual.tools]
    resource_tools = [name for name in tool_names if name.startswith(f"{SERVER_NAME}.resource_")]
    assert len(resource_tools) == 2
    assert f"{SERVER_NAME}.resource_get_test_document" in resource_tools
    assert f"{SERVER_NAME}.resource_get_config" in resource_tools

    # Check resource tool properties
    test_doc_tool = next((tool for tool in register_result.manual.tools if tool.name == f"{SERVER_NAME}.resource_get_test_document"), None)
    assert test_doc_tool is not None
    assert "Read resource:" in test_doc_tool.description
    assert "file://test_document.txt" in test_doc_tool.description


@pytest.mark.asyncio
async def test_call_resource_tool(transport: McpCommunicationProtocol, mcp_manual_with_resources: McpCallTemplate):
    """Verify that calling a resource tool returns the resource content."""
    # Register the manual with resources
    await transport.register_manual(None, mcp_manual_with_resources)

    # Call the test document resource
    result = await transport.call_tool(None, f"{SERVER_NAME}.resource_get_test_document", {}, mcp_manual_with_resources)
    
    # Check that we get the resource content
    assert isinstance(result, dict)
    assert "contents" in result
    contents = result["contents"]
    
    # The content should contain the test document text
    found_test_content = False
    for content_item in contents:
        if isinstance(content_item, dict) and "text" in content_item:
            if "This is a test document" in content_item["text"]:
                found_test_content = True
                break
        elif isinstance(content_item, str) and "This is a test document" in content_item:
            found_test_content = True
            break
    
    assert found_test_content, f"Expected test document content not found in: {contents}"


@pytest.mark.asyncio
async def test_call_resource_tool_json_content(transport: McpCommunicationProtocol, mcp_manual_with_resources: McpCallTemplate):
    """Verify that calling a JSON resource tool returns the structured content."""
    # Register the manual with resources
    await transport.register_manual(None, mcp_manual_with_resources)

    # Call the config.json resource
    result = await transport.call_tool(None, f"{SERVER_NAME}.resource_get_config", {}, mcp_manual_with_resources)
    
    # Check that we get the resource content
    assert isinstance(result, dict)
    assert "contents" in result
    contents = result["contents"]
    
    # The content should contain the JSON config
    found_json_content = False
    for content_item in contents:
        if isinstance(content_item, dict) and "text" in content_item:
            if "test_config" in content_item["text"]:
                found_json_content = True
                break
        elif isinstance(content_item, str) and "test_config" in content_item:
            found_json_content = True
            break
    
    assert found_json_content, f"Expected JSON content not found in: {contents}"


@pytest.mark.asyncio
async def test_call_nonexistent_resource_tool(transport: McpCommunicationProtocol, mcp_manual_with_resources: McpCallTemplate):
    """Verify that calling a non-existent resource tool raises an error."""
    with pytest.raises(ValueError, match="Resource 'nonexistent' not found in any configured server"):
        await transport.call_tool(None, f"{SERVER_NAME}.resource_nonexistent", {}, mcp_manual_with_resources)


@pytest.mark.asyncio
async def test_resource_tool_without_registration(transport: McpCommunicationProtocol, mcp_manual_with_resources: McpCallTemplate):
    """Verify that resource tools work even without prior registration."""
    # Don't register the manual first - test direct call
    result = await transport.call_tool(None, f"{SERVER_NAME}.resource_get_test_document", {}, mcp_manual_with_resources)
    
    # Should still work and return content
    assert isinstance(result, dict)
    assert "contents" in result


@pytest.mark.asyncio
async def test_call_tool_streaming_yields_single_chunk(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Streaming mode should emit the awaited result as one chunk, not a coroutine."""
    chunks = [chunk async for chunk in transport.call_tool_streaming(None, f"{SERVER_NAME}.echo", {"message": "test"}, mcp_manual)]
    assert chunks == [{"reply": "you said: test"}]


# --- Child stderr routing and structuredContent unwrapping ---

@pytest.mark.asyncio
async def test_stdio_child_stderr_suppressed_by_default(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate, monkeypatch):
    """Without the opt-in, stdio children write stderr to os.devnull, not the host's stderr."""
    monkeypatch.delenv("UTCP_MCP_CHILD_STDERR", raising=False)
    session = await transport._get_or_create_session(SERVER_NAME, mcp_manual)
    try:
        assert session.connector.errlog is not sys.stderr
        assert session.connector.errlog.name == os.devnull
    finally:
        await transport._cleanup_session(SERVER_NAME, mcp_manual)


@pytest.mark.asyncio
async def test_stdio_child_stderr_inherit_opt_in(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate, monkeypatch):
    """UTCP_MCP_CHILD_STDERR=inherit restores the host's stderr for debugging."""
    monkeypatch.setenv("UTCP_MCP_CHILD_STDERR", "inherit")
    session = await transport._get_or_create_session(SERVER_NAME, mcp_manual)
    try:
        assert session.connector.errlog is sys.stderr
    finally:
        await transport._cleanup_session(SERVER_NAME, mcp_manual)


@pytest.mark.asyncio
async def test_process_tool_result_unwraps_only_single_key_result_wrapper(transport: McpCommunicationProtocol):
    """A FastMCP {"result": x} wrapper is unwrapped; a real object with a result key is not."""
    from types import SimpleNamespace
    assert transport._process_tool_result(SimpleNamespace(structuredContent={"result": 42}, content=[]), "t") == 42
    assert transport._process_tool_result(
        SimpleNamespace(structuredContent={"result": 1, "extra": 2}, content=[]), "t"
    ) == {"result": 1, "extra": 2}
    assert transport._process_tool_result(SimpleNamespace(structuredContent={"answer": 42}, content=[]), "t") == {"answer": 42}
    assert transport._process_tool_result(SimpleNamespace(structuredContent={"result": ["a", "b"]}, content=[]), "t") == ["a", "b"]
    # FastMCP only wraps non-object returns, so {"result": {...}} is a genuine
    # object return from the tool and must keep its shape.
    assert transport._process_tool_result(
        SimpleNamespace(structuredContent={"result": {"nested": True}}, content=[]), "t"
    ) == {"result": {"nested": True}}
    # No structuredContent: fall back to text content.
    text_only = SimpleNamespace(structuredContent=None, content=[SimpleNamespace(text="7")])
    assert transport._process_tool_result(text_only, "t") == 7


@pytest.mark.asyncio
async def test_mcp_client_and_session_are_reused_across_calls(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """Repeated calls with the same configuration reuse one client and one session
    instead of spawning a new server process per call."""
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "one"}, mcp_manual)
    assert len(transport._mcp_clients) == 1
    client_after_first = next(iter(transport._mcp_clients.values()))
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "two"}, mcp_manual)
    assert len(transport._mcp_clients) == 1
    assert next(iter(transport._mcp_clients.values())) is client_after_first
    assert list(client_after_first.sessions.keys()) == [SERVER_NAME]


@pytest.mark.asyncio
async def test_manuals_with_different_configurations_get_separate_clients(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """The protocol object is shared by every manual; one manual's calls must not
    evict another manual's sessions."""
    other_manual = McpCallTemplate(
        name="other_manual",
        call_template_type="mcp",
        config=McpConfig(mcpServers={"other_server": dict(mcp_manual.config.mcpServers[SERVER_NAME])}),
    )
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "a"}, mcp_manual)
    await transport.call_tool(None, "other_server.echo", {"message": "b"}, other_manual)
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "c"}, mcp_manual)
    assert len(transport._mcp_clients) == 2
    sessions = sorted(name for c in transport._mcp_clients.values() for name in c.sessions)
    assert sessions == sorted([SERVER_NAME, "other_server"])


@pytest.mark.asyncio
async def test_close_after_use_does_not_raise(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """close() used to raise AttributeError after cleaning up; it must complete."""
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "one"}, mcp_manual)
    await transport.close()
    assert transport._mcp_clients == {}


@pytest.mark.asyncio
async def test_changed_configuration_releases_the_stale_client(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """When a manual's configuration changes and nothing else uses the old one,
    the old client's sessions are closed instead of lingering until close()."""
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "a"}, mcp_manual)
    changed = McpCallTemplate(
        name=mcp_manual.name,
        call_template_type="mcp",
        config=McpConfig(mcpServers={SERVER_NAME: {**mcp_manual.config.mcpServers[SERVER_NAME], "env": {"CHANGED": "1"}}}),
    )
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "b"}, changed)
    assert len(transport._mcp_clients) == 1
    assert next(iter(transport._mcp_clients.values())).config["mcpServers"][SERVER_NAME]["env"] == {"CHANGED": "1"}


@pytest.mark.asyncio
async def test_deregistering_one_of_two_manuals_sharing_a_configuration_keeps_the_client(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    twin = McpCallTemplate(
        name="twin_manual",
        call_template_type="mcp",
        config=McpConfig(mcpServers=dict(mcp_manual.config.mcpServers)),
    )
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "a"}, mcp_manual)
    await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "b"}, twin)
    assert len(transport._mcp_clients) == 1

    await transport.deregister_manual(None, mcp_manual)
    # The twin still owns the configuration: its client and session survive.
    assert len(transport._mcp_clients) == 1
    assert await transport.call_tool(None, f"{SERVER_NAME}.echo", {"message": "c"}, twin) == {"reply": "you said: c"}

    await transport.deregister_manual(None, twin)
    assert transport._mcp_clients == {}


@pytest.mark.asyncio
async def test_same_manual_name_from_two_clients_with_different_configurations(transport: McpCommunicationProtocol, mcp_manual: McpCallTemplate):
    """The protocol is a process-wide singleton: two UtcpClient instances may register
    a manual of the same name with different configurations, and one must not
    close the other's client."""
    client_a, client_b = object(), object()
    manual_b = McpCallTemplate(
        name=mcp_manual.name,
        call_template_type="mcp",
        config=McpConfig(mcpServers={SERVER_NAME: {**mcp_manual.config.mcpServers[SERVER_NAME], "env": {"OWNER": "b"}}}),
    )
    await transport.call_tool(client_a, f"{SERVER_NAME}.echo", {"message": "a"}, mcp_manual)
    await transport.call_tool(client_b, f"{SERVER_NAME}.echo", {"message": "b"}, manual_b)
    assert len(transport._mcp_clients) == 2
    # Client a's session is still alive and reused.
    await transport.call_tool(client_a, f"{SERVER_NAME}.echo", {"message": "a2"}, mcp_manual)
    assert len(transport._mcp_clients) == 2

    await transport.deregister_manual(client_b, manual_b)
    assert len(transport._mcp_clients) == 1
    assert await transport.call_tool(client_a, f"{SERVER_NAME}.echo", {"message": "a3"}, mcp_manual) == {"reply": "you said: a3"}
