from unittest.mock import Mock

import pytest

from O365.calendar import Event
from O365.connection import MSGraphProtocol


NAME = 'com.example.schedule'
EVENT_URL = 'https://graph.microsoft.com/v1.0/users/staff/events/item-1'
URL = EVENT_URL + '/extensions'


@pytest.fixture
def event():
    data = {
        'id': 'item-1',
        'start': {'dateTime': '2025-01-02T10:00:00', 'timeZone': 'UTC'},
        'end': {'dateTime': '2025-01-02T11:00:00', 'timeZone': 'UTC'},
    }
    return Event(con=Mock(), protocol=MSGraphProtocol(timezone='UTC'),
                 main_resource='users/staff', **{Event._cloud_data_key: data})


@pytest.mark.parametrize('method,verb,path', [
    ('add_open_extension', 'post', URL),
    ('update_open_extension', 'patch', URL + '/' + NAME),
])
def test_write_open_extension(event, method, verb, path):
    properties = {'Project_Code': 'A', 'isBillable': False, 'hours': 0}
    expected = {'@odata.type': '#microsoft.graph.openTypeExtension',
                'extensionName': NAME, **properties}
    request = getattr(event.con, verb)
    request.return_value.json.return_value = {**expected, 'id': 'extension-id'}

    event.subject = 'Planning'
    result = getattr(event, method)(NAME, properties)

    request.assert_called_once_with(path, data=expected)
    assert result == {**expected, 'id': 'extension-id'}
    assert properties == {'Project_Code': 'A', 'isBillable': False, 'hours': 0}
    # The extension is saved separately from pending event edits.
    event.con.reset_mock()
    assert event.save()
    event.con.patch.assert_called_once_with(EVENT_URL, data={'subject': 'Planning'})


def test_get_open_extension(event):
    data = {'extensionName': NAME, 'Project_Code': 'A'}
    event.con.get.return_value.json.return_value = data
    assert event.get_open_extension(NAME) == data
    event.con.get.assert_called_once_with(URL + '/' + NAME)


def test_delete_open_extension(event):
    event.con.delete.return_value.status_code = 204
    assert event.delete_open_extension('a/b?#') is True
    event.con.delete.assert_called_once_with(URL + '/a%2Fb%3F%23')
    event.con.delete.return_value.json.assert_not_called()


@pytest.mark.parametrize('method,args,verb,expected', [
    ('add_open_extension', ({'hours': 2},), 'post', None),
    ('get_open_extension', (), 'get', None),
    ('update_open_extension', ({'hours': 3},), 'patch', None),
    ('delete_open_extension', (), 'delete', False),
])
def test_open_extension_failure(event, method, args, verb, expected):
    getattr(event.con, verb).return_value = None
    assert getattr(event, method)(NAME, *args) is expected

    event.con.reset_mock()
    event.object_id = None
    with pytest.raises(RuntimeError):
        getattr(event, method)(NAME, *args)
    assert not event.con.mock_calls


@pytest.mark.parametrize('name', ['', ' ', '.', '..', None])
def test_invalid_open_extension_name(event, name):
    with pytest.raises(ValueError):
        event.get_open_extension(name)
    assert not event.con.mock_calls


@pytest.mark.parametrize('key', ['id', 'extensionName', '@odata.type'])
def test_open_extension_reserved_properties(event, key):
    with pytest.raises(ValueError):
        event.add_open_extension(NAME, {key: 'other'})
    assert not event.con.mock_calls
