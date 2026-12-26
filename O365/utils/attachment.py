import base64
import logging
from io import BytesIO
from pathlib import Path

from .utils import ApiComponent, NEXT_LINK_KEYWORD

log = logging.getLogger(__name__)

UPLOAD_SIZE_LIMIT_SIMPLE = 1024 * 1024 * 3  # 3 MB
DEFAULT_UPLOAD_CHUNK_SIZE = 1024 * 1024 * 3
DOWNLOAD_ATTACHMENTS_METADATA = 'metadata'


def parse_download_attachments_mode(download_attachments):
    """Validate and normalize the ``download_attachments`` option.

    :param download_attachments: ``False``/``None`` to skip downloading,
     ``True`` to download full attachments with content, or ``'metadata'`` to
     fetch attachment metadata only.
    :return: ``None`` to skip, ``False`` for full download
     (``metadata_only=False``), or ``True`` for metadata-only download
     (``metadata_only=True``).
    :rtype: bool or None
    :raises ValueError: if ``download_attachments`` is not a bool, None, or
     ``'metadata'``.
    """
    if download_attachments is None or download_attachments is False:
        return None
    if download_attachments is True:
        return False
    if download_attachments == DOWNLOAD_ATTACHMENTS_METADATA:
        return True
    raise ValueError(
        "Invalid 'download_attachments' value {!r}. "
        "Expected False, True, or {!r}.".format(
            download_attachments, DOWNLOAD_ATTACHMENTS_METADATA
        )
    )


class AttachableMixin:
    def __init__(self, attachment_name_property=None, attachment_type=None):
        """ Defines the functionality for an object to be attachable.
        Any object that inherits from this class will be attachable
        (if the underlying api allows that)

        """
        self.__attachment_name = None
        self.__attachment_name_property = attachment_name_property
        self.__attachment_type = self._gk(attachment_type)

    @property
    def attachment_name(self):
        """ Name of the attachment

        :getter: get attachment name
        :setter: set new name for the attachment
        :type: str
        """
        if self.__attachment_name is not None:
            return self.__attachment_name
        if self.__attachment_name_property:
            return getattr(self, self.__attachment_name_property, '')
        else:
            # property order resolution:
            # 1) try property 'subject'
            # 2) try property 'name'
            try:
                attachment_name = getattr(self, 'subject')
            except AttributeError:
                attachment_name = getattr(self, 'name', '')
            return attachment_name

    @attachment_name.setter
    def attachment_name(self, value):
        self.__attachment_name = value

    @property
    def attachment_type(self):
        """ Type of attachment

        :rtype: str
        """
        return self.__attachment_type

    def to_api_data(self):
        """ Returns a dict to communicate with the server

        :rtype: dict
        """
        raise NotImplementedError()


class UploadSessionRequest(ApiComponent):

    def __init__(self, parent, attachment):
        super().__init__(protocol=parent.protocol,
                         main_resource=parent.main_resource)
        self._attachment = attachment

    def to_api_data(self):
        attachment_item = {
            self._cc('attachmentType'): self._attachment.attachment_type,
            self._cc('name'): self._attachment.name,
            self._cc('size'): self._attachment.size
        }
        if self._attachment.is_inline:
            attachment_item[self._cc('isInline')] = self._attachment.is_inline
        data = {self._cc('AttachmentItem'): attachment_item}
        return data


