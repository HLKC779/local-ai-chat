import asyncio
import json
import logging
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

OLLAMA_CHAT_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODEL = "qwen3:1.7b"
MAX_HISTORY_MESSAGES = 20
DATABASE_PATH = (
    Path.home()
    / "Library"
    / "Application Support"
    / "LocalAIChat"
    / "chat_history.sqlite3"
)

logger = logging.getLogger(__name__)


def initialize_database() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                sender TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def save_message(role: str, sender: str, content: str) -> None:
    with sqlite3.connect(DATABASE_PATH, timeout=30) as connection:
        connection.execute(
            "INSERT INTO chat_messages (role, sender, content) VALUES (?, ?, ?)",
            (role, sender, content),
        )


def load_recent_messages(limit: int) -> list[dict[str, str]]:
    with sqlite3.connect(DATABASE_PATH, timeout=30) as connection:
        rows = connection.execute(
            """
            SELECT role, sender, content
            FROM chat_messages
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [
        {"role": role, "sender": sender, "content": content}
        for role, sender, content in reversed(rows)
    ]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await asyncio.to_thread(initialize_database)
    yield


api = FastAPI(lifespan=lifespan)


class ConnectionManager:
    def __init__(self) -> None:
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        history = await asyncio.to_thread(
            load_recent_messages, MAX_HISTORY_MESSAGES
        )
        await websocket.send_text(
            json.dumps({"type": "history", "messages": history})
        )
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict[str, str]) -> None:
        payload = json.dumps(message)
        for connection in self.active_connections.copy():
            try:
                await connection.send_text(payload)
            except WebSocketDisconnect:
                self.disconnect(connection)


manager = ConnectionManager()
ai_response_lock = asyncio.Lock()


def request_ai_reply(messages: list[dict[str, str]]) -> str:
    request = Request(
        OLLAMA_CHAT_URL,
        data=json.dumps(
            {
                "model": OLLAMA_MODEL,
                "messages": messages,
                "stream": False,
                "think": False,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=120) as response:
        result = json.load(response)

    if not isinstance(result, dict) or not isinstance(result.get("message"), dict):
        raise ValueError("Ollama returned an unexpected response")

    content = result["message"].get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Ollama returned an empty response")
    return content.strip()


async def respond_with_ai() -> None:
    async with ai_response_lock:
        try:
            history = await asyncio.to_thread(
                load_recent_messages, MAX_HISTORY_MESSAGES
            )
        except (sqlite3.Error, OSError):
            logger.exception("Could not load local chat memory")
            await manager.broadcast(
                {
                    "type": "error",
                    "sender": "System",
                    "content": "The local chat memory could not be read.",
                }
            )
            return

        messages = [
            {"role": message["role"], "content": message["content"]}
            for message in history
        ]
        try:
            reply = await asyncio.to_thread(request_ai_reply, messages)
        except (URLError, TimeoutError, ValueError, KeyError):
            logger.exception("Could not get a reply from the local Ollama model")
            await manager.broadcast(
                {
                    "type": "error",
                    "sender": "System",
                    "content": "The local AI could not respond. Check that Ollama is running with qwen3:1.7b.",
                }
            )
            return

        try:
            await asyncio.to_thread(save_message, "assistant", "Qwen", reply)
        except (sqlite3.Error, OSError):
            logger.exception("Could not save the local AI response")
            await manager.broadcast(
                {
                    "type": "error",
                    "sender": "System",
                    "content": "The AI replied, but its response could not be saved to local memory.",
                }
            )
            return

        await manager.broadcast(
            {"type": "message", "sender": "Qwen", "content": reply}
        )


@api.get("/")
def page() -> FileResponse:
    return FileResponse(Path(__file__).with_name("chat.html"))


@api.websocket("/chat")
async def chat(websocket: WebSocket) -> None:
    await manager.connect(websocket)
    try:
        while True:
            content = (await websocket.receive_text()).strip()
            if not content:
                continue

            try:
                await asyncio.to_thread(save_message, "user", "Browser", content)
            except (sqlite3.Error, OSError):
                logger.exception("Could not save a chat message")
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "error",
                            "sender": "System",
                            "content": "Your message could not be saved to local memory.",
                        }
                    )
                )
                continue

            await manager.broadcast(
                {"type": "message", "sender": "Browser", "content": content}
            )
            asyncio.create_task(respond_with_ai())
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)


if __name__ == "__main__":
    uvicorn.run(api, host="127.0.0.1", port=8000)
