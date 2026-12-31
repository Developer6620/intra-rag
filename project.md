# Project notes

## What this is

A multi-client RAG chatbot. The admin connects a client's MySQL database, picks
the columns the chatbot may use, adds files, and hands out a link or API key.
Rebuilt from the scripts in the parent folder. Behaviour and UI are meant to be
the same. See README.md for commands, layers and security.

## Progress

Every feature of the original works. On 31 December 2026 both versions were run
side by side on real Qdrant and MariaDB with a stand-in for Ollama:

- 82 requests gave the same status and reply.
- All 54 requests to the model were identical, so Gemma is asked the same things.
- 18 screens matched, apart from rendering noise that the original also shows
  against itself.

Not yet run with the real Gemma, on Windows, or as a Docker image.

## Decisions

- **Start command is `service.py`.** The admin page tells people to run it, and
  the page may not change.
- **Own Qdrant collection, `intrarag_documents`.** The folder watcher removes
  chunks of files that are not in its folder. With the old name it would have
  deleted what the original had stored.
- **Prompts are unchanged, word for word.** Protection against instructions in
  files does not rely on them. See the top of `application/prompts.py`.
- **`stage2.py` was not carried over as a separate flow.** It was an earlier,
  files-only version of stage 4 with its own prompt. `ask --files-only` covers it.
- **Links and API keys are encrypted, not hashed,** because the dashboard has to
  show them again. Clients saved by the original are read and then encrypted.
- **`SqlGuard` rewrites tables instead of checking columns.** The database then
  rejects hidden columns, however the query is written.

## Different from the original

- `DB_PASSWORD` must be set in `.env` for `check`, `ask` and `local-chat`.
- Host names other than localhost need `ALLOWED_HOSTS`.
- 10 wrong keys in a minute give a 429 for the rest of that minute.
- JSON requests over 1 MB give a 413.
- 422 replies no longer repeat what was sent.
- Deleting a client or file while Qdrant is down gives a clear 503, not a 500.
- If `SECRET_KEY` is lost, saved links and keys are lost too, not only the
  database passwords.
- Changes to files in `ui` need a restart.

## Next steps

- Chat history, so follow-up questions work.
- A server with HTTPS.

## Known issues

- An error text in `ui/index.html` says to check `stage4.py serve`. Here that
  command is `service.py local-chat`. Left alone because the UI may not change.
- Money is described as PKR and "count every order" is in the SQL rules for all
  clients. Both come from the sample database and were kept.
- `ADMIN_NAME` defaults to Mahmood Ali, as before.