class BaseAttachment(ApiComponent):
    """ BaseAttachment class is the base object for dealing with attachments """

    _endpoints = {'attach': '/messages/{id}/attachments'}

    def __init__(self, attachment=None, *, parent=None, **kwargs):
        """ Creates a new attachment, optionally from existing cloud data

        :param attachment: attachment data (dict = cloud data,
         other = user data)
        :type attachment: dict or str or Path or list[str] or AttachableMixin
        :param BaseAttachments parent: the parent Attachments
        :param Protocol protocol: protocol to use if no parent specified
         (kwargs)
        :param str main_resource: use this resource instead of parent resource
         (kwargs)
        """
        kwargs.setdefault('protocol', getattr(parent, 'protocol', None))
        kwargs.setdefault('main_resource',
                          getattr(parent, 'main_resource', None))

        super().__init__(**kwargs)
        self._parent = parent
        #: The attachment's file name. |br| **Type:** str
        self.name = None
        #: The attachment's type. Default 'file' |br| **Type:** str
        self.attachment_type = 'file'
        #: The attachment's id. Default 'file' |br| **Type:** str
        self.attachment_id = None
        #: The attachment's content id Default 'file'. |br| **Type:** str
        self.content_id = None
        #: The attachment's MIME content type. |br| **Type:** str
        self.content_type = None
        #: true if the attachment is an inline attachment; otherwise, false. |br| **Type:** bool
        self.is_inline = False
        #: Path to the attachment if on disk |br| **Type:** Path
        self.attachment = None
        #: Content of the attachment |br| **Type:** any
        self.content = None
        #: Indicates if the attachment is stored on disk. |br| **Type:** bool
        self.on_disk = False
        #: Indicates if the attachment is stored on cloud. |br| **Type:** bool
        self.on_cloud = kwargs.get('on_cloud', False)
        self.size = None

        if attachment:
            if isinstance(attachment, dict):
                if self._cloud_data_key in attachment:
                    # data from the cloud
                    attachment = attachment.get(self._cloud_data_key)
                    self._update_from_cloud_data(attachment)
                    self.on_disk = False
                else:
                    file_path = attachment.get('path', attachment.get('name'))
                    if file_path is None:
                        raise ValueError('Must provide a valid "path" or '
                                         '"name" for the attachment')
                    self.content = attachment.get('content')
                    self.content_type = attachment.get('content_type')
                    self.on_disk = attachment.get('on_disk')
                    self.attachment_id = attachment.get('attachment_id')
                    self.attachment = Path(file_path) if self.on_disk else None
                    self.name = (self.attachment.name if self.on_disk
                                 else attachment.get('name'))
                    self.size = self.attachment.stat().st_size if self.attachment else None

            elif isinstance(attachment, str):
                self.attachment = Path(attachment)
                self.name = self.attachment.name
            elif isinstance(attachment, Path):
                self.attachment = attachment
                self.name = self.attachment.name
            elif isinstance(attachment, (tuple, list)):
                # files with custom names or Inmemory objects
                file_obj, custom_name = attachment
                if isinstance(file_obj, BytesIO):
                    # in memory objects
                    self.size = file_obj.getbuffer().nbytes
                    self.content = base64.b64encode(file_obj.getvalue()).decode('utf-8')
                else:
                    self.attachment = Path(file_obj)
                self.name = custom_name

            elif isinstance(attachment, AttachableMixin):
                # Object that can be attached (Message for example)
                self.attachment_type = 'item'
                self.attachment = attachment
                self.name = attachment.attachment_name
                self.content = attachment.to_api_data()
                self.content['@odata.type'] = attachment.attachment_type

            if self.content is None and self.attachment and self.attachment.exists():
                with self.attachment.open('rb') as file:
                    self.content = base64.b64encode(file.read()).decode('utf-8')
                self.on_disk = True
                self.size = self.attachment.stat().st_size

    def __len__(self):
        """ Returns the size of this attachment """
        return self.size

    def __eq__(self, other):
        return self.attachment_id == other.attachment_id

    def to_api_data(self):
        """ Returns a dict to communicate with the server

        :rtype: dict
        """
        data = {'@odata.type': self._gk(
            '{}_attachment_type'.format(self.attachment_type)),
            self._cc('name'): self.name}

        if self.is_inline:
            data[self._cc('isInline')] = self.is_inline
        if self.attachment_type == 'file':
            data[self._cc('contentBytes')] = self.content
            if self.content_id is not None:
                data[self._cc('contentId')] = self.content_id
        else:
            data[self._cc('item')] = self.content

        return data

    def _update_from_cloud_data(self, data):
        """Update attributes from a cloud API attachment dictionary without
        clearing already-loaded fields that are absent from partial responses.
        """
        cc = self._cc
        if cc('id') in data:
            self.attachment_id = data.get(cc('id'))
        if cc('contentId') in data:
            self.content_id = data.get(cc('contentId'))
        if cc('isInline') in data:
            self.is_inline = bool(data.get(cc('isInline')))
        if cc('name') in data:
            self.name = data.get(cc('name'))
        if cc('contentType') in data:
            self.content_type = data.get(cc('contentType'))
        content_bytes = data.get(cc('contentBytes'))
        if content_bytes is not None:
            self.content = content_bytes
        if '@odata.type' in data:
            odata_type = data.get('@odata.type') or ''
            self.attachment_type = 'item' if 'item' in odata_type.lower() else 'file'
        if cc('size') in data:
            self.size = data.get(cc('size'))

    def download_content(self, force=False):
        """Download this file attachment's content from the cloud on demand.

        Useful when attachments were initially retrieved with
        ``download_attachments(metadata_only=True)`` or
        ``download_attachments='metadata'``. Only file attachments return
        ``contentBytes``; item and reference attachments return ``False`` (use
        ``MessageAttachments.get_mime_content`` or ``get_eml_as_object`` for
        item attachments).

        :param bool force: if True, re-download content even if it is already
         loaded in memory
        :return: True if content is loaded/downloaded, False otherwise
        :rtype: bool
        """
        if (
            not isinstance(self._parent, BaseAttachments)
            or getattr(self._parent, '_parent', None) is None
        ):
            raise RuntimeError(
                'Cannot download content for an attachment without a parent collection'
            )
        if not self.on_cloud:
            raise RuntimeError(
                'Cannot download content for an unsaved attachment'
            )
        if not self.attachment_id:
            raise RuntimeError(
                'Cannot download content for an attachment without an attachment_id'
            )
        parent_obj = self._parent._parent
        if not parent_obj.object_id:
            raise RuntimeError(
                'Attempted to download attachment content of an unsaved {}'.format(
                    parent_obj.__class__.__name__
                )
            )

        if self.content is not None and not force:
            return True

        url = self._parent.build_url(
            self._parent._endpoints.get('attachment').format(
                id=parent_obj.object_id,
                ida=self.attachment_id,
            )
        )
        response = parent_obj.con.get(url)
        if not response:
            return False

        data = response.json()
        if not isinstance(data, dict):
            return False

        content_bytes = data.get(self._cc('contentBytes'))
        self._update_from_cloud_data(data)
        if content_bytes is None:
            log.debug(
                'Attachment %s response did not contain contentBytes',
                self.attachment_id,
            )
            return False
        return True

    def save(self, location=None, custom_name=None):
        """  Save the attachment locally to disk

        :param str location: path string to where the file is to be saved.
        :param str custom_name: a custom name to be saved as
        :return: Success / Failure
        :rtype: bool
        """
        if self.content is None or not isinstance(self.content, (str, bytes)):
            return False

        location = Path(location or '')
        if not location.exists():
            log.debug('the location provided does not exist')
            return False

        name = custom_name or self.name
        name = name.replace('/', '-').replace('\\', '')
        try:
            path = location / name
            with path.open('wb') as file:
                file.write(base64.b64decode(self.content))
            self.attachment = path
            self.on_disk = True
            self.size = self.attachment.stat().st_size

            log.debug('file saved locally.')
        except Exception as e:
            log.error('file failed to be saved: %s', str(e))
            return False
        return True

    def attach(self, api_object, on_cloud=False):
        """ Attach this attachment to an existing api_object. This
        BaseAttachment object must be an orphan BaseAttachment created for the
        sole purpose of attach it to something and therefore run this method.

        :param api_object: object to attach to
        :param on_cloud: if the attachment is on cloud or not
        :return: Success / Failure
        :rtype: bool
        """

        if self.on_cloud:
            # item is already saved on the cloud.
            return True

        # api_object must exist and if implements attachments
        # then we can attach to it.
        if api_object and getattr(api_object, 'attachments', None):
            if on_cloud:
                if not api_object.object_id:
                    raise RuntimeError(
                        'A valid object id is needed in order to attach a file')
                # api_object builds its own url using its
                # resource and main configuration
                url = api_object.build_url(self._endpoints.get('attach').format(
                    id=api_object.object_id))

                response = api_object.con.post(url, data=self.to_api_data())

                return bool(response)
            else:
                if self.attachment_type == 'file':
                    api_object.attachments.add([{
                        'attachment_id': self.attachment_id,
                        # TODO: copy attachment id? or set to None?
                        'path': str(
                            self.attachment) if self.attachment else None,
                        'name': self.name,
                        'content': self.content,
                        'on_disk': self.on_disk
                    }])
                else:
                    raise RuntimeError('Only file attachments can be attached')

    def __str__(self):
        return self.__repr__()

    def __repr__(self):
        return 'Attachment: {}'.format(self.name)


