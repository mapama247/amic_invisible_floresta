# Amic Invisible La Floresta

Secret santa program to randomly pair participants and notify them via email.

### How To Use
- Install dependencies: `pip install -r requirements.txt`
- Copy `.env.example` to `.env` and fill in your Gmail address and app password
- Edit yaml file with participants' info (e.g. `participants/adults.yaml`)
- Edit text file with the email template (e.g. `templates/amic_invisible_adults.txt`)
- Run:
  - Dry run (print pairings and messages, send nothing): `bash run.sh` or add `--dry_run`
  - Dev run (send real emails, all remapped to your sender via Gmail `+alias`): add `--dev_run`
  - Production: omit both flags
- Optional `--seed N` makes the draw reproducible
- Tests: `pytest`

Example:

```bash
python run.py \
  --template ./templates/amic_invisible_adults.txt \
  --participants ./participants/adults.yaml \
  --dry_run \
  --seed 42
```

Credentials are read from `.env` (`EMAIL_ADDRESS`, `EMAIL_PASSWORD`). 
Optional `SMTP_HOST` / `SMTP_PORT` override the Gmail defaults.

### Website

`app.py` is a small website (built with [Streamlit](https://streamlit.io)) so anyone in the family
can run the draw from a browser: enter the family passphrase, pick *Amic Invisible* or *Caga Tió*,
untick whoever is not playing this year, check the message, and press **Draw and send**.
Nobody, not even the organiser, sees the pairings. **Simulacre** does a practice draw and shows
every email that would be sent, without sending anything; those pairings are thrown away.

**Try it with made-up data** (nothing is sent or saved):

```bash
pip install -r requirements.txt
DEMO_MODE=true streamlit run app.py
```

**Where the real data lives.** This repo is public, so it holds only code and made-up demo data.
Real names, emails and birthdates live in a separate **private** repo (e.g. `amic_invisible_dades`)
with the same layout:

```
participants/adults.yaml
participants/kids.yaml
templates/amic_invisible_adults.txt   # optional: if missing, this repo's template is used
templates/caga_tio_nens.txt           # optional
```

The website only reads those files: edits made on the page last while it is open, and the
"Tornar a la versió per defecte" button reloads them. After each real draw (never a practice one)
it writes two things there: `participants/sent_log.yaml` (date of the last send, for the "already
sent" warning) and a file in `past_draws/`, e.g. `past_draws/2026-12-24_1832_adults.yaml`, with the
date, who played, how many emails went out and who gives to whom. For the adults, the pairings
are encrypted with `HISTORY_KEY`, so opening the repo doesn't spoil the surprise; the kids' ones
are plain text. `draw_history.read_pairings()` reads both (with the key for the encrypted ones). Locally, `participants/` is git-ignored: keep your
own copy there for `run.sh` and for running the website on your computer.

**Run it with your real data on your computer:** copy `.streamlit/secrets.toml.example` to
`.streamlit/secrets.toml` and fill it in (or keep using `.env` and just add `APP_PASSWORD`),
then `streamlit run app.py`. Without `GITHUB_TOKEN`, it reads and saves the local `participants/`
files.

**Put it online (free)** with Streamlit Community Cloud:
1. Create the **private** data repo on GitHub and put the participants files in it.
2. Create a [fine-grained GitHub token](https://github.com/settings/personal-access-tokens/new)
   with access to *only the private data repo* and permission *Contents: Read and write*.
   This lets the website read the participants and record the draws.
3. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, choose
   *Create app*, select **this** repo, branch `main` and file `app.py`.
4. In *Advanced settings > Secrets*, paste the contents of `.streamlit/secrets.toml.example`
   with real values, with `GITHUB_REPO` set to the **private data repo**
   (e.g. `your-user/amic_invisible_dades`), `GITHUB_TOKEN` to the token and `HISTORY_KEY`
   to a newly generated key (command in the example file). Keep a copy of that key elsewhere:
   without it, past pairings can't be read.
5. Share the app link and the passphrase with the family.

The app sleeps when nobody uses it; the first visit of the year may show a button to wake it up.

Participants can be kept from year to year and switched off instead of deleted:

```yaml
Pau:
    email: pau@example.com
    exclude: Núria
    active: false   # not playing this year; their exclusions are ignored too
```

### How to set up your google account

In order to send emails with Python, you cannot use your regular Gmail password anymore. \
You need to generate a special password as follows:
1. Go to [myaccount.google.com](myaccount.google.com)
2. Turn on 2-step verification: `Security` > `Signing in to Google` > `2-Step Verification`
3. Go to [myaccount.google.com/u/4/apppasswords](myaccount.google.com/u/4/apppasswords) and log in.
4. Chose "other" under *select app* and write *Python* as the app name. Click "generate".
5. Copy the 16 character password and paste it in `.env` as `EMAIL_PASSWORD`.

### TO DO List
- Persist the draw before sending (resume after mid-send failure)
- Unify pairing logic (pair_people vs try_assign_secret_santa)
- CLI presets (e.g. --preset adults|kids)
- Nice-to-have: HTML emails (templates + multipart MIME)
- New feature: send reminders as the deadline approaches
- New feature: auto-delete sent emails so that there's no trace