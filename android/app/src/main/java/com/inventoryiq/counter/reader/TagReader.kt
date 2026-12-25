package com.inventoryiq.counter.reader

import com.inventoryiq.counter.data.Kind
import javax.inject.Inject
import kotlin.math.abs
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow

data class TagRead(val sku: String, val epc: String, val rssi: Int)

/** The seam where a hardware reader would go. This project only has the simulated one. */
interface TagReader {
    /** [alreadyRead] lets a resumed count continue instead of repeating saved pulses. */
    fun reads(storeId: Int, kind: Kind, alreadyRead: Int): Flow<TagRead>
}

/**
 * Replays a fixed script that matches examples/full.csv and examples/search.csv. The full count
 * sees chairs 1 to 8. The search sees chair 8 again and finds chair 9. Chair 10 stays missing.
 */
class SimulatedReader @Inject constructor() : TagReader {
    private data class Unit(val number: Int, val hits: Int, val peak: Int)

    private val full = listOf(
        Unit(1, 4, -63), Unit(2, 3, -59), Unit(3, 7, -69), Unit(4, 2, -56),
        Unit(5, 5, -51), Unit(6, 1, -72), Unit(7, 2, -63), Unit(8, 3, -68),
    )
    private val search = listOf(Unit(8, 3, -58), Unit(9, 6, -49))

    override fun reads(storeId: Int, kind: Kind, alreadyRead: Int): Flow<TagRead> = flow {
        val script = if (kind == Kind.FULL) full else search
        script
            .flatMap { unit -> List(unit.hits) { unit to unit.peak - abs(it - unit.hits / 2) } }
            .drop(alreadyRead)
            .forEach { (unit, rssi) ->
                delay(PULSE_MS)
                emit(TagRead("CHR-100", "DEMO-$storeId-CHR-100-${unit.number}", rssi))
            }
    }

    private companion object {
        const val PULSE_MS = 120L
    }
}
