from unittest import mock

import pytest

from O365.address_book import AddressBook
from O365.connection import MSGraphProtocol


@pytest.mark.parametrize("source", ["lookup", "list", "create"])
def test_contact_folder_requests_use_folder_id(source):
    con = mock.Mock()
    book = AddressBook(con=con, protocol=MSGraphProtocol())
    data = {"id": "work-id", "displayName": "Work"}
    con.get.return_value.json.return_value = {"value": [data]}
    if source == "lookup":
        folder = book.get_folder(folder_name="Work")
    elif source == "list":
        folder = book.get_folders()[0]
    else:
        con.post.return_value.json.return_value = data
        folder = book.create_child_folder("Work")

    url = book.build_url("/contactFolders/work-id/contacts")
    con.get.return_value.json.return_value = {"value": []}
    list(folder.get_contacts())
    con.get.assert_called_with(url, params=mock.ANY)

    folder.get_folders()
    con.get.assert_called_with(book.build_url("/contactFolders/work-id/childFolders"),
                               params=None)

    contact = folder.new_contact()
    assert contact.folder_id == "work-id"
    contact.name = "Alex"
    con.post.return_value.json.return_value = {"id": "contact-id"}
    assert contact.save()
    con.post.assert_called_with(url, data=mock.ANY)
    assert "birthday" not in con.post.call_args.kwargs["data"]


def test_new_contact_in_address_book_uses_root():
    con = mock.Mock()
    book = AddressBook(con=con, protocol=MSGraphProtocol())
    con.post.return_value.json.return_value = {"id": "contact-id"}
    contact = book.new_contact()
    contact.name = "Alex"
    assert contact.save()
    con.post.assert_called_once_with(book.build_url("/contacts"), data=mock.ANY)
