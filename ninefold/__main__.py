"""Run the connector on localhost. The public name is the Cloudflare Tunnel."""

from __future__ import annotations

import os

from ninefold.server import make_server
from ninefold.service import NinefoldService
from ninefold.vendors import Vendors


def main() -> None:
    host = os.environ.get("NINEFOLD_BIND", "127.0.0.1")
    port = int(os.environ.get("NINEFOLD_PORT", "8787"))
    service = NinefoldService(Vendors(dict(os.environ)))
    httpd = make_server(host, port, service, os.environ.get("NINEFOLD_BEARER_TOKEN", "").strip())
    print(f"ninefold listening on http://{host}:{port}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
