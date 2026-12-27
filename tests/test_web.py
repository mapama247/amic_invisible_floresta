import base64
import time
import json
import smtplib
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

import utils
from Person import Kid, Person
import roster
from history import History
from storage import GitHubStore, StorageError

ROOT = Path(__file__).parent.parent


def people(spec):
    """spec: {name: [excluded names]}"""
    return [Person(n, f"{n.lower()}@example.com", exclude=list(ex)) for n, ex in spec.items()]


class TestActiveParticipants:
    def test_drops_inactive_and_their_exclusions(self):
        group = people({"A": ["B", "C"], "B": [], "C": [], "D": []})
        group[1].active = False
        active = utils.active_participants(group)
        assert [p.name for p in active] == ["A", "C", "D"]
        assert active[0].exclude == ["C"]
        assert group[0].exclude == ["B", "C"]  # originals untouched


class TestFindProblems:
    def test_forced_chain_is_possible(self):
        everyone = ["Mar", "Quim", "Roc", "Bru", "Txell", "Abril", "Gina"]
        wanted = {"Mar": "Quim", "Quim": "Bru", "Roc": "Mar", "Bru": "Roc",
                  "Txell": "Abril", "Abril": "Gina", "Gina": "Txell"}
        group = people({g: [n for n in everyone if n not in (g, r)] for g, r in wanted.items()})
        assert utils.find_problems(group) == []

    def test_nobody_can_give_to_someone(self):
        group = people({"A": ["C"], "B": ["C"], "C": [], "D": ["C"]})
        assert {"kind": "cannot_receive", "name": "C"} in utils.find_problems(group)

    def test_someone_excludes_everyone(self):
        group = people({"A": ["B", "C"], "B": [], "C": []})
        assert {"kind": "cannot_give", "name": "A"} in utils.find_problems(group)

    def test_impossible_without_obvious_culprit(self):
        # A and B can only give to C.
        group = people({"A": ["B", "D"], "B": ["A", "D"], "C": [], "D": ["C"]})
        assert utils.find_problems(group) == [{"kind": "impossible", "name": None}]

    def test_too_few(self):
        assert utils.find_problems(people({"A": [], "B": []}))[0]["kind"] == "too_few"

    def test_every_message_has_text(self):
        for kind in ("too_few", "cannot_give", "cannot_receive", "impossible"):
            assert utils.describe_problem({"kind": kind, "name": "X"})


class TestYamlRoundTrip:
    def test_kids_with_inactive(self):
        original = [Kid("Quim", "p@example.com", "11-03-2017", exclude=["Mar"]),
                    Kid("Mar", "p@example.com", "04-10-2018", active=False),
                    Kid("Roc", "n@example.com", "23-06-2020")]
        text = utils.participants_to_yaml(original)
        data = yaml.safe_load(text)
        assert data["Quim"] == {"email": "p@example.com", "birthdate": "11-03-2017", "exclude": "Mar"}
        assert data["Mar"]["active"] is False
        assert "active" not in data["Roc"]
        loaded = utils.participants_from_dict(data)
        assert [(p.name, p.active, p.exclude) for p in loaded] == [
            ("Quim", True, ["Mar"]), ("Mar", False, []), ("Roc", True, [])]

    def test_existing_files_still_load(self):
        loaded = utils.process_yaml_data(str(ROOT / "tests/fixtures/kids.yaml"))
        assert all(p.active for p in loaded)

    def test_missing_email(self):
        with pytest.raises(ValueError, match="no email"):
            utils.participants_from_dict({"A": {"exclude": None}})


class TestSendEmails:
    MESSAGES = [{"to": "a@example.com", "subject": "s", "body": "b"},
                {"to": "b@example.com", "subject": "s", "body": "b"}]

    def test_one_failure_does_not_stop_the_rest(self):
        smtp = MagicMock()
        smtp.__enter__.return_value = smtp
        smtp.send_message.side_effect = [smtplib.SMTPRecipientsRefused({}), None]
        with patch("utils.smtplib.SMTP_SSL", return_value=smtp):
            errors = utils.send_emails("me@example.com", "pwd", self.MESSAGES)
        assert errors[0] is not None and errors[1] is None
        smtp.login.assert_called_once()

    def test_login_failure_fails_all(self):
        smtp = MagicMock()
        smtp.__enter__.return_value = smtp
        smtp.login.side_effect = smtplib.SMTPAuthenticationError(535, b"bad credentials")
        with patch("utils.smtplib.SMTP_SSL", return_value=smtp):
            errors = utils.send_emails("me@example.com", "pwd", self.MESSAGES)
        assert all("bad credentials" in e for e in errors)


