"""
Website for the family Secret Santa (Amic Invisible / Caga Tió).

Run locally:   streamlit run app.py
Settings come from Streamlit secrets (.streamlit/secrets.toml or the Streamlit Cloud settings),
falling back to environment variables / .env. See README.md.
"""
import hmac
import html
import math
import os
import random
import string
import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml
from dotenv import load_dotenv

import draw_history
import roster
import utils
from history import History
from storage import GitHubStore, LocalStore, MemoryStore, StorageError

ROOT = Path(__file__).parent
HEADER_IMAGE = ROOT / "assets" / "header.webp"
PAGE_STYLE = """<style>
[data-testid="stHeader"] {display: none;}
[data-testid="stMainBlockContainer"] {padding-top: 1rem; max-width: 60rem;}
.st-key-page_header img {border-radius: 12px;}
.st-key-page_header [data-testid="stElementToolbar"] {display: none !important;}
/* No toolbar on tables (add row, columns, download, search, fullscreen), except the
   "delete rows" button that appears only while rows are selected. */
[data-testid="stElementContainer"]:has([data-testid="stDataFrame"])
  [data-testid="stElementToolbarButton"]:not(:has([aria-label="Delete row(s)"])) {display: none !important;}
/* Participants list (step 1). Wide screens: one line per person under the column titles, so the
   fields' own labels are hidden, and everything is always shown. Phones: the columns stack, so no
   titles row and each person is a card, closed (only Juga and the name) until its arrow opens it. */
@media (min-width: 640px) {
  [class*="st-key-roster_row_"] [data-testid="stWidgetLabel"] {display: none;}
  [class*="st-key-delete_"] button p {display: none;}
  [class*="st-key-toggle_"] {display: none;}
}
@media (max-width: 639.98px) {
  .st-key-roster_head {display: none;}
  [class*="st-key-roster_row_"] {border: 1px solid #e6d9c7; border-radius: 10px; padding: 0.5rem 0.75rem;
                                 position: relative;}
  /* Open card, top line: "Juga", the delete button right after it, and the arrow that closes the
     card in the top-right corner (far from delete). That column lies over the top line, so it lets
     clicks through to the tick box except on its buttons. */
  [class*="st-key-roster_row_"] [data-testid="stColumn"]:has([class*="st-key-delete_"]) {
    position: absolute; top: 0.25rem; left: 0.75rem; right: 0.5rem; width: auto !important;
    min-width: 0 !important; pointer-events: none;}
  [class*="st-key-roster_row_"] [data-testid="stColumn"]:has([class*="st-key-delete_"]) button {pointer-events: auto;}
  [class*="st-key-roster_row_"] [class*="st-key-delete_"] {order: -1; margin-left: 5.5rem; margin-right: auto;}
  /* Kids: name and birth date side by side, half each. */
  [class*="st-key-roster_row_"] [data-testid="stHorizontalBlock"]:has([class*="_birth"]) {flex-wrap: wrap;}
  [class*="st-key-roster_row_"] [data-testid="stHorizontalBlock"]:has([class*="_birth"]) > [data-testid="stColumn"]:has([class*="_name"]),
  [class*="st-key-roster_row_"] [data-testid="stHorizontalBlock"]:has([class*="_birth"]) > [data-testid="stColumn"]:has([class*="_birth"]) {
    flex: 1 1 calc(50% - 0.5rem) !important; width: calc(50% - 0.5rem) !important; min-width: 0 !important;}
  [class*="st-key-roster_row_"] [data-testid="stHorizontalBlock"]:has([class*="_birth"]) > [data-testid="stColumn"]:has([class*="_name"]) {order: 1;}
  [class*="st-key-roster_row_"] [data-testid="stHorizontalBlock"]:has([class*="_birth"]) > [data-testid="stColumn"]:has([class*="_birth"]) {order: 2;}
  [class*="st-key-roster_row_"] [data-testid="stHorizontalBlock"]:has([class*="_birth"]) > [data-testid="stColumn"]:has([class*="_email"]) {order: 3;}
  [class*="st-key-roster_row_"] [data-testid="stHorizontalBlock"]:has([class*="_birth"]) > [data-testid="stColumn"]:has([class*="_exclude"]) {order: 4;}
  [class*="st-key-toggle_"] button p {display: none;}
  /* Closed card: one line with the tick box, the name and the arrow that opens it. */
  [class*="st-key-roster_row_"]:not([class*="_open"]) [data-testid="stHorizontalBlock"] {
    flex-wrap: nowrap !important; align-items: center;}
  [class*="st-key-roster_row_"]:not([class*="_open"]) [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has([class*="_email"]),
  [class*="st-key-roster_row_"]:not([class*="_open"]) [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has([class*="_birth"]),
  [class*="st-key-roster_row_"]:not([class*="_open"]) [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has([class*="_exclude"]),
  [class*="st-key-roster_row_"]:not([class*="_open"]) [class*="st-key-delete_"],
  [class*="st-key-roster_row_"]:not([class*="_open"]) [data-testid="stWidgetLabel"],
  [class*="st-key-roster_row_"]:not([class*="_open"]) [class*="_playing"] [data-testid="stMarkdownContainer"] {display: none;}
  [class*="st-key-roster_row_"]:not([class*="_open"]) [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has([class*="_playing"]) {
    flex: 0 0 auto !important; width: auto !important; min-width: 0 !important; order: 0;}
  [class*="st-key-roster_row_"]:not([class*="_open"]) [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has([class*="_name"]) {
    flex: 1 1 auto !important; width: auto !important; min-width: 0 !important; order: 1;}
  /* The name reads as plain text, not as a box to fill in. It can still be edited by tapping it,
     and then a faint outline shows. */
  [class*="st-key-roster_row_"]:not([class*="_open"]) [class*="_name"] div:has(> input) {
    background: transparent !important; border-color: transparent !important;}
  [class*="st-key-roster_row_"]:not([class*="_open"]) [class*="_name"] div:has(> input:focus) {
    border-color: #e6d9c7 !important;}
  [class*="st-key-roster_row_"]:not([class*="_open"]) [class*="_name"] input {
    padding-left: 0.25rem; font-size: 1.05rem; font-weight: 500;}
  [class*="st-key-roster_row_"]:not([class*="_open"]) [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has([class*="st-key-delete_"]) {
    position: static; flex: 0 0 auto !important; width: auto !important; min-width: 0 !important; order: 2;}
}
/* Pick-lists: when the names don't fit on one line, wrap onto more lines instead of hiding them. */
[data-testid="stMultiSelectTagsContainer"] {flex-wrap: wrap; overflow: visible; height: auto; max-height: none;}
[data-testid="stMultiSelect"] div:has([data-testid="stMultiSelectTagsContainer"]) {height: auto !important; max-height: none !important;}
.st-key-roster_head p {overflow-wrap: normal; word-break: normal; hyphens: none;}
/* Test email: the result stays on the button's line; a long error wraps inside its own space. */
.st-key-mail_test_row {flex-wrap: nowrap;}
.st-key-mail_test_row > * {min-width: 0; flex-shrink: 1;}
.st-key-mail_test_row > :first-child {flex-shrink: 0;}
/* Undo/redo: no shortcut badge on the button (it is in the tooltip), smaller grey text. */
.st-key-table_undo kbd {display: none;}
/* Login: the "No la recordo" button, small and grey like the undo/redo ones. */
.st-key-password_hint button {color: #8a7b6c; font-size: 0.85rem;}
.st-key-table_actions {flex-wrap: nowrap;}
.st-key-table_actions button {white-space: nowrap;}
.st-key-table_undo button {color: #8a7b6c; font-size: 0.85rem;}
/* No "Press Enter to apply/submit" hints anywhere: leaving a box applies it too, and the login
   form has its own "Entra" button. */
[data-testid="InputInstructions"] {display: none;}
</style>"""
REQUIRED_PLACEHOLDERS = ("name", "partner")
# Login: at most this many wrong passwords in any rolling window, counted for all visitors together.
MAX_LOGIN_FAILURES = 10
LOGIN_WINDOW_SECONDS = 15 * 60

