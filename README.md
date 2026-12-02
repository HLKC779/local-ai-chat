# Local AI Chat

A small, single-room chat app built with FastAPI WebSockets and a local Qwen model served by Ollama.

- Chat messages are pushed to every connected browser immediately.
- Qwen 3 1.7B automatically responds to messages using Ollama on your computer.
- Chat history is stored locally in SQLite. The app restores the most recent 20 messages for the browser and the model after a restart; the database keeps the full transcript.
- Chat content is not sent to a cloud AI service.

## Requirements

- Python 3.10 or newer
- [Ollama](https://ollama.com/)
- The `qwen3:1.7b` model

## Setup

Pull the model once:

```bash
ollama pull qwen3:1.7b
```

Create a Python environment and install the app dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Make sure Ollama is running, then start the server:

```bash
python main.py
```

Open <http://127.0.0.1:8000/> in two browser windows to chat. The server binds to localhost, so it is only available on the current computer.

## Local chat memory

On macOS, the SQLite transcript is stored at:

```text
~/Library/Application Support/LocalAIChat/chat_history.sqlite3
```

The database is intentionally excluded from Git. Stop the server before deleting this file if you want to clear the saved chat.

## Tests

Run the local memory tests with:

```bash
python -m unittest discover -s tests -v
```
