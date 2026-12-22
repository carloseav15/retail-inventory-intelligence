# Inventory IQ · Offline RFID simulation

This Swift 6 client replays a fictional chair count for store 1 on January 19, 2026. The iOS and macOS targets share the screen, counter and HTTP client. No physical reader, vendor SDK or real inventory is required.

## Run on macOS 14+

From the repository root with Xcode and uv installed, run `uv run --locked python mobile_demo.py`. Quit the app with Command-Q to stop the API. The launcher builds a local debug app and starts FastAPI on 127.0.0.1 port 8128 with a temporary store-scoped import token. The separate PostgreSQL cluster under .local/handheld persists between launches. The web demo uses its own database.

1. Select **Scan full count**. Pause and resume at any time. The simulation stops at 27 reads of eight unique chairs out of ten.
2. Select **Search for missing units**. Expand the search to inspect hit counts and peak signal. Tag 8 repeats and tag 9 is new. Nine separate units have now been seen.
3. Quit and reopen to verify the queue survives. Select **Sync saved sessions**. Each successful acknowledgement is recorded separately. If the connection drops, retry with the same session IDs.
4. **Restart local demo** only clears local progress after confirmation. A replay against the same server returns unchanged.

The atomic JSON file in Application Support/InventoryIQ/demo-v1.json stores a cursor per immutable synthetic pulse sequence and acknowledgement state. The sequence is reconstructed locally. A real reader would need a durable event log. Credentials stay out of this file. Downloads and background transfers are outside this demo.

## iPhone target

Run `cd mobile && xcodegen generate`, open InventoryIQ.xcodeproj and choose an installed iOS 17+ simulator. Scanning works offline. For simulator sync use a local RFID API on 127.0.0.1 port 8128 with an import token scoped to store 1. Enter that token in the secure field. On a physical phone loopback addresses the phone itself. Remote sync and Zebra integration are outside the current scope.

## Verification

From the repository root run `uv run --locked python mobile_demo.py --check`. This creates a temporary PostgreSQL cluster, runs Swift Testing, checks the exported bytes against both example CSVs, simulates lost acknowledgements after each accepted upload and verifies two imports and one outstanding unit in SQL. Plain `swift test` inside mobile skips the HTTP test without the launcher.
