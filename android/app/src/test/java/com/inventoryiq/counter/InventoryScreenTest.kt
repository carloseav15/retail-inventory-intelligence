package com.inventoryiq.counter

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.lifecycle.viewModelScope
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.inventoryiq.counter.FakeServer.Fault
import com.inventoryiq.counter.data.CountState
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.sync.SyncResult
import com.inventoryiq.counter.ui.InventoryScreen
import com.inventoryiq.counter.ui.InventoryTheme
import com.inventoryiq.counter.ui.InventoryViewModel
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config

@RunWith(AndroidJUnit4::class)
@Config(qualifiers = "w411dp-h891dp")
class InventoryScreenTest {
    @get:Rule val compose = createComposeRule()

    private val server = FakeServer()
    private val device = Device(server.api())
    private var viewModel: InventoryViewModel? = null

    @After fun tearDown() {
        viewModel?.viewModelScope?.cancel()
        device.close()
        server.close()
    }

    private fun show() {
        val model = InventoryViewModel(device.repository).also { viewModel = it }
        compose.setContent { InventoryTheme { InventoryScreen(model) } }
    }

    private fun waitFor(text: String) {
        compose.waitUntil(15_000) {
            compose.onAllNodes(hasText(text)).fetchSemanticsNodes().isNotEmpty()
        }
        compose.onNodeWithText(text).assertIsDisplayed()
    }

    private fun tap(text: String) {
        waitFor(text)
        compose.onNodeWithText(text).assertIsEnabled().performClick()
    }

    private fun countOnScreen(start: String, reads: String) {
        tap(start)
        waitFor("Scan")
        compose.onNodeWithText("Finish count").assertIsNotEnabled()
        tap("Scan")
        waitFor(reads)
        waitFor("Scan")
        tap("Finish count")
    }

    @Test fun `offline count, lost receipt and retry end with one missing unit`() {
        runBlocking { assertEquals(SyncResult.DONE, device.sync()) }
        show()
        waitFor("Everything is synced")

        countOnScreen("Start full count", "27 reads")
        waitFor("2 missing")
        waitFor("1 count saved on this device")

        countOnScreen("Search for missing units", "9 reads")
        waitFor("1 missing")
        waitFor("2 counts saved on this device")
        assertEquals(0, server.uploadedBodies.size)

        server.fault = Fault.LOSE_RECEIPT
        runBlocking { assertEquals(SyncResult.RETRY, device.sync()) }
        waitFor("2 counts saved on this device")
        server.fault = null

        runBlocking { assertEquals(SyncResult.DONE, device.sync()) }
        waitFor("Everything is synced")
        waitFor("1 missing")
        assertEquals(2, server.imports.size)
    }

    @Test fun `the filter shows only what is missing`() {
        runBlocking {
            device.sync()
            device.count(Kind.FULL)
        }
        show()
        waitFor("Table")
        tap("To find")
        waitFor("Desk chair")
        compose.onNodeWithText("Table").assertDoesNotExist()
    }

    @Test fun `a refused count explains itself and can be discarded`() {
        runBlocking {
            device.sync()
            device.count(Kind.FULL)
            server.fault = Fault.INVALID
            device.sync()
        }
        show()
        waitFor("The server could not match this count to its records.")
        tap("Discard this count")
        waitFor("Start full count")
        runBlocking { assertEquals(0, device.repository.sessions.first().count { it.state == CountState.REJECTED }) }
    }

    @Test
    @Config(qualifiers = "es-w411dp-h891dp")
    fun `Spanish device shows Spanish texts`() {
        runBlocking { device.sync() }
        show()
        waitFor("Empezar conteo completo")
        waitFor("Todo está sincronizado")
    }
}