class TestGitHubStore:
    def response(self, payload):
        resp = MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value = json.dumps(payload).encode()
        return resp

    def test_read_and_write_with_sha(self):
        file = {"sha": "abc", "content": base64.b64encode("Quim: {}\n".encode()).decode()}
        store = GitHubStore("token", "user/repo", "main")
        with patch("storage.urllib.request.urlopen", return_value=self.response(file)) as urlopen:
            assert store.read("participants/kids.yaml") == "Quim: {}\n"
            store.write("participants/kids.yaml", "Roc: {}\n", "msg")
        put = urlopen.call_args_list[-1].args[0]
        body = json.loads(put.data)
        assert put.get_method() == "PUT" and body["sha"] == "abc" and body["branch"] == "main"
        assert base64.b64decode(body["content"]).decode() == "Roc: {}\n"
        assert put.headers["Authorization"] == "Bearer token"

    def test_http_error(self):
        import urllib.error
        err = urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)
        with patch("storage.urllib.request.urlopen", side_effect=err):
            with pytest.raises(StorageError, match="401"):
                GitHubStore("t", "u/r").write("x", "y", "m")


class TestPairingDiagram:
    def test_cycles(self):
        pairs = {"A": "B", "B": "C", "C": "A", "D": "E", "E": "D"}
        assert utils.pairing_cycles(pairs) == [["A", "B", "C"], ["D", "E"]]

    def test_dot_has_one_arrow_per_giver(self):
        pairs = {"Núria": "Biel", "Biel": 'Joan "Xic"', 'Joan "Xic"': "Núria"}
        dot = utils.pairing_dot(pairs)
        assert dot.count(" -> ") == 3
        assert '"Biel" -> "Joan \\"Xic\\""' in dot  # quotes in names are escaped


class TestRoster:
    def kids(self):
        return [Kid("Quim", "p@example.com", "11-03-2017", exclude=["Mar"]),
                Kid("Mar", "p@example.com", "04-10-2018", exclude=["Quim"], active=False),
                Kid("Roc", "n@example.com", "23-06-2020")]

    def test_round_trip(self):
        rows = roster.rows_from_people(self.kids())
        assert rows[0]["exclude"] == [1] and rows[1]["playing"] is False
        people, errors = roster.rows_to_people(rows, is_kids=True)
        assert not errors
        assert [(p.name, p.exclude, p.active) for p in people] == [
            ("Quim", ["Mar"], True), ("Mar", ["Quim"], False), ("Roc", [], True)]

    def test_rename_keeps_exclusions(self):
        rows = roster.rows_from_people(self.kids())
        rows[1]["name"] = "Mar M."
        people, _ = roster.rows_to_people(rows, is_kids=True)
        assert people[0].exclude == ["Mar M."]

    def test_delete_removes_from_exclusions(self):
        rows = roster.delete_row(roster.rows_from_people(self.kids()), 1)
        assert [r["name"] for r in rows] == ["Quim", "Roc"] and rows[0]["exclude"] == []

    def test_blank_rows_ignored_and_errors(self):
        rows = roster.rows_from_people(self.kids()) + [roster.new_row(9)]
        assert roster.rows_to_people(rows, is_kids=True)[1] == []
        rows[-1]["email"] = "x@example.com"
        _, errors = roster.rows_to_people(rows, is_kids=True)
        assert errors == ["A la persona número 4 li falta el nom."]
        rows[-1]["name"] = "Quim"
        _, errors = roster.rows_to_people(rows, is_kids=True)
        assert any("surt més d'un cop" in e for e in errors)

    def test_snapshot_round_trip(self):
        rows = roster.rows_from_people(self.kids())
        assert roster.rows_from_snapshot(roster.snapshot(rows)) == rows
        assert roster.next_id(rows) == 3 and roster.next_id([]) == 0


