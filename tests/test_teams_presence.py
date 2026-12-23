from unittest import mock

import pytest

from O365.connection import MSGraphProtocol
from O365.teams import (
    Activity,
    Availability,
    PreferredActivity,
    PreferredAvailability,
    Teams,
)


@pytest.fixture
def teams():
    teams = Teams(con=mock.Mock(), protocol=MSGraphProtocol(timezone="UTC"))
    teams.con.get.return_value.json.return_value = {"id": "user"}
    return teams


def test_set_my_presence_sends_expiration_duration(teams):
    teams.set_my_presence(
        "session", Availability.BUSY, Activity.INACALL, "PT1H"
    )

    teams.con.post.assert_called_once_with(
        teams.protocol.service_url + "me/presence/setPresence",
        data={
            "sessionId": "session",
            "availability": Availability.BUSY.value,
            "activity": Activity.INACALL.value,
            "expirationDuration": "PT1H",
        },
    )


def test_set_my_user_preferred_presence_sends_expiration_duration(teams):
    teams.set_my_user_preferred_presence(
        PreferredAvailability.AWAY, PreferredActivity.AWAY, "PT8H"
    )

    teams.con.post.assert_called_once_with(
        teams.protocol.service_url + "me/presence/setUserPreferredPresence",
        data={
            "availability": PreferredAvailability.AWAY.value,
            "activity": PreferredActivity.AWAY.value,
            "expirationDuration": "PT8H",
        },
    )
