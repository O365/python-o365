import base64
from collections import deque
from io import BytesIO

import pytest

from O365.calendar import Calendar, Event, Schedule
from O365.connection import MSGraphProtocol
from O365.mailbox import Folder
from O365.message import Message, MessageAttachment
from O365.utils.attachment import BaseAttachment
from O365.utils.casing import to_pascal_case


class MockResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload

    def __bool__(self):
        return 200 <= self.status_code < 300


class MockConnection:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = deque(responses or [])

    def get(self, url, params=None, **kwargs):
        self.calls.append((url, params, kwargs))
        if not self.responses:
            raise AssertionError(f"Unexpected HTTP GET to {url!r} with params={params!r}")
        return self.responses.popleft()


class PascalCaseProtocol(MSGraphProtocol):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.casing_function = to_pascal_case


def _make_message(
    con,
    cloud_data=None,
    download_attachments=False,
    protocol=None,
    main_resource=None,
):
    data = {
        "id": "msg-1",
        "subject": "Quarterly report",
        "hasAttachments": True,
    }
    if cloud_data:
        data.update(cloud_data)
    kwargs = {
        "con": con,
        "protocol": protocol or MSGraphProtocol(timezone="UTC"),
        "download_attachments": download_attachments,
        "__cloud_data__": data,
    }
    if main_resource is not None:
        kwargs["main_resource"] = main_resource
    return Message(**kwargs)


def _make_event(
    con,
    cloud_data=None,
    download_attachments=False,
    protocol=None,
    main_resource=None,
):
    data = {
        "id": "evt-1",
        "subject": "Design review",
        "hasAttachments": True,
    }
    if cloud_data:
        data.update(cloud_data)
    kwargs = {
        "con": con,
        "protocol": protocol or MSGraphProtocol(timezone="UTC"),
        "download_attachments": download_attachments,
        "__cloud_data__": data,
    }
    if main_resource is not None:
        kwargs["main_resource"] = main_resource
    return Event(**kwargs)