class TestHistory:
    def test_undo_redo(self):
        h = History("a")
        assert not h.can_undo and h.undo() is None
        h.record("b"); h.record("c")
        assert h.undo() == "b" and h.undo() == "a" and not h.can_undo
        assert h.redo() == "b" and h.current == "b"

    def test_same_state_is_not_a_change(self):
        h = History("a")
        assert h.record("a") is False and not h.can_undo

    def test_new_change_clears_redo(self):
        h = History("a")
        h.record("b"); h.undo(); h.record("x")
        assert not h.can_redo and h.undo() == "a"

    def test_limit(self):
        h = History(0, limit=3)
        for i in range(1, 10):
            h.record(i)
        assert [h.undo() for _ in range(3)] == [8, 7, 6] and not h.can_undo


streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


def default_button(at):
    return next(b for b in at.button if b.label == "⏮️ Tornar a la versió per defecte")


def demo_app(group="kids"):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.secrets["DEMO_MODE"] = "true"
    at.run()
    if at.radio[0].value != group:
        at.radio[0].set_value(group).run()
    return at


def field(at, rid, name, group="kids"):
    """Key of one person's field (name, email, playing, birth, exclude) in the participants list."""
    return f"p_{group}_{at.session_state[f'rows_version_{group}']}_{rid}_{name}"


def row_ids(at, group="kids"):
    return [r["id"] for r in at.session_state[f"rows_{group}"]]


def click(at, key):
    at.button(key=key).click().run()
    assert not at.exception
    return at


def delete(at, rid, group="kids"):
    """Press a person's delete button and confirm in the pop-up."""
    click(at, f"delete_{group}_{rid}")
    return click(at, "confirm_delete")


# Demo kids, in order: Arlet(0) and Biel(1) exclude each other, Clara(2) and Dani(3) too,
# Ona(4) excludes nobody, Pau(5) is not playing.
ARLET, BIEL, CLARA, DANI, ONA, PAU = range(6)


