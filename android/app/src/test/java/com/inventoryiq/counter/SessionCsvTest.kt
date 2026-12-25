package com.inventoryiq.counter

import com.inventoryiq.counter.data.CountSession
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.data.TagTotal
import com.inventoryiq.counter.data.sessionCsv
import com.inventoryiq.counter.reader.SimulatedReader
import java.io.File
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

/** The simulated reader and the CSV must reproduce the files the backend tests already use. */
class SessionCsvTest {
    private val skus = listOf("CHR-100", "CUS-500", "LAN-400", "PLN-600", "TBL-200", "UMB-300")

    @Test fun `full count matches the shared example`() = check(Kind.FULL)

    @Test fun `search matches the shared example`() = check(Kind.SEARCH)

    private fun check(kind: Kind) = runTest {
        val id = "DEMO-${kind.name}-01"
        val tags = SimulatedReader().reads(1, kind, 0).toList().groupBy { it.epc }.map { (epc, reads) ->
            TagTotal(id, epc, reads.first().sku, reads.size, reads.maxOf { it.rssi })
        }
        val csv = sessionCsv(CountSession(id, 1, "2026-01-19", kind), tags, skus)
        // Row order carries no meaning in the contract.
        assertEquals(
            File("../../examples/${kind.wire}.csv").readLines().sorted(),
            csv.trim().lines().sorted(),
        )
    }
}
