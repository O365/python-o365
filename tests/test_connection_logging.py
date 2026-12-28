from unittest.mock import Mock

import requests

from O365.connection import Connection


def test_access_token_is_not_logged(caplog):
    con = Connection(("client_id", "client_secret"))
    session = requests.Session()
    session.headers["Authorization"] = "Bearer secret-token"
    session.request = Mock()

    with caplog.at_level("DEBUG", logger="O365.connection"):
        con._internal_request(session, "https://graph.microsoft.com/v1.0/me", "get")

    assert "User-Agent" in caplog.text
    assert "secret-token" not in caplog.text
    assert session.headers["Authorization"] == "Bearer secret-token"
