import sys
import pytest
import random
from datetime import date
from pathlib import Path
from unittest.mock import patch

import utils
from Person import Kid, Person

FIXTURES = Path(__file__).parent / "fixtures"


def make_people(names_excludes):
    """Build Person list from [(name, exclude_list), ...]."""
    return [
        Person(name=name, email=f"{name.lower()}@example.com", exclude=list(excludes))
        for name, excludes in names_excludes
    ]


def pairing_map(participants):
    return {p.name: p.partner.name for p in participants}


class TestValidateEmail:
    def test_valid(self):
        assert utils.validate_email("user@example.com")
        assert utils.validate_email("user+tag@example.co.uk")

    def test_invalid(self):
        assert not utils.validate_email("")
        assert not utils.validate_email(None)
        assert not utils.validate_email("not-an-email")
        assert not utils.validate_email("@missing-local.com")


class TestValidateParticipants:
    def test_ok(self):
        people = make_people([("A", ["B"]), ("B", []), ("C", [])])
        utils.validate_participants(people)

    def test_duplicate_names(self):
        people = [
            Person("A", "a@example.com"),
            Person("A", "a2@example.com"),
            Person("B", "b@example.com"),
        ]
        with pytest.raises(ValueError, match="Duplicate"):
            utils.validate_participants(people)

    def test_invalid_email(self):
        people = make_people([("A", []), ("B", []), ("C", [])])
        people[0].email = "bad"
        with pytest.raises(ValueError, match="Invalid email"):
            utils.validate_participants(people)

    def test_invalid_exclude(self):
        people = make_people([("A", ["Z"]), ("B", []), ("C", [])])
        with pytest.raises(ValueError, match="Invalid exclude"):
            utils.validate_participants(people)


class TestPairPeople:
    def test_valid_assignment(self):
        people = make_people([
            ("A", ["B"]),
            ("B", ["A"]),
            ("C", []),
            ("D", []),
        ])
        random.seed(1)
        utils.pair_people(people)

        pairs = pairing_map(people)
        assert set(pairs.keys()) == {"A", "B", "C", "D"}
        assert set(pairs.values()) == {"A", "B", "C", "D"}
        assert pairs["A"] != "A" and pairs["A"] != "B"
        assert pairs["B"] != "B" and pairs["B"] != "A"
        for giver, receiver in pairs.items():
            assert giver != receiver

    def test_reproducible_with_seed(self):
        def draw(seed):
            people = make_people([
                ("A", []),
                ("B", []),
                ("C", []),
                ("D", []),
            ])
            random.seed(seed)
            utils.pair_people(people)
            return pairing_map(people)

        assert draw(42) == draw(42)
        assert draw(42) != draw(99)

    def test_too_few_people(self):
        people = make_people([("A", []), ("B", [])])
        with pytest.raises(AssertionError, match="Not enough"):
            utils.pair_people(people)

    def test_impossible_exclusions_raises(self):
        people = make_people([
            ("A", ["B", "C"]),
            ("B", ["A", "C"]),
            ("C", ["A", "B"]),
        ])
        with pytest.raises(RuntimeError, match="Could not find a valid pairing"):
            utils.pair_people(people, max_attempts=50)


class TestComposeMessage:
    def test_adult(self):
        giver = Person("xavi", "m@example.com")
        giver.partner = Person("berta", "e@example.com")
        msg = utils.compose_message(giver, "Hola {name} -> {partner}")
        assert msg == "Hola Xavi -> BERTA"

    def test_kid(self):
        giver = Kid("quim", "p@example.com", "11-03-2017")
        partner = Kid("mar", "l@example.com", "04-10-2018")
        giver.partner = partner
        msg = utils.compose_message(giver, "Hola {name} -> {partner} ({age})")
        assert msg.startswith("Hola Quim -> MAR (")
        assert msg.endswith(")")


class TestPerson:
    def test_exclude_default_not_shared(self):
        a = Person("A", "a@example.com")
        b = Person("B", "b@example.com")
        a.exclude.append("B")
        assert b.exclude == []


class TestReadYaml:
    def test_invalid_yaml_raises(self, tmp_path):
        bad = tmp_path / "bad.yaml"
        bad.write_text("Xavi:\n  email: [unclosed\n")
        with pytest.raises(ValueError, match="Error reading YAML"):
            utils.read_yaml(str(bad))


class TestKid:
    def test_invalid_birthdate(self):
        with pytest.raises(ValueError, match="Invalid date format"):
            Kid("quim", "p@example.com", "2017-02-25")

    def test_future_birthdate_rejected(self):
        with patch("Person.date") as mock_date:
            mock_date.today.return_value = date(2026, 11, 7)
            mock_date.side_effect = lambda *a, **k: date(*a, **k)
            with pytest.raises(ValueError, match="in the future"):
                Kid("quim", "p@example.com", "01-01-2030")

    def test_age_in_years(self):
        with patch("Person.date") as mock_date:
            mock_date.today.return_value = date(2026, 11, 7)
            mock_date.side_effect = lambda *a, **k: date(*a, **k)
            kid = Kid("quim", "p@example.com", "11-03-2017")
            assert kid.age == "9 anys"

    def test_age_one_year(self):
        with patch("Person.date") as mock_date:
            mock_date.today.return_value = date(2026, 11, 7)
            mock_date.side_effect = lambda *a, **k: date(*a, **k)
            kid = Kid("baby", "b@example.com", "01-10-2025")
            assert kid.age == "1 any"


class TestProcessYamlData:
    def test_adults_fixture(self):
        people = utils.process_yaml_data(str(FIXTURES / "adults.yaml"))
        assert len(people) == 4
        assert all(isinstance(p, Person) and not isinstance(p, Kid) for p in people)
        by_name = {p.name: p for p in people}
        assert by_name["Núria"].exclude == ["Albert"]
        assert by_name["Xavi"].exclude == []

    def test_kids_fixture(self):
        people = utils.process_yaml_data(str(FIXTURES / "kids.yaml"))
        assert len(people) == 3
        assert all(isinstance(p, Kid) for p in people)
        by_name = {p.name: p for p in people}
        assert by_name["Quim"].exclude == ["Mar"]


class TestParseArgs:
    def test_seed_and_dry_run(self, monkeypatch):
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "run.py",
                "--participants",
                "participants.yaml",
                "--template",
                "template.txt",
                "--dry_run",
                "--seed",
                "7",
            ],
        )
        args = utils.parse_args()
        assert args.dry_run is True
        assert args.seed == 7
        assert args.smtp_host == "smtp.gmail.com"
        assert args.smtp_port == 465
