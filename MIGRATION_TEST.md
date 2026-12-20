# Testing the account device migration

Branch `claude/migration-test`. This file exists on this branch only and is not
meant to be merged.

## What changes

The RFID card sensors of an account sit on a device named "Elli Account". Until
now that device was identified by the fixed value `account` for every account.
On this branch it is identified by `account_<subject>`, where the subject is the
unique ID of the config entry (the `sub` of the Elli sign-in).

When the integration starts, it looks for the entry's device with the old
identifier and replaces the identifier in place. Nothing else is touched:

- the device keeps its ID, its area, the name you gave it and its entities
- entity unique IDs, entity IDs and history are unchanged
- the wallbox devices are unchanged

An entry without a unique ID (set up before unique IDs existed and not
re-authenticated since) keeps the old identifier until its next
re-authentication.

Note: since Home Assistant 2026.9, the minimum version of this integration, a
device belongs to exactly one config entry, so two accounts already have
separate "Elli Account" devices. The change makes the identifier say which
account it is; it does not move any entity between devices.

## Before you install

1. **Take a full Home Assistant backup** (Settings → System → Backups). It is
   the only clean way back.
2. Note the current state under Settings → Devices & services → Elli Charger:
   - the "Elli Account" device: its area and, if you renamed it, its name
   - the entity ID of each RFID card sensor, e.g. `sensor.elli_account_rfid_…`
   - open one card sensor and check that its history shows past values

## Install the branch

Through HACS:

1. HACS → three dots → Custom repositories → add this repository as
   "Integration" (skip if it is installed from there already).
2. Open "Elli Charger" in HACS → three dots → Redownload → select the branch
   `claude/migration-test` as the version → Download.
3. Restart Home Assistant.

Or by hand: copy `custom_components/elli_charger_ha` of this branch over the
folder of the same name in your configuration directory, then restart.

## After the restart

- The integration loads without an error (Settings → System → Logs, search for
  `elli_charger_ha`).
- There is still exactly one "Elli Account" device per account, in the same
  area and with the same name as before. No second, empty "Elli Account" device
  appeared.
- Every RFID card sensor has the same entity ID as before and its history
  continues without a gap.
- Dashboards and automations that use the card sensors still work.
- Optional: in `config/.storage/core.device_registry` the device now has
  `["elli_charger_ha", "account_<subject>"]` under `identifiers`.
- Restart once more: nothing changes the second time.

## Rolling back

Restore the backup taken before the test. That returns the device registry to
its old state together with the old version of the integration.

Going back to the released version **without** restoring the backup does not
undo the migration. The released version looks for a device with the identifier
`account`, does not find one and creates a new "Elli Account" device:

- the RFID card sensors move to the new device; their entity IDs and history
  are kept
- the new device has no area and not the name you gave the old one
- the migrated device stays behind without entities, and the integration offers
  no way to delete it from the UI

Installing this branch again after that keeps both devices: the card sensors
return to the migrated device and the one the released version created stays
behind empty.
