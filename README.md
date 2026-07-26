# HavenApp — Home Assistant integration

The server-side half of [HavenApp](https://github.com/timmead/HavenApp), a native iOS client for Home Assistant.

This integration runs inside **your own** Home Assistant and gives HavenApp a place to store its configuration, so your dashboard follows you across devices and everyone in the household sees the same curated home.

**There is no HavenApp-operated server anywhere in this design.** Your Home Assistant is the single source of truth; the app's local cache is read-through only.

## Requirements

- Home Assistant 2024.1.0 or newer
- [HACS](https://hacs.xyz)

## Installation

1. In HACS, add this repository as a **custom repository** (category: Integration):
   `https://github.com/timmead/hacs-havenapp`
2. Install **HavenApp**.
3. Restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration** and add **HavenApp**. There is nothing to configure.

## What it does

Registers a small set of WebSocket commands under `havenapp/`:

| Command | Purpose |
|---|---|
| `havenapp/info` | Version and capability handshake, so the app can detect the integration and feature-gate cleanly |
| `havenapp/config/get` | Read a stored configuration record |
| `havenapp/config/set` | Write one, with optimistic concurrency |
| `havenapp/config/delete` | Remove one |

Configuration is stored in three scopes:

- **`shared`** — the curated, house-centric dashboard everyone in the household sees. Readable by any Home Assistant user; **writable only by admins**.
- **`user:<id>`** — personal state that follows a person across their devices. Private to that user.
- **`device:<id>`** — genuinely per-device state. Bound to the installing device on first write, and not accessible to anyone else.

Concurrent edits use optimistic concurrency: every write declares the version it was based on, and a stale write is **rejected** with the current record rather than silently overwriting someone else's changes.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install pytest pytest-asyncio pytest-homeassistant-custom-component
.venv/bin/python -m pytest
```

Tests run against a real in-process Home Assistant, so they exercise actual command registration, schema validation and permission checks.
