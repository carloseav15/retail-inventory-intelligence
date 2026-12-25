package com.inventoryiq.counter

import android.content.Context
import android.net.ConnectivityManager
import android.os.ParcelFileDescriptor
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.inventoryiq.counter.ui.MainActivity
import org.junit.After
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/**
 * The installed app with its real database, WorkManager and HTTP client. The device loses its
 * network, counts, and syncs by itself when the network returns. Start it with
 * `android_demo.py --device`, which provides the API and then checks PostgreSQL.
 */
@RunWith(AndroidJUnit4::class)
class OfflineSyncDeviceTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    private val instrumentation = InstrumentationRegistry.getInstrumentation()

    private fun shell(command: String) =
        ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand(command))
            .use { it.readBytes() }

    private fun network(on: Boolean) {
        val action = if (on) "enable" else "disable"
        shell("svc wifi $action")
        shell("svc data $action")
        val manager = instrumentation.targetContext.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        compose.waitUntil(30_000) { (manager.activeNetwork != null) == on }
        if (!on) assertNull(manager.activeNetwork)
    }

    private fun waitFor(text: String) = compose.waitUntil(60_000) {
        compose.onAllNodes(hasText(text)).fetchSemanticsNodes().isNotEmpty()
    }

    private fun tap(text: String) {
        waitFor(text)
        compose.onNodeWithText(text).performClick()
    }

    private fun count(start: String, reads: String) {
        tap(start)
        tap("Scan")
        waitFor(reads)
        waitFor("Scan")
        tap("Finish count")
    }

    @After fun reconnect() = network(on = true)

    @Test fun countsOfflineAndSyncsWhenTheNetworkReturns() {
        waitFor("Everything is synced")
        network(on = false)

        count("Start full count", "27 reads")
        waitFor("2 missing")
        count("Search for missing units", "9 reads")
        waitFor("1 missing")
        waitFor("2 counts saved on this device")
        waitFor("Waiting for a connection. It will sync by itself.")

        network(on = true)
        waitFor("Everything is synced")
        waitFor("1 missing")
    }
}
