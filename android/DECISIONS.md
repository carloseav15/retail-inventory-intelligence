# Android client decisions

All decided on 2026-12-25 by the implementing agent (Claude Code). The repository owner approved the project and delegated these choices.

| Decision | Why | Rejected alternative |
| --- | --- | --- |
| Live in `android/` of this repository | The app, the API and `examples/*.csv` share one contract. One pull request can change them together, and CI tests the app against the real API in the same commit. `mobile/` already works this way. | A separate repository. Easier to find on a profile, but it would copy the contract and the test server. |
| Room 3.0 | The official guide now recommends it. It uses its own package, so it does not clash with the Room 2 inside WorkManager. | Room 2.8, only needed for older SupportSQLite code. |
| Kotlin 2.4, not 2.5 | Hilt 2.61 rejects Kotlin 2.5 metadata. Checked by building. | Forcing a newer metadata library into Hilt. |
| A session ID created on the device, and a payload frozen when the count finishes | Every retry sends the same bytes, so the server can answer `unchanged`. It reuses the replay rule in `app/rfid.py` with no backend change. | Fixed IDs, as in the SwiftUI demo. Two devices would look like the same count. |
| One unique WorkManager job that uploads and then downloads | One path for launch, retry and the Sync button. | Separate upload and refresh jobs that need ordering. |
| Retrofit and OkHttp | Small typed interface over five endpoints, familiar to Android teams. | Ktor client, useful mainly for multiplatform code. |
| No navigation library | There are two screens, and the open count decides which one makes sense. | Navigation 3. Revisit with a third screen. |

Versions are pinned in [libs.versions.toml](gradle/libs.versions.toml). They were read from the Google Maven and Maven Central metadata and the official release notes on the same date.
