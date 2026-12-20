## [3.1.0](https://github.com/alexhaller/Elli-Charger_HA/compare/v3.0.3...v3.1.0) (2026-12-20)

### Features

* add entities for stations and RFID cards that appear after setup ([d32b36c](https://github.com/alexhaller/Elli-Charger_HA/commit/d32b36c025e8c90ab2af6d57b2237ab6373a9f9c))

### Bug Fixes

* close the config flow's API client when the flow ends ([08db847](https://github.com/alexhaller/Elli-Charger_HA/commit/08db847a998d91cf8083ac81f1ecd1245a6c81ab))
* default the charging records PDF to the real configuration directory ([3ce4526](https://github.com/alexhaller/Elli-Charger_HA/commit/3ce4526b76c92078fd6edd2bd0298503a3e4e01d))
* detect a connected car whatever the case of the lifecycle state ([f1b5323](https://github.com/alexhaller/Elli-Charger_HA/commit/f1b532310a747f1d2e1d250242f693909ac5f027))
* download charging records through the account that owns the station ([df6dcfc](https://github.com/alexhaller/Elli-Charger_HA/commit/df6dcfc063ea542fbba48a4d8febab151e3c9185))
* keep the RFID cards through an outage of their endpoint ([e2bc9b4](https://github.com/alexhaller/Elli-Charger_HA/commit/e2bc9b4a4a51cae5a85d5b858220543e66ff53cf))
* pick the latest charging session by its start time ([d222328](https://github.com/alexhaller/Elli-Charger_HA/commit/d22232804a13b19a7b00452df1e0556172b0ad67))
* refuse a re-authentication with a different Elli account ([3182b12](https://github.com/alexhaller/Elli-Charger_HA/commit/3182b1284a6c285920a2251812efc1f40689b5e5))
* renew a rejected access token in the charging records download ([ef55863](https://github.com/alexhaller/Elli-Charger_HA/commit/ef55863d3968140cc873966129d158ca84b9b66e))
* report no session energy instead of 0 when there is no value ([f4a0b0e](https://github.com/alexhaller/Elli-Charger_HA/commit/f4a0b0e020537a69b4e3e8af50373cecbbb44c34))
* show an unknown serial number instead of the text None ([b51fe87](https://github.com/alexhaller/Elli-Charger_HA/commit/b51fe87c318eeded733fc3809b1cc89af53d922b))
* tell a failed connection from a rejected authorization in the config flow ([ce68f4c](https://github.com/alexhaller/Elli-Charger_HA/commit/ce68f4c00321369e423e92fee6d9413e28f43022))

### Documentation

* describe the typed snapshot and the options reload ([af15983](https://github.com/alexhaller/Elli-Charger_HA/commit/af15983881ed1dfd1b37425b688493d3eda0c91c))

### Code Refactoring

* close the API client in the executor on unload ([33464d1](https://github.com/alexhaller/Elli-Charger_HA/commit/33464d1a28057a3fd3646c3bb56398530a932c92))
* describe sensors and binary sensors with entity descriptions ([f8baeb1](https://github.com/alexhaller/Elli-Charger_HA/commit/f8baeb150dcc093c1e79343195b2eb75d4737f8a))
* move the entity icons to icons.json ([bc8092b](https://github.com/alexhaller/Elli-Charger_HA/commit/bc8092bfadb8b376a55969e02ec34210e1fa2374))
* name the entities through translations ([526afb8](https://github.com/alexhaller/Elli-Charger_HA/commit/526afb8e291195cc6c19b03e9776d811527d82d2))
* reload on option changes through OptionsFlowWithReload ([f4c3533](https://github.com/alexhaller/Elli-Charger_HA/commit/f4c35333e51d66fddc92264274be4d8d51bfa037))
* return None for a last session without a state ([b6ad19a](https://github.com/alexhaller/Elli-Charger_HA/commit/b6ad19a06b60d9e3a7f2dc2f4f50da7ee458925c))
* type the coordinator snapshot as a dataclass ([9d8246d](https://github.com/alexhaller/Elli-Charger_HA/commit/9d8246d379684743b19d49ac24965a02f0602a51))
* use the current Home Assistant import locations ([886340a](https://github.com/alexhaller/Elli-Charger_HA/commit/886340a8a40c11b75cf1cd4827ff843cb0181105))

## [3.0.3](https://github.com/alexhaller/Elli-Charger_HA/compare/v3.0.2...v3.0.3) (2026-11-26)

### Bug Fixes

* ship the brand icon at the sizes hassfest accepts ([cd1109a](https://github.com/alexhaller/Elli-Charger_HA/commit/cd1109a69ffe1e629e1f58820be82172a0235c99))

## [3.0.2](https://github.com/alexhaller/Elli-Charger_HA/compare/v3.0.1...v3.0.2) (2026-11-09)

### Bug Fixes

* restrict the charging records download to admins and checked paths ([bb1c526](https://github.com/alexhaller/Elli-Charger_HA/commit/bb1c526fab806187ceb388a7aaa498c52bded7cf))

## [3.0.1](https://github.com/alexhaller/Elli-Charger_HA/compare/v3.0.0...v3.0.1) (2026-11-07)

### Bug Fixes

* accept fractional charging power from the Elli API ([352c841](https://github.com/alexhaller/Elli-Charger_HA/commit/352c84165c91aec5032fbf1eb16b0a8e64f75532))

## [3.0.0](https://github.com/alexhaller/Elli-Charger_HA/compare/v2.0.5...v3.0.0) (2026-10-09)

### ⚠ BREAKING CHANGES

* requires Home Assistant 2026.9.0 or later.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>

### Features

* build schemas with probatio and require Home Assistant 2026.9 ([5af5fd4](https://github.com/alexhaller/Elli-Charger_HA/commit/5af5fd43363aed44f86f7ce6b59913bc4c4e0a00))

## [2.0.5](https://github.com/alexhaller/Elli-Charger_HA/compare/v2.0.4...v2.0.5) (2026-08-07)

### Bug Fixes

* warn once per firmware outage, and pin the changelog preset ([ca996ec](https://github.com/alexhaller/Elli-Charger_HA/commit/ca996ec5aafbcc979227c16333033e7bd5fcded7))

## [2.0.4](https://github.com/alexhaller/Elli-Charger_HA/compare/v2.0.3...v2.0.4) (2026-08-07)

## [2.0.3](https://github.com/alexhaller/Elli-Charger_HA/compare/v2.0.2...v2.0.3) (2026-08-07)

## [2.0.2](https://github.com/alexhaller/Elli-Charger_HA/compare/v2.0.1...v2.0.2) (2026-08-06)

## [2.0.1](https://github.com/alexhaller/Elli-Charger_HA/compare/v2.0.0...v2.0.1) (2026-08-06)

## [2.0.0](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.5.1...v2.0.0) (2026-08-06)

## [1.5.1](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.5.0...v1.5.1) (2026-08-02)

## [1.5.0](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.4.1...v1.5.0) (2026-05-25)

### Features

* bump elli-client to 1.3.0, add import_executor, fix _attr_unique_id convention ([68b10e2](https://github.com/alexhaller/Elli-Charger_HA/commit/68b10e27de848877ce2b58cb31334fe2026640d3))

## [1.4.1](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.4.0...v1.4.1) (2026-05-18)

### Bug Fixes

* suppress noisy 401 re-auth log by demoting to debug level ([4998200](https://github.com/alexhaller/Elli-Charger_HA/commit/49982004a401f8de612ac81b732b0f94f0756120))

## [1.4.0](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.3.7...v1.4.0) (2026-05-17)

### Features

* add serial number and session RFID sensors, fix session power unit to kW, remove redundant accumulated energy sensor ([f6984ba](https://github.com/alexhaller/Elli-Charger_HA/commit/f6984ba30344c0fb25e9b93a5d1261c459034d88))

## [1.3.7](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.3.6...v1.3.7) (2026-05-16)

### Bug Fixes

* remove redundant wallbox status sensor ([3edb312](https://github.com/alexhaller/Elli-Charger_HA/commit/3edb31227a8f83ce440514832898886cde2854be))

## [1.3.6](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.3.5...v1.3.6) (2026-05-16)

### Bug Fixes

* resolve API float validation, blocking SSL init, and rename integration ([c744478](https://github.com/alexhaller/Elli-Charger_HA/commit/c7444787428b5a3f85d210a8b609e147ebbaba85))

## [1.3.5](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.3.4...v1.3.5) (2026-05-14)

### Bug Fixes

* broaden mypy ignore for elli_client to cover import-untyped ([2ee0c61](https://github.com/alexhaller/Elli-Charger_HA/commit/2ee0c61118c5713b9f728f4645531694dd66d056))

## [1.3.4](https://github.com/alexhaller/Elli-Charger_HA/compare/v1.3.3...v1.3.4) (2026-05-14)

### Bug Fixes

* remove invalid domains and iot_class fields from hacs.json ([0f5ceeb](https://github.com/alexhaller/Elli-Charger_HA/commit/0f5ceeb0c1e4a427147c551d9358dd5f67cb5e50))

### Code Refactoring

* apply HA/HACS conventions and Python 3.12 optimisations ([72f5f30](https://github.com/alexhaller/Elli-Charger_HA/commit/72f5f307e2a236d5c61094c18d5ed67d25b76c52))

## [1.3.3](https://github.com/alexhaller/elli-charger-ha/compare/v1.3.2...v1.3.3) (2026-04-04)

### Bug Fixes

* deleted npm modules ([dcfca13](https://github.com/alexhaller/elli-charger-ha/commit/dcfca13a3ba4b93fc91ba9fbaa5144b969054313))

## [1.3.2](https://github.com/alexhaller/elli-charger-ha/compare/v1.3.1...v1.3.2) (2026-03-30)

### Bug Fixes

* Showing 0 for session power and energy instead of unknown for inactive sessions ([47ca8db](https://github.com/alexhaller/elli-charger-ha/commit/47ca8dbbbe8f6a7362cee071332e9913ab8faa0c))

## [1.3.1](https://github.com/alexhaller/elli-charger-ha/compare/v1.3.0...v1.3.1) (2026-03-29)

### Bug Fixes

* accumulated:energy should be shown correct now. ([dadf491](https://github.com/alexhaller/elli-charger-ha/commit/dadf4912059b6e8ebac46d3f9995823c0a68a86c))

## [1.3.0](https://github.com/alexhaller/elli-charger-ha/compare/v1.2.0...v1.3.0) (2026-03-28)

### Features

* reworked sensors ([006d90a](https://github.com/alexhaller/elli-charger-ha/commit/006d90a89ad6e49934cc56721c50703905fd89fc))

## [1.2.0](https://github.com/alexhaller/elli-charger-ha/compare/v1.1.0...v1.2.0) (2026-03-28)

### Features

* Added total cumulative energy, RFID cards, and PDF export ([11f06bc](https://github.com/alexhaller/elli-charger-ha/commit/11f06bc343b64e8d4be43bd22e7b9939106625ee))
* Added total cumulative energy, RFID cards, and PDF export ([3a473f5](https://github.com/alexhaller/elli-charger-ha/commit/3a473f5127695ebbc8214cdb87cd86e2b50d607e))
* New functionality, simplification, rework ([340e767](https://github.com/alexhaller/elli-charger-ha/commit/340e767f7da44a623d0bfc3eca79ae1e0b0d41e4))

### Bug Fixes

* GitHub Action execution should work now. ([eb1eab2](https://github.com/alexhaller/elli-charger-ha/commit/eb1eab2ce86fa98b5816c9a53fe396372206f9f9))
* Updated GitHub action ([d761dfd](https://github.com/alexhaller/elli-charger-ha/commit/d761dfd02b509eda86cdf088e6e4420aaacd4671))