GROUPS = {  # the first one is selected when the page opens
    "adults": {
        "label": "🌲 Amic Invisible (adults)",
        "participants": "participants/adults.yaml",
        "template": "templates/amic_invisible_adults.txt",
        "demo_participants": "demo/adults.yaml",
        "kids": False,
        "subject": "🌲 Amic Invisible 🌲",
        "encrypt_pairings": True,  # in the draw history: opening the data repo must not spoil it
    },
    "kids": {
        "label": "🪵 Caga Tió (nens)",
        "participants": "participants/kids.yaml",
        "template": "templates/caga_tio_nens.txt",
        "demo_participants": "demo/kids.yaml",
        "kids": True,
        "subject": "🪵 Caga Tió 🪵",
        "encrypt_pairings": False,  # plain text in the history: no secret worth keeping
    },
}

COL_PLAYING, COL_NAME, COL_EMAIL, COL_BIRTH, COL_EXCLUDE = (
    "Juga", "Nom", "Email", "Data de naixement", "No pot regalar a")


# ---------------------------------------------------------------- settings & storage

load_dotenv(ROOT / ".env")


def setting(key, default=None):
    try:
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:  # no secrets file at all
        pass
    return os.getenv(key, default)


DEMO = (setting("DEMO_MODE", "false") or "").lower() in ("1", "true", "yes")


