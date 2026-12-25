package com.inventoryiq.counter

import androidx.test.ext.junit.runners.AndroidJUnit4
import com.inventoryiq.counter.FakeServer.Fault
import com.inventoryiq.counter.data.CountState
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.sync.SyncResult
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SyncTest {
    private val server = FakeServer()
    private val device = Device(server.api())

    @After fun tearDown() {
        device.close()
        server.close()
    }

    @Test fun `uploads the full count before the search and does not repeat them`() = runTest {
        device.sync()
        val full = device.count(Kind.FULL)
        val search = device.count(Kind.SEARCH)

        assertEquals(SyncResult.DONE, device.sync())
        assertEquals(SyncResult.DONE, device.sync())

        assertEquals(listOf("full", "search"), server.imports.keys.toList())
        assertEquals(2, server.uploadedBodies.size)
        assertEquals(CountState.SYNCED, device.state(full))
        assertEquals(CountState.SYNCED, device.state(search))
        // The server's copy of these tags is now local too. The totals must not double.
        assertEquals(9, device.product("CHR-100").found)
    }

    @Test fun `a lost request is sent again`() = runTest {
        device.sync()
        val full = device.count(Kind.FULL)
        server.fault = Fault.LOSE_REQUEST

        assertEquals(SyncResult.RETRY, device.sync())
        assertTrue(server.imports.isEmpty())
        server.fault = null
        assertEquals(SyncResult.DONE, device.sync())

        assertEquals(CountState.SYNCED, device.state(full))
        assertEquals(full.id, server.imports.getValue("full").id)
    }

    @Test fun `a lost receipt and a closed app do not create a duplicate`() = runTest {
        device.sync()
        val full = device.count(Kind.FULL)
        val search = device.count(Kind.SEARCH)
        server.fault = Fault.LOSE_RECEIPT

        assertEquals(SyncResult.RETRY, device.sync())
        assertEquals(full.id, server.imports.getValue("full").id)
        assertEquals(CountState.READY, device.state(full))

        device.restart()
        server.fault = null
        assertEquals(SyncResult.DONE, device.sync())

        assertEquals(2, server.imports.size)
        val attempts = server.uploadedBodies.filter { full.id in it }
        assertTrue(attempts.size >= 2)
        assertEquals("Every attempt sends the same bytes", 1, attempts.toSet().size)
        assertEquals(CountState.SYNCED, device.state(full))
        assertEquals(CountState.SYNCED, device.state(search))
        assertEquals(9, device.product("CHR-100").found)
    }

    @Test fun `an unavailable server keeps the count`() = runTest {
        device.sync()
        val full = device.count(Kind.FULL)
        server.fault = Fault.UNAVAILABLE
        assertEquals(SyncResult.RETRY, device.sync())
        assertEquals(CountState.READY, device.state(full))
    }

    @Test fun `denied access keeps the count and stops retrying`() = runTest {
        device.sync()
        val full = device.count(Kind.FULL)
        server.fault = Fault.DENY
        assertEquals(SyncResult.DENIED, device.sync())
        assertEquals(CountState.READY, device.state(full))
        server.fault = null
        assertEquals(SyncResult.DONE, device.sync())
        assertEquals(CountState.SYNCED, device.state(full))
    }

    @Test fun `a refused count is no evidence and holds back its search until discarded`() = runTest {
        device.sync()
        val full = device.count(Kind.FULL)
        val search = device.count(Kind.SEARCH)
        server.fault = Fault.INVALID

        assertEquals(SyncResult.DONE, device.sync())
        assertEquals(CountState.REJECTED, device.state(full))
        assertEquals(CountState.READY, device.state(search))
        assertTrue(server.imports.isEmpty())
        assertEquals(2, device.product("CHR-100").found)

        server.fault = null
        device.repository.discardRejected(full.id)
        assertNull(device.dao.session(full.id))
        val again = device.count(Kind.FULL)
        assertEquals(SyncResult.DONE, device.sync())
        assertEquals(again.id, server.imports.getValue("full").id)
        assertEquals(CountState.SYNCED, device.state(search))
    }

    @Test fun `a second device cannot replace the first count`() = runTest {
        device.sync()
        val late = device.count(Kind.FULL)
        server.imports["full"] = FakeServer.Import(
            "DEMO-OTHER",
            setOf("DEMO-OTHER,1,2026-01-19,full,CHR-100,DEMO-1-CHR-100-10,1,-50".split(",")),
        )

        assertEquals(SyncResult.DONE, device.sync())
        assertEquals(CountState.REJECTED, device.state(late))
        assertEquals(409, device.dao.session(late.id)?.rejectionCode)
        assertEquals("DEMO-OTHER", server.imports.getValue("full").id)
        // What the other device verified replaces the refused evidence.
        assertEquals(1, device.product("CHR-100").found)
    }

    @Test fun `downloads every page`() = runTest {
        server.products = List(230) { Triple("SKU-$it", "Product $it", it) }
        assertEquals(SyncResult.DONE, device.sync())
        assertEquals(230, device.repository.products.first().size)
    }
}
