package com.inventoryiq.counter

import androidx.test.ext.junit.runners.AndroidJUnit4
import com.inventoryiq.counter.data.CountState
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.sync.SyncResult
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class OfflineCountTest {
    private val server = FakeServer()
    private val device = Device(server.api())

    @After fun tearDown() {
        device.close()
        server.close()
    }

    private suspend fun downloadThenDisconnect() {
        assertEquals(SyncResult.DONE, device.sync())
        server.close()
    }

    @Test fun `counts and searches without a server`() = runTest {
        downloadThenDisconnect()

        val full = device.count(Kind.FULL)
        assertEquals(8, device.product("CHR-100").found)
        assertEquals(2, device.product("CHR-100").missing)

        val search = device.count(Kind.SEARCH)
        // Chair 8 appears in both sessions. It still counts once.
        assertEquals(9, device.product("CHR-100").found)
        assertEquals(1, device.product("CHR-100").missing)

        assertEquals(SyncResult.RETRY, device.sync())
        assertEquals(CountState.READY, device.state(full))
        assertEquals(CountState.READY, device.state(search))
    }

    @Test fun `repeated pulses raise hits and keep the strongest signal`() = runTest {
        downloadThenDisconnect()
        val session = device.scan(Kind.FULL, pulses = 4)
        val tag = device.dao.tags(session.id).single()
        assertEquals("DEMO-1-CHR-100-1", tag.epc)
        assertEquals(4, tag.hits)
        assertEquals(-63, tag.peakRssi)
    }

    @Test fun `an interrupted count resumes after the app is closed`() = runTest {
        downloadThenDisconnect()
        val before = device.scan(Kind.FULL, pulses = 10)
        device.restart()
        assertEquals(10, device.dao.readCount(before.id))

        val after = device.scan(Kind.FULL)
        assertEquals(before.id, after.id)
        assertEquals(27, device.dao.readCount(after.id))
        assertEquals(8, device.dao.tags(after.id).size)
    }

    @Test fun `a finished count is frozen`() = runTest {
        downloadThenDisconnect()
        val session = device.count(Kind.FULL)
        val payload = device.dao.session(session.id)?.payload

        assertFalse(device.dao.record(session.id, "CHR-100", "DEMO-1-CHR-100-10", -50))
        device.repository.finish(session.id)

        assertEquals(session.id, device.repository.start(Kind.FULL)?.id)
        assertEquals(payload, device.dao.session(session.id)?.payload)
        assertEquals(8, device.product("CHR-100").found)
    }

    @Test fun `nothing can be counted before the first download`() = runTest {
        server.close()
        assertEquals(SyncResult.RETRY, device.sync())
        assertNull(device.repository.start(Kind.FULL))
    }

    @Test fun `a new week does not disturb an open count`() = runTest {
        device.sync()
        device.scan(Kind.FULL, pulses = 5)
        server.week = "2026-01-26"
        server.products = listOf(Triple("NEW-1", "Another product", 1))

        assertEquals(SyncResult.DONE, device.sync())
        assertEquals("2026-01-19", device.dao.snapshot()?.weekOf)

        val session = device.count(Kind.FULL)
        assertEquals(SyncResult.DONE, device.sync())
        assertEquals("2026-01-26", device.dao.snapshot()?.weekOf)
        // Its upload was acknowledged and its week is over, so it leaves the device.
        assertNull(device.dao.session(session.id))
        assertEquals(session.id, server.imports["full"]?.id)
    }
}