def get_store():
    if DEMO:
        if "demo_store" not in st.session_state:
            files = {}
            for g in GROUPS.values():
                files[g["participants"]] = (ROOT / g["demo_participants"]).read_text(encoding="utf-8")
                files[g["template"]] = (ROOT / g["template"]).read_text(encoding="utf-8")
            st.session_state.demo_store = MemoryStore(files)
        return st.session_state.demo_store
    token, repo = setting("GITHUB_TOKEN"), setting("GITHUB_REPO")
    if token and repo:
        return GitHubStore(token, repo, setting("GITHUB_BRANCH", "main"))
    return LocalStore(ROOT)


# ---------------------------------------------------------------- login

def page_header():
    """The banner instead of a text title, with little empty space above it."""
    st.html(PAGE_STYLE)
    with st.container(key="page_header"):
        st.image(str(HEADER_IMAGE), width="stretch", alt="Amic Invisible, La Floresta")


@st.cache_resource
def login_failures():
    """Shared by every visitor of this server, so a refresh does not reset it."""
    return []


def login_gate():
    if DEMO or st.session_state.get("authenticated"):
        return
    expected = setting("APP_PASSWORD")
    page_header()
    if not expected:
        st.error("Falta configurar la contrasenya del web (APP_PASSWORD). Mira el README.")
        st.stop()

    failures = login_failures()
    now = time.time()
    failures[:] = [t for t in failures if now - t < LOGIN_WINDOW_SECONDS]
    if len(failures) >= MAX_LOGIN_FAILURES:
        # Each failure stops counting LOGIN_WINDOW_SECONDS after it happened: wait for the oldest one.
        minutes = max(1, math.ceil((LOGIN_WINDOW_SECONDS - (now - failures[0])) / 60))
        st.error(f"Massa intents fallits. Torna-ho a provar d'aquí a {minutes} "
                 f"{'minut' if minutes == 1 else 'minuts'}.")
        st.stop()

    with st.form("login"):
        # "current-password": a login, not a sign-up, so browsers offer to fill/save it, not invent a new one.
        password = st.text_input("Contrasenya", type="password", autocomplete="current-password")
        submitted = st.form_submit_button("Entra")
    # The hint only on request, from a discreet button under the form (pressing it again hides the
    # hint). Outside the form: a button inside it would submit the form, and count as a failed login.
    # As text rather than a placeholder in the box: a placeholder cannot wrap and gets cut off on phones.
    st.button("No la recordo", icon=":material/help:", type="tertiary", size="small", key="password_hint",
              on_click=lambda: st.session_state.update(
                  show_password_hint=not st.session_state.get("show_password_hint")))
    if st.session_state.get("show_password_hint"):
        st.caption("Els 4 primers gossos de La Floresta, per ordre de defunció, tot junt i en minúscules.")
    if submitted:
        if hmac.compare_digest(password.encode(), expected.encode()):
            st.session_state.authenticated = True
            st.rerun()
        failures.append(now)
        time.sleep(1.5)
        st.error("Contrasenya incorrecta.")
    st.stop()


