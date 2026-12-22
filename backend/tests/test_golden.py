"""The golden scenarios load, and a scenario that can't be trusted is refused (SPEC §9).

Scores are the evaluation harness's job; these tests only hold the files to their format, so a
typo in an expectation fails here instead of quietly scoring the extractor wrong.
"""

import json

import pytest

from dealdesk.extract.golden import GOLDEN, BadScenario, load_scenario, load_set
from dealdesk.extract.items import ItemKind


def test_the_dev_set_loads_with_both_channels():
    scenarios = load_set(GOLDEN / "dev")
    assert len(scenarios) >= 6
    assert {s.channel for s in scenarios} == {"chat", "email"}
    for scenario in scenarios:
        assert scenario.messages and scenario.expected, scenario.name


def test_the_held_out_set_loads_if_it_exists():
    # Written by Nigel and never read while tuning; this only checks it parses.
    for scenario in load_set(GOLDEN / "held_out"):
        assert scenario.messages, scenario.name


def test_an_absent_set_is_empty(tmp_path):
    assert load_set(tmp_path / "nowhere") == []


CHAT = "11/01/2027, 09:12 - Marcus Bell: What's the churn?\n"


def _scenario(tmp_path, spec: dict, chat: str = CHAT):
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "chat.txt").write_text(chat)
    (folder / "scenario.json").write_text(json.dumps(spec))
    return folder


GOOD = {"roles": {"Marcus Bell": "buyer"}, "day_first": True}


def test_a_chat_scenario_points_at_lines(tmp_path):
    spec = GOOD | {"expected": [{"line": 1, "kind": "diligence_question", "fields": {}}]}
    scenario = load_scenario(_scenario(tmp_path, spec))
    assert scenario.messages[0].line_ref == "line 1"
    assert scenario.messages[0].role == "buyer"
    assert (scenario.expected[0].line_ref, scenario.expected[0].kind) == (
        "line 1",
        ItemKind.DILIGENCE_QUESTION,
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"roles": {}}, "no role for sender 'Marcus Bell'"),
        ({"roles": {"Marcus Bell": "investor"}}, "unknown roles"),
        ({"expected": [{"line": 1, "kind": "question"}]}, "unknown kind"),
        ({"expected": [{"line": 2, "kind": "pass"}]}, "no message starts at 2"),
        ({"traps": [{"line": 9}]}, "no message starts at 9"),
        (
            {"expected": [{"line": 1, "kind": "offer", "fields": {"amt": 1}}]},
            r"can't be matched on \['amt'\]",
        ),
    ],
)
def test_a_scenario_with_a_mistake_is_refused(tmp_path, change, message):
    with pytest.raises(BadScenario, match=message):
        load_scenario(_scenario(tmp_path, GOOD | change))


def test_a_chat_that_doesnt_read_cleanly_is_refused(tmp_path):
    with pytest.raises(BadScenario, match="doesn't read cleanly"):
        load_scenario(
            _scenario(tmp_path, GOOD | {"day_first": None}, "01/02/2027, 09:12 - A: hi\n")
        )


def test_chat_and_email_together_are_refused(tmp_path):
    folder = _scenario(tmp_path, GOOD)
    (folder / "01.eml").write_bytes(
        b"From: a@example.com\nDate: Mon, 11 Jan 2027 09:00 +0000\n\nhi"
    )
    with pytest.raises(BadScenario, match="not both"):
        load_scenario(folder)


def test_email_scenarios_point_at_file_names(tmp_path):
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "01.eml").write_bytes(
        b"From: Leah <Leah@Example.com>\nDate: Mon, 11 Jan 2027 09:00 +0000\n\nCan we talk?"
    )
    spec = {
        "roles": {"leah@example.com": "buyer"},
        "expected": [{"email": "01.eml", "kind": "call_requested"}],
    }
    (folder / "scenario.json").write_text(json.dumps(spec))
    scenario = load_scenario(folder)
    assert [(m.line_ref, m.role, m.text) for m in scenario.messages] == [
        ("01.eml", "buyer", "Can we talk?")
    ]
    assert scenario.expected[0].line_ref == "01.eml"


def test_bad_json_is_refused(tmp_path):
    folder = _scenario(tmp_path, GOOD)
    (folder / "scenario.json").write_text("{not json")
    with pytest.raises(BadScenario, match="isn't valid JSON"):
        load_scenario(folder)
