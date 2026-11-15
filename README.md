# Ninefold

Ninefold is Noventia's control center for Juno: one front door onto Claude, ChatGPT, and Cursor. This repository is that service. It is not Kompete and it is not Florida Dispensary Deals.

Juno calls one HTTPS service. The same four operations are available as plain HTTP and as remote MCP tools:

| Operation | What it does |
| --- | --- |
| `send_to_claude` | Anthropic Messages API. Returns the reply text. |
| `send_to_chatgpt` | OpenAI Responses API. Returns the reply text. |
| `send_to_cursor` | Launches a Cursor cloud agent on a repository and returns its id. This is a long job, not a one-shot chat reply. |
| `read_reply` | That agent's status, plus the text of runs that have already finished. |

Ninefold runs on Juno's Linux box. It listens on `127.0.0.1:8787` only. Cloudflare Tunnel (`cloudflared`) makes `https://ninefoldconnect.io` answer by an outbound connection. Do not open an inbound firewall port. The public name stays down until the tunnel route below is in place.

## HTTP

Every request needs `Authorization: Bearer <NINEFOLD_BEARER_TOKEN>`.

```http
POST /send_to_claude
{"message": "Hello"}

POST /send_to_chatgpt
{"message": "Hello"}

POST /send_to_cursor
{"message": "Add a note to the README", "repo": "sfandetti/some-repo"}

POST /read_reply
{"id": "bc-..."}
```

Claude and ChatGPT respond with `{"text": "..."}`. Cursor launch responds with `{"id", "runId", "status", "url"}`. `read_reply` responds with `status`, `url`, `latestRun`, and `transcript`.

`repo` may be `owner/name` or an `https://` URL on `github.com`, `gitlab.com`, or `bitbucket.org`.

A run that is still going has an empty `text`. Cursor only puts the assistant reply on the run after it finishes (`FINISHED`, `ERROR`, `CANCELLED`, or `EXPIRED`). This connector does not hold the live stream open.

## Remote MCP

`POST /mcp` with `Content-Type: application/json` and the same bearer token. Protocol `2025-06-18`.

Tools: `send_to_claude`, `send_to_chatgpt`, `send_to_cursor`, `read_reply`.

Juno adds the remote MCP server as:

- URL: `https://ninefoldconnect.io/mcp`
- Auth: bearer token, the value of `NINEFOLD_BEARER_TOKEN`

That URL will not resolve until Seth finishes the DNS steps.

## Keys

The service reads keys from the environment only. It never returns them. If a vendor error message contains a key, the reply says `[redacted]` instead.

| Variable | Who creates it | Required for |
| --- | --- | --- |
| `NINEFOLD_BEARER_TOKEN` | Seth generates a long random string and gives that string to Juno | Every call |
| `ANTHROPIC_API_KEY` | Seth, in the Anthropic console | `send_to_claude` |
| `OPENAI_API_KEY` | Seth, in the OpenAI console | `send_to_chatgpt` |
| `CURSOR_API_KEY` | Seth, Cursor Dashboard → API Keys | `send_to_cursor` and `read_reply` |

Optional: `ANTHROPIC_MODEL` (default `claude-sonnet-5-5`), `OPENAI_MODEL` (default `gpt-6-astra`).

The keys stay out of this repository. On the box they live in `/etc/ninefold.env`. A call that needs a missing key returns `503` and the name of the variable. The unit tests use a fake transport and do not call the vendors.

Copy `.env.example` to `/etc/ninefold.env` and fill in the four values. Mode `600`. Do not commit that file. Do not paste the vendor keys into chat. The only value Juno needs is `NINEFOLD_BEARER_TOKEN`.

## Install on Juno's Linux box

This is the host. It is not Seth's PC and it is not a paid server. The commands assume Ubuntu or Debian and a checkout at `/opt/ninefold`. Python's standard library is the only dependency. There is no pip install.

```sh
sudo apt-get update
sudo apt-get install -y python3 python3-venv git
sudo useradd --system --create-home --home-dir /opt/ninefold --shell /usr/sbin/nologin ninefold || true
sudo git clone https://github.com/sfandetti/ninefold.git /opt/ninefold
sudo chown -R ninefold:ninefold /opt/ninefold
sudo -u ninefold python3 -m venv /opt/ninefold/.venv
sudo install -m 600 -o ninefold -g ninefold /opt/ninefold/.env.example /etc/ninefold.env
sudo editor /etc/ninefold.env
```

`/etc/ninefold.env` needs these four names, each with a real value:

```
NINEFOLD_BEARER_TOKEN=
ANTHROPIC_API_KEY=
OPENAI_API_KEY=
CURSOR_API_KEY=
```