# ---------------------------------------------------------------- participants list (step 1)

FIELDS = ("playing", "name", "email", "birth", "exclude")


def widget_key(key, field, row_id):
    # The version changes when rows are restored (undo, reload...), so every field is recreated
    # showing the restored value instead of keeping what the browser had.
    return f"p_{key}_{st.session_state[f'rows_version_{key}']}_{row_id}_{field}"


def sync_rows(key):
    """Copy what the user typed into the fields back into the rows."""
    for r in st.session_state[f"rows_{key}"]:
        for field in FIELDS:
            k = widget_key(key, field, r["id"])
            if k in st.session_state:
                value = st.session_state[k]
                r[field] = list(value) if field == "exclude" else value


def refresh_fields(key):
    st.session_state[f"rows_version_{key}"] += 1


def begin_change(key):
    """Before a button changes the rows: remember the current state, so it can be undone."""
    sync_rows(key)
    st.session_state[f"history_{key}"].record(roster.snapshot(st.session_state[f"rows_{key}"]))


def add_person(key):
    begin_change(key)
    rows = st.session_state[f"rows_{key}"]
    row = roster.new_row(roster.next_id(rows))
    rows.append(row)
    open_rows(key).add(row["id"])  # on phones a new person's card starts open, to fill everything in


def open_rows(key):
    """Ids of the people whose card is open on phones (there, a card shows only Juga and the name)."""
    return st.session_state.setdefault(f"open_rows_{key}", set())


def toggle_row(key, row_id):
    open_rows(key).symmetric_difference_update({row_id})


def delete_person(key, row_id):
    begin_change(key)
    st.session_state[f"rows_{key}"] = roster.delete_row(st.session_state[f"rows_{key}"], row_id)
    refresh_fields(key)  # other people's pick-lists lose the deleted person


def ask_delete(key, row_id):
    st.session_state["pending_delete"] = (key, row_id)


@st.dialog("Estàs segur?")
def confirm_delete(key, row_id, name):
    st.write(f"S'esborrarà {name or 'aquesta persona'} de la llista.")
    with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
        if st.button("Ignorar", key="cancel_delete"):
            st.rerun()
        if st.button("Eliminar", key="confirm_delete", type="primary"):
            delete_person(key, row_id)
            st.rerun()


def undo(key, redo=False):
    begin_change(key)
    history = st.session_state[f"history_{key}"]
    snap = history.redo() if redo else history.undo()
    if snap is not None:
        st.session_state[f"rows_{key}"] = roster.rows_from_snapshot(snap)
        refresh_fields(key)


def describe_problem_ca(problem):
    return {
        "too_few": "Calen com a mínim 3 participants que juguin.",
        "cannot_give": f"{problem['name']} té tothom a «{COL_EXCLUDE}», així que no pot regalar a ningú.",
        "cannot_receive": f"Tothom té {problem['name']} a «{COL_EXCLUDE}», així que ningú li pot regalar.",
        "impossible": "Amb aquestes exclusions no hi ha cap manera que tothom faci i rebi un sol regal. "
                      "Treu alguna exclusió.",
    }[problem["kind"]]


def template_error(template, is_kids):
    sample = {"name": "Nom", "partner": "NOM", **({"age": "7 anys"} if is_kids else {})}
    try:
        template.format(**sample)
    except (KeyError, IndexError):
        allowed = "{name}, {partner}" + (", {age}" if is_kids else "")
        return f"El missatge té una marca entre claus que no existeix. Pots fer servir: {allowed}."
    except ValueError:
        return "El missatge té una clau «{» o «}» sense tancar."
    used = {field for _, field, _, _ in string.Formatter().parse(template) if field is not None}
    missing = [f"{{{f}}}" for f in REQUIRED_PLACEHOLDERS if f not in used]
    if missing:
        return (f"Al missatge hi falta {' i '.join(missing)}: sense això el correu no diria "
                "qui el rep o a qui ha de regalar.")
    return None


