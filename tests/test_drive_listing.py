from unittest import mock

import pytest

from O365.connection import MSGraphProtocol
from O365.drive import Drive


def make_drive():
    con = mock.Mock()
    con.get.return_value.json.return_value = {"value": []}
    return Drive(con=con, protocol=MSGraphProtocol(), main_resource="me")


@pytest.mark.parametrize("method", ["get_items", "get_recent"])
def test_listing_does_not_keep_params_of_earlier_calls(method):
    filtered = make_drive()
    getattr(filtered, method)(limit=5, query="name eq 'report'", order_by="name")
    assert filtered.con.get.call_args.kwargs["params"] == {
        "$top": 5,
        "$orderby": "name",
        "$filter": "name eq 'report'",
    }

    for drive in (filtered, make_drive()):
        getattr(drive, method)(limit=5)
        assert drive.con.get.call_args.kwargs["params"] == {"$top": 5}
