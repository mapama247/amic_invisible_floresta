import os
import copy
import re
import yaml
import email
import random
import smtplib
import argparse
import collections
from typing import List
from dotenv import load_dotenv
from Person import Person, Kid

def parse_args():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--participants", type=str, required=True, help="Path to a yaml file with participant information.")
    parser.add_argument("--template", type=str, required=True, help="Path to txt file with a template for the email body.")
    parser.add_argument("--dev_run", action="store_true", help="Send real emails, remapped to the sender address (Gmail +alias), with higher verbosity.")
    parser.add_argument("--dry_run", action="store_true", help="Print pairings and email bodies without sending anything.")
    parser.add_argument("--seed", type=int, default=None, help="Optional RNG seed for reproducible pairings.")
    args = parser.parse_args()

    args.email_address = os.getenv("EMAIL_ADDRESS")
    args.email_password = os.getenv("EMAIL_PASSWORD")
    args.smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    args.smtp_port = int(os.getenv("SMTP_PORT", "465"))
    if not args.dry_run and (not args.email_address or not args.email_password):
        parser.error("EMAIL_ADDRESS and EMAIL_PASSWORD must be set in .env unless --dry_run is used.")

    return args

def read_yaml(yaml_path: str) -> dict:
    with open(yaml_path, "r") as stream:
        try:
            return yaml.safe_load(stream)
        except yaml.YAMLError as e:
            raise ValueError(f"Error reading YAML file '{yaml_path}': {e}") from e

def validate_email(email_str: str) -> bool:
    if not email_str or not isinstance(email_str, str):
        return False
    pattern = r'^[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email_str.strip()))

def validate_participants(participants: List[Person]) -> None:
    """Validate that all exclude names correspond to valid participants, check for duplicates, and validate emails."""
    participant_names = [p.name for p in participants]
    participant_names_set = set(participant_names)
    
    # Check for duplicate names
    if len(participant_names) != len(participant_names_set):
        duplicates = [name for name in participant_names_set if participant_names.count(name) > 1]
        raise ValueError(f"Duplicate participant names found: {', '.join(duplicates)}")
    
    # Validate email addresses
    invalid_emails = []
    for participant in participants:
        if not validate_email(participant.email):
            invalid_emails.append(f"{participant.name} ({participant.email})")
    if invalid_emails:
        raise ValueError(f"Invalid email for: {', '.join(invalid_emails)}")
    
    # Check that all exclude names are valid participant names
    for participant in participants:
        if participant.exclude:
            invalid_excludes = [name for name in participant.exclude if name not in participant_names_set]
            if invalid_excludes:
                raise ValueError(
                    f"Invalid exclude names for {participant.name}: {invalid_excludes}. "
                    f"Valid participant names are: {', '.join(sorted(participant_names_set))}"
                )

def parse_exclude(value) -> List[str]:
    """Turn 'A, B' (or a list, or None) into ['A', 'B']."""
    if value is None:
        return []
    items = value if isinstance(value, list) else str(value).split(",")
    return [str(x).strip() for x in items if str(x).strip()]

def participants_from_dict(data: dict) -> List[Person]:
    """Build participants from the parsed YAML mapping {name: {email, birthdate?, exclude?, active?}}."""
    if not isinstance(data, dict) or not data:
        raise ValueError("The participants file is empty or not a mapping of names.")
    persons = []
    for name, info in data.items():
        name = str(name).strip()
        if not isinstance(info, dict) or not info.get("email"):
            raise ValueError(f"Participant {name} has no email.")
        active = info.get("active", True) is not False
        exclude = parse_exclude(info.get("exclude"))
        if info.get("birthdate"):
            new_person = Kid(name=name, email=info["email"], birthdate=str(info["birthdate"]),
                             exclude=exclude, active=active)
        else:
            new_person = Person(name=name, email=info["email"], exclude=exclude, active=active)
        persons.append(new_person)

    validate_participants(persons)

    return persons

def process_yaml_data(yaml_path: str) -> List[Person]:
    return participants_from_dict(read_yaml(yaml_path))

def participants_to_yaml(participants: List[Person]) -> str:
    """Serialize participants back to the same YAML layout the files use."""
    data = {}
    for p in participants:
        info = {"email": p.email}
        if isinstance(p, Kid):
            info["birthdate"] = p.birthdate.strftime("%d-%m-%Y")
        info["exclude"] = ", ".join(p.exclude) if p.exclude else None
        if not p.active:
            info["active"] = False
        data[p.name] = info
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)

def active_participants(participants: List[Person]) -> List[Person]:
    """Copies of the participants playing this year, with exclusions of absent people dropped."""
    active = [p for p in participants if p.active]
    active_names = {p.name for p in active}
    result = []
    for p in active:
        clone = copy.copy(p)
        clone.exclude = [name for name in p.exclude if name in active_names]
        clone.partner = None
        result.append(clone)
    return result

