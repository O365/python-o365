from unittest import mock

import pytest

from O365.connection import MSGraphProtocol
from O365.tasks import ChecklistItem, Folder, Task, ToDo
from O365.utils import ImportanceLevel


@pytest.fixture
def task():
    return Task(
        con=mock.Mock(),
        protocol=MSGraphProtocol(timezone="UTC"),
        folder_id="folder",
        __cloud_data__={"id": "task", "title": "Original", "importance": "high"},
    )


@pytest.mark.parametrize("importance", ["low", "normal", "high"])
@pytest.mark.parametrize("as_enum", [False, True])
def test_save_task_importance(task, importance, as_enum):
    task.importance = ImportanceLevel.from_value(importance) if as_enum else importance

    assert task.save() is True
    task.con.patch.assert_called_once_with(
        task.protocol.service_url + "me/todo/lists/folder/tasks/task",
        data={"importance": importance},
    )
    assert task.importance == importance
    assert task.is_starred is (importance == "high")
    assert task.save() is True
    task.con.patch.assert_called_once()


@pytest.mark.parametrize("importance", ["low", "normal", "high"])
@pytest.mark.parametrize("as_enum", [False, True])
def test_create_task_importance(task, importance, as_enum):
    task.task_id = None
    task.con.post.return_value.json.return_value = {"id": "new-task"}
    task.importance = ImportanceLevel.from_value(importance) if as_enum else importance
    task.subject = "New task"

    assert task.save() is True
    task.con.post.assert_called_once_with(
        task.protocol.service_url + "me/todo/lists/folder/tasks",
        data={
            "title": "New task",
            "status": "notStarted",
            "importance": importance,
            "body": None,
            "dueDateTime": None,
            "reminderDateTime": None,
        },
    )


@pytest.mark.parametrize("value", [None, "", "urgent", 1, [], {}])
def test_invalid_task_importance(task, value):
    with pytest.raises(ValueError, match="'importance' must be"):
        task.importance = value

    assert task.importance == "high"
    assert task.save() is True
    task.con.patch.assert_not_called()


def test_task_importance_uses_shared_enum_conversion(task):
    task.importance = "High"

    assert task.save() is True
    task.con.patch.assert_called_once_with(
        task.protocol.service_url + "me/todo/lists/folder/tasks/task",
        data={"importance": "high"},
    )
    assert task.importance == "high"


def test_save_task_importance_with_other_edits(task):
    task.importance = "low"
    task.subject = "Renamed"
    task.body = "Updated notes"
    task.mark_completed()

    assert task.save() is True
    task.con.patch.assert_called_once_with(
        task.protocol.service_url + "me/todo/lists/folder/tasks/task",
        data={
            "importance": "low",
            "title": "Renamed",
            "body": {"contentType": "html", "content": "Updated notes"},
            "status": "completed",
        },
    )


@pytest.mark.parametrize("importance", ["low", "normal", "high", None])
def test_unrelated_task_edit_does_not_send_importance(task, importance):
    task = Task(
        con=task.con,
        protocol=task.protocol,
        folder_id="folder",
        __cloud_data__={
            "id": "task",
            **({"importance": importance} if importance is not None else {}),
        },
    )
    task.subject = "Renamed"

    assert task.save() is True
    task.con.patch.assert_called_once_with(
        task.protocol.service_url + "me/todo/lists/folder/tasks/task",
        data={"title": "Renamed"},
    )
    assert task.importance == importance


def test_create_task_without_importance():
    task = Task(
        con=mock.Mock(),
        protocol=MSGraphProtocol(timezone="UTC"),
        folder_id="folder",
        subject="New task",
    )
    task.con.post.return_value.json.return_value = {"id": "new-task"}

    assert task.save() is True
    assert "importance" not in task.con.post.call_args.kwargs["data"]


@pytest.fixture
def checklist_item(task):
    task.con.patch.return_value.json.return_value = {}
    return ChecklistItem(
        parent=task,
        __cloud_data__={"id": "item", "displayName": "Original", "isChecked": True},
    )


