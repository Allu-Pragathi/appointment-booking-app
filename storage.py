"""Run the same SQLite statements locally and on the hosted database."""

import json
import os
import sqlite3
from contextlib import closing
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class StorageUnavailable(Exception):
    pass


def create_executor(path, *, local_only=False):
    url = os.getenv("TURSO_DATABASE_URL")
    token = os.getenv("TURSO_AUTH_TOKEN")
    if not local_only and (url or token or os.getenv("VERCEL") == "1"):
        if not url or not token:
            raise StorageUnavailable("Booking storage is being set up. Please try again later.")
        return turso_executor(url, token)

    path.parent.mkdir(parents=True, exist_ok=True)

    def execute(sql, params=()):
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.row_factory = sqlite3.Row
            return connection.execute(sql, params).fetchall()

    return execute


def turso_executor(url, token):
    parts = urlsplit(url)
    if parts.scheme not in {"https", "libsql", "turso"} or not parts.hostname:
        raise StorageUnavailable("The booking database URL is invalid.")
    endpoint = parts._replace(scheme="https", path="/v2/pipeline", query="", fragment="").geturl()

    def execute(sql, params=()):
        args = [
            {"type": "integer" if isinstance(value, int) else "text", "value": str(value)}
            for value in params
        ]
        body = {"requests": [{"type": "execute", "stmt": {"sql": sql, "args": args}}, {"type": "close"}]}
        request = Request(
            endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=10) as response:
                reply = json.load(response)
        except (URLError, TimeoutError, ValueError):
            raise StorageUnavailable("The booking database is temporarily unavailable.") from None
        results = reply.get("results", [])
        if len(results) != 2 or any(item.get("type") != "ok" for item in results):
            raise StorageUnavailable("The booking database could not complete the request.")

        result = results[0]["response"]["result"]
        columns = [column["name"] for column in result["cols"]]
        return [dict(zip(columns, map(decode_value, row))) for row in result["rows"]]

    return execute


def decode_value(cell):
    if cell["type"] == "null":
        return None
    if cell["type"] == "integer":
        return int(cell["value"])
    if cell["type"] == "float":
        return float(cell["value"])
    return cell["value"]