class BaseAttachments(ApiComponent):
    """ A Collection of BaseAttachments """

    _endpoints = {
        'attachments': '/messages/{id}/attachments',
        'attachment': '/messages/{id}/attachments/{ida}'
    }
    _attachment_constructor = BaseAttachment  #: :meta private:
    _METADATA_SELECT_FIELDS = ('id', 'name', 'contentType', 'size', 'isInline')

    def __init__(self, parent, attachments=None):
        """ Attachments must be a list of path strings or dictionary elements

        :param Account parent: parent object
        :param attachments: list of attachments
        :type attachments: list[str] or list[Path] or str or Path or dict
        """
        super().__init__(protocol=parent.protocol,
                         main_resource=parent.main_resource)
        self._parent = parent
        self.__attachments = []
        # holds on_cloud attachments removed from the parent object
        self.__removed_attachments = []
        self.untrack = True
        if attachments:
            self.add(attachments)
        self.untrack = False

    def __iter__(self):
        return iter(self.__attachments)

    def __getitem__(self, key):
        return self.__attachments[key]

    def __contains__(self, item):
        return item in {attachment.name for attachment in self.__attachments}

    def __len__(self):
        return len(self.__attachments)

    def __str__(self):
        attachments = len(self.__attachments)
        parent_has_attachments = getattr(self._parent, 'has_attachments', False)
        if parent_has_attachments and attachments == 0:
            return 'Number of Attachments: unknown'
        else:
            return 'Number of Attachments: {}'.format(attachments)

    def __repr__(self):
        return self.__str__()

    def __bool__(self):
        return bool(len(self.__attachments))

    def to_api_data(self):
        """ Returns a dict to communicate with the server

        :rtype: dict
        """
        return [attachment.to_api_data() for attachment in self.__attachments if
                attachment.on_cloud is False]

    def clear(self):
        """ Clear the attachments """
        for attachment in self.__attachments:
            if attachment.on_cloud:
                self.__removed_attachments.append(attachment)
        self.__attachments = []
        self._update_parent_attachments()
        self._track_changes()

    def _track_changes(self):
        """ Update the track_changes on the parent to reflect
        a needed update on this field """
        if getattr(self._parent, '_track_changes',
                   None) is not None and self.untrack is False:
            # noinspection PyProtectedMember
            self._parent._track_changes.add('attachments')

    def _update_parent_attachments(self):
        """ Tries to update the parent property 'has_attachments' """
        try:
            self._parent.has_attachments = bool(len(self.__attachments))
        except AttributeError:
            pass

    def add(self, attachments):
        """ Add more attachments

        :param attachments: list of attachments
        :type attachments: list[str] or list[Path] or str or Path or dict
        """
        if attachments:
            if isinstance(attachments, (str, Path)):
                attachments = [attachments]
            if isinstance(attachments, (list, tuple, set)):
                # User provided attachments
                attachments_temp = [
                    self._attachment_constructor(attachment, parent=self)
                    for attachment in attachments]
            elif isinstance(attachments,
                            dict) and self._cloud_data_key in attachments:
                # Cloud downloaded attachments. We pass on_cloud=True
                # to track if this attachment is saved on the server
                attachments_temp = [self._attachment_constructor(
                    {self._cloud_data_key: attachment}, parent=self,
                    on_cloud=True)
                    for attachment in
                    attachments.get(self._cloud_data_key, [])]
            else:
                raise ValueError('Attachments must be a str or Path or a '
                                 'list, tuple or set of the former')

            self.__attachments.extend(attachments_temp)
            self._update_parent_attachments()
            self._track_changes()

    def remove(self, attachments):
        """ Remove the specified attachments

        :param attachments: list of attachments
        :type attachments: list[str] or list[Path] or str or Path or dict
        """
        if isinstance(attachments, (list, tuple)):
            attachments = ({attachment.name
                            if isinstance(attachment, BaseAttachment)
                            else attachment for attachment in attachments})
        elif isinstance(attachments, str):
            attachments = {attachments}
        elif isinstance(attachments, BaseAttachment):
            attachments = {attachments.name}
        else:
            raise ValueError('Incorrect parameter type for attachments')

        new_attachments = []
        for attachment in self.__attachments:
            if attachment.name not in attachments:
                new_attachments.append(attachment)
            else:
                if attachment.on_cloud:
                    # add to removed_attachments so later we can delete them
                    self.__removed_attachments.append(
                        attachment)
        self.__attachments = new_attachments
        self._update_parent_attachments()
        self._track_changes()

    def _merge_cloud_attachments(self, attachments):
        """Merge cloud attachment dicts into this collection without
        duplicating existing cloud attachments (or duplicate IDs within the
        same response) and without resurrecting cloud attachments queued in
        ``__removed_attachments`` for deletion. Existing cloud attachments are
        updated only after all new entries have been constructed.
        """
        existing_by_id = {
            att.attachment_id: att
            for att in self.__attachments
            if att.on_cloud and att.attachment_id is not None
        }
        removed_ids = {
            att.attachment_id
            for att in self.__removed_attachments
            if att.on_cloud and att.attachment_id is not None
        }
        pending_updates = []
        new_attachments = []
        new_by_id = {}
        id_key = self._cc('id')
        for cloud_att in attachments:
            att_id = cloud_att.get(id_key)
            if att_id is not None and att_id in removed_ids:
                continue
            if att_id is not None and att_id in existing_by_id:
                pending_updates.append((existing_by_id[att_id], cloud_att))
            elif att_id is not None and att_id in new_by_id:
                pending_updates.append((new_by_id[att_id], cloud_att))
            else:
                att = self._attachment_constructor(
                    {self._cloud_data_key: cloud_att},
                    parent=self,
                    on_cloud=True,
                )
                new_attachments.append(att)
                if att.attachment_id is not None:
                    new_by_id[att.attachment_id] = att
        for target_att, cloud_att in pending_updates:
            target_att._update_from_cloud_data(cloud_att)
        if new_attachments:
            self.__attachments.extend(new_attachments)
            self._update_parent_attachments()
            self._track_changes()

    def download_attachments(self, metadata_only=False):
        """ Downloads this message attachments into memory.
        Need a call to 'attachment.save' to save them on disk.

        Existing cloud attachments matching by ``attachment_id`` are updated in
        place without duplicating or pruning previously loaded entries, and
        cloud attachments already removed locally are not resurrected.

        :param bool metadata_only: if True, retrieve only base attachment
         metadata (id, name, contentType, size, isInline) without downloading
         contentBytes; for newly loaded attachments, ``content`` and
         ``content_id`` remain ``None`` until ``attachment.download_content()``
         or a full ``download_attachments()`` is called (existing loaded content
         is preserved).
        :return: Success / Failure
        :rtype: bool
        """
        if not self._parent.has_attachments:
            log.debug(
                'Parent {} has no attachments, skipping out early.'.format(
                    self._parent.__class__.__name__))
            return False

        if not self._parent.object_id:
            raise RuntimeError(
                'Attempted to download attachments of an unsaved {}'.format(
                    self._parent.__class__.__name__))

        url = self.build_url(self._endpoints.get('attachments').format(
            id=self._parent.object_id))

        if metadata_only:
            select_fields = ','.join(
                self._cc(field) for field in self._METADATA_SELECT_FIELDS
            )
            response = self._parent.con.get(url, params={'$select': select_fields})
        else:
            response = self._parent.con.get(url)
        if not response:
            return False

        data = response.json()
        attachments = list(data.get('value', []))
        next_link = data.get(NEXT_LINK_KEYWORD)
        seen_links = {url}
        while next_link and next_link not in seen_links:
            seen_links.add(next_link)
            next_response = self._parent.con.get(next_link)
            if not next_response:
                return False
            next_data = next_response.json()
            attachments.extend(next_data.get('value', []))
            next_link = next_data.get(NEXT_LINK_KEYWORD)

        # Everything received from cloud must be passed as self._cloud_data_key
        previous_untrack = self.untrack
        self.untrack = True
        try:
            self._merge_cloud_attachments(attachments)
        finally:
            self.untrack = previous_untrack

        # TODO: when it's a item attachment the attachment itself
        #  is not downloaded. We must download it...
        return True

    def _update_attachments_to_cloud(self, chunk_size=None):
        """ Push new, unsaved attachments to the cloud and remove removed
        attachments. This method should not be called for non draft messages.
        """
        # ! potentially several api requests can be made by this method.
        chunk_size = chunk_size if chunk_size is not None else DEFAULT_UPLOAD_CHUNK_SIZE

        for attachment in self.__attachments:
            if attachment.on_cloud is False:
                file_size = attachment.size
                if file_size <= UPLOAD_SIZE_LIMIT_SIMPLE:
                    url = self.build_url(self._endpoints.get('attachments').format(
                        id=self._parent.object_id))
                    # upload attachment:
                    response = self._parent.con.post(url, data=attachment.to_api_data())
                    if not response:
                        return False

                    data = response.json()

                    # update attachment data
                    attachment.attachment_id = data.get('id')
                    attachment.content = data.get(self._cc('contentBytes'), None)
                else:
                    # Upload with session
                    url = self.build_url(
                        self._endpoints.get('create_upload_session').format(
                            id=self._parent.object_id))

                    request = UploadSessionRequest(parent=self, attachment=attachment)
                    file_data = request.to_api_data()
                    response = self._parent.con.post(url, data=file_data)
                    if not response:
                        return False

                    data = response.json()

                    upload_url = data.get(self._cc('uploadUrl'), None)
                    log.info('Resumable upload on url: {}'.format(upload_url))
                    expiration_date = data.get(self._cc('expirationDateTime'), None)
                    if expiration_date:
                        log.info('Expiration Date for this upload url is: {}'.format(
                            expiration_date))
                    if upload_url is None:
                        log.error('Create upload session response without '
                                  'upload_url for file {}'.format(attachment.name))
                        return False

                    def write_stream(read_byte_chunk):
                        current_bytes = 0
                        while True:
                            data = read_byte_chunk()
                            if not data:
                                break
                            transfer_bytes = len(data)
                            headers = {
                                'Content-type': 'application/octet-stream',
                                'Content-Length': str(len(data)),
                                'Content-Range': 'bytes {}-{}/{}'
                                                 ''.format(current_bytes,
                                                           current_bytes +
                                                           transfer_bytes - 1,
                                                           file_size)
                            }
                            current_bytes += transfer_bytes

                            # this request mut NOT send the authorization header.
                            # so we use a naive simple request.
                            response = self._parent.con.naive_request(upload_url, 'PUT',
                                                              data=data,
                                                              headers=headers)
                            if not response:
                                return False

                            if response.status_code == 201:
                                # file is completed
                                break
                            else:  # Usually 200
                                data = response.json()
                                log.debug('Successfully put {} bytes'.format(
                                    data.get("nextExpectedRanges")))
                        return True

                    if attachment.attachment:
                        with attachment.attachment.open(mode='rb') as file:
                            read_from_file = lambda : file.read(chunk_size)
                            upload_completed = write_stream(read_byte_chunk=read_from_file)
                    else:
                        buffer = BytesIO(base64.b64decode(attachment.content))
                        read_byte_chunk = lambda : buffer.read(chunk_size)
                        upload_completed = write_stream(read_byte_chunk=read_byte_chunk)

                    if not upload_completed:
                        return False

                attachment.on_cloud = True

        for attachment in self.__removed_attachments:
            if attachment.on_cloud and attachment.attachment_id is not None:
                # delete attachment
                url = self.build_url(self._endpoints.get('attachment').format(
                    id=self._parent.object_id, ida=attachment.attachment_id))

                response = self._parent.con.delete(url)
                if not response:
                    return False

        self.__removed_attachments = []  # reset the removed attachments

        log.debug('Successfully updated attachments on {}'.format(
            self._parent.object_id))

        return True

