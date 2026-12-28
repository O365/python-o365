import pytest

from O365.connection import MSGraphProtocol
from O365.utils.query import QueryBuilder


@pytest.fixture
def builder():
    return QueryBuilder(protocol=MSGraphProtocol())


def test_any_over_scalar_collection_with_none_attribute(builder):
    query = builder.any(
        collection="categories",
        filter_instance=builder.equals(None, "CAT"),
    )
    assert query.as_params() == {"$filter": "categories/any(a: a eq 'CAT')"}


def test_any_over_scalar_collection_with_empty_attribute(builder):
    query = builder.any(
        collection="categories",
        filter_instance=builder.equals("", "CAT"),
    )
    assert query.as_params() == {"$filter": "categories/any(a: a eq 'CAT')"}


def test_function_operation_with_none_attribute(builder):
    query = builder.any(
        collection="categories",
        filter_instance=builder.startswith(None, "CA"),
    )
    assert query.as_params() == {"$filter": "categories/any(a: startswith(a, 'CA'))"}


def test_named_attribute_is_unchanged(builder):
    query = builder.any(
        collection="email_addresses",
        filter_instance=builder.equals("address", "george@best.com"),
    )
    assert query.as_params() == {
        "$filter": "emailAddresses/any(a: a/address eq 'george@best.com')"
    }