# ---------------------------------------------------------------- state

def load_group(store, key):
    group = GROUPS[key]
    text = store.read(group["participants"]) or ""
    data = yaml.safe_load(text) if text.strip() else None
    people = utils.participants_from_dict(data) if data else []
    template = store.read(group["template"])
    if template is None:  # not in the private data repo yet: start from the template in this repo
        template = (ROOT / group["template"]).read_text(encoding="utf-8")
    template = template.rstrip()  # no empty line at the end of the box
    rows = roster.rows_from_people(people)
    st.session_state[f"rows_{key}"] = rows
    st.session_state[f"rows_version_{key}"] = st.session_state.get(f"rows_version_{key}", 0) + 1
    if f"history_{key}" in st.session_state:
        st.session_state[f"history_{key}"].record(roster.snapshot(rows))  # reloading can be undone too
    else:
        st.session_state[f"history_{key}"] = History(roster.snapshot(rows))
    st.session_state[f"saved_people_{key}"] = utils.participants_to_yaml(people) if people else ""
    st.session_state[f"template_{key}"] = template
    st.session_state[f"message_{key}"] = template
    st.session_state[f"saved_template_{key}"] = template


def history_key():
    """Key that encrypts the pairings in the draw history. Demo: a throwaway one."""
    if DEMO:
        return st.session_state.setdefault("demo_history_key", draw_history.new_key())
    key = setting("HISTORY_KEY")
    return key if draw_history.valid_key(key) else None


def save_draw_record(store, key, outbox):
    """Write (or, after a retry, rewrite) this draw's file in the history."""
    record = st.session_state.setdefault(f"draw_record_{key}", {"sent_at": draw_history.now().isoformat()})
    sent_at = datetime.fromisoformat(record["sent_at"])
    try:
        store.write(draw_history.entry_path(key, sent_at),
                    draw_history.make_entry(key, sent_at, outbox,
                                            history_key() if group["encrypt_pairings"] else None),
                    f"Record {key} draw (website)")
    except StorageError as e:
        st.warning(f"Els correus han sortit, però no s'ha pogut guardar a l'historial: {e}")


# ---------------------------------------------------------------- sending

def email_settings():
    return {
        "sender_addr": setting("EMAIL_ADDRESS"),
        "sender_pwd": setting("EMAIL_PASSWORD"),
        "smtp_host": setting("SMTP_HOST", "smtp.gmail.com"),
        "smtp_port": int(setting("SMTP_PORT", "465")),
    }


def deliver(outbox):
    """Send every message in the outbox that is not sent yet. Updates each item's 'error'."""
    pending = [m for m in outbox if m["error"] is not None]
    if not pending:
        return
    if DEMO:
        errors = [None] * len(pending)
    else:
        errors = utils.send_emails(messages=pending, **email_settings())
    for m, err in zip(pending, errors):
        m["error"] = err


# ---------------------------------------------------------------- page

st.set_page_config(page_title="Amic Invisible La Floresta", page_icon="🎁", layout="centered")
login_gate()
store = get_store()

page_header()

key = st.radio("Quin sorteig vols fer?", list(GROUPS), format_func=lambda k: GROUPS[k]["label"],
               horizontal=True)
group = GROUPS[key]

if f"rows_{key}" not in st.session_state or st.session_state.pop(f"reload_{key}", False):
    try:
        load_group(store, key)
    except (StorageError, ValueError, yaml.YAMLError) as e:
        st.error(f"No s'han pogut llegir les dades: {e}")
        st.stop()

# ---- 1. participants
st.header("1. Participants")

columns = [  # (field, title, relative width)
    ("playing", COL_PLAYING, 0.6),
    ("name", COL_NAME, 1.15),
    ("email", COL_EMAIL, 2.3),
] + ([("birth", COL_BIRTH, 1.65)] if group["kids"] else []) + [
    ("exclude", COL_EXCLUDE, 4.6),
    ("delete", "", 0.35),
]
widths = [c[2] for c in columns]

