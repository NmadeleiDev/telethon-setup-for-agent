# Telegram Agent Setup Guide

This repository is designed for an agent-operated Telegram login flow.

`telegram_last_chats.py` is not meant to be the final product logic. It is a
template/bootstrap script whose job is to:

- verify that Telethon credentials and auth work
- complete the login flow without stdin prompts
- create the local Telethon `.session` file the agent can reuse later

After setup is complete, the agent should implement whatever Telethon-based
script or logic is needed for the human's actual request. The existing script is
only the setup template and a simple smoke test.

The intended handoff is:

1. The user sends the agent a `.env` file with Telegram app credentials and phone details.
2. The agent saves that file as `.env` in this directory and runs `send-code`.
3. Telegram sends the verification code to the user.
4. The user sends that verification code to the agent.
5. The agent runs `sign-in --code ...` to finish authentication.
6. The agent can then run `list-chats` as a smoke test or implement the actual
   Telethon workflow the human asked for, using the saved session.

No step should require stdin prompts.

## What The Agent Needs

The user should provide a `.env` file with:

```dotenv
TELEGRAM_API_ID=123456
TELEGRAM_API_HASH=your_api_hash_here
TELEGRAM_PHONE=+15551234567
TELEGRAM_2FA_PASSWORD=your_2fa_password_here
```

Required:

- `TELEGRAM_API_ID`
- `TELEGRAM_API_HASH`
- `TELEGRAM_PHONE`

Optional:

- `TELEGRAM_2FA_PASSWORD`

`TELEGRAM_2FA_PASSWORD` is only needed if Telegram two-step verification is enabled for that account.

## One-Time Environment Setup

The agent should prepare the local environment with:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Then write the user-provided `.env` contents into `.env` in the repo root.

## Agent Workflow

This workflow is only for bootstrapping auth and producing a reusable local
Telethon session. It is not the agent's end goal.

### Step 1: Request the login code

The agent runs:

```bash
python3 telegram_last_chats.py send-code
```

Expected result:

- Telegram sends a verification code to the user
- the script creates `telegram_cli.login.json`
- the script prints the next step to run

At this point, the agent should ask the user for the Telegram verification code.

### Step 2: Complete sign-in with the user-provided code

After the user replies with the code, the agent runs:

```bash
python3 telegram_last_chats.py sign-in --code 12345
```

Expected result:

- the session is authorized
- `telegram_cli.session` is available for future runs
- `telegram_cli.login.json` is removed after successful sign-in

If the account requires Telegram 2FA, the script reads `TELEGRAM_2FA_PASSWORD` from `.env`. The agent should not expect a separate password prompt.

### Step 3: Use the authenticated session

After auth succeeds, the agent can run:

```bash
python3 telegram_last_chats.py list-chats --limit 5
```

This command is just a verification step. Once it works, the agent should treat
the local `.session` file as the reusable auth state and then write or modify
whatever Telethon code is needed for the real task.

## Recovery Rules

If `sign-in --code ...` fails because the code expired:

1. run `python3 telegram_last_chats.py send-code` again
2. ask the user for the new code
3. rerun `python3 telegram_last_chats.py sign-in --code ...`

If the script reports that the session is already authorized, the agent can skip auth and go straight to `list-chats`.

If the script reports that the session is not authorized, the agent should restart the flow from `send-code`.

If Telegram 2FA is enabled and `.env` does not contain `TELEGRAM_2FA_PASSWORD`, the agent should ask the user to update `.env` and then rerun `sign-in --code ...`.

## Files Created

- `telegram_cli.session`: Telethon session database for the authorized account
- `telegram_cli.login.json`: temporary state used between `send-code` and `sign-in`

Both files are sensitive. The agent should avoid printing their contents back to the user.

## Minimal Agent Script

The exact sequence an agent should follow is:

```text
1. Receive `.env` from the user.
2. Save it as `.env` in this directory.
3. Ensure dependencies are installed.
4. Run `python3 telegram_last_chats.py send-code`.
5. Ask the user for the Telegram verification code.
6. Run `python3 telegram_last_chats.py sign-in --code <user_code>`.
7. Run `python3 telegram_last_chats.py list-chats --limit 5` to verify the session works.
8. Implement or run the Telethon logic that actually satisfies the human's request, reusing the saved `.session`.
```
