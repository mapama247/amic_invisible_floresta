from datetime import datetime

import pytest
import yaml

import draw_history as dh

OUTBOX = [{"name": "Montse", "partner": "Joan", "error": None},
          {"name": "Joan", "partner": "Laia", "error": None},
          {"name": "Laia", "partner": "Montse", "error": "550 mailbox unavailable"}]
SENT_AT = datetime(2026, 12, 24, 18, 32, tzinfo=dh.TIMEZONE)


def test_round_trip():
    key = dh.new_key()
    text = dh.make_entry("adults", SENT_AT, OUTBOX, key)
    assert sorted(dh.read_pairings(text, key)) == [("Joan", "Laia"), ("Laia", "Montse"), ("Montse", "Joan")]
    entry = dh.read_entry(text)
    assert entry["sent_at"] == "2026-12-24T18:32+01:00"
    assert entry["group"] == "adults"
    assert entry["participants"] == ["Joan", "Laia", "Montse"]
    assert (entry["emails_sent"], entry["emails_failed"]) == (2, 1)


def test_pairings_are_not_readable_in_the_file():
    text = dh.make_entry("adults", SENT_AT, OUTBOX, dh.new_key())
    encrypted = yaml.safe_load(text)["pairings_encrypted"]
    assert not any(name in encrypted for name in ("Montse", "Joan", "Laia"))
    assert "partner" not in text and text.startswith("# ")


def test_wrong_key_is_refused():
    text = dh.make_entry("adults", SENT_AT, OUTBOX, dh.new_key())
    with pytest.raises(ValueError):
        dh.read_pairings(text, dh.new_key())


def test_valid_key():
    assert dh.valid_key(dh.new_key())
    assert not dh.valid_key(None) and not dh.valid_key("") and not dh.valid_key("paste-the-generated-key-here")


def test_entry_path_and_local_time():
    assert dh.entry_path("kids", SENT_AT) == "past_draws/2026-12-24_1832_kids.yaml"
    assert dh.now().utcoffset() is not None  # always with the time zone


def test_plain_text_without_key():
    text = dh.make_entry("kids", SENT_AT, OUTBOX, None)
    entry = dh.read_entry(text)
    assert entry["pairings"] == {"Joan": "Laia", "Laia": "Montse", "Montse": "Joan"}
    assert "pairings_encrypted" not in entry and "xifrades" not in text
    assert dh.read_pairings(text) == [("Joan", "Laia"), ("Laia", "Montse"), ("Montse", "Joan")]


def test_encrypted_needs_the_key():
    text = dh.make_entry("adults", SENT_AT, OUTBOX, dh.new_key())
    with pytest.raises(ValueError):
        dh.read_pairings(text)
