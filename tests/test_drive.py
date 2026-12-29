from io import BytesIO
from unittest.mock import MagicMock, Mock, call

import pytest

from O365.connection import MSGraphProtocol
from O365.drive import Drive, DriveItemVersion, File, Folder


@pytest.fixture
def drive():
    return Drive(con=MagicMock(), protocol=MSGraphProtocol())


def test_download_progress_follows_output_writes(drive):
    item = File(parent=drive, __cloud_data__={'size': 5})
    response = drive.con.get.return_value.__enter__.return_value
    response.headers = {}
    response.iter_content.return_value = [b'ab', b'', b'cd', b'e']
    output = BytesIO()
    events = []

    def progress(done, total):
        events.append((done, total, output.getvalue()))

    assert item.download(output=output, chunk_size=2, progress_callback=progress)
    assert events == [(2, 5, b'ab'), (4, 5, b'abcd'), (5, 5, b'abcde')]


@pytest.mark.parametrize('headers, total', [
    ({'Content-Length': '4'}, 4),
    ({}, None),
    ({'Content-Encoding': 'gzip', 'Content-Length': '24'}, None),
])
def test_converted_version_uses_download_size(drive, headers, total):
    item = File(parent=drive, __cloud_data__={'id': 'doc'})
    version = DriveItemVersion(parent=item, __cloud_data__={'id': '1.0', 'size': 100})
    response = drive.con.get.return_value.__enter__.return_value
    response.headers = headers
    response.iter_content.return_value = [b'%P', b'DF']
    progress = Mock()

    assert version.download(output=BytesIO(), convert_to_pdf=True, chunk_size=2,
                            progress_callback=progress)
    assert progress.call_args_list == [call(2, total), call(4, total)]


def test_download_to_disk_and_failed_request(drive, tmp_path):
    item = File(parent=drive, __cloud_data__={'name': 'notes.txt'})
    response = drive.con.get.return_value.__enter__.return_value
    response.content = b'notes'
    progress = Mock()
    assert item.download(to_path=tmp_path, progress_callback=progress)
    assert (tmp_path / 'notes.txt').read_bytes() == b'notes'
    progress.assert_called_once_with(5, 5)

    response.__bool__.return_value = False
    assert not item.download(to_path=tmp_path, progress_callback=progress)
    progress.assert_called_once_with(5, 5)


def test_simple_upload_reports_success_only(drive, tmp_path):
    folder = Folder(parent=drive)
    path = tmp_path / 'notes.txt'
    path.write_bytes(b'notes')
    progress = Mock()
    drive.con.put.return_value = None
    assert folder.upload_file(path, progress_callback=progress) is None
    progress.assert_not_called()

    drive.con.put.return_value = Mock()
    drive.con.put.return_value.json.return_value = {'id': 'new'}
    result = folder.upload_file(path, progress_callback=progress)
    assert result.object_id == 'new'
    progress.assert_called_once_with(5, 5)


@pytest.mark.parametrize('success', [True, False])
def test_upload_progress_counts_only_accepted_chunks(drive, success):
    folder = Folder(parent=drive)
    drive.con.post.return_value.json.return_value = {'uploadUrl': 'https://example.org/upload'}
    complete = Mock(status_code=201)
    complete.json.return_value = {'id': 'uploaded'}
    drive.con.naive_request.side_effect = [Mock(status_code=202), complete if success else None]
    progress = Mock()

    result = folder.upload_file(None, item_name='notes.txt', stream=BytesIO(b'notes'),
                                stream_size=5, chunk_size=3, upload_in_chunks=True,
                                progress_callback=progress)
    ranges = [request.kwargs['headers']['Content-Range']
              for request in drive.con.naive_request.call_args_list]
    assert ranges == ['bytes 0-2/5', 'bytes 3-4/5']
    if success:
        assert result.object_id == 'uploaded'
        assert progress.call_args_list == [call(3, 5), call(5, 5)]
    else:
        assert result is None
        progress.assert_called_once_with(3, 5)


def test_progress_on_empty_download_and_write_error(drive):
    item = File(parent=drive)
    response = drive.con.get.return_value.__enter__.return_value
    response.headers = {'Content-Length': '0'}
    response.iter_content.return_value = []
    progress = Mock()
    assert item.download(output=BytesIO(), chunk_size=2, progress_callback=progress)
    progress.assert_called_once_with(0, 0)

    progress.reset_mock()
    response.headers = {'Content-Length': '2'}
    response.iter_content.return_value = [b'ab']
    output = Mock()
    output.write.side_effect = OSError('write failed')
    assert not item.download(output=output, chunk_size=2, progress_callback=progress)
    progress.assert_not_called()


def test_progress_error_does_not_fail_an_accepted_upload(drive, caplog):
    folder = Folder(parent=drive)
    drive.con.put.return_value.json.return_value = {'id': 'uploaded'}
    progress = Mock(side_effect=RuntimeError('display failed'))
    result = folder.upload_file(None, item_name='notes.txt', stream=BytesIO(b'a'),
                                stream_size=1, progress_callback=progress)
    assert result.object_id == 'uploaded'
    assert 'display failed' in caplog.text
