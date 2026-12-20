"""The seed catalog is complete and internally consistent."""

import pytest

from dealdesk.models.core import BusinessModel
from dealdesk.models.events import PassReason
from dealdesk.seed import catalog


@pytest.mark.parametrize("model", list(BusinessModel))
def test_every_business_model_is_covered(model: BusinessModel) -> None:
    assert catalog.NICHES[model]
    assert catalog.CHECKLISTS[model]
    assert model in catalog.COPY_CHANGES


@pytest.mark.parametrize("model", list(BusinessModel))
def test_checklist_keys_are_unique_and_include_the_pnl(model: BusinessModel) -> None:
    keys = [key for key, _ in catalog.CHECKLISTS[model]]

    assert len(keys) == len(set(keys))
    assert "pnl_24m" in keys


def test_every_pass_reason_except_other_has_a_message() -> None:
    covered = set(catalog.PASSES)

    assert covered == set(PassReason) - {PassReason.OTHER}


@pytest.mark.parametrize("topic", list(catalog.QUESTIONS))
def test_questions_ask_about_their_topic(topic: str) -> None:
    for question in catalog.QUESTIONS[topic]:
        assert "?" in question
        assert topic in question.lower()


def test_names_are_unique() -> None:
    for names in (catalog.BUYER_FIRST_NAMES, catalog.BUYER_SURNAMES, catalog.NAME_PREFIXES):
        assert len(names) == len(set(names))
