"""
The participants list as the website edits it: one row per person, with a stable id.

Exclusions point to ids, not names, so renaming someone updates every list that mentions
them, and deleting someone removes them from everyone's exclusions.
A row is {"id": int, "playing": bool, "name": str, "email": str, "birth": date | None,
"exclude": [ids]}.
"""
from datetime import date
from typing import List, Tuple

import utils
from Person import Kid, Person

EXCLUDE_LABEL = "No pot regalar a"


def new_row(row_id: int) -> dict:
    return {"id": row_id, "playing": True, "name": "", "email": "", "birth": None, "exclude": []}


def rows_from_people(people: List[Person]) -> List[dict]:
    ids = {p.name: i for i, p in enumerate(people)}
    return [{
        "id": ids[p.name],
        "playing": p.active,
        "name": p.name,
        "email": p.email,
        "birth": getattr(p, "birthdate", None),
        "exclude": [ids[n] for n in p.exclude if n in ids],
    } for p in people]


def next_id(rows: List[dict]) -> int:
    return max((r["id"] for r in rows), default=-1) + 1


def delete_row(rows: List[dict], row_id: int) -> List[dict]:
    return [{**r, "exclude": [e for e in r["exclude"] if e != row_id]} for r in rows if r["id"] != row_id]


def snapshot(rows: List[dict]) -> tuple:
    """Hashable, comparable copy of the rows, for undo/redo."""
    return tuple((r["id"], bool(r["playing"]), r["name"], r["email"], r["birth"], tuple(r["exclude"]))
                 for r in rows)


def rows_from_snapshot(snap: tuple) -> List[dict]:
    return [{"id": i, "playing": playing, "name": name, "email": email, "birth": birth, "exclude": list(exclude)}
            for i, playing, name, email, birth, exclude in snap]


def is_blank(row: dict) -> bool:
    return not row["name"].strip() and not row["email"].strip() and row["birth"] is None and not row["exclude"]


def rows_to_people(rows: List[dict], is_kids: bool) -> Tuple[List[Person], List[str]]:
    """Returns (people, errors). Errors are in Catalan, for the person using the website.
    Rows left completely empty (e.g. just added) are ignored."""
    rows = [r for r in rows if not is_blank(r)]
    names = {r["id"]: r["name"].strip() for r in rows}
    errors, people, seen = [], [], set()
    for position, r in enumerate(rows, start=1):
        name, email = names[r["id"]], r["email"].strip()
        if not name:
            errors.append(f"A la persona número {position} li falta el nom.")
            continue
        if name in seen:
            errors.append(f"El nom {name} surt més d'un cop. Fes servir noms diferents (p. ex. «Núria G.»).")
            continue
        seen.add(name)
        if not utils.validate_email(email):
            errors.append(f"{name}: el correu «{email or '(buit)'}» no és vàlid.")
        if is_kids:
            if r["birth"] is None:
                errors.append(f"{name}: falta la data de naixement.")
            elif r["birth"] > date.today():
                errors.append(f"{name}: la data de naixement és en el futur.")
        exclude = [names[e] for e in r["exclude"] if e != r["id"] and names.get(e)]
        if errors:
            continue
        if is_kids:
            people.append(Kid(name, email, r["birth"].strftime("%d-%m-%Y"), exclude=exclude, active=r["playing"]))
        else:
            people.append(Person(name, email, exclude=exclude, active=r["playing"]))
    return (people if not errors else []), errors
