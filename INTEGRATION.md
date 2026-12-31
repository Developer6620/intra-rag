# The chatbot service

One service, many clients. Each client has their own files, their own database
connection, their own allowed columns, and their own link and key.

## Start it

Docker Desktop (Qdrant) and Ollama must be running.

```powershell
python.exe -m pip install -r requirements.txt
copy .env.example .env
python.exe service.py admin-key
python.exe service.py serve
```

Run `admin-key` once and keep the key private. Then open
http://localhost:8001/admin and sign in with it.

## Add a client

1. **Add client** and give it a name.
2. **Data access**: enter host, port, username and password. Leave the database
   name empty to pick from a list. Tick the columns the chatbot may use, then
   press **Save access**. Nothing is allowed until you do.
3. **Files**: add their PDF, TXT or MD files.
4. **Share**: copy the link, the embed code or the key.

Ask the client for a read-only database login:

```sql
CREATE USER 'chatbot'@'YOUR-SERVER-ADDRESS' IDENTIFIED BY 'a long password';
GRANT SELECT ON their_database.* TO 'chatbot'@'YOUR-SERVER-ADDRESS';
```

## Three ways a client can use it

| Way | For |
|---|---|
| Link | Opening the chat page directly |
| Embed code | Showing the chat page inside their own site |
| API key | Their backend asks, and they build the screen |

The API is `POST /v1/chat` with the header `X-API-Key`. From a FastAPI backend:

```python
import os

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI()


class Question(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@app.post("/ask")
async def ask(question: Question):  # add your own login check here
    try:
        async with httpx.AsyncClient(timeout=300) as http:
            reply = await http.post(
                os.environ["CHATBOT_URL"] + "/v1/chat",
                headers={"X-API-Key": os.environ["CHATBOT_KEY"]},
                json={"message": question.message},
            )
            reply.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "The assistant is not available.")
    return reply.json()
```

The reply is `{"answer": "...", "source": "files", "files": ["policy.pdf"]}`.
`source` is `files`, `database` or `both`.

| Status | Meaning |
|---|---|
| 401 | The key is missing or wrong, or the chatbot is turned off |
| 422 | The message is empty or longer than 2,000 characters |
| 429 | More than 10 questions, or 10 wrong keys, in a minute |
| 503 | The chatbot cannot answer now |

`examples/ask_chatbot.php` does the same from plain PHP.

## How the data is protected

- Hidden columns are removed from the query before it runs, so the database
  itself rejects any attempt to use them.
- The connection is read-only, even if the login could make changes.
- Database passwords, links and API keys are encrypted in `data/clients.json`. The key for that is
  `SECRET_KEY` in `.env`. Back up both, and never commit either.
- Clients never see the SQL or the raw rows.

A link works for anyone who has it. Allow only what everyone at that client may
see, and use **Make new link** if it spreads too far.

## Before real clients use it

- Run it on a server with HTTPS, and put its name in `ALLOWED_HOSTS` in `.env`. Until then the links open on your computer only.
- That server must be able to reach each client's database.
- Gemma E2B on a laptop answers one question at a time, slowly. Several clients
  need a stronger machine.