class TestDownloadAttachmentsMetadata:
    base_url = MSGraphProtocol().service_url

    def test_metadata_only_selects_base_fields_and_leaves_content_none(self):
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "OrderRequestExporter_2026.xlsx",
                                "contentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                "size": 1345678,
                                "isInline": False,
                            },
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-2",
                                "name": "logo.png",
                                "contentType": "image/png",
                                "size": 4096,
                                "isInline": True,
                            },
                            {
                                "@odata.type": "#microsoft.graph.itemAttachment",
                                "id": "att-3",
                                "name": "Forwarded thread",
                                "contentType": None,
                                "size": 8192,
                                "isInline": False,
                            },
                        ]
                    }
                )
            ]
        )
        msg = _make_message(con)

        assert msg.attachments.download_attachments(metadata_only=True) is True
        assert len(con.calls) == 1
        url, params, _ = con.calls[0]
        assert url == self.base_url + "me/messages/msg-1/attachments"
        assert params == {"$select": "id,name,contentType,size,isInline"}

        assert len(msg.attachments) == 3
        assert "OrderRequestExporter_2026.xlsx" in msg.attachments

        xlsx, logo, item = list(msg.attachments)
        assert xlsx.attachment_id == "att-1"
        assert xlsx.name == "OrderRequestExporter_2026.xlsx"
        assert (
            xlsx.content_type
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert xlsx.size == 1345678
        assert len(xlsx) == 1345678
        assert xlsx.is_inline is False
        assert xlsx.attachment_type == "file"
        assert xlsx.content is None
        assert xlsx.content_id is None
        assert xlsx.on_cloud is True

        assert logo.is_inline is True
        assert logo.content_type == "image/png"
        assert logo.content is None

        assert item.attachment_type == "item"
        assert item.content_type is None
        assert item.content is None

    def test_full_download_remains_backwards_compatible_and_sets_content_type(self):
        raw = base64.b64encode(b"hello world").decode("utf-8")
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "hello.txt",
                                "contentType": "text/plain",
                                "size": 11,
                                "isInline": False,
                                "contentId": "cid-1",
                                "contentBytes": raw,
                            }
                        ]
                    }
                )
            ]
        )
        msg = _make_message(con, download_attachments=True)

        assert len(con.calls) == 1
        url, params, _ = con.calls[0]
        assert url == self.base_url + "me/messages/msg-1/attachments"
        assert params is None

        [att] = list(msg.attachments)
        assert att.name == "hello.txt"
        assert att.content_type == "text/plain"
        assert att.content_id == "cid-1"
        assert att.content == raw
        assert att.size == 11
        assert att.on_cloud is True

    def test_event_download_attachments_true_and_metadata_only(self):
        raw = base64.b64encode(b"agenda").decode("utf-8")
        con_full = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "eatt-full",
                                "name": "agenda.txt",
                                "contentType": "text/plain",
                                "size": 6,
                                "isInline": False,
                                "contentBytes": raw,
                            }
                        ]
                    }
                )
            ]
        )
        event_full = _make_event(con_full, download_attachments=True)
        assert len(con_full.calls) == 1
        assert con_full.calls[0][0] == self.base_url + "me/events/evt-1/attachments"
        assert con_full.calls[0][1] is None
        assert event_full.attachments[0].content == raw

        con_meta = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "eatt-1",
                                "name": "agenda.pdf",
                                "contentType": "application/pdf",
                                "size": 2048,
                                "isInline": False,
                            }
                        ]
                    }
                )
            ]
        )
        event_meta = _make_event(con_meta)
        assert event_meta.attachments.download_attachments(metadata_only=True) is True
        assert len(con_meta.calls) == 1
        url, params, _ = con_meta.calls[0]
        assert url == self.base_url + "me/events/evt-1/attachments"
        assert params == {"$select": "id,name,contentType,size,isInline"}
        [att] = list(event_meta.attachments)
        assert att.name == "agenda.pdf"
        assert att.content_type == "application/pdf"
        assert att.content is None

    def test_pascal_case_protocol_select_and_download_content(self):
        raw = base64.b64encode(b"pascal").decode("utf-8")
        protocol = PascalCaseProtocol(timezone="UTC")
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "Id": "att-p1",
                                "Name": "spec.txt",
                                "ContentType": "text/plain",
                                "Size": 6,
                                "IsInline": True,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "Id": "att-p1",
                        "Name": "spec.txt",
                        "ContentType": "text/plain",
                        "Size": 6,
                        "IsInline": True,
                        "ContentId": "cid-p1",
                        "ContentBytes": raw,
                    }
                ),
            ]
        )
        msg = Message(
            con=con,
            protocol=protocol,
            download_attachments="metadata",
            __cloud_data__={"Id": "msg-p1", "Subject": "Pascal", "HasAttachments": True},
        )
        assert len(con.calls) == 1
        assert con.calls[0][1] == {"$select": "Id,Name,ContentType,Size,IsInline"}
        [att] = list(msg.attachments)
        assert att.attachment_id == "att-p1"
        assert att.name == "spec.txt"
        assert att.content_type == "text/plain"
        assert att.size == 6
        assert att.is_inline is True
        assert att.content is None

        assert att.download_content() is True
        assert len(con.calls) == 2
        assert att.content == raw
        assert att.content_id == "cid-p1"

    def test_shared_mailbox_main_resource_endpoints(self):
        raw = base64.b64encode(b"shared").decode("utf-8")
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-shared",
                                "name": "orders.xlsx",
                                "contentType": "application/vnd.ms-excel",
                                "size": 6,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "id": "att-shared",
                        "name": "orders.xlsx",
                        "contentType": "application/vnd.ms-excel",
                        "size": 6,
                        "isInline": False,
                        "contentBytes": raw,
                    }
                ),
            ]
        )
        msg = _make_message(
            con,
            download_attachments="metadata",
            main_resource="users/orders@example.com",
        )
        assert (
            con.calls[0][0]
            == self.base_url + "users/orders@example.com/messages/msg-1/attachments"
        )
        assert con.calls[0][1] == {"$select": "id,name,contentType,size,isInline"}
        assert msg.attachments[0].download_content() is True
        assert (
            con.calls[1][0]
            == self.base_url
            + "users/orders@example.com/messages/msg-1/attachments/att-shared"
        )
        assert msg.attachments[0].content == raw

    def test_download_attachments_follows_odata_next_link(self):
        next_url = self.base_url + "me/messages/msg-1/attachments?$select=id,name,contentType,size,isInline&$skip=1"
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "page1.pdf",
                                "contentType": "application/pdf",
                                "size": 10,
                                "isInline": False,
                            }
                        ],
                        "@odata.nextLink": next_url,
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-2",
                                "name": "page2.pdf",
                                "contentType": "application/pdf",
                                "size": 20,
                                "isInline": False,
                            }
                        ]
                    }
                ),
            ]
        )
        msg = _make_message(con, download_attachments="metadata")
        assert len(con.calls) == 2
        assert con.calls[0][1] == {"$select": "id,name,contentType,size,isInline"}
        assert con.calls[1][0] == next_url
        assert con.calls[1][1] is None
        assert [a.name for a in msg.attachments] == ["page1.pdf", "page2.pdf"]
        assert all(a.content is None for a in msg.attachments)

    def test_download_attachments_next_link_failure_returns_false(self):
        next_url = self.base_url + "me/messages/msg-1/attachments?$skip=1"
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {"id": "att-1", "name": "page1.pdf", "size": 10}
                        ],
                        "@odata.nextLink": next_url,
                    }
                ),
                MockResponse({}, status_code=503),
            ]
        )
        msg = _make_message(con)
        assert msg.attachments.download_attachments(metadata_only=True) is False
        assert len(con.calls) == 2
        assert len(msg.attachments) == 0

    def test_guards_error_handling_and_untrack_finally(self):
        con = MockConnection()
        msg_no_att = _make_message(con, {"hasAttachments": False})
        assert msg_no_att.attachments.download_attachments(metadata_only=True) is False
        assert con.calls == []

        msg_unsaved = _make_message(con, {"id": None, "hasAttachments": True})
        with pytest.raises(RuntimeError):
            msg_unsaved.attachments.download_attachments(metadata_only=True)
        assert con.calls == []

        con_fail = MockConnection([MockResponse({}, status_code=500)])
        msg_fail = _make_message(con_fail)
        assert msg_fail.attachments.download_attachments(metadata_only=True) is False
        assert len(msg_fail.attachments) == 0

        con_empty = MockConnection([MockResponse({"value": []})])
        msg_empty = _make_message(con_empty)
        assert msg_empty.attachments.download_attachments(metadata_only=True) is True
        assert len(msg_empty.attachments) == 0

        # Ensure untrack resets to False even if merge raises
        con_err = MockConnection([MockResponse({"value": ["not-a-dict"]})])
        msg_err = _make_message(con_err)
        with pytest.raises(AttributeError):
            msg_err.attachments.download_attachments(metadata_only=True)
        assert msg_err.attachments.untrack is False

    def test_dedup_across_metadata_repeated_full_and_single_response(self):
        raw = base64.b64encode(b"payload").decode("utf-8")
        con = MockConnection(
            [
                # Duplicate ID inside a single response
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "doc.pdf",
                                "contentType": "application/pdf",
                                "size": 7,
                                "isInline": False,
                            },
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "doc.pdf",
                                "contentType": "application/pdf",
                                "size": 7,
                                "isInline": False,
                            },
                        ]
                    }
                ),
                # Repeated metadata-only call
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "doc.pdf",
                                "contentType": "application/pdf",
                                "size": 7,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                # Full upgrade call
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "doc.pdf",
                                "contentType": "application/pdf",
                                "size": 7,
                                "isInline": False,
                                "contentId": "cid-doc",
                                "contentBytes": raw,
                            }
                        ]
                    }
                ),
            ]
        )
        msg = _make_message(con)
        msg._track_changes.clear()
        assert msg.attachments.download_attachments(metadata_only=True) is True
        assert len(msg.attachments) == 1
        att_ref = msg.attachments[0]
        assert att_ref.content is None

        assert msg.attachments.download_attachments(metadata_only=True) is True
        assert len(msg.attachments) == 1
        assert msg.attachments[0] is att_ref

        assert msg.attachments.download_attachments() is True
        assert len(msg.attachments) == 1
        assert msg.attachments[0] is att_ref
        assert att_ref.content == raw
        assert att_ref.content_id == "cid-doc"
        assert "attachments" not in msg._track_changes
        assert len(con.calls) == 3

    def test_metadata_refresh_does_not_clobber_loaded_content_or_local_attachments(self):
        raw = base64.b64encode(b"already-here").decode("utf-8")
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "doc.pdf",
                                "contentType": "application/pdf",
                                "size": 12,
                                "isInline": False,
                                "contentId": "cid-1",
                                "contentBytes": raw,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "doc.pdf",
                                "contentType": "application/pdf",
                                "size": 12,
                                "isInline": False,
                            }
                        ]
                    }
                ),
            ]
        )
        msg = _make_message(con)
        assert msg.attachments.download_attachments() is True
        msg.attachments.add([(BytesIO(b"local"), "local.txt")])
        assert len(msg.attachments) == 2

        assert msg.attachments.download_attachments(metadata_only=True) is True
        assert len(con.calls) == 2
        assert len(msg.attachments) == 2
        cloud_att = msg.attachments[0]
        local_att = msg.attachments[1]
        assert cloud_att.content == raw
        assert cloud_att.content_id == "cid-1"
        assert local_att.name == "local.txt"
        assert local_att.on_cloud is False


