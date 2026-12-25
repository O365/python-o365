from unittest import mock
from urllib.parse import quote, unquote

import pytest
from requests import Request

from O365.connection import MSGraphProtocol
from O365.drive import Drive, Folder

PATHS = [
    "/Documents/report.docx",
    "/Projects/C#",
    "/Projects/C#/notes.txt",
    "/Invoices/Invoice #12.xlsx",
    "/100% done #3.docx",
    # examples of https://learn.microsoft.com/en-us/graph/onedrive-addressing-driveitems
    "/Adele's Files/doc (1).docx",
    "/Adele's Files/estimate%s.docx",
    "/Break#Out/saved_game[1].bin",
    "/My Files/#nine.docx",
]


def build_drive(drive_id=None):
    parent = mock.Mock(protocol=MSGraphProtocol(), main_resource="me")
    parent.con.get.return_value.json.return_value = {"id": "1", "name": "item", "value": []}
    cloud_data = {"id": drive_id} if drive_id else {}
    return Drive(parent=parent, **{"__cloud_data__": cloud_data})


def sent_path(con):
    """ The path of the last request as the server gets it, without the query """
    url = con.get.call_args[0][0]
    path_url = Request("GET", url).prepare().path_url
    assert "?" not in path_url
    return path_url


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("drive_id, prefix", [
    (None, "/v1.0/me/drive/root:"),
    ("drive-id", "/v1.0/me/drives/drive-id/root:"),
])
def test_get_item_by_path_sends_the_whole_path(drive_id, prefix, path):
    drive = build_drive(drive_id)

    drive.get_item_by_path(path)

    assert unquote(sent_path(drive.con)) == prefix + path


@pytest.mark.parametrize("path", PATHS)
def test_get_item_by_path_accepts_an_encoded_path(path):
    drive = build_drive()

    drive.get_item_by_path(quote(path))

    assert unquote(sent_path(drive.con)) == "/v1.0/me/drive/root:" + path


@pytest.mark.parametrize("text", ["george best quotes", "C#", "what is this?", "100% done"])
def test_search_sends_the_whole_text(text):
    drive = build_drive()
    other_drive = build_drive("drive-id")
    folder = Folder(parent=drive, **{"__cloud_data__": {"id": "folder-id"}})

    for container, prefix in (
        (drive, "/v1.0/me/drive"),
        (other_drive, "/v1.0/me/drives/drive-id"),
        (folder, "/v1.0/me/drive/items/folder-id"),
    ):
        list(container.search(text, limit=5))

        assert unquote(sent_path(container.con)) == f"{prefix}/search(q='{text}')"
