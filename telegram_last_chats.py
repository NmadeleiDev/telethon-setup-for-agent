#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv
    from telethon.errors import PhoneCodeExpiredError, PhoneCodeInvalidError, SessionPasswordNeededError
    from telethon.sync import TelegramClient
except ImportError as exc:
    missing = exc.name or "dependency"
    print(
        f"Missing dependency: {missing}. Install them with "
        "`pip install -r requirements.txt`.",
        file=sys.stderr,
    )
    raise SystemExit(1) from exc


API_ID_KEYS = ("TELEGRAM_API_ID", "APP_ID")
API_HASH_KEYS = ("TELEGRAM_API_HASH", "API_HASH")
PHONE_KEYS = ("TELEGRAM_PHONE",)
PASSWORD_KEYS = ("TELEGRAM_2FA_PASSWORD", "TELEGRAM_PASSWORD")


def parse_args() -> argparse.Namespace:
    repo_root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Non-interactive Telegram CLI using Telethon."
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=repo_root / ".env",
        help="Path to the .env file with Telegram API credentials and phone data.",
    )
    parser.add_argument(
        "--session",
        default=str(repo_root / "telegram_cli"),
        help="Session file prefix. Telethon will create <value>.session.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    send_code_parser = subparsers.add_parser(
        "send-code",
        help="Send a Telegram login code to the phone number from .env.",
    )
    send_code_parser.set_defaults(handler=handle_send_code)

    sign_in_parser = subparsers.add_parser(
        "sign-in",
        help="Complete sign-in with the code received from Telegram.",
    )
    sign_in_parser.add_argument(
        "--code",
        required=True,
        help="Telegram login code received after running send-code.",
    )
    sign_in_parser.set_defaults(handler=handle_sign_in)

    list_chats_parser = subparsers.add_parser(
        "list-chats",
        help="Print the latest chats from an existing authorized session.",
    )
    list_chats_parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="How many chats to print.",
    )
    list_chats_parser.set_defaults(handler=handle_list_chats)

    return parser.parse_args()