sync_rows(key)  # so every pick-list already shows names as just typed
rows = st.session_state[f"rows_{key}"]
names = {r["id"]: r["name"].strip() for r in rows}

# Column titles. Hidden on phones, where each field has its own label.
with st.container(key="roster_head"):
    for cell, (_, title, _) in zip(st.columns(widths, vertical_alignment="bottom"), columns):
        if title:
            cell.markdown(f"**{title}**")

for r in rows:
    rid = r["id"]
    is_open = rid in open_rows(key)
    with st.container(key=f"roster_row_{rid}" + ("_open" if is_open else "")):
        cells = st.columns(widths, vertical_alignment="center")
        for cell, (field, title, _) in zip(cells, columns):
            wkey = widget_key(key, field, rid)
            if field == "playing":
                cell.checkbox(title, value=r["playing"], key=wkey)
            elif field in ("name", "email"):
                cell.text_input(title, value=r[field], key=wkey, placeholder=title)
            elif field == "birth":
                cell.date_input(title, value=r["birth"], min_value=date(1990, 1, 1), max_value=date.today(),
                                format="DD/MM/YYYY", key=wkey)
            elif field == "exclude":
                options = [o for o in names if o != rid and names[o]]
                cell.multiselect(title, options, default=[e for e in r["exclude"] if e in options],
                                 format_func=lambda o: names.get(o, "?"), key=wkey,
                                 placeholder="Ningú")
            else:
                buttons = cell.container(horizontal=True, gap="small", horizontal_alignment="right")
                buttons.button("Amaga" if is_open else "Mostra", key=f"toggle_{key}_{rid}", type="tertiary",
                               icon=":material/expand_less:" if is_open else ":material/expand_more:",
                               on_click=toggle_row, args=(key, rid))
                buttons.button("Esborra", icon=":material/delete:", key=f"delete_{key}_{rid}", type="tertiary",
                            help=f"Esborra {names[rid] or 'aquesta persona'}",
                            on_click=ask_delete, args=(key, rid))
sync_rows(key)
# Deleting asks first. The question is shown once; closing it any other way also keeps the person.
pending = st.session_state.pop("pending_delete", None)
if pending and pending[0] == key and pending[1] in names:
    confirm_delete(key, pending[1], names[pending[1]])

# Undo/redo: every change to the list is remembered for this visit.
history = st.session_state[f"history_{key}"]
state = roster.snapshot(rows)
history.record(state)

# One line, also on phones: add a person on the left, undo/redo on the right.
with st.container(key="table_actions", horizontal=True, vertical_alignment="center", gap="small"):
    st.button("Afegeix una persona", icon=":material/person_add:", type="tertiary", key=f"add_{key}",
              on_click=add_person, args=(key,))
    # Small, discreet buttons; the keyboard shortcuts are the main way to use them.
    undo_box = st.container(key="table_undo", horizontal=True, horizontal_alignment="right", gap="small")
with undo_box:
    st.button("Desfés", icon=":material/undo:", type="tertiary", size="small", shortcut="Ctrl+Z", key="undo",
              disabled=not history.can_undo, help="Desfà l'últim canvi (Ctrl+Z)",
              on_click=undo, args=(key,))
    st.button("Refés", icon=":material/redo:", type="tertiary", size="small", shortcut="Ctrl+Shift+Z",
              key="redo", disabled=not history.can_redo, help="Torna a fer el canvi desfet (Ctrl+Shift+Z)",
              on_click=undo, args=(key,), kwargs={"redo": True})

people, row_errors = roster.rows_to_people(rows, group["kids"])
# Short status lines, so each fits on one line of a phone.
for err in row_errors:
    st.error(f"❌ {err}")

# Live status of the table: is a draw possible with who is playing?
playing = utils.active_participants(people) if not row_errors else []
problems = utils.find_problems(playing) if not row_errors else []
for problem in problems:
    st.error(f"❌ {describe_problem_ca(problem)}")
if not row_errors and not problems:
    st.success(f"✅ {len(playing)} participants i el sorteig és possible")

