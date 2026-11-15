"""Run the connector on localhost. The public name is the Cloudflare Tunnel."""

from __future__ import annotations

import os

from matrix_connector.server import make_server
from matrix_connector.service import MatrixService
from matrix_connector.vendors import Vendors


def main() -> None:
    host = os.environ.get("MATRIX_BIND", "127.0.0.1")
    port = int(os.environ.get("MATRIX_PORT", "8787"))
    service = MatrixService(Vendors(dict(os.environ)))
    httpd = make_server(host, port, service, os.environ.get("MATRIX_BEARER_TOKEN", "").strip())
    print(f"matrix-connector listening on http://{host}:{port}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
