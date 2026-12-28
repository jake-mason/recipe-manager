"""Unit tests for groceries/reminders.py — no real osascript calls."""

from unittest.mock import patch

import pytest

from groceries.reminders import (
    Reminder,
    _applescript_escape,
    add_ad_hoc_item,
    complete_reminder,
    delete_reminder,
    list_reminders,
    verify_list_exists,
)

SEP = "\x1e"


class TestApplescriptEscape:
    def test_clean_string(self):
        assert _applescript_escape("Milk") == "Milk"

    def test_double_quote_escaped(self):
        assert _applescript_escape('Say "hi"') == 'Say \\"hi\\"'

    def test_backslash_escaped(self):
        assert _applescript_escape("a\\b") == "a\\\\b"


class TestListReminders:
    def test_parses_multiple_reminders(self):
        fake_output = SEP.join([
            "id-1\nid-2",
            "Milk (1 gal)\nEggs (12)",
            "Groceries | Dairy\n",
            "false\ntrue",
        ])
        with patch("groceries.reminders._run_osascript", return_value=fake_output) as mock_osa:
            result = list_reminders()

        assert result == [
            Reminder(id="id-1", name="Milk (1 gal)", body="Groceries | Dairy", completed=False),
            Reminder(id="id-2", name="Eggs (12)", body="", completed=True),
        ]
        mock_osa.assert_called_once()

    def test_empty_list_returns_empty(self):
        with patch("groceries.reminders._run_osascript", return_value=""):
            assert list_reminders() == []

    def test_uses_requested_list_name(self):
        with patch("groceries.reminders._run_osascript", return_value="") as mock_osa:
            list_reminders(list_name="Shopping")
        script = mock_osa.call_args[0][0]
        assert 'tell list "Shopping"' in script

    def test_malformed_output_raises(self):
        with patch("groceries.reminders._run_osascript", return_value="only-one-block"):
            with pytest.raises(RuntimeError):
                list_reminders()


class TestCompleteReminder:
    def test_sends_completed_true(self):
        with patch("groceries.reminders._run_osascript", return_value="") as mock_osa:
            complete_reminder("abc-123", completed=True)
        script = mock_osa.call_args[0][0]
        assert 'id is "abc-123"' in script
        assert "set completed of target to true" in script

    def test_sends_completed_false(self):
        with patch("groceries.reminders._run_osascript", return_value="") as mock_osa:
            complete_reminder("abc-123", completed=False)
        script = mock_osa.call_args[0][0]
        assert "set completed of target to false" in script

    def test_escapes_id(self):
        with patch("groceries.reminders._run_osascript", return_value="") as mock_osa:
            complete_reminder('a"b', completed=True)
        script = mock_osa.call_args[0][0]
        assert 'id is "a\\"b"' in script

    def test_propagates_not_found_error(self):
        with patch("groceries.reminders._run_osascript", side_effect=RuntimeError("Can't get reminder")):
            with pytest.raises(RuntimeError):
                complete_reminder("nonexistent")


class TestDeleteReminder:
    def test_sends_delete_statement(self):
        with patch("groceries.reminders._run_osascript", return_value="") as mock_osa:
            delete_reminder("abc-123")
        script = mock_osa.call_args[0][0]
        assert 'delete (first reminder whose id is "abc-123")' in script

    def test_propagates_not_found_error(self):
        with patch("groceries.reminders._run_osascript", side_effect=RuntimeError("Can't get reminder")):
            with pytest.raises(RuntimeError):
                delete_reminder("nonexistent")


class TestAddAdHocItem:
    def test_returns_new_id(self):
        with patch("groceries.reminders._run_osascript", return_value="new-id-42"):
            result = add_ad_hoc_item("Paper towels")
        assert result == "new-id-42"

    def test_includes_note_when_given(self):
        with patch("groceries.reminders._run_osascript", return_value="id") as mock_osa:
            add_ad_hoc_item("Paper towels", note="from web UI")
        script = mock_osa.call_args[0][0]
        assert 'body:"from web UI"' in script

    def test_omits_body_when_no_note(self):
        with patch("groceries.reminders._run_osascript", return_value="id") as mock_osa:
            add_ad_hoc_item("Paper towels")
        script = mock_osa.call_args[0][0]
        assert "body:" not in script

    def test_escapes_name(self):
        with patch("groceries.reminders._run_osascript", return_value="id") as mock_osa:
            add_ad_hoc_item('Say "hi"')
        script = mock_osa.call_args[0][0]
        assert 'name:"Say \\"hi\\""' in script


class TestVerifyListExists:
    def test_raises_when_missing(self):
        with patch("groceries.reminders._run_osascript", side_effect=RuntimeError("not found")):
            with pytest.raises(RuntimeError):
                verify_list_exists("Nonexistent")

    def test_passes_when_present(self):
        with patch("groceries.reminders._run_osascript", return_value="") as mock_osa:
            verify_list_exists("Groceries")
        mock_osa.assert_called_once()