@pytest.mark.parametrize("checked", [False, True])
def test_rename_checklist_item_preserves_completion(task, checked):
    task.con.patch.return_value.json.return_value = {}
    item = ChecklistItem(
        parent=task,
        __cloud_data__={"id": "item", "displayName": "Original", "isChecked": checked},
    )
    item.displayname = "Renamed"

    assert item.save() is True
    task.con.patch.assert_called_once_with(
        task.protocol.service_url + "me/todo/lists/folder/tasks/task/checklistItems/item",
        data={"displayName": "Renamed"},
    )
    assert item.displayname == "Renamed"
    assert item.is_checked is checked
    assert item.save() is True
    task.con.patch.assert_called_once()


@pytest.mark.parametrize("checked", [False, True])
def test_rename_checklist_item_with_completion_change(checklist_item, checked):
    checklist_item.displayname = "Renamed"
    if checked:
        checklist_item.mark_checked()
    else:
        checklist_item.mark_unchecked()

    assert checklist_item.save() is True
    checklist_item.con.patch.assert_called_once_with(
        checklist_item.protocol.service_url
        + "me/todo/lists/folder/tasks/task/checklistItems/item",
        data={"displayName": "Renamed", "isChecked": checked},
    )
    assert checklist_item.is_checked is checked


@pytest.mark.parametrize("value", [None, 1, [], {}])
def test_invalid_checklist_displayname(checklist_item, value):
    with pytest.raises(ValueError, match="'displayname' must be a string"):
        checklist_item.displayname = value

    assert checklist_item.displayname == "Original"
    assert checklist_item.save() is True
    checklist_item.con.patch.assert_not_called()


def test_failed_task_save_retains_importance_change(task):
    task.con.patch.return_value = False
    task.importance = "low"

    assert task.save() is False
    task.con.patch.return_value = mock.Mock()
    assert task.save() is True
    assert task.con.patch.call_args_list == [
        mock.call(
            task.protocol.service_url + "me/todo/lists/folder/tasks/task",
            data={"importance": "low"},
        )
    ] * 2


def _folder_page(start, count, next_link=None):
    page = {
        "value": [
            {"id": f"folder-{i}", "displayName": f"List {i}"}
            for i in range(start, start + count)
        ]
    }
    if next_link:
        page["@odata.nextLink"] = next_link
    response = mock.Mock()
    response.json.return_value = page
    return response


@pytest.fixture
def todo():
    return ToDo(
        con=mock.Mock(), protocol=MSGraphProtocol(timezone="UTC")
    )


def test_list_folders_delta_paginate_returns_all_pages(todo):
    todo.con.get.side_effect = [
        _folder_page(0, 47, "https://graph.example/next-1"),
        _folder_page(47, 7, "https://graph.example/next-2"),
        _folder_page(54, 0),
    ]

    folders = list(todo.list_folders_delta(paginate=True))

    assert [folder.folder_id for folder in folders] == [
        f"folder-{i}" for i in range(54)
    ]
    assert todo.con.get.call_args_list == [
        mock.call(
            todo.protocol.service_url + "me/todo/lists/delta", params=None
        ),
        mock.call("https://graph.example/next-1"),
        mock.call("https://graph.example/next-2"),
    ]


def test_list_folders_delta_without_paginate_returns_first_page(todo):
    todo.con.get.return_value = _folder_page(
        0, 47, "https://graph.example/next-1"
    )

    folders = todo.list_folders_delta()

    assert len(folders) == 47
    todo.con.get.assert_called_once_with(
        todo.protocol.service_url + "me/todo/lists/delta", params=None
    )


