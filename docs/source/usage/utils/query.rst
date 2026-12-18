Query
=====

.. _query_builder:

Query Builder
-------------

A query can be created for every ``ApiComponent`` (such as ``MailBox``). The ``Query`` can be used to handle the filtering, sorting, selecting, expanding and search very easily.

For example:

.. code-block:: python

    from datetime import datetime, timezone

    builder = mailbox.new_query()
    query = builder.chain_or(
        builder.contains('subject', 'george best'),
        builder.startswith('subject', 'quotes'),
        group=True,
    )
    # Apply the date filter to both subject matches. MS Graph uses createdDateTime.
    since = datetime(2018, 3, 21, tzinfo=timezone.utc)
    query = query & builder.greater('created_date_time', since)

    print(query.as_params()['$filter'])
    # (contains(subject, 'george best') or startswith(subject, 'quotes')) and createdDateTime gt 2018-03-21T00:00:00+00:00

    filtered_messages = mailbox.get_messages(query=query)

If the subject contains an apostrophe, double it in the OData string literal.
For example, use ``builder.contains("subject", "who''s the best?")`` to match ``who's the best?``.

You can also specify specific data to be retrieved with "select":

.. code-block:: python

    # select only some properties for the retrieved messages:
    query = builder.select('subject', 'to_recipients', 'created_date_time')

    messages_with_selected_properties = mailbox.get_messages(query=query)

You can also search content. As said in the graph docs:

    You can currently search only message and person collections. A $search request returns up to 250 results. You cannot use $filter or $orderby in a search request.
    
    If you do a search on messages and specify only a value without specific message properties, the search is carried out on the default search properties of from, subject, and body.

    .. code-block:: python

        # searching is the easy part ;)
        query = builder.search('george best is da boss')
        messages = mailbox.get_messages(query=query)

