"""Record of the real draws (never the practice ones), kept in the private data repo.

One YAML file per draw, e.g. past_draws/2026-12-24_1832_adults.yaml. Who played, when and how many
emails went out are readable. Who gives to whom is either encrypted with HISTORY_KEY (kept in the
app's secrets), so opening the repo does not spoil the surprise, or, when no key is given (the
kids' draw), plain text. read_pairings() reads both, for a future "past draws" page.
"""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import yaml
from cryptography.fernet import Fernet, InvalidToken

FOLDER = "past_draws"
TIMEZONE = ZoneInfo("Europe/Madrid")  # Streamlit Cloud runs on UTC
HEADER_ENCRYPTED = ("# Sorteig enviat des de la web. Les parelles (qui regala a qui) estan xifrades amb\n"
                    "# HISTORY_KEY, la clau guardada als Secrets de la web. No editis aquest fitxer.\n")
HEADER_PLAIN = "# Sorteig enviat des de la web. No editis aquest fitxer.\n"


def new_key() -> str:
    return Fernet.generate_key().decode()


def valid_key(key) -> bool:
    try:
        Fernet(key)
        return True
    except (TypeError, ValueError):
        return False


def now() -> datetime:
    return datetime.now(TIMEZONE)


def entry_path(group: str, sent_at: datetime) -> str:
    return f"{FOLDER}/{sent_at:%Y-%m-%d_%H%M}_{group}.yaml"


def make_entry(group: str, sent_at: datetime, outbox: list, key) -> str:
    """The file's text for one draw. outbox: the sent messages (name, partner, error).
    key: encrypt the pairings with it; None: write them in plain text."""
    pairs = [[m["name"], m["partner"]] for m in outbox]
    data = {
        "sent_at": sent_at.isoformat(timespec="minutes"),
        "group": group,
        "participants": sorted(m["name"] for m in outbox),  # sorted: the order would hint at the pairs
        "emails_sent": sum(m["error"] is None for m in outbox),
        "emails_failed": sum(m["error"] is not None for m in outbox),
    }
    if key is None:
        data["pairings"] = {giver: receiver for giver, receiver in sorted(pairs)}  # giver: receiver
        header = HEADER_PLAIN
    else:
        data["pairings_encrypted"] = Fernet(key).encrypt(json.dumps(pairs, ensure_ascii=False).encode()).decode()
        header = HEADER_ENCRYPTED
    return header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)


def read_entry(text: str) -> dict:
    return yaml.safe_load(text) or {}


def read_pairings(text: str, key=None) -> list:
    """[(giver, receiver), ...] of one history file. Encrypted ones need the key (ValueError if wrong)."""
    entry = read_entry(text)
    if "pairings" in entry:
        return sorted(entry["pairings"].items())
    if key is None:
        raise ValueError("these pairings are encrypted: HISTORY_KEY needed")
    try:
        raw = Fernet(key).decrypt(entry["pairings_encrypted"].encode())
    except InvalidToken:
        raise ValueError("wrong HISTORY_KEY for this file") from None
    return [tuple(pair) for pair in json.loads(raw)]
