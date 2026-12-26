from O365 import Account
from O365.utils import NEXT_LINK_KEYWORD, Pagination


class MockResponse:
    def __init__(self, items, next_link=None):
        self.data = {"value": items}
        if next_link:
            self.data[NEXT_LINK_KEYWORD] = next_link

    def json(self):
        return self.data


class MockConnection:
    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, **kwargs):
        self.requested.append(url)
        return self.pages[url]


class TestPagination:
    def paginate(self, pages, data=(1, 2), limit=None):
        parent = Account(("client id", "client secret")).mailbox()
        parent.con = self.con = MockConnection(pages)
        return Pagination(parent=parent, data=data, next_link="page2", limit=limit)

    def test_follows_next_link(self):
        items = self.paginate({"page2": MockResponse([3], "page3"), "page3": MockResponse([4])})
        assert list(items) == [1, 2, 3, 4]

    def test_empty_page_does_not_end_the_iteration(self):
        items = self.paginate({
            "page2": MockResponse([], "page3"),
            "page3": MockResponse([], "page4"),
            "page4": MockResponse([3, 4]),
        })
        assert list(items) == [1, 2, 3, 4]
        assert self.con.requested == ["page2", "page3", "page4"]

    def test_empty_last_page_ends_the_iteration(self):
        items = self.paginate({"page2": MockResponse([])})
        assert list(items) == [1, 2]
        assert self.con.requested == ["page2"]

    def test_limit_after_empty_page(self):
        items = self.paginate({
            "page2": MockResponse([], "page3"),
            "page3": MockResponse([3, 4], "page4"),
        }, limit=3)
        assert list(items) == [1, 2, 3]
        assert self.con.requested == ["page2", "page3"]