class TestAttachmentDownloadContent:
    base_url = MSGraphProtocol().service_url

    def test_download_single_attachment_content_and_save(self, tmp_path):
        raw_bytes = b"excel binary content"
        raw_b64 = base64.b64encode(raw_bytes).decode("utf-8")
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "skip_me.pdf",
                                "contentType": "application/pdf",
                                "size": 999999,
                                "isInline": False,
                            },
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-2",
                                "name": "OrderRequestExporter_42.xlsx",
                                "contentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                "size": len(raw_bytes),
                                "isInline": False,
                            },
                        ]
                    }
                ),
                MockResponse(
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "id": "att-2",
                        "name": "OrderRequestExporter_42.xlsx",
                        "contentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        "size": len(raw_bytes),
                        "isInline": False,
                        "contentId": "cid-42",
                        "contentBytes": raw_b64,
                    }
                ),
            ]
        )
        msg = _make_message(con, download_attachments="metadata")
        first, second = list(msg.attachments)

        assert first.content is None
        assert second.content is None
        assert second.save(location=tmp_path) is False

        assert second.download_content() is True
        assert len(con.calls) == 2
        url, params, _ = con.calls[1]
        assert url == self.base_url + "me/messages/msg-1/attachments/att-2"
        assert params is None

        assert second.content == raw_b64
        assert second.content_id == "cid-42"
        assert first.content is None  # untouched, never downloaded

        assert second.save(location=tmp_path) is True
        assert (tmp_path / "OrderRequestExporter_42.xlsx").read_bytes() == raw_bytes

        # Calling download_content again skips redundant HTTP call unless force=True
        assert second.download_content() is True
        assert len(con.calls) == 2

    def test_download_content_on_pre_expanded_cloud_data_attachment(self):
        raw_b64 = base64.b64encode(b"expanded").decode("utf-8")
        con = MockConnection(
            [
                MockResponse(
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "id": "att-exp",
                        "name": "expanded.txt",
                        "contentType": "text/plain",
                        "size": 8,
                        "isInline": False,
                        "contentBytes": raw_b64,
                    }
                )
            ]
        )
        msg = _make_message(
            con,
            cloud_data={
                "attachments": [
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "id": "att-exp",
                        "name": "expanded.txt",
                        "contentType": "text/plain",
                        "size": 8,
                        "isInline": False,
                    }
                ]
            },
        )
        assert len(con.calls) == 0
        [att] = list(msg.attachments)
        assert att.content is None
        assert att.download_content() is True
        assert len(con.calls) == 1
        assert con.calls[0][0] == self.base_url + "me/messages/msg-1/attachments/att-exp"
        assert att.content == raw_b64

    def test_download_content_force_refetches(self):
        old_b64 = base64.b64encode(b"old").decode("utf-8")
        new_b64 = base64.b64encode(b"new").decode("utf-8")
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "notes.txt",
                                "contentType": "text/plain",
                                "size": 3,
                                "isInline": False,
                                "contentBytes": old_b64,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "id": "att-1",
                        "name": "notes.txt",
                        "contentType": "text/plain",
                        "size": 3,
                        "isInline": False,
                        "contentBytes": new_b64,
                    }
                ),
            ]
        )
        msg = _make_message(con, download_attachments=True)
        [att] = list(msg.attachments)
        assert att.content == old_b64

        assert att.download_content(force=True) is True
        assert len(con.calls) == 2
        assert att.content == new_b64

    def test_download_content_event_attachment_uses_events_endpoint(self):
        raw_b64 = base64.b64encode(b"agenda").decode("utf-8")
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "eatt-9",
                                "name": "agenda.txt",
                                "contentType": "text/plain",
                                "size": 6,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "id": "eatt-9",
                        "name": "agenda.txt",
                        "contentType": "text/plain",
                        "size": 6,
                        "isInline": False,
                        "contentBytes": raw_b64,
                    }
                ),
            ]
        )
        event = _make_event(con, download_attachments="metadata")
        [att] = list(event.attachments)
        assert att.content is None

        assert att.download_content() is True
        assert len(con.calls) == 2
        assert con.calls[1][0] == self.base_url + "me/events/evt-1/attachments/eatt-9"
        assert att.content == raw_b64

    def test_download_content_zero_byte_file_attachment(self, tmp_path):
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-empty",
                                "name": "empty.txt",
                                "contentType": "text/plain",
                                "size": 0,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "@odata.type": "#microsoft.graph.fileAttachment",
                        "id": "att-empty",
                        "name": "empty.txt",
                        "contentType": "text/plain",
                        "size": 0,
                        "isInline": False,
                        "contentBytes": "",
                    }
                ),
            ]
        )
        msg = _make_message(con, download_attachments="metadata")
        [att] = list(msg.attachments)

        assert att.download_content() is True
        assert len(con.calls) == 2
        assert att.content == ""
        assert att.save(location=tmp_path) is True
        assert (tmp_path / "empty.txt").read_bytes() == b""

    def test_download_content_missing_content_bytes_or_http_error_returns_false(self):
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.itemAttachment",
                                "id": "item-1",
                                "name": "Attached email",
                                "size": 500,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "@odata.type": "#microsoft.graph.itemAttachment",
                        "id": "item-1",
                        "name": "Attached email",
                        "size": 500,
                        "isInline": False,
                    }
                ),
                MockResponse({}, status_code=404),
            ]
        )
        msg = _make_message(con, download_attachments="metadata")
        [att] = list(msg.attachments)

        assert att.download_content() is False
        assert att.content is None
        assert att.download_content() is False
        assert att.content is None
        assert len(con.calls) == 3

    def test_download_content_guards(self):
        orphan = BaseAttachment(
            {"name": "orphan.txt", "content": None},
            protocol=MSGraphProtocol(timezone="UTC"),
        )
        with pytest.raises(RuntimeError):
            orphan.download_content()

        con = MockConnection()
        msg = _make_message(con, {"hasAttachments": False})

        # Attachment constructed directly with a Message instead of MessageAttachments
        direct_parent_att = MessageAttachment(
            {msg._cloud_data_key: {"id": "att-1", "name": "bad.txt", "size": 1}},
            parent=msg,
            on_cloud=True,
        )
        with pytest.raises(RuntimeError):
            direct_parent_att.download_content()

        msg.attachments.add([(BytesIO(b"local"), "local.txt")])
        with pytest.raises(RuntimeError):
            msg.attachments[0].download_content()

        msg_unsaved = _make_message(con, {"id": None, "hasAttachments": True})
        msg_unsaved.attachments.add(
            {
                msg_unsaved._cloud_data_key: [
                    {"id": "att-1", "name": "a.txt", "size": 1}
                ]
            }
        )
        with pytest.raises(RuntimeError):
            msg_unsaved.attachments[0].download_content()

        msg_missing_id = _make_message(con, {"id": "msg-1", "hasAttachments": True})
        msg_missing_id.attachments.add(
            {msg_missing_id._cloud_data_key: [{"name": "no-id.txt", "size": 1}]}
        )
        with pytest.raises(RuntimeError):
            msg_missing_id.attachments[0].download_content(force=True)
        assert con.calls == []