def read_env(keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = os.getenv(key)
        if value:
            return value
    return None


def load_env_file(env_file: Path) -> None:
    if not env_file.exists():
        raise FileNotFoundError(
            f"Expected environment file at {env_file}. Create it from .env.example."
        )
    load_dotenv(dotenv_path=env_file, override=True)


def load_credentials() -> tuple[int, str]:
    api_id_raw = read_env(API_ID_KEYS)
    api_hash = read_env(API_HASH_KEYS)

    if not api_id_raw or not api_hash:
        raise ValueError(
            "Missing TELEGRAM_API_ID/APP_ID or TELEGRAM_API_HASH/API_HASH in .env."
        )

    try:
        api_id = int(api_id_raw)
    except ValueError as exc:
        raise ValueError("TELEGRAM_API_ID/APP_ID must be an integer.") from exc

    return api_id, api_hash


def load_phone() -> str:
    phone = read_env(PHONE_KEYS)
    if not phone:
        raise ValueError("Missing TELEGRAM_PHONE in .env.")
    return phone


def load_password(required: bool = False) -> str | None:
    password = read_env(PASSWORD_KEYS)
    if required and not password:
        raise ValueError(
            "This account requires 2FA. Set TELEGRAM_2FA_PASSWORD "
            "(or TELEGRAM_PASSWORD) in .env."
        )
    return password


def login_state_path(session_name: str) -> Path:
    session_path = Path(session_name)
    return session_path.with_name(f"{session_path.name}.login.json")


def save_login_state(path: Path, phone: str, phone_code_hash: str) -> None:
    path.write_text(
        json.dumps(
            {
                "phone": phone,
                "phone_code_hash": phone_code_hash,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def load_login_state(path: Path) -> dict[str, str]:
    if not path.exists():
        raise FileNotFoundError(
            f"Expected login state file at {path}. Run `send-code` first."
        )

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid login state file at {path}.") from exc

    phone = data.get("phone")
    phone_code_hash = data.get("phone_code_hash")
    if not phone or not phone_code_hash:
        raise ValueError(
            f"Login state file at {path} is missing phone or phone_code_hash."
        )

    return {"phone": phone, "phone_code_hash": phone_code_hash}


def remove_login_state(path: Path) -> None:
    if path.exists():
        path.unlink()


def dialog_kind(dialog: object) -> str:
    if getattr(dialog, "is_user", False):
        return "user"
    if getattr(dialog, "is_group", False):
        return "group"
    if getattr(dialog, "is_channel", False):
        return "channel"
    return "chat"


def display_name(user: object) -> str:
    first_name = getattr(user, "first_name", None) or ""
    last_name = getattr(user, "last_name", None) or ""
    username = getattr(user, "username", None)
    full_name = " ".join(part for part in (first_name, last_name) if part).strip()
    if full_name:
        return full_name
    if username:
        return f"@{username}"
    return str(getattr(user, "id", "unknown"))


def handle_send_code(args: argparse.Namespace) -> int:
    api_id, api_hash = load_credentials()
    phone = load_phone()
    state_path = login_state_path(args.session)

    client = TelegramClient(args.session, api_id, api_hash)
    client.connect()
    try:
        if client.is_user_authorized():
            remove_login_state(state_path)
            print("Session is already authorized.")
            return 0

        sent_code = client.send_code_request(phone)
    finally:
        client.disconnect()

    if not sent_code.phone_code_hash:
        print("Telegram did not return a phone_code_hash.", file=sys.stderr)
        return 1

    save_login_state(state_path, phone, sent_code.phone_code_hash)

    print("Login code requested.")
    print(f"phone={phone}")
    print(f"login_state_file={state_path}")
    if sent_code.timeout is not None:
        print(f"code_timeout_seconds={sent_code.timeout}")
    print("next_step=run sign-in --code <telegram_code>")
    return 0


def handle_sign_in(args: argparse.Namespace) -> int:
    api_id, api_hash = load_credentials()
    env_phone = load_phone()
    state_path = login_state_path(args.session)
    login_state = load_login_state(state_path)
    phone = login_state["phone"]
    phone_code_hash = login_state["phone_code_hash"]

    if env_phone != phone:
        raise ValueError(
            "TELEGRAM_PHONE in .env does not match the phone stored in the login state."
        )

    client = TelegramClient(args.session, api_id, api_hash)
    client.connect()
    try:
        if client.is_user_authorized():
            remove_login_state(state_path)
            me = client.get_me()
            print(f"Session is already authorized as {display_name(me)}.")
            return 0

        try:
            client.sign_in(phone=phone, code=args.code, phone_code_hash=phone_code_hash)
        except SessionPasswordNeededError:
            password = load_password(required=True)
            client.sign_in(password=password)
        except PhoneCodeExpiredError:
            remove_login_state(state_path)
            print("The login code expired. Run `send-code` again.", file=sys.stderr)
            return 1
        except PhoneCodeInvalidError:
            print("The login code is invalid.", file=sys.stderr)
            return 1

        me = client.get_me()
    finally:
        client.disconnect()

    remove_login_state(state_path)
    print(f"Signed in successfully as {display_name(me)}.")
    return 0


def handle_list_chats(args: argparse.Namespace) -> int:
    if args.limit < 1:
        print("--limit must be at least 1.", file=sys.stderr)
        return 1

    api_id, api_hash = load_credentials()

    client = TelegramClient(args.session, api_id, api_hash)
    client.connect()
    try:
        if not client.is_user_authorized():
            print(
                "Session is not authorized. Run `send-code`, then `sign-in --code ...`.",
                file=sys.stderr,
            )
            return 1

        dialogs = client.get_dialogs(limit=args.limit)
    finally:
        client.disconnect()

    if not dialogs:
        print("No chats found.")
        return 0

    for index, dialog in enumerate(dialogs, start=1):
        title = dialog.name or "<untitled>"
        last_message_at = (
            dialog.date.isoformat(sep=" ", timespec="seconds")
            if dialog.date
            else "unknown"
        )
        print(
            f"{index}. {title} [{dialog_kind(dialog)}] "
            f"id={dialog.id} last_message_at={last_message_at}"
        )

    return 0


def main() -> int:
    args = parse_args()

    try:
        load_env_file(args.env_file)
        return args.handler(args)
    except (FileNotFoundError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