# ---- 2. message
st.header("2. Missatge")
placeholders = ["`{name}`: Nom de qui fa el regal", "`{partner}`: Nom de qui rep el regal"] + (
    ["`{age}`: Edat de qui rep el regal"] if group["kids"] else [])
st.caption("Marques disponibles:\n" + "".join(f"\n* {p}" for p in placeholders))
# Streamlit forgets a box's text while the box is not on screen (e.g. while the other group is shown),
# so keep our own copy and put it back.
if f"template_{key}" not in st.session_state:
    st.session_state[f"template_{key}"] = st.session_state[f"message_{key}"]
template = st.text_area("Text del correu", key=f"template_{key}", height="content", label_visibility="collapsed")
st.session_state[f"message_{key}"] = template
tpl_error = template_error(template, group["kids"])
if tpl_error:
    st.error(tpl_error)

# ---- back to the default (what is in the data repo). The website never changes the data repo:
# edits only last while the page is open, and the draw uses what is on screen.
new_people_yaml = utils.participants_to_yaml(people) if people else ""
changed = bool(row_errors) or (new_people_yaml != st.session_state[f"saved_people_{key}"]
                               or template != st.session_state[f"saved_template_{key}"])
if st.button("⏮️ Tornar a la versió per defecte", disabled=not changed, width="stretch",
             help="Desfà els canvis i torna a carregar la llista i el missatge guardats."):
    st.session_state[f"reload_{key}"] = True
    st.rerun()

# ---- 3. draw & send
st.header("3. Sorteig")
ready = not row_errors and not tpl_error and not problems
mail = email_settings()
mail_ready = DEMO or (mail["sender_addr"] and mail["sender_pwd"])
history_ready = not group["encrypt_pairings"] or history_key() is not None
if not mail_ready:
    st.error("Falta configurar el correu que envia (EMAIL_ADDRESS i EMAIL_PASSWORD). Mira el README.")
elif not DEMO:
    with st.expander("✉️ Comprova que el correu funciona"):
        # One test per visit is enough: after a success the button stays off (no pile of test emails).
        test_result = st.session_state.get("mail_test")  # None, "ok" or "error"
        # The result goes beside the button, even on phones (no wrapping onto a line of its own).
        with st.container(key="mail_test_row", horizontal=True, vertical_alignment="center", gap="medium"):
            if st.button("Enviar correu de prova", disabled=bool(tpl_error) or test_result == "ok"):
                body = template.format(**{"name": "Prova", "partner": "(NOM SECRET)",
                                          **({"age": "7 anys"} if group["kids"] else {})})
                with st.spinner("Enviant..."):
                    err = utils.send_emails(messages=[{"to": mail["sender_addr"], "subject": "[PROVA] " + group["subject"],
                                                       "body": body}], **mail)[0]
                if err:
                    print(f"Test email failed: {err}", flush=True)  # details only in the server log
                st.session_state["mail_test"] = "error" if err else "ok"
                st.rerun()
            # Plain HTML text, so the address is not turned into a blue link.
            if test_result == "ok":
                st.html('<span style="color:#2e7d32">✅ Funciona</span>', width="content")
            elif test_result == "error":
                st.html(f'<span style="color:#b3261e; overflow-wrap:anywhere">Error: revisa la configuració de '
                        f'{html.escape(mail["sender_addr"])}</span>', width="content")

if not history_ready:
    st.error("Falta configurar la clau de l'historial (HISTORY_KEY), o no és vàlida. Mira el README.")

outbox_key = f"outbox_{key}"
dry_key = f"dryrun_{key}"


def draw_outbox(participants, text):
    random.seed()
    try:
        drawn = utils.pair_people(participants)
    except RuntimeError:
        st.error("No s'ha trobat cap sorteig vàlid. Torna-ho a provar o treu alguna exclusió.")
        st.stop()
    return [{"name": p.name, "partner": p.partner.name, "to": p.email, "subject": group["subject"],
             "body": utils.compose_message(p, text), "error": "pendent"} for p in drawn]

outbox = st.session_state.get(outbox_key)