def test_list_folders_batch_paginates_up_to_limit(todo):
    todo.con.get.side_effect = [
        _folder_page(0, 2, "https://graph.example/next-1"),
        _folder_page(2, 2, "https://graph.example/next-2"),
        _folder_page(4, 2),
    ]

    folders = list(todo.list_folders(limit=5, batch=2))

    assert [folder.folder_id for folder in folders] == [
        f"folder-{i}" for i in range(5)
    ]
    todo.con.get.assert_any_call(
        todo.protocol.service_url + "me/todo/lists", params={"$top": 2}
    )



def _task_page(start, count, next_link=None):
    page = {
        "value": [
            {"id": f"task-{i}", "title": f"Task {i}"}
            for i in range(start, start + count)
        ]
    }
    if next_link:
        page["@odata.nextLink"] = next_link
    response = mock.Mock()
    response.json.return_value = page
    return response


@pytest.fixture
def folder():
    return Folder(
        con=mock.Mock(),
        protocol=MSGraphProtocol(timezone="UTC"),
        __cloud_data__={"id": "folder", "displayName": "Tasks"},
    )


def test_get_tasks_batch_returns_all_pages(folder):
    folder.con.get.side_effect = [
        _task_page(0, 2, "https://graph.example/next-1"),
        _task_page(2, 2, "https://graph.example/next-2"),
        _task_page(4, 1),
    ]

    tasks = list(folder.get_tasks(batch=2))

    assert [task.task_id for task in tasks] == [
        f"task-{i}" for i in range(5)
    ]
    assert all(task.folder_id == "folder" for task in tasks)
    folder.con.get.assert_any_call(
        folder.protocol.service_url + "me/todo/lists/folder/tasks",
        params={"$top": 2},
    )


def test_get_tasks_without_batch_returns_first_page(folder):
    folder.con.get.return_value = _task_page(
        0, 2, "https://graph.example/next-1"
    )

    tasks = list(folder.get_tasks())

    assert [task.task_id for task in tasks] == ["task-0", "task-1"]
    folder.con.get.assert_called_once()


def _checklist_page(start, count, next_link=None):
    page = {
        "value": [
            {"id": f"item-{i}", "displayName": f"Item {i}"}
            for i in range(start, start + count)
        ]
    }
    if next_link:
        page["@odata.nextLink"] = next_link
    response = mock.Mock()
    response.json.return_value = page
    return response


def test_get_checklist_items_batch_returns_all_pages(task):
    task.con.get.side_effect = [
        _checklist_page(0, 2, "https://graph.example/next-1"),
        _checklist_page(2, 1),
    ]

    items = list(task.get_checklist_items(batch=2))

    assert [item.item_id for item in items] == [
        f"item-{i}" for i in range(3)
    ]
    assert all(item.task_id == "task" for item in items)
    task.con.get.assert_any_call(
        task.protocol.service_url
        + "me/todo/lists/folder/tasks/task/checklistItems",
        params={"$top": 2},
    )



def test_get_tasks_failed_response_returns_empty(folder):
    folder.con.get.return_value = False

    assert list(folder.get_tasks(batch=2)) == []


def test_get_checklist_items_failed_response_returns_empty(task):
    task.con.get.return_value = False

    assert list(task.get_checklist_items(batch=2)) == []


def test_get_tasks_batch_without_next_link_single_page(folder):
    folder.con.get.return_value = _task_page(0, 2)

    tasks = list(folder.get_tasks(batch=2))

    assert [task.task_id for task in tasks] == ["task-0", "task-1"]
    folder.con.get.assert_called_once()


def test_get_tasks_empty_final_page(folder):
    folder.con.get.side_effect = [
        _task_page(0, 2, "https://graph.example/next-1"),
        _task_page(2, 0),
    ]

    tasks = list(folder.get_tasks(batch=2))

    assert [task.task_id for task in tasks] == ["task-0", "task-1"]


def test_get_checklist_items_empty_final_page(task):
    task.con.get.side_effect = [
        _checklist_page(0, 2, "https://graph.example/next-1"),
        _checklist_page(2, 0),
    ]

    items = list(task.get_checklist_items(batch=2))

    assert [item.item_id for item in items] == ["item-0", "item-1"]
