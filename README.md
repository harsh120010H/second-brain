# Silent Second Brain

A **voice-first personal list manager** for people who think in English, Hindi and Hinglish.

Tap one button, speak naturally ("jeans leni hai aur kal Python course dekhna hai"), and the app files each thing into the right list. It never talks back. You see a small receipt on screen, and if you say "shopping list dikha" it simply opens that list.

> Built by Harsh to fix a daily habit problem: thinking *"yaad rakhunga"* and then forgetting half of it at the store.
> **Built with AI assistance (Claude).** I designed the idea and the rules, tested it on my own real sentences, debugged it, and deployed it myself.

---

## What it does

- **Speak, don't type.** Mic button, then Whisper transcription (English, Hindi, Hinglish).
- **Auto-routing.** Several different things in one breath go to the right lists. No duplicate lists.
- **New list only when you ask.** "Goa Trip ki nayi list bana aur sunscreen add kar" creates one. Anything else never does.
- **Deadlines are optional.** Default is no deadline. Say a time, date, month or year and it appears in **Upcoming** (with precision: exact time, day, month or year).
- **Silent, visual-first.** A paper-slip receipt confirms what was filed. One tap to undo.
- **Works offline.** No signal in a mall? Commands wait on your phone and are sent when you are back online. "Kal" still means *the day after you spoke*, not the day it was sent.
- **Installable on your phone** (PWA) with a home-screen "Record" shortcut.
- **Multiple users.** The admin adds friends; each friend gets their own token and a separate list. No code is shared.

### Example

| You say | What happens |
|---|---|
| "jeans leni hai aur kal Python course dekhna hai" | Two items: Jeans in Shopping, Python course in Learning with a deadline of tomorrow |
| "Groceries ki list banao, apple 1kg, banana 2 dozen, avocado 3pcs nai 4 krdo" | New list *Groceries* with Apple 1kg, Banana 2 dozen, Avocado 4pcs |
| "wo wali cheez leni hai" | Saved to Inbox as is. Nothing is invented |
| "shopping list dikha" | Opens the Shopping list silently |
| "jeans le li" | Marks the Jeans item done |
| "9 baje nahi 10 baje kar do" | Edits the existing item's time |

---
## Screenshots

<p align="center">
  <img src="docs/receipt.png" width="250" alt="Receipt">
  <img src="docs/home.png" width="250" alt="Home">
  <img src="docs/inbox.png" width="250" alt="Inbox">
</p>

---
## How it works

```mermaid
flowchart LR
    A[Mic / typed text] --> B[Whisper speech-to-text]
    B --> C[LLM turns text into actions JSON]
    C --> D[Code validates every action]
    D --> E[(SQLite, one file per user)]
    E --> F[PWA screen + receipt + undo]
```

**The LLM never writes to the database.** It only proposes `actions`. My code checks each one and applies it.

Seven actions: `add`, `complete`, `edit`, `move`, `delete`, `show`, `create_list`.

### Safety nets (do not trust the model blindly)

- A new list is created only if the transcript explicitly asks for one.
- Unknown list id, or confidence below 0.6, goes to **Inbox** with a suggested list.
- If the model skips part of what you said, the code retries **only the missed part** once.
- Anything still missed is saved in Inbox **flagged**, one item per missed part. Nothing is silently lost.
- If every AI provider is down, the raw transcript is saved to Inbox.
- Each voice command is one batch, so **Undo** reverses the whole command (including edits and moves).
- Fallback chain: primary model, other models on the same provider, second provider, local Ollama (optional), raw Inbox.

---

## Tech stack

| Part | Choice |
|---|---|
| Backend | Python, FastAPI, SQLite |
| Speech-to-text | Whisper (`whisper-large-v3-turbo` on Groq) |
| LLM | Any OpenAI-compatible API (Groq and NVIDIA NIM tested) |
| Optional local model | Ollama, used as a background checker or last fallback |
| Frontend | One-file vanilla JS PWA, service worker, IndexedDB offline queue |
| Hosting | Ubuntu VPS, systemd, Caddy (automatic HTTPS) |