if outbox is None:
    st.write("**🧪 Simulacre**: fa un sorteig de prova i et mostra quins correus s'enviarien, "
             "sense enviar res.")
    st.write("**🎲 Sorteig**: fa el sorteig i envia els correus sense mostrar els aparellaments.")
    if not ready:
        st.warning("Abans d'enviar, corregeix els errors dels passos 1 i 2.")
    confirmed = st.checkbox(f"Entenc que el sorteig enviarà {len(playing)} correus",
                            disabled=not ready, key="confirm_send")
    dry_col, real_col = st.columns(2)
    with dry_col:
        dry_run = st.button("🧪 Simulacre", disabled=not ready, width="stretch")
    with real_col:
        real_run = st.button("🎲 Sorteig", type="primary",
                             disabled=not (ready and mail_ready and history_ready and confirmed),
                             width="stretch")

    if dry_run:
        st.session_state[dry_key] = {"for": (state, template), "outbox": draw_outbox(playing, template)}
    if real_run:
        st.session_state.pop(dry_key, None)  # don't leave practice pairings on screen
        outbox = draw_outbox(playing, template)
        st.session_state[outbox_key] = outbox
        st.session_state.pop(f"draw_record_{key}", None)  # a new draw, a new history file
        with st.spinner("Enviant correus..."):
            deliver(outbox)
        save_draw_record(store, key, outbox)
        st.rerun()

    dry = st.session_state.get(dry_key)
    if dry and dry["for"] != (state, template):
        st.session_state.pop(dry_key)  # the table or the message changed since: it's out of date
        dry = None
    if dry:
        # No fullscreen/toolbar for the diagram. Two drawings: loops side by side on wide screens,
        # one under the other with bigger names on phones (which can't zoom into it).
        st.html("<style>[class*='st-key-dry_run_diagram'] [data-testid='stElementToolbar']"
                "{display: none !important;}"
                "@media (max-width: 639.98px) {[class*='st-key-dry_run_diagram_wide'] {display: none;}}"
                "@media (min-width: 640px) {[class*='st-key-dry_run_diagram_narrow'] {display: none;}}"
                # The names at the size the drawing was laid out for (see utils.pairing_font_size).
                + "".join(f"[class*='st-key-dry_run_diagram_{layout}'] svg text {{font-family: Helvetica, Arial, "
                          f"sans-serif !important; font-size: {utils.pairing_font_size(layout == 'narrow')}px "
                          "!important;}" for layout in ("wide", "narrow"))
                + "</style>")
        pairs = {m["name"]: m["partner"] for m in dry["outbox"]}
        for layout in ("wide", "narrow"):
            with st.container(key=f"dry_run_diagram_{layout}_{key}"):
                st.graphviz_chart(utils.pairing_dot(pairs, narrow=layout == "narrow"),
                                  alt="Diagrama del sorteig de prova: qui regala a qui")
        st.write("I aquests serien els correus:")
        for m in dry["outbox"]:
            # The address always on its own line, so every box looks the same.
            with st.expander(f"✉️ Correu per a {m['name']}  \n({m['to']})"):
                st.markdown(f"**Assumpte:** {m['subject']}")
                st.text(m["body"])
else:
    failed = [m for m in outbox if m["error"] is not None]
    if not failed:
        st.snow()
        st.success(f"Fet! S'han enviat els {len(outbox)} correus. Bon Nadal! 🎄")
    else:
        st.error(f"S'han enviat {len(outbox) - len(failed)} de {len(outbox)} correus. "
                 "Torna a provar els que han fallat (mantenen la mateixa parella). "
                 "No tanquis ni recarreguis aquesta pàgina fins que tots hagin sortit.")
    st.dataframe(pd.DataFrame([{"Per a": m["name"], "Correu": m["to"],
                                "Estat": "✅ Enviat" if m["error"] is None else f"❌ {m['error']}"}
                               for m in outbox]), hide_index=True, width="stretch")
    if failed and st.button("🔁 Torna a enviar els que han fallat", type="primary"):
        with st.spinner("Enviant..."):
            deliver(outbox)
        save_draw_record(store, key, outbox)  # same draw: update its counts
        st.rerun()
