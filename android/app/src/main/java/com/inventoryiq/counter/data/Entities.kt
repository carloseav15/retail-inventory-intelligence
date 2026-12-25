package com.inventoryiq.counter.data

import androidx.room3.Entity
import androidx.room3.ForeignKey
import androidx.room3.Index
import androidx.room3.PrimaryKey

/** The API accepts one full count and one follow-up search per store and week. */
enum class Kind(val wire: String) { FULL("full"), SEARCH("search") }

enum class CountState {
    /** Still open. Reads can be added. */
    COUNTING,

    /** Finished and frozen. Waiting for the server to acknowledge it. */
    READY,

    /** Acknowledged by the server. */
    SYNCED,

    /** The server understood the count and refused it. Resending would not help. */
    REJECTED,
}

/** The store and week the device last downloaded, plus what the server already had. */
@Entity(tableName = "snapshots")
data class Snapshot(
    @PrimaryKey val storeId: Int,
    val storeName: String,
    val weekOf: String,
    val fullOnServer: Boolean,
    val searchOnServer: Boolean,
)

@Entity(tableName = "products")
data class Product(@PrimaryKey val sku: String, val name: String, val onHand: Int)

/** Tags other sessions already verified this week, so a repeated read is never counted twice. */
@Entity(tableName = "server_tags")
data class ServerTag(@PrimaryKey val epc: String, val sku: String)

/**
 * [id] is created once on the device and travels with every retry. The server uses it to
 * recognize a replay. [payload] is written when the count finishes, so all retries are identical.
 */
@Entity(
    tableName = "count_sessions",
    indices = [Index("storeId", "weekOf", "kind", unique = true)],
)
data class CountSession(
    @PrimaryKey val id: String,
    val storeId: Int,
    val weekOf: String,
    val kind: Kind,
    val state: CountState = CountState.COUNTING,
    val payload: String? = null,
    val rejectionCode: Int? = null,
)

/** One row per tag and session. Repeated pulses raise [hits], never the unit count. */
@Entity(
    tableName = "tag_reads",
    primaryKeys = ["sessionId", "epc"],
    foreignKeys = [
        ForeignKey(CountSession::class, ["id"], ["sessionId"], onDelete = ForeignKey.CASCADE),
    ],
)
data class TagTotal(
    val sessionId: String,
    val epc: String,
    val sku: String,
    val hits: Int,
    val peakRssi: Int,
)

/** [found] counts distinct tags across the server and this device. */
data class ProductCount(val sku: String, val name: String, val onHand: Int, val found: Int) {
    val missing get() = (onHand - found).coerceAtLeast(0)
    val extra get() = (found - onHand).coerceAtLeast(0)
}
