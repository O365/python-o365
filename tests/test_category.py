from unittest import mock

import pytest

from O365.category import Categories, Category, CategoryColor
from O365.connection import MSGraphProtocol


@pytest.mark.parametrize("color", list(CategoryColor))
def test_get_by_value(color):
    assert CategoryColor.get(color.value) is color
    assert CategoryColor.get(color.value.capitalize()) is color
    assert CategoryColor.get(color.value.upper()) is color


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("red", CategoryColor.RED),
        ("RED", CategoryColor.RED),
        ("DarkGreen", CategoryColor.DARKGREEN),
    ],
)
def test_get_by_name(name, expected):
    assert CategoryColor.get(name) is expected


def test_get_invalid_color_raises():
    with pytest.raises(ValueError, match="not a valid color"):
        CategoryColor.get("preset99")


def test_update_color_with_preset_value():
    con = mock.Mock()
    con.patch.return_value = mock.Mock()
    category = Category(
        con=con,
        protocol=MSGraphProtocol(),
        **{"__cloud_data__": {"id": "cat-1", "displayName": "Work", "color": "preset0"}},
    )

    assert category.update_color("preset4")
    assert category.color is CategoryColor.GREEN
    con.patch.assert_called_once_with(mock.ANY, data={"color": "preset4"})


def test_create_category_with_preset_value():
    con = mock.Mock()
    response = mock.Mock()
    response.json.return_value = {
        "id": "cat-2",
        "displayName": "Work",
        "color": "preset4",
    }
    con.post.return_value = response
    categories = Categories(con=con, protocol=MSGraphProtocol())

    created = categories.create_category("Work", color="preset4")

    assert created is not None
    assert created.color is CategoryColor.GREEN
    con.post.assert_called_once_with(
        mock.ANY, data={"displayName": "Work", "color": "preset4"}
    )