Start it in the foreground to confirm the bind, then leave it to systemd. The listen address is `127.0.0.1` and the port is `8787`.

```sh
sudo cp /opt/ninefold/deploy/ninefold.service /etc/systemd/system/ninefold.service
sudo systemctl daemon-reload
sudo systemctl enable --now ninefold
```

`deploy/run.sh` is the start command systemd runs. By hand, from `/opt/ninefold`, that is:

```sh
sudo --user ninefold /opt/ninefold/deploy/run.sh
```

It prints `ninefold listening on http://127.0.0.1:8787` and stays in the foreground. A local check, after the Anthropic key is in the env file:

```sh
curl -sS -H "Authorization: Bearer $(sudo awk -F= '/^NINEFOLD_BEARER_TOKEN=/{print $2}' /etc/ninefold.env)" http://127.0.0.1:8787/send_to_claude -H 'Content-Type: application/json' -d '{"message":"ping"}'
```

A `401` means the bearer token was wrong. A `503` that names `ANTHROPIC_API_KEY` means that key is empty.

## Cloudflare Tunnel

cloudflared dials out to Cloudflare. Nothing on the box accepts a public connection. Install Cloudflare's Linux package so the binary is `/usr/bin/cloudflared`. The tunnel config in this repo already names the hostname and the local port:

```yaml
ingress:
  - hostname: ninefoldconnect.io
    service: http://127.0.0.1:8787
  - service: http_status:404
```

That file is `deploy/config.yml`. Copy it, then fill in the tunnel id:

```sh
sudo mkdir -p /etc/cloudflared
sudo cp /opt/ninefold/deploy/config.yml /etc/cloudflared/config.yml
sudo cp /opt/ninefold/deploy/cloudflared.service /etc/systemd/system/cloudflared.service
```

Do not start the tunnel unit yet. The config still says `TUNNEL_UUID`. The zone is already on Cloudflare. The tunnel itself is not created yet.

## DNS

`ninefoldconnect.io` is the public name. `ninefoldconnect.com` is registered and is not the tunnel hostname.

The `ninefoldconnect.io` zone is on Cloudflare. The nameservers are `alfred.ns.cloudflare.com` and `brynne.ns.cloudflare.com`. That change has propagated, and Google Search Console has verified the property. Porkbun remains the registrar. No further nameserver change is required.

The name still does not point at this service. Seth still has to create the Cloudflare Tunnel and route the apex.

1. On the box, as a user who can open a browser: `cloudflared tunnel login`. Approve the Cloudflare page. That writes a cert file. Seth has to do this login. Juno cannot approve the Cloudflare account.
2. `cloudflared tunnel create ninefold`. Note the UUID it prints.
3. Put that UUID in `/etc/cloudflared/config.yml` in both places that say `TUNNEL_UUID`.
4. Move the credentials JSON that the create command wrote to `/etc/cloudflared/<UUID>.json`. `sudo chown ninefold:ninefold` that file and `/etc/cloudflared/config.yml`. Mode `600` on the JSON.
5. In Cloudflare DNS for `ninefoldconnect.io` (or `cloudflared tunnel route dns ninefold ninefoldconnect.io`), route the apex to `<UUID>.cfargotunnel.com`. Proxy it (orange cloud).
6. `sudo systemctl enable --now cloudflared`
7. Give Juno only the bearer token and the URL `https://ninefoldconnect.io/mcp`.

## What Seth does himself

1. Create `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, and `CURSOR_API_KEY`. Put them in `/etc/ninefold.env` on the box. Do not send them to Juno or put them in this repo.
2. Generate `NINEFOLD_BEARER_TOKEN` (for example `openssl rand -hex 32`). Put it in the same env file. This is the only secret Juno gets.
3. Log in with `cloudflared tunnel login`, create the tunnel, and route `ninefoldconnect.io` on the Cloudflare zone that is already live.

Juno's box is the host. This repository does not install itself there. Juno can clone, create the venv, install the systemd unit, and start `ninefold` on that box. The public URL stays down until the tunnel route exists.

## Tests

From a checkout, with no API keys:

```sh
python3 -m unittest discover -s tests -v
```

Live check, after the three vendor keys are in the environment. This starts a temporary connector on localhost. It does not use the public site. It prints `pass` or `fail` for Claude, ChatGPT, and Cursor, and it does not print the keys or the replies. The Cursor line creates one cloud agent on `https://github.com/sfandetti/ninefold` and asks it not to change files. Set `NINEFOLD_SMOKE_REPO` to send that agent somewhere else.

```sh
python3 scripts/smoke_test
```
