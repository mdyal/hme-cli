from hme.session import SessionState


def test_session_state_round_trips_storage_state() -> None:
    state = {"cookies": [{"name": "dsid", "value": "secret"}], "origins": []}

    session = SessionState(region="global", storage_state=state)

    assert SessionState.from_json(session.to_json()) == session