def allowed_receivers(participants: List[Person]) -> dict:
    names = [p.name for p in participants]
    return {p.name: [n for n in names if n != p.name and n not in p.exclude] for p in participants}

def _has_complete_draw(allowed: dict) -> bool:
    """Bipartite perfect matching (Kuhn's algorithm): can everyone give and receive exactly once?"""
    receiver_of = {}

    def try_assign(giver, seen):
        for receiver in allowed[giver]:
            if receiver in seen:
                continue
            seen.add(receiver)
            if receiver not in receiver_of or try_assign(receiver_of[receiver], seen):
                receiver_of[receiver] = giver
                return True
        return False

    return all(try_assign(giver, set()) for giver in allowed)

def find_problems(participants: List[Person]) -> List[dict]:
    """
    Explain why no draw is possible, without drawing. Returns [] if a draw exists, else a list of
    {"kind": "too_few" | "cannot_give" | "cannot_receive" | "impossible", "name": str | None}.
    """
    if len(participants) < 3:
        return [{"kind": "too_few", "name": None}]
    allowed = allowed_receivers(participants)
    problems = [{"kind": "cannot_give", "name": g} for g, rs in allowed.items() if not rs]
    receivable = {r for rs in allowed.values() for r in rs}
    problems += [{"kind": "cannot_receive", "name": p.name} for p in participants if p.name not in receivable]
    if not problems and not _has_complete_draw(allowed):
        problems.append({"kind": "impossible", "name": None})
    return problems

def describe_problem(problem: dict) -> str:
    return {
        "too_few": "At least 3 participants are needed.",
        "cannot_give": f"{problem['name']} excludes everyone, so they cannot give to anyone.",
        "cannot_receive": f"Everyone excludes {problem['name']}, so nobody can give to them.",
        "impossible": "The exclusions leave no way for everyone to give and receive exactly once.",
    }[problem["kind"]]

def compose_message(person: Person, template: str) -> str:
    values = {
        "name": person.name.title(),
        "partner": person.partner.name.upper(),
    }
    if isinstance(person, Kid):
        values["age"] = person.partner.age
    return template.format(**values)

def send_email(
    sender_addr: str,
    sender_pwd: str,
    recipient: Person,
    message: str,
    subject: str = None,
    smtp_host: str = "smtp.gmail.com",
    smtp_port: int = 465,
) -> bool:
    if not subject:
        if isinstance(recipient, Kid):
            subject = f"🪵 Caga Tió 🪵"
        else:
            subject = f"🌲 Amic Invisible 🌲"
    try:
        msg = email.message.EmailMessage()
        msg['Subject'] = subject
        msg['From'] = sender_addr
        msg['To'] = recipient.email
        msg.set_content(message)
        with smtplib.SMTP_SSL(smtp_host, smtp_port) as smtp:
            smtp.login(sender_addr, sender_pwd)
            smtp.send_message(msg)
            print(f"\tEmail sent to {recipient.email} :)")
        return True
    except Exception as e:
        print(f"There has been a problem, email not sent: {e}")
    return False

def send_emails(
    sender_addr: str,
    sender_pwd: str,
    messages: List[dict],
    smtp_host: str = "smtp.gmail.com",
    smtp_port: int = 465,
) -> List[str]:
    """
    Send several emails over one SMTP connection. Each message is {"to", "subject", "body"}.
    Returns one entry per message: None if sent, else the error text. Never raises.
    """
    errors = [None] * len(messages)
    try:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30) as smtp:
            smtp.login(sender_addr, sender_pwd)
            for i, m in enumerate(messages):
                try:
                    msg = email.message.EmailMessage()
                    msg["Subject"] = m["subject"]
                    msg["From"] = sender_addr
                    msg["To"] = m["to"]
                    msg.set_content(m["body"])
                    smtp.send_message(msg)
                except Exception as e:
                    errors[i] = str(e) or e.__class__.__name__
    except Exception as e:
        reason = str(e) or e.__class__.__name__
        errors = [e_ or reason for e_ in errors]
    return errors

def pairing_cycles(pairs: dict) -> List[List[str]]:
    """Split {giver: receiver} into closed loops, e.g. [["A", "B", "C"], ["D", "E"]]."""
    cycles, seen = [], set()
    for start in pairs:
        if start in seen:
            continue
        cycle, name = [], start
        while name not in seen and name in pairs:
            seen.add(name)
            cycle.append(name)
            name = pairs[name]
        cycles.append(cycle)
    return cycles

def pairing_font_size(narrow: bool = False) -> int:
    """Size of the names in the draw diagram. The page must set it on the text too: Streamlit's
    own style shrinks every text in a chart, which leaves the names small and low in their boxes."""
    return 24 if narrow else 15


