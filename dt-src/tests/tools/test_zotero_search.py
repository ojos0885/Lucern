from __future__ import annotations

from typing import Any

import httpx
import pytest

from deeptutor.tools.zotero_search import ZoteroSearchClient, ZoteroSearchError


class FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "https://api.zotero.org"),
                response=httpx.Response(self.status_code),
            )

    def json(self) -> Any:
        return self.payload


class FakeClient:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def get(self, url: str, *, headers: dict, params: dict) -> FakeResponse:
        self.url = url
        self.headers = headers
        self.params = params
        return self.response


def _item(title: str = "Attention Is All You Need") -> dict[str, Any]:
    return {
        "key": "OUTER1",
        "links": {"alternate": {"href": "https://www.zotero.org/users/123/items/OUTER1"}},
        "data": {
            "key": "ABCD1234",
            "itemType": "journalArticle",
            "title": title,
            "creators": [{"firstName": "Ashish", "lastName": "Vaswani"}],
            "date": "2017-06-12",
            "DOI": "10.5555/example",
            "url": "https://example.com/paper",
            "abstractNote": "A compact abstract.",
        },
    }


@pytest.mark.asyncio
async def test_zotero_client_requests_public_user_library() -> None:
    client = FakeClient(FakeResponse([_item()]))

    items = await ZoteroSearchClient(lambda: client).search(
        query="attention",
        user_id="12345",
    )

    assert client.url == "https://api.zotero.org/users/12345/items/top"
    assert "Authorization" not in client.headers
    assert client.headers["Zotero-API-Version"] == "3"
    assert client.params["q"] == "attention"
    assert client.params["qmode"] == "titleCreatorYear"
    assert items[0]["title"] == "Attention Is All You Need"
    assert items[0]["authors"] == ["Ashish Vaswani"]
    assert items[0]["year"] == "2017"
    assert items[0]["zotero_key"] == "ABCD1234"


@pytest.mark.asyncio
async def test_zotero_client_maps_private_library_auth_error() -> None:
    client = FakeClient(FakeResponse([], status_code=403))
    search = ZoteroSearchClient(lambda: client)

    with pytest.raises(ZoteroSearchError, match="invalid_api_key") as exc_info:
        await search.search(query="attention", user_id="12345", api_key="secret")

    assert exc_info.value.status_code == 403
    assert client.headers["Authorization"] == "Bearer secret"
