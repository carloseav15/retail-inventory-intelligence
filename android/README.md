# Inventory IQ · Android offline count

A Kotlin and Jetpack Compose app that shows a store's products, records a count without a network and syncs it to the Inventory IQ API without duplicates. All data is fictional and the RFID reader is simulated.

![Counting, two counts saved offline, synced, and the Spanish dark theme](docs/screens.png)

## Run it

You need uv, JDK 21, the Android SDK and a running emulator. From the repository root:

```sh
uv run --locked python android_demo.py
```

This prepares a local PostgreSQL, installs the debug app and serves the API on 127.0.0.1 port 8128. The emulator reaches it at 10.0.2.2. Random access tokens are created in the ignored `.local/android` folder and passed to the debug build. Stop with Ctrl-C. To start over, delete that folder and uninstall the app.

Turn on airplane mode, run the full count, then search for the missing units. Ten chairs are expected, the count sees eight, and the search finds one more. Turn the network back on and both counts sync by themselves.

## How duplicates are avoided

1. Each pulse is saved in Room as it arrives. A tag has one row per session, so repeated pulses raise its hit count and never the unit count.
2. Finishing a count freezes the exact CSV with a session ID created on the device.
3. WorkManager uploads when there is a network, full count first. The app marks a count as synced only after a receipt that matches it.
4. If the connection drops or the app dies before the receipt is saved, the next attempt sends the same bytes. The server answers `unchanged`.
5. The found total is the union of tags from the server and the device.

A 409 or 422 means the server refused the count. The app explains it and lets you discard it. A 401 or 403 keeps the count and waits for someone to fix the access.

Code: [data](app/src/main/java/com/inventoryiq/counter/data) (Room), [sync](app/src/main/java/com/inventoryiq/counter/sync) (HTTP and WorkManager), [reader](app/src/main/java/com/inventoryiq/counter/reader), [ui](app/src/main/java/com/inventoryiq/counter/ui). Choices are in [DECISIONS.md](DECISIONS.md).

## What was tested

| Command | Covers |
| --- | --- |
| `./gradlew testDebugUnitTest` in `android/` | Offline count, resume after closing, lost requests and receipts, refused counts, WorkManager constraints, the Compose screens, missing translations and the shared example CSVs. Uses a fake server. |
| `uv run --locked python android_demo.py --check` | The same sync code against the real FastAPI and PostgreSQL, losing the receipt of every new import. SQL then confirms two imports and one missing unit. |
| `uv run --locked python android_demo.py --device` | The installed app on an emulator. The test turns the network off, counts, turns it on and waits for the automatic sync. SQL confirms the result. |

On December 25, 2026 all three passed on Apple Silicon with an Android 16 emulator. By hand, the app was also force-stopped in the middle of a count, and again after the server had saved an upload but before the app received the reply. It resumed the count and the server reported the retry as `unchanged`.

## Simulated parts and limits

- The reader replays a fixed script for one product. There is no reader hardware or vendor SDK. `TagReader` is where one would connect.
- It only works with the `rfid` demo dataset, one store and its latest week. The API accepts one full count and one search per week.
- Tokens are compiled into the debug build and suit a local demo only. There is no user login, and release builds have no server configured.
- It has not run on a physical phone, against a deployed API or with large catalogs.
- The app downloads every tag already seen that week, which would need paging into Room at a larger scale.
