import pytest

from O365.connection import MSGraphProtocol
from O365.utils.query import QueryBuilder


@pytest.fixture
def builder():
    return QueryBuilder(protocol=MSGraphProtocol())


@pytest.mark.parametrize(
    "word, rendered",
    [
        ("plain", "'plain'"),
        ("O'Brien", "'O''Brien'"),
        ("'", "''''"),
        ("a''b", "'a''''b'"),
    ],
)
def test_string_in_a_filter_has_its_quotes_doubled(builder, word, rendered):
    assert builder.equals("subject", word).as_params() == {
        "$filter": f"subject eq {rendered}"
    }
    assert builder.contains("subject", word).as_params() == {
        "$filter": f"contains(subject, {rendered})"
    }
    assert builder.startswith("subject", word).as_params() == {
        "$filter": f"startswith(subject, {rendered})"
    }


def test_other_values_in_a_filter_are_not_quoted(builder):
    assert builder.equals("importance", 3).as_params() == {
        "$filter": "importance eq 3"
    }
    assert builder.equals("isRead", True).as_params() == {
        "$filter": "isRead eq true"
    }
