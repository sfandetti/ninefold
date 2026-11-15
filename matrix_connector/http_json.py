"""Small JSON HTTP client. Tests replace this function."""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request_json(method: str, url: str, headers: dict[str, str], body: dict | None, timeout: float) -> tuple[int, object]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            status = getattr(response, "status", 200)
    except HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        status = exc.code
    except (URLError, TimeoutError, OSError) as exc:
        raise ConnectionError(str(exc.reason if isinstance(exc, URLError) else exc)) from exc
    if not raw:
        return status, {}
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, {"message": raw[:500]}