class TestDownloadAttachmentsMode:
    base_url = MSGraphProtocol().service_url

    @pytest.mark.parametrize("bad_mode", ["meta", "Metadata", "", 1, 0, ["metadata"]])
    def test_invalid_download_attachments_mode_raises_value_error(self, bad_mode):
        con = MockConnection()
        with pytest.raises(ValueError):
            _make_message(
                con, {"hasAttachments": False}, download_attachments=bad_mode
            )
        with pytest.raises(ValueError):
            _make_event(
                con, {"hasAttachments": False}, download_attachments=bad_mode
            )

        folder = Folder(con=con, protocol=MSGraphProtocol(timezone="UTC"), root=True)
        with pytest.raises(ValueError):
            folder.get_messages(download_attachments=bad_mode)
        with pytest.raises(ValueError):
            folder.get_message(object_id="msg-1", download_attachments=bad_mode)

        cal = Calendar(con=con, protocol=MSGraphProtocol(timezone="UTC"))
        with pytest.raises(ValueError):
            cal.get_events(include_recurring=False, download_attachments=bad_mode)

        schedule = Schedule(con=con, protocol=MSGraphProtocol(timezone="UTC"))
        with pytest.raises(ValueError):
            schedule.get_events(include_recurring=False, download_attachments=bad_mode)
        assert con.calls == []

    def test_folder_get_messages_and_pagination_metadata_mode(self):
        next_url = self.base_url + "me/messages?$skip=1"
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {"id": "m1", "subject": "One", "hasAttachments": True}
                        ],
                        "@odata.nextLink": next_url,
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "a1",
                                "name": "first.xlsx",
                                "contentType": "application/vnd.ms-excel",
                                "size": 100,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {"id": "m2", "subject": "Two", "hasAttachments": True}
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "a2",
                                "name": "second.xlsx",
                                "contentType": "application/vnd.ms-excel",
                                "size": 200,
                                "isInline": False,
                            }
                        ]
                    }
                ),
            ]
        )
        folder = Folder(con=con, protocol=MSGraphProtocol(timezone="UTC"), root=True)
        messages = list(
            folder.get_messages(limit=2, batch=1, download_attachments="metadata")
        )
        assert len(con.calls) == 4
        assert [m.object_id for m in messages] == ["m1", "m2"]
        assert [m.attachments[0].name for m in messages] == [
            "first.xlsx",
            "second.xlsx",
        ]
        assert all(m.attachments[0].content is None for m in messages)
        assert con.calls[1][1] == {"$select": "id,name,contentType,size,isInline"}
        assert con.calls[3][1] == {"$select": "id,name,contentType,size,isInline"}

    def test_folder_get_message_by_id_and_query_metadata_mode(self):
        con = MockConnection(
            [
                MockResponse(
                    {"id": "m1", "subject": "Direct", "hasAttachments": True}
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "a1",
                                "name": "invoice.pdf",
                                "contentType": "application/pdf",
                                "size": 50,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {"id": "m2", "subject": "Queried", "hasAttachments": True}
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "a2",
                                "name": "quote.pdf",
                                "contentType": "application/pdf",
                                "size": 60,
                                "isInline": False,
                            }
                        ]
                    }
                ),
            ]
        )
        folder = Folder(con=con, protocol=MSGraphProtocol(timezone="UTC"), root=True)
        m1 = folder.get_message(object_id="m1", download_attachments="metadata")
        m2 = folder.get_message(
            query="subject eq 'Queried'", download_attachments="metadata"
        )
        assert len(con.calls) == 4
        assert m1.attachments[0].name == "invoice.pdf"
        assert m1.attachments[0].content is None
        assert con.calls[1][1] == {"$select": "id,name,contentType,size,isInline"}
        assert m2.attachments[0].name == "quote.pdf"
        assert m2.attachments[0].content is None
        assert con.calls[3][1] == {"$select": "id,name,contentType,size,isInline"}

    def test_schedule_and_calendar_get_events_metadata_and_batch_override(self):
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {"id": "e1", "subject": "Sync", "hasAttachments": True}
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "ea1",
                                "name": "slides.pptx",
                                "contentType": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                                "size": 5000,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {"id": "e2", "subject": "Batched", "hasAttachments": True}
                        ]
                    }
                ),
            ]
        )
        schedule = Schedule(con=con, protocol=MSGraphProtocol(timezone="UTC"))
        events = list(
            schedule.get_events(
                include_recurring=False, download_attachments="metadata"
            )
        )
        assert len(events) == 1
        assert events[0].attachments[0].name == "slides.pptx"
        assert events[0].attachments[0].content is None
        assert con.calls[1][0] == self.base_url + "me/events/e1/attachments"
        assert con.calls[1][1] == {"$select": "id,name,contentType,size,isInline"}

        # Existing Calendar.get_events behavior disables download_attachments when batch is set
        batched = list(
            schedule.get_events(
                include_recurring=False, batch=5, download_attachments="metadata"
            )
        )
        assert len(batched) == 1
        assert len(batched[0].attachments) == 0
        assert len(con.calls) == 3