def pairing_dot(pairs: dict, narrow: bool = False) -> str:
    """Graphviz diagram of the draw: every loop drawn as a ring of names with arrows.

    The page shrinks the drawing to its width, so on a phone (narrow) the loops go one under
    the other, with bigger names, instead of side by side."""
    colors = ["#b3261e", "#2e6b3a", "#9a6b00", "#1f4e79"]

    def quote(name):
        return '"' + str(name).replace("\\", "\\\\").replace('"', '\\"') + '"'

    lines = [
        "digraph sorteig {",
        '  layout=circo; bgcolor="transparent"; mindist=0.5; pad=0.2; pack=40; '
        + ('packmode="array_1";' if narrow else 'packmode="array_c1";'),
        f'  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize={pairing_font_size(narrow)}, '
        'fontcolor="white", penwidth=0, margin="0.18,0.08"];',
        '  edge [color="#6b5a4a", penwidth=2, arrowsize=0.9];',
    ]
    for i, cycle in enumerate(pairing_cycles(pairs)):
        color = colors[i % len(colors)]
        for name in cycle:
            lines.append(f'  {quote(name)} [fillcolor="{color}"];')
        for name in cycle:
            lines.append(f"  {quote(name)} -> {quote(pairs[name])};")
    lines.append("}")
    return "\n".join(lines)

def pair_people(participants: List[Person], max_attempts: int = 10000) -> List[Person]:
    assert len(participants) > 2, "Not enough people :("
    for _ in range(max_attempts):
        print("Starting draw...")
        break_out_flag = False
        candidates = participants.copy()
        for participant in participants:
            print(f"Finding a partner for {participant.name}...")
            excluded_names = participant.exclude + [participant.name]
            avail_candidates = [p for p in candidates if p.name not in excluded_names]
            if not avail_candidates:
                break_out_flag = True
                break
            partner = random.choice(avail_candidates)
            candidates.remove(partner)
            participant.partner = partner
        if not break_out_flag:
            return participants
    raise RuntimeError(
        f"Could not find a valid pairing after {max_attempts} attempts. "
        "Check that exclusion rules still allow a complete draw."
    )


def calculate_probabilities(participants, simulations=100000, verbose=True):
    """
    Calculate the probability of each participant being paired with others in Secret Santa.
    Accounts for dependencies created by exclusion rules.
    
    Args:
        participants: List of participant names
        exclusions: Dictionary where keys are participants and values are lists of excluded pairings
        simulations: Number of Monte Carlo simulations to run (default: 100000)
    
    Returns:
        Dictionary with probabilities for each participant's possible pairings
    """
    exclusions = {p.name:p.exclude for p in participants} # exclusions = {'A': ['B'], 'B': ['A'], 'C': []}
    participants = [p.name for p in participants] # participants = ['A', 'B', 'C', 'D']

    # Count successful pairings
    pairing_counts = {p: collections.defaultdict(int) for p in participants}
    successful_draws = 0
    
    for _ in range(simulations):
        # Try to create a valid Secret Santa assignment
        assignment = try_assign_secret_santa(participants, exclusions)
        
        if assignment:
            successful_draws += 1
            # Count this assignment
            for giver, receiver in assignment.items():
                pairing_counts[giver][receiver] += 1
    
    # Calculate probabilities
    probabilities = {}
    for giver in participants:
        probabilities[giver] = {}
        for receiver in participants:
            if receiver != giver and receiver not in exclusions.get(giver, []):
                count = pairing_counts[giver][receiver]
                prob = (count / successful_draws * 100) if successful_draws > 0 else 0
                probabilities[giver][receiver] = prob
    
    # Print results
    if verbose:
        print("\n" + "#"*22 + "\nPOLL ODDS CALCULATION\n" + "#"*22) 
        for giver in participants:
            print(f"{giver}'s probabilities:")
            if probabilities[giver]:
                for receiver, prob in sorted(probabilities[giver].items(), key=lambda x: x[1], reverse=True):
                    print(f"  → {receiver}: {prob:.2f}%")
            else:
                print(f"  No valid options")
            print()
    
    return probabilities


def try_assign_secret_santa(participants, exclusions):
    """
    Attempt to create a valid Secret Santa assignment using random selection.
    Returns the assignment dict if successful, None if impossible.
    """
    assignment = {}
    remaining_receivers = participants.copy()
    
    # Shuffle to randomize attempt order
    givers = participants.copy()
    random.shuffle(givers)
    
    for giver in givers:
        # Find valid receivers for this giver
        valid = [r for r in remaining_receivers 
                if r != giver and r not in exclusions.get(giver, [])]
        
        if not valid:
            return None  # Dead end, invalid assignment
        
        # Randomly select one
        receiver = random.choice(valid)
        assignment[giver] = receiver
        remaining_receivers.remove(receiver)
    
    return assignment