class TestWebsite:
    def test_demo_draw_and_send(self):
        at = demo_app()
        assert not at.exception
        assert any("el sorteig és possible" in s.value for s in at.success)
        send = next(b for b in at.button if b.label == "🎲 Sorteig")
        assert send.disabled  # needs the confirmation first
        at.checkbox(key="confirm_send").check().run()
        next(b for b in at.button if b.label == "🎲 Sorteig").click().run()
        assert not at.exception
        assert any("Fet!" in s.value for s in at.success)
        statuses = at.dataframe[-1].value["Estat"].tolist()
        assert statuses and all(s == "✅ Enviat" for s in statuses)

    def test_status_follows_the_list(self):
        at = demo_app()
        headers = [h.value for h in at.header]
        assert headers == ["1. Participants", "2. Missatge", "3. Sorteig"]
        for rid in (ARLET, BIEL, CLARA, DANI):
            delete(at, rid)
        assert row_ids(at) == [ONA, PAU]
        assert not any("el sorteig és possible" in s.value for s in at.success)
        assert any("mínim 3" in e.value for e in at.error)
        assert any("passos 1 i 2" in w.value for w in at.warning)

    def test_untick_playing(self):
        at = demo_app()
        at.checkbox(key=field(at, ARLET, "playing")).uncheck().run()
        assert any("4 participants i" in s.value for s in at.success)

    def test_pick_list_offers_everyone_else(self):
        at = demo_app()
        pick = at.multiselect(key=field(at, ARLET, "exclude"))
        assert pick.value == [BIEL]
        assert ARLET not in pick.options and "Arlet" not in pick.options  # never yourself
        assert {"Biel", "Clara", "Dani", "Ona", "Pau"} <= set(map(str, pick.options))

    def test_exclude_everyone_explains_the_problem(self):
        at = demo_app()
        at.multiselect(key=field(at, ONA, "exclude")).set_value([ARLET, BIEL, CLARA, DANI, PAU]).run()
        assert any("Ona té tothom" in e.value for e in at.error)

    def test_rename_updates_pick_lists(self):
        at = demo_app()
        at.text_input(key=field(at, BIEL, "name")).input("Bielet").run()
        assert not at.exception
        assert at.multiselect(key=field(at, ARLET, "exclude")).value == [BIEL]  # still Biel's id
        assert "Bielet" in map(str, at.multiselect(key=field(at, ARLET, "exclude")).options)

    def test_delete_removes_from_everyones_exclusions(self):
        at = demo_app()
        delete(at, BIEL)
        assert BIEL not in row_ids(at)
        assert at.multiselect(key=field(at, ARLET, "exclude")).value == []
        assert not at.error and any("el sorteig és possible" in s.value for s in at.success)

    def test_delete_asks_first(self):
        at = click(demo_app(), f"delete_kids_{BIEL}")
        assert BIEL in row_ids(at)  # not yet: the pop-up asks
        assert at.button(key="confirm_delete").label == "Eliminar"
        click(at, "cancel_delete")
        assert BIEL in row_ids(at)
        assert not any(b.key == "confirm_delete" for b in at.button)  # the pop-up is gone
        delete(at, BIEL)
        assert BIEL not in row_ids(at)

    def test_add_person(self):
        at = demo_app()
        click(at, "add_kids")
        new = row_ids(at)[-1]
        assert new == PAU + 1 and not at.error  # an empty new row is simply ignored
        at.text_input(key=field(at, new, "name")).input("Gal·la").run()
        assert any("Gal·la: el correu" in e.value for e in at.error)
        assert any("Gal·la: falta la data de naixement" in e.value for e in at.error)
        at.text_input(key=field(at, new, "email")).input("familia.riera@example.com").run()
        at.date_input(key=field(at, new, "birth")).set_value(date(2020, 5, 4)).run()
        assert not at.error
        assert any("6 participants i" in s.value for s in at.success)

    def test_cards_start_closed_and_open_on_click(self):
        """On phones a card shows only Juga and the name until it is opened; new people start open."""
        at = demo_app()
        assert at.session_state["open_rows_kids"] == set()
        click(at, f"toggle_kids_{BIEL}")
        assert at.session_state["open_rows_kids"] == {BIEL}
        assert at.button(key=f"toggle_kids_{BIEL}").label == "Amaga"
        click(at, f"toggle_kids_{BIEL}")
        assert at.session_state["open_rows_kids"] == set()
        click(at, "add_kids")
        assert at.session_state["open_rows_kids"] == {PAU + 1}

    def test_dry_run_shows_emails_without_sending(self):
        at = demo_app()
        assert not at.info  # no demo banner at the top
        with patch("utils.send_emails") as send:
            next(b for b in at.button if "Simulacre" in b.label).click().run()  # no confirmation needed
        send.assert_not_called()
        assert not at.exception
        assert at.get("graphviz_chart") and not at.info  # just the diagram, no blue box
        dot = at.get("graphviz_chart")[0].proto.spec
        arrows = [line.strip().rstrip(";").split(" -> ") for line in dot.splitlines() if " -> " in line]
        givers, receivers = [g.strip('"') for g, _ in arrows], [r.strip('"') for _, r in arrows]
        assert len(arrows) == 5  # Pau is not playing in the demo data
        assert set(givers) == set(receivers) and "Pau" not in givers
        assert all(g != r for g, r in zip(givers, receivers))
        mail_boxes = [e for e in at.expander if "Correu per a" in e.label]
        assert len(mail_boxes) == 5 and all("@example.com" in e.label for e in mail_boxes)
        assert "outbox_kids" not in at.session_state  # nothing was really sent

        at.text_area[0].set_value(at.text_area[0].value + "\nAdeu!").run()
        assert not at.get("graphviz_chart")  # out of date: removed

    def test_real_run_clears_dry_run(self):
        at = demo_app()
        next(b for b in at.button if "Simulacre" in b.label).click().run()
        at.checkbox(key="confirm_send").check().run()
        next(b for b in at.button if b.label == "🎲 Sorteig").click().run()
        assert any("Fet!" in s.value for s in at.success)
        assert not at.get("graphviz_chart")
        assert "Li toca regalar a" not in at.dataframe[-1].value.columns  # real pairings stay secret

    def test_amic_invisible_is_the_default(self):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
        at.secrets["DEMO_MODE"] = "true"
        at.run()
        assert at.radio[0].value == "adults"
        assert at.radio[0].options[0].startswith("🌲 Amic Invisible")

    def test_switch_to_adults(self):
        at = demo_app()
        at.radio[0].set_value("adults").run()
        assert not at.exception
        assert any("5 participants" in s.value for s in at.success)
        assert not at.date_input  # adults have no birthdate

    def test_message_survives_switching_groups(self):
        at = demo_app()  # kids
        original_kids = at.text_area[0].value
        assert "{partner}" in original_kids
        at.text_area[0].set_value("Hola {name}! Regala a {partner}. Editat").run()
        at.radio[0].set_value("adults").run()
        original_adults = at.text_area[0].value
        assert "{partner}" in original_adults and original_adults != original_kids
        at.radio[0].set_value("kids").run()
        assert at.text_area[0].value == "Hola {name}! Regala a {partner}. Editat"  # the edit is kept
        assert not at.error
        at.radio[0].set_value("adults").run()
        assert at.text_area[0].value == original_adults
        at.radio[0].set_value("kids").run()
        default_button(at).click().run()
        assert at.text_area[0].value == original_kids

    def test_message_box_has_no_trailing_empty_line(self):
        at = demo_app()
        assert not at.text_area[0].value.endswith("\n")
        assert default_button(at).disabled  # trimming the end is not a change

    def test_back_to_default_reloads_and_never_writes(self):
        at = demo_app()
        store = at.session_state["demo_store"]
        before = dict(store.files)
        assert default_button(at).disabled  # nothing changed yet
        assert not any("Desa" in b.label for b in at.button)  # no way to save
        at.text_input(key=field(at, BIEL, "name")).input("Bielet").run()
        at.text_area[0].set_value("Hola {name}, regala a {partner}").run()
        delete(at, CLARA)
        assert not default_button(at).disabled
        default_button(at).click().run()
        assert not at.exception
        names = [at.text_input(key=field(at, rid, "name")).value for rid in row_ids(at)]
        assert names == ["Arlet", "Biel", "Clara", "Dani", "Ona", "Pau"]
        assert "Hola {name}, regala a {partner}" != at.text_area[0].value
        assert default_button(at).disabled
        assert store.files == before  # the data repo was never written

    def test_back_to_default_works_with_errors_on_screen(self):
        at = demo_app()
        at.text_input(key=field(at, BIEL, "name")).input("").run()
        assert at.error and not default_button(at).disabled  # a broken list can be reset
        default_button(at).click().run()
        assert not at.error and at.text_input(key=field(at, BIEL, "name")).value == "Biel"

    def test_message_falls_back_to_this_repos_template(self):
        from storage import MemoryStore
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
        at.secrets["DEMO_MODE"] = "true"
        # A data repo with participants but no templates yet.
        at.session_state["demo_store"] = MemoryStore({
            "participants/adults.yaml": (ROOT / "demo/adults.yaml").read_text(encoding="utf-8")})
        at.run()
        assert not at.exception
        assert at.text_area[0].value == (ROOT / "templates/amic_invisible_adults.txt").read_text(encoding="utf-8").rstrip()

    def test_bad_placeholder_blocks_sending(self):
        at = demo_app()
        at.text_area[0].set_value("Hola {nom}").run()
        assert any("marca entre claus" in e.value for e in at.error)

    @pytest.mark.parametrize("text, missing", [
        ("Hola {name}, bon Nadal", "{partner}"),
        ("Et toca {partner}", "{name}"),
        ("Hola! Sense marques", "{name} i {partner}"),
        ("Hola {{name}}, et toca {partner}", "{name}"),  # escaped braces are plain text
    ])
    def test_missing_placeholder_blocks_sending(self, text, missing):
        at = demo_app()
        at.text_area[0].set_value(text).run()
        assert any(f"hi falta {missing}" in e.value for e in at.error)
        assert any("passos 1 i 2" in w.value for w in at.warning)
        assert at.checkbox(key="confirm_send").disabled  # can't even confirm
        assert next(b for b in at.button if b.label == "🎲 Sorteig").disabled

    def test_undo_after_deleting_everyone(self):
        at = demo_app()
        assert at.button(key="undo").disabled  # nothing to undo yet
        everyone = row_ids(at)
        for rid in everyone:
            delete(at, rid)
        assert row_ids(at) == []
        assert any("mínim 3" in e.value for e in at.error)

        for _ in everyone:
            click(at, "undo")
        assert row_ids(at) == everyone
        assert at.multiselect(key=field(at, ARLET, "exclude")).value == [BIEL]  # exclusions restored too
        assert any("el sorteig és possible" in s.value for s in at.success)
        assert at.button(key="undo").disabled

        click(at, "redo")
        assert row_ids(at) == everyone[1:]

    def test_undo_a_typed_change(self):
        at = demo_app()
        at.text_input(key=field(at, ONA, "name")).input("Onatge").run()
        click(at, "undo")
        assert at.text_input(key=field(at, ONA, "name")).value == "Ona"
        click(at, "redo")
        assert at.text_input(key=field(at, ONA, "name")).value == "Onatge"

    def test_undo_has_ctrl_z(self):
        at = demo_app()
        assert at.button(key="undo").proto.shortcut.lower() in ("ctrl+z", "mod+z", "cmd+z")

    def test_login_locks_after_ten_failures(self):
        import streamlit as st
        st.cache_resource.clear()  # the failure count is shared by every visitor (and test)
        try:
            at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
            at.secrets["APP_PASSWORD"] = "secret phrase"
            at.run()
            for attempt in range(10):
                at.text_input[0].input(f"wrong {attempt}")
                at.button[0].click().run()
                assert any("incorrecta" in e.value for e in at.error)
            at.run()
            assert not at.text_input  # no password box while locked
            assert any("Massa intents fallits" in e.value and "15 minuts" in e.value for e in at.error)
            # The oldest failure expires after 15 minutes, freeing one attempt.
            with patch("time.time", return_value=time.time() + 15 * 60 + 1):
                at.run()
            assert at.text_input and not at.error
        finally:
            st.cache_resource.clear()

    def real_site(self, gmail_answer):
        """Logged-in, non-demo site with the demo families as its data and a fake Gmail."""
        from storage import MemoryStore
        files = {f"participants/{g}.yaml": (ROOT / f"demo/{g}.yaml").read_text(encoding="utf-8")
                 for g in ("adults", "kids")}
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
        for k, v in {"DEMO_MODE": "false", "APP_PASSWORD": "x", "EMAIL_ADDRESS": "sender@example.com",
                     "EMAIL_PASSWORD": "pwd"}.items():
            at.secrets[k] = v
        at.session_state["authenticated"] = True
        return at, patch("storage.LocalStore", lambda root: MemoryStore(files)), \
            patch("utils.send_emails", return_value=[gmail_answer])

    def test_mail_test_success_disables_button(self):
        at, store, gmail = self.real_site(None)
        with store, gmail as sent:
            at.run()
            assert not at.exception
            assert [e.label for e in at.expander] == ["✉️ Comprova que el correu funciona"]
            assert not any("S'enviarà" in m.value for m in at.markdown)
            button = next(b for b in at.button if b.label == "Enviar correu de prova")
            button.click().run()
            assert sent.call_count == 1 and sent.call_args.kwargs["messages"][0]["to"] == "sender@example.com"
            assert any("✅ Funciona" in h.proto.body for h in at.get("html"))
            assert next(b for b in at.button if b.label == "Enviar correu de prova").disabled
            at.run()
            assert sent.call_count == 1  # no second test email

    def test_mail_test_failure(self):
        at, store, gmail = self.real_site("535 Username and Password not accepted")
        with store, gmail:
            at.run()
            next(b for b in at.button if b.label == "Enviar correu de prova").click().run()
            assert any("Error: revisa la configuració de sender@example.com" in h.proto.body for h in at.get("html"))
            assert not next(b for b in at.button if b.label == "Enviar correu de prova").disabled  # can retry

    def history_site(self, history_key, gmail):
        """Logged-in, non-demo site with the demo families, a fake Gmail and an in-memory data repo."""
        from storage import MemoryStore
        files = {f"participants/{g}.yaml": (ROOT / f"demo/{g}.yaml").read_text(encoding="utf-8")
                 for g in ("adults", "kids")}
        store = MemoryStore(files)
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
        for k, v in {"DEMO_MODE": "false", "APP_PASSWORD": "x", "EMAIL_ADDRESS": "sender@example.com",
                     "EMAIL_PASSWORD": "pwd", "HISTORY_KEY": history_key}.items():
            if v is not None:
                at.secrets[k] = v
        at.session_state["authenticated"] = True
        return at, store, patch("storage.LocalStore", lambda root: store), patch("utils.send_emails", side_effect=gmail)

    @staticmethod
    def history_files(store):
        return {p: t for p, t in store.files.items() if p.startswith("past_draws/")}

    def test_real_draw_is_recorded_with_encrypted_pairings(self):
        import draw_history
        key = draw_history.new_key()
        at, store, local, gmail = self.history_site(key, lambda messages, **kw: [None] * len(messages))
        with local, gmail as sent:
            at.run()
            next(b for b in at.button if "Simulacre" in b.label).click().run()
            assert not self.history_files(store)  # practice draws are never recorded
            at.checkbox(key="confirm_send").check().run()
            next(b for b in at.button if b.label == "🎲 Sorteig").click().run()
            assert not at.exception and any("Fet!" in s.value for s in at.success)
        (path, text), = self.history_files(store).items()
        assert path.startswith("past_draws/") and path.endswith("_adults.yaml")
        assert sorted(store.files) == sorted(["participants/adults.yaml", "participants/kids.yaml", path])  # nothing else
        entry = draw_history.read_entry(text)
        assert entry["participants"] == sorted(["Montse", "Joan", "Laia", "Oriol", "Teresa"])
        assert (entry["emails_sent"], entry["emails_failed"]) == (5, 0)
        # The stored pairings are exactly the ones that were emailed.
        emailed = {m["to"]: m["body"] for m in sent.call_args.kwargs["messages"]}
        pairs = draw_history.read_pairings(text, key)
        assert len(pairs) == 5 and sorted(g for g, _ in pairs) == sorted(r for _, r in pairs)
        people = yaml.safe_load(store.files["participants/adults.yaml"])
        for giver, receiver in pairs:
            assert receiver.upper() in emailed[people[giver]["email"]].upper()

    def test_retry_updates_the_same_history_file(self):
        import draw_history
        calls = []

        def gmail(messages, **kw):
            calls.append(len(messages))
            return ["421 try later"] + [None] * (len(messages) - 1) if len(calls) == 1 else [None] * len(messages)
        at, store, local, patched = self.history_site(draw_history.new_key(), gmail)
        with local, patched:
            at.run()
            at.checkbox(key="confirm_send").check().run()
            next(b for b in at.button if b.label == "🎲 Sorteig").click().run()
            (path1, text1), = self.history_files(store).items()
            assert draw_history.read_entry(text1)["emails_failed"] == 1
            next(b for b in at.button if "Torna a enviar" in b.label).click().run()
        assert calls == [5, 1]
        (path2, text2), = self.history_files(store).items()
        assert path2 == path1
        assert (draw_history.read_entry(text2)["emails_sent"], draw_history.read_entry(text2)["emails_failed"]) == (5, 0)

    def test_no_history_key_blocks_the_real_draw(self):
        for bad_key in (None, "paste-the-generated-key-here"):
            at, store, local, gmail = self.history_site(bad_key, lambda messages, **kw: [None] * len(messages))
            with local, gmail as sent:
                at.run()
                assert any("HISTORY_KEY" in e.value for e in at.error)
                at.checkbox(key="confirm_send").check().run()
                assert next(b for b in at.button if b.label == "🎲 Sorteig").disabled
                next(b for b in at.button if "Simulacre" in b.label).click().run()  # practice still works
                assert at.get("graphviz_chart") and not sent.called

    def test_kids_draw_is_recorded_in_plain_text_and_needs_no_key(self):
        import draw_history
        at, store, local, gmail = self.history_site(None, lambda messages, **kw: [None] * len(messages))
        with local, gmail:
            at.run()
            at.radio[0].set_value("kids").run()
            assert not any("HISTORY_KEY" in e.value for e in at.error)
            at.checkbox(key="confirm_send").check().run()
            next(b for b in at.button if b.label == "🎲 Sorteig").click().run()
            assert not at.exception and any("Fet!" in s.value for s in at.success)
        (path, text), = self.history_files(store).items()
        assert path.endswith("_kids.yaml")
        entry = draw_history.read_entry(text)
        assert len(entry["pairings"]) == 5 and "pairings_encrypted" not in entry  # Pau is not playing

    def test_password_hint_only_on_request(self):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
        at.secrets["APP_PASSWORD"] = "secret phrase"
        at.run()
        assert not any("gossos" in c.value for c in at.caption)
        at.button(key="password_hint").click().run()
        assert any("gossos" in c.value for c in at.caption)
        assert not at.error  # asking for the hint is not a failed login
        at.button(key="password_hint").click().run()  # pressed again, it hides the hint
        assert not any("gossos" in c.value for c in at.caption)

    def test_login_required(self):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
        at.secrets["APP_PASSWORD"] = "secret phrase"
        at.run()
        assert not at.radio  # nothing visible before logging in
        at.text_input[0].input("wrong")
        at.button[0].click().run()
        assert any("incorrecta" in e.value for e in at.error)
        assert not at.radio
