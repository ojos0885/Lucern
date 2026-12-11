"""OpenAPI documentation for routes returning bytes, downloads, or text streams."""

from fastapi import Response as WireResponse

__all__ = ["WireResponse", "media_response"]


def media_response(*media_types: str) -> dict:
    return {
        200: {
            "content": {
                media: {
                    "schema": {
                        "type": "string",
                        **({} if media.startswith("text/") else {"format": "binary"}),
                    }
                }
                for media in media_types
            }
        }
    }
