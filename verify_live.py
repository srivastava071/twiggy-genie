"""Run against a trusted Twiggy server. --voice spends about five Sarvam calls."""

import argparse
import asyncio
import base64
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def verify(url, voice):
    async with httpx.AsyncClient(base_url=url, timeout=120) as http:
        health = await http.get("/healthz")
        health.raise_for_status()
        assert health.json()["status"] == "ok"
        assert (await http.post("/mcp")).status_code == 401
        r = await http.post(
            "/api/eval/token",
            json={
                "city": "Bengaluru",
                "diet": "veg",
                "allergens": ["peanut"],
                "budget": 500,
            },
        )
        r.raise_for_status()
        http.headers["Authorization"] = "Bearer " + r.json()["token"]
        async with streamable_http_client(url + "/mcp", http_client=http) as (
            read,
            write,
            _,
        ):
            async with ClientSession(read, write) as session:
                await session.initialize()
                assert len((await session.list_tools()).tools) == 8

                async def tool(name, **kwargs):
                    result = await session.call_tool(name, kwargs)
                    assert not result.isError
                    return result.structuredContent

                assert (await tool("add_to_cart", dish_id="D0001"))["total"] == 343
                assert (await tool("preview_order"))["confirmation_id"]
                assert (await tool("place_order", confirmation_id="invalid"))["error"]
                assert not (await tool("track_order"))["order_id"]
                assert not (
                    await tool("add_to_cart", dish_id="D0001", quantity=0, mode="set")
                )["items"]
        print("PASS: HTTP health, auth, MCP, safe cart and preview. No order placed.")
        if voice:
            assert (await http.get("/api/sarvam/status")).json()[
                "configured"
            ], "Set SARVAM_API_KEY first"
            speech = await http.post(
                "/api/sarvam/speak", json={"text": "I want a spicy dosa."}
            )
            speech.raise_for_status()
            audio = base64.b64decode(speech.json()["audio"])
            assert audio.startswith(b"RIFF")
            result = await http.post(
                "/api/sarvam/listen",
                content=audio,
                headers={"Content-Type": "audio/wav"},
            )
            result.raise_for_status()
            print("Sarvam transcript:", result.json()["text"])
            assert "dosa" in result.json()["text"].lower()
            reply = await http.post(
                "/api/chat", json={"text": "spicy dosa", "smart": True}
            )
            reply.raise_for_status()
            assert (
                "sarvam_agent" in reply.text
                and "preview_order" in reply.text
                and "local_fallback" not in reply.text
            )
            print("PASS: Sarvam speech round trip and AI agent order preview")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--voice", action="store_true")
    args = parser.parse_args()
    asyncio.run(verify(args.url.rstrip("/"), args.voice))
