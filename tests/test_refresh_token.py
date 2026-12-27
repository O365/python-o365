import time
from unittest import mock

from O365.connection import Connection
from O365.utils.token import MemoryTokenBackend


def test_refresh_token_with_expired_client_credentials_token():
    token_backend = MemoryTokenBackend()
    token_backend.add(
        {
            "client_id": "client-id",
            "scope": ["https://graph.microsoft.com/.default"],
            "token_endpoint": "https://login.microsoftonline.com/tenant-id/oauth2/v2.0/token",
            "response": {
                "access_token": "expired-token",
                "token_type": "Bearer",
                "expires_in": 3600,
            },
        },
        now=int(time.time()) - 7200,
    )
    con = Connection(
        ("client-id", "client-secret"),
        auth_flow_type="credentials",
        tenant_id="tenant-id",
        token_backend=token_backend,
    )
    con._msal_client = mock.Mock()
    con._msal_client.acquire_token_for_client.return_value = {
        "access_token": "new-token"
    }

    assert con.refresh_token() is True
    con._msal_client.acquire_token_for_client.assert_called_once_with(
        scopes=["https://graph.microsoft.com/.default"]
    )
    assert con.session.headers["Authorization"] == "Bearer new-token"