---

## Project structure

```
app/
  config.py    settings from .env
  db.py        SQLite schema, per-user database path
  schemas.py   action model
  prompt.py    system prompt, rules, few-shot examples
  llm.py       provider fallback chain, JSON parsing
  engine.py    validation, apply actions, undo, missed-part recovery
  stt.py       Groq Whisper client
  users.py     friends: hashed tokens, per-user DB, daily limit
  main.py      API, auth guard, admin endpoints, serves web/
web/           index.html, sw.js, manifest.json, icons
tests/         pytest (logic, API, multi-user)
eval/          real-model test on Hinglish sentences
```

---

## Run it locally

Requires Python 3.10+.

```bash
python -m venv venv
# Windows: venv\Scripts\activate    macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
```

Fill the LLM lines in `.env` (key, model name), then:

```bash
python -m pytest -q                      # logic tests, no internet needed
python eval/run_eval.py                  # real model on Hinglish cases
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://localhost:8000`. The mic works on `localhost` or HTTPS only.
Leave `APP_TOKEN` empty for single-user local development.

### Configuration (`.env`)

| Variable | Purpose |
|---|---|
| `LLM_BASE_URL`, `LLM_API_KEYS`, `LLM_MODEL` | Primary provider (comma-separate keys for key fallback) |
| `LLM_FALLBACK_MODELS` | Other models tried on the same provider |
| `LLM2_*` | Second provider, tried if the first fails or is slow |
| `LLM_TIMEOUT`, `LLM_MAX_RETRIES` | Timeouts and retries |
| `LLM_CONFIDENCE_THRESHOLD` | Below this, items go to Inbox (default 0.6) |
| `STT_API_KEYS`, `STT_MODEL`, `STT_LANGUAGE` | Whisper settings (uses the Groq LLM key if empty) |
| `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_THINK`, `OLLAMA_AUDIT` | Optional local model |
| `APP_TOKEN` | Admin token. Set it before putting the app on the internet |
| `DATA_DIR`, `USER_DAILY_LIMIT` | Where per-user databases live, and the daily command limit for non-admin users |
| `DB_PATH`, `TIMEZONE`, `USE_MOCK` | Admin database path, timezone, mock mode for development |

---

## Multi-user (admin and friends)

- The admin token comes from `APP_TOKEN`.
- In the app, the admin opens **Users**, adds a friend, and copies a ready-made invite message (link plus token).
- Each friend has a **separate SQLite file** under `DATA_DIR`. Friends cannot see each other's data or open admin screens.
- Tokens are stored **hashed** (SHA-256); the token is shown once.
- The admin can disable, re-enable, reset the token of, or delete a user (delete removes their data permanently).

---

## Deploying

I run it on a small Ubuntu VPS:

1. Copy the project to the server, create a venv, `pip install -r requirements.txt`, and create a server-side `.env`.
2. Run it as a **systemd** service bound to `127.0.0.1:8000`.
3. Put **Caddy** in front for automatic HTTPS:

```
your-domain.example {
    reverse_proxy 127.0.0.1:8000
}
```

4. Open only ports 80 and 443 (plus SSH) in the firewall.
5. Back up `brain.db` and the `data/` folder regularly.

Never commit `.env`, `*.db`, `data/` or private keys. They are in `.gitignore`.

---

## Privacy and limits

- Your audio and text are sent to third-party AI providers (Whisper and the LLM). Do not say passwords or bank details.
- The server owner can technically read the database files of every user.
- Free API tiers have rate limits; with many users at once a request can fall back to a slower provider or to the raw Inbox.

---

## Status and known gaps

- **Tests:** pytest suite passes. The `eval/` suite runs real Hinglish sentences against the live model; the last full run was 17 of 19, and the prompt was improved afterwards (a full re-run is still pending).
- **Not done yet:** duplicate detection, recurring tasks, inline item editing in the UI, location reminders, automatic backups, a weekly "do you still want this?" review.
- Whisper can mishear in noisy places; the "Suna:" line on the receipt shows what it heard.

---

## License

Not decided yet. All rights reserved for now.
