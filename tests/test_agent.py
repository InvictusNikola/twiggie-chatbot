import asyncio

import pytest
from mcp import Client

from app.agent import is_yes, order_blocked, recent
from app.mcp_server import mcp

SHOWN = [{"role": "tool", "content": '{"confirmation_id": "cnf_1"}'}]


@pytest.mark.parametrize("text", ["yes", "Yes, place it", "ok", "haan kar do", "theek hai"])
def test_yes(text):
    assert is_yes(text)


@pytest.mark.parametrize("text", ["no", "yes but make it two", "wait", "nahi", "what is the total?", "don't place it"])
def test_not_yes(text):
    assert not is_yes(text)


def test_order_needs_a_preview_from_an_earlier_message():
    assert order_blocked("cnf_1", [], "yes")
    assert order_blocked("cnf_2", SHOWN, "yes")
    assert order_blocked("cnf_1", SHOWN, "make it two")
    assert order_blocked("cnf_1", SHOWN, "yes") is None


def test_history_is_cut_at_a_user_message():
    turn = [{"role": "user"}, {"role": "assistant"}, {"role": "tool"}]
    assert len(recent(turn * 10)) == 18
    assert recent(turn * 10)[0]["role"] == "user"


def test_mcp_needs_a_token(client):
    assert client.post("/mcp", json={}).status_code == 401


def test_mcp_tool_names_and_schemas():
    async def list_tools():
        async with Client(mcp) as c:
            return (await c.list_tools()).tools
    tools = asyncio.run(list_tools())
    assert [t.name for t in tools] == [
        "search_restaurants", "get_menu", "add_to_cart", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    ]
    assert all(t.input_schema and t.output_schema for t in tools)


def test_mcp_call_uses_the_token_owner(client, login):
    headers = {**login(allergens=["peanut"]), "Accept": "application/json, text/event-stream",
               "MCP-Protocol-Version": "2025-06-18"}
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "add_to_cart", "arguments": {"dish_id": "D0001", "quantity": 2}}}
    result = client.post("/mcp", headers=headers, json=call).json()["result"]
    assert result["structuredContent"]["total"] == 686
    assert client.get("/api/cart", headers=headers).json()["total"] == 686