class TestMergeAndStateInvariants:
    base_url = MSGraphProtocol().service_url

    def test_removed_cloud_attachment_not_resurrected_on_redownload(self):
        payload = {
            "value": [
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "id": "att-del",
                    "name": "remove_me.txt",
                    "contentType": "text/plain",
                    "size": 5,
                    "isInline": False,
                },
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "id": "att-keep",
                    "name": "keep_me.txt",
                    "contentType": "text/plain",
                    "size": 8,
                    "isInline": False,
                },
            ]
        }
        con = MockConnection([MockResponse(payload), MockResponse(payload)])
        msg = _make_message(con, download_attachments="metadata")
        assert [a.attachment_id for a in msg.attachments] == ["att-del", "att-keep"]

        msg.attachments.remove("remove_me.txt")
        assert [a.attachment_id for a in msg.attachments] == ["att-keep"]

        assert msg.attachments.download_attachments(metadata_only=True) is True
        assert [a.attachment_id for a in msg.attachments] == ["att-keep"]

    def test_merge_is_atomic_on_constructor_failure(self):
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "original.txt",
                                "size": 10,
                                "isInline": False,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "mutated.txt",
                                "size": 20,
                                "isInline": False,
                            },
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-2",
                                "name": "boom.txt",
                                "size": 30,
                                "isInline": False,
                            },
                        ]
                    }
                ),
            ]
        )
        msg = _make_message(con, download_attachments="metadata")
        assert msg.attachments[0].name == "original.txt"

        def failing_ctor(*args, **kwargs):
            raise RuntimeError("ctor failure")

        msg.attachments._attachment_constructor = failing_ctor
        with pytest.raises(RuntimeError, match="ctor failure"):
            msg.attachments.download_attachments(metadata_only=True)

        assert len(msg.attachments) == 1
        assert msg.attachments[0].name == "original.txt"
        assert msg.attachments[0].size == 10

    def test_download_attachments_preserves_caller_untrack_true(self):
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "a.txt",
                                "size": 1,
                                "isInline": False,
                            }
                        ]
                    }
                )
            ]
        )
        msg = _make_message(con, download_attachments=False)
        msg.attachments.untrack = True
        assert msg.attachments.download_attachments(metadata_only=True) is True
        assert msg.attachments.untrack is True

    def test_pagination_stops_when_next_link_points_to_initial_url(self):
        initial_url = self.base_url + "me/messages/msg-1/attachments"
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "p1.txt",
                                "size": 4,
                                "isInline": False,
                            }
                        ],
                        "@odata.nextLink": initial_url,
                    }
                )
            ]
        )
        msg = _make_message(con, download_attachments=False)
        assert msg.attachments.download_attachments(metadata_only=False) is True
        assert len(con.calls) == 1
        assert [a.attachment_id for a in msg.attachments] == ["att-1"]

    def test_explicit_null_content_id_clears_stale_value_while_omitted_preserves(self):
        con = MockConnection(
            [
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "img.png",
                                "contentId": "cid-1",
                                "contentBytes": "YWJj",
                                "size": 3,
                                "isInline": True,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "img.png",
                                "size": 3,
                                "isInline": True,
                            }
                        ]
                    }
                ),
                MockResponse(
                    {
                        "value": [
                            {
                                "@odata.type": "#microsoft.graph.fileAttachment",
                                "id": "att-1",
                                "name": "img.png",
                                "contentId": None,
                                "contentBytes": "YWJj",
                                "size": 3,
                                "isInline": False,
                            }
                        ]
                    }
                ),
            ]
        )
        msg = _make_message(con, download_attachments=True)
        assert msg.attachments[0].content_id == "cid-1"

        # Metadata-only omits contentId: existing content_id and content preserved.
        assert msg.attachments.download_attachments(metadata_only=True) is True
        assert msg.attachments[0].content_id == "cid-1"
        assert msg.attachments[0].content == "YWJj"

        # Full response explicitly sets contentId: None -> clears stale value.
        assert msg.attachments.download_attachments(metadata_only=False) is True
        assert msg.attachments[0].content_id is None
        assert msg.attachments[0].is_inline is False
