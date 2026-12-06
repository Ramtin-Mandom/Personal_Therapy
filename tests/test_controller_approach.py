"""Default reflection approach and per-session overrides in the controller. Temporary storage, no model
calls, synthetic text only."""
import pytest

from app import sessions_repo as srepo
from app.controller import Controller
from app.domain import Feeling


class NoModel:
    def list_models(self):
        return []

    def chat(self, *a, **kw):
        raise AssertionError("no model call expected")


@pytest.fixture
def ctl(tmp_path):
    c = Controller(str(tmp_path), client=NoModel())
    yield c
    c.shutdown()


def test_default_is_talk_it_through(ctl):
    assert ctl.default_approach() == "person_centered"
    assert ctl.current.settings.approach == "person_centered"


def test_default_persists_in_prefs(tmp_path):
    c = Controller(str(tmp_path), client=NoModel())
    c.set_default_approach("cbt")
    c.shutdown()
    c2 = Controller(str(tmp_path), client=NoModel())
    assert c2.default_approach() == "cbt"
    assert c2.current.settings.approach == "cbt"
    c2.shutdown()


def test_unknown_saved_default_falls_back(ctl):
    ctl.set_pref("default_approach", "no_longer_exists")
    assert ctl.default_approach() == "person_centered"


def test_setting_an_unknown_default_is_refused(ctl):
    with pytest.raises(ValueError):
        ctl.set_default_approach("bogus")
    assert ctl.pref("default_approach") == "person_centered"


def test_new_session_copies_the_current_default(ctl):
    ctl.set_default_approach("act")
    ctl.new_session()
    assert ctl.current.settings.approach == "act"


def test_changing_default_updates_a_blank_session_but_not_a_started_one(ctl):
    ctl.set_default_approach("narrative")
    assert ctl.current.settings.approach == "narrative"     # nothing written yet: follows the default
    ctl.write_journal("A synthetic note.")
    ctl.set_default_approach("existential")
    assert ctl.current.settings.approach == "narrative"     # started session keeps its own choice
    assert ctl.session()["approach"] == "narrative"


def test_override_is_saved_with_the_session(ctl):
    ctl.set_settings(feeling=Feeling.READY)
    ctl.write_journal("A synthetic note.")
    ctl.set_settings(approach="motivational_interviewing")
    assert ctl.current.settings.approach == "motivational_interviewing"
    assert ctl.session()["approach"] == "motivational_interviewing"
    assert ctl.pref("default_approach") == "person_centered"   # the override never changes the default


def test_unknown_override_is_refused(ctl):
    with pytest.raises(ValueError):
        ctl.set_settings(approach="bogus")
    assert ctl.current.settings.approach == "person_centered"


def test_resume_restores_saved_approach_even_after_default_changes(ctl):
    ctl.set_settings(approach="dbt_skills")
    ctl.write_journal("A synthetic note.")
    sid = ctl.current.id
    ctl.set_default_approach("cbt")
    ctl.new_session()
    assert ctl.current.settings.approach == "cbt"
    ctl.open_session(sid)
    assert ctl.current.settings.approach == "dbt_skills"


@pytest.mark.parametrize("stored", ["supportive", "an_unknown_id"])
def test_older_sessions_fall_back_to_talk_it_through(ctl, stored):
    ctl.write_journal("A synthetic note from version 0.1.0.")
    sid = ctl.current.id
    ctl.store.execute("UPDATE sessions SET approach = ? WHERE id = ?", (stored, sid))
    ctl.store.commit()
    ctl.set_default_approach("cbt")
    ctl.new_session()
    ctl.open_session(sid)
    assert ctl.current.settings.approach == "person_centered"
    assert len(srepo.list_turns(ctl.store, sid)) == 1    # history is untouched
