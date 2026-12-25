package com.inventoryiq.counter

import androidx.test.ext.junit.runners.AndroidJUnit4
import com.inventoryiq.counter.data.CountState
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.sync.InventoryApi
import com.inventoryiq.counter.sync.SyncResult
import java.io.IOException
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.runBlocking
import okhttp3.Interceptor
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

/** Runs against the real FastAPI and PostgreSQL that `android_demo.py --check` starts. */
@RunWith(AndroidJUnit4::class)
class LiveApiTest {
    @Test fun `every lost receipt is recovered as unchanged`() = runBlocking {
        val url = System.getenv("IQ_TEST_URL")
        assumeTrue("Run python android_demo.py --check", url != null)

        val imported = AtomicInteger()
        val unchanged = AtomicInteger()
        // The server commits each new count and then the connection drops before the app knows.
        val loseFirstReceipts = Interceptor { chain ->
            val response = chain.proceed(chain.request())
            if (chain.request().method == "POST" && response.isSuccessful) {
                val body = response.peekBody(10_000).string()
                if ("\"unchanged\"" in body) unchanged.incrementAndGet()
                if ("\"imported\"" in body) {
                    imported.incrementAndGet()
                    response.close()
                    throw IOException("Connection lost")
                }
            }
            response
        }
        val api = InventoryApi.create(
            "$url/",
            checkNotNull(System.getenv("IQ_READ_KEY")),
            checkNotNull(System.getenv("IQ_IMPORT_KEY")),
            loseFirstReceipts,
        )
        Device(api).use { device ->
            assertEquals(SyncResult.DONE, device.sync())
            assertEquals(10, device.product("CHR-100").onHand)
            val full = device.count(Kind.FULL)
            val search = device.count(Kind.SEARCH)

            assertEquals(SyncResult.RETRY, device.sync())
            device.restart()
            assertEquals(SyncResult.RETRY, device.sync())
            assertEquals(CountState.SYNCED, device.state(full))
            assertEquals(CountState.READY, device.state(search))
            device.restart()
            assertEquals(SyncResult.DONE, device.sync())

            assertEquals(CountState.SYNCED, device.state(search))
            assertEquals(9, device.product("CHR-100").found)
            assertEquals(1, device.product("CHR-100").missing)
        }
        assertEquals(2, imported.get())
        assertEquals(2, unchanged.get())
    }
}
