import random

import utils

if __name__ == "__main__":
    args = utils.parse_args()

    if args.seed is not None:
        random.seed(args.seed)

    participants = utils.active_participants(utils.process_yaml_data(args.participants))

    problems = utils.find_problems(participants)
    if problems:
        print("No draw is possible with these participants and exclusions:")
        for problem in problems:
            print(f"  - {utils.describe_problem(problem)}")
        raise SystemExit(1)

    with open(args.template, "r") as f:
        template = f.read()

    participants = utils.pair_people(participants)

    if args.dev_run or args.dry_run:
        if args.dev_run:
            utils.calculate_probabilities(participants, verbose=True)
        print("\nPairings:")
        for p in participants:
            excludes = ", ".join(p.exclude) if p.exclude else "-"
            print(f"  {p.name} -> {p.partner.name} (exclude: {excludes})")
        print()

    if not args.dry_run:
        mode = "dev" if args.dev_run else "PRODUCTION"
        print(f"About to send {len(participants)} emails ({mode}).")
        if args.dev_run:
            print(f"Recipients will be remapped to {args.email_address} (+aliases).")
        else:
            print("Emails will go to the real participant addresses.")
        answer = input("Continue? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Aborted.")
            raise SystemExit(0)
        print()

    for participant in participants:
        txt_content = utils.compose_message(participant, template)
        intended_email = participant.email

        if args.dev_run:
            local, domain = args.email_address.split("@", 1)
            participant.email = f"{local}+{participant.name}@{domain}"

        if args.dry_run:
            print(f"[dry-run] Would send to {participant.name} <{participant.email}>"
                  + (f" (original: {intended_email})" if args.dev_run else ""))
            print("-" * 40)
            print(txt_content)
            print("-" * 40)
            continue

        print(f"Sending notification to {participant.name}...")
        utils.send_email(
            args.email_address,
            args.email_password,
            participant,
            txt_content,
            smtp_host=args.smtp_host,
            smtp_port=args.smtp_port,
        )
