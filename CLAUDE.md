# CLAUDE.md — Elli Charger HA Integration

## Project overview

Cloud-polling integration for Elli EV wallboxes via the Elli REST API (OAuth2 PKCE auth).

- GitHub: https://github.com/alexhaller/Elli-Charger_HA
- Project forked from: https://github.com/mawiak/hacs-elli-charger
- API documentation: https://github.com/mawiak/elli-client/blob/main/docs/api.md

Key files:
- `__init__.py` — coordinator poll interval: configurable (default 5 min); `ElliBaseEntity` base class; `ElliDataUpdateCoordinator` with the `ElliData` snapshot; `async_migrate_entry` (v1 → v2)
- `config_flow.py` — required user input: the OAuth callback URL pasted by the user; options flow for scan_interval
- `const.py` — DOMAIN, CONF_REFRESH_TOKEN, CONF_CALLBACK_URL, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
- Platforms: `sensor.py`, `binary_sensor.py`

## Development rules

This file is self-contained: everything that applies to this repository is stated here.

**Scope.** Change only what was asked for, and do not add comments to code you leave unchanged. Report anything else you notice instead of changing it.

**Checks.** Run them after every change and fix every finding before the change counts as done. Fix the cause; `# noqa`, `# type: ignore` and warning filters are the last resort.

```bash
ruff check .
ruff format --check .        # `ruff format .` fixes it
mypy custom_components/
pip-audit -r <file with the requirements from manifest.json>
pytest tests -q -p no:respx -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function
```

- **Secret scan.** Before every push, run `betterleaks git . --redact --ignore-file .betterleaksignore` on the committed state (version as in `validate.yml`); push only if it finds nothing. Known harmless values are listed by fingerprint in `.betterleaksignore`. A real secret must be revoked: deleting it from the code is not enough. For a made-up value in a test, put `betterleaks:allow` in a comment on that line.
- `.github/workflows/validate.yml` is the reference for these commands and for the pinned `ruff` and `mypy` versions; bump those deliberately. Install `elli-client` and `homeassistant` next to the tools, so that mypy sees the real types.
- pytest needs `requirements.test.txt` and does not run on Windows (`fcntl`); there, CI is the place where tests are verified. `hassfest` and the HACS check run in CI only.
- **Requirements** in `manifest.json`: before a release, check for newer versions and read their changelog. A major bump and the code migration it needs belong in the same commit. Never list a package that Home Assistant core itself installs (e.g. `aiohttp`): a second pin can break the system.

**Commits and releases.** Commit messages follow Conventional Commits. Release Please prepares a release PR with the changelog and manifest version. Merge it after the required checks pass to publish its `v` tag and GitHub release. Versioning follows Conventional Commits: `feat` → minor, `fix` / `perf` / `revert` → patch, a breaking change → major; `docs`, `chore`, `refactor`, `style`, `test`, `build` and `ci` release nothing. Never edit `version` in `manifest.json` or `CHANGELOG.md` by hand.

**Home Assistant conventions.**

- Python 3.14+, minimum HA Core 2026.9.0 (`hacs.json`). Build schemas with `probatio`, never `voluptuous`: HA replaced it in 2026.9.
- No blocking I/O in async methods or at module top level; keep `"import_executor": true` in `manifest.json`.
- Per-entry state lives in `entry.runtime_data`, not in `hass.data[DOMAIN]`. Change a config entry only through `hass.config_entries.async_update_entry()`.
- Platform entities read from the coordinator, and all device or API access goes through the client class. Declare `PARALLEL_UPDATES` in every platform module: `0` if it only reads, `1` if it writes.
- Entity unique IDs are stored in every user's registry: never change their format without a migration.
- Entity names and icons live in `strings.json` / `translations/*.json` and `icons.json` by `translation_key`, not in the code (exception: `_attr_name = None` for the entity that carries the device name).
- `strings.json` and `translations/en.json` must be identical; `translations/de.json` has the same keys.
- Services that change credentials or network settings, reset the device, send raw commands or write files are registered with `async_register_admin_service`. Never log tokens, PINs, passwords or raw config entry data.

## Project-specific notes

- **Domain**: `elli_charger_ha`; pip-audit packages: `elli-client==1.5.0`
- **Brand**: `custom_components/elli_charger_ha/brand/icon.png` (256×256) + `brand/icon@2x.png` (512×512)
- **`.releaserc.json`** `prepareCmd` path: `custom_components/elli_charger_ha/manifest.json`
- **CI Python version**: `validate.yml` must stay on Python 3.14. Home Assistant requires
  Python >= 3.14.2, so an older runner silently resolves to an ancient `homeassistant` and
  mypy checks against a stale API.
- **Auth**: OAuth2 PKCE against `login.elli.eco`, not host/IP. `login(email, password)` is
  deprecated upstream and unreliable (Cloudflare Turnstile) — do not reintroduce it. The
  OAuth client's `redirect_uri` is the Elli iOS custom scheme
  (`com.elli.ios.emsp://…`), registered at Auth0 and **not** changeable, so HA cannot
  receive the callback itself and cannot use `application_credentials`. The config flow
  therefore shows `create_authorization().authorization_url` and has the user paste the
  resulting callback URL back in; `exchange_callback()` then yields the tokens.
- **Tokens**: only the refresh token is persisted (`entry.data[CONF_REFRESH_TOKEN]`).
  The coordinator calls `client.refresh()` for an access token and writes the rotated
  refresh token back via `async_update_entry`. Never register an entry update
  listener: it would fire on every token rotation and reload the integration in a loop,
  and `OptionsFlowWithReload` (which reloads when the scan interval changes) raises
  `ValueError` if the entry has one.
- **Only re-authenticate on auth errors.** `_with_auth_retry` — the one retry path, shared
  by `_async_update_data` and the PDF download of the service — renews the token and
  repeats the call only when `_is_auth_error()` says so (`AuthenticationError`, or a
  `ValueError` reading "Not authenticated" / ": 401 "). Never on timeouts: the Elli
  `/stations` endpoint has been observed hanging for the full 30 s client timeout, and
  retrying the whole round doubled every poll to 60 s **and** burned a refresh token
  rotation each time — which risks tripping Auth0's reuse detection and revoking the
  token family. The client raises a plain `ValueError` for API failures, so the status
  code is only available as message text; there is no cleaner discriminator.
- **Config entry unique ID**: the `sub` claim of the OAuth `id_token` (decoded, not
  verified — it arrives over TLS from our own PKCE exchange). Entity unique IDs are
  unaffected and stay rooted on `station.id`.
- **Entry migration**: `VERSION = 2`. v1 entries held email/password, which cannot be
  converted into a refresh token; `async_migrate_entry` clears the data and setup raises
  `ConfigEntryAuthFailed`, which sends the user through the browser flow once.
- **Unique IDs**: entity unique IDs are rooted on `station.id` (cloud stable identifier), e.g. `f"{station_id}_session_energy"`. RFID cards use `f"{card_id}_rfid_card"`. Do not include entry_id.
- **Scan interval**: user-configurable via options flow (1–60 min); no fixed module-level `SCAN_INTERVAL`
