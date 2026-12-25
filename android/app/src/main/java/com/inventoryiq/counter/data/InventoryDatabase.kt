package com.inventoryiq.counter.data

import android.content.Context
import androidx.room3.Dao
import androidx.room3.Database
import androidx.room3.Insert
import androidx.room3.OnConflictStrategy
import androidx.room3.Query
import androidx.room3.Room
import androidx.room3.RoomDatabase
import androidx.room3.Transaction
import androidx.sqlite.driver.AndroidSQLiteDriver
import kotlinx.coroutines.flow.Flow

@Database(
    entities = [Snapshot::class, Product::class, ServerTag::class, CountSession::class, TagTotal::class],
    version = 1,
)
abstract class InventoryDatabase : RoomDatabase() {
    abstract fun dao(): InventoryDao

    companion object {
        fun open(context: Context, name: String = "inventory.db"): InventoryDatabase =
            Room.databaseBuilder<InventoryDatabase>(context, name)
                .setDriver(AndroidSQLiteDriver())
                .build()
    }
}

@Dao
abstract class InventoryDao {
    @Query("SELECT * FROM snapshots LIMIT 1")
    abstract fun watchSnapshot(): Flow<Snapshot?>

    @Query("SELECT * FROM snapshots LIMIT 1")
    abstract suspend fun snapshot(): Snapshot?

    // UNION removes tags seen by more than one session. Rejected counts are not evidence.
    @Query(
        """
        SELECT p.sku, p.name, p.onHand, COUNT(seen.epc) AS found
        FROM products p LEFT JOIN (
            SELECT sku, epc FROM server_tags
            UNION
            SELECT t.sku, t.epc FROM tag_reads t
            JOIN count_sessions c ON c.id = t.sessionId
            JOIN snapshots s ON s.storeId = c.storeId AND s.weekOf = c.weekOf
            WHERE c.state != 'REJECTED'
        ) seen ON seen.sku = p.sku
        GROUP BY p.sku ORDER BY p.sku
        """,
    )
    abstract fun watchProducts(): Flow<List<ProductCount>>

    @Query("SELECT * FROM count_sessions ORDER BY weekOf, kind")
    abstract fun watchSessions(): Flow<List<CountSession>>

    @Query("SELECT * FROM tag_reads WHERE sessionId = :sessionId ORDER BY sku, length(epc), epc")
    abstract fun watchTags(sessionId: String): Flow<List<TagTotal>>

    @Query("SELECT * FROM tag_reads WHERE sessionId = :sessionId ORDER BY sku, length(epc), epc")
    abstract suspend fun tags(sessionId: String): List<TagTotal>

    @Query("SELECT * FROM count_sessions WHERE id = :id")
    abstract suspend fun session(id: String): CountSession?

    @Query("SELECT * FROM count_sessions WHERE storeId = :storeId AND weekOf = :weekOf AND kind = :kind")
    abstract suspend fun session(storeId: Int, weekOf: String, kind: Kind): CountSession?

    /** The server needs the full count first, so a refused one holds back that week's search. */
    @Query(
        """
        SELECT * FROM count_sessions c WHERE state = 'READY' AND NOT EXISTS (
            SELECT 1 FROM count_sessions r WHERE r.storeId = c.storeId
            AND r.weekOf = c.weekOf AND r.state = 'REJECTED')
        ORDER BY weekOf, kind LIMIT 1
        """,
    )
    abstract suspend fun nextToUpload(): CountSession?

    @Query("SELECT COALESCE(SUM(hits), 0) FROM tag_reads WHERE sessionId = :sessionId")
    abstract suspend fun readCount(sessionId: String): Int

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    protected abstract suspend fun insert(session: CountSession)

    /** Returns the open or finished session for this cut. Starting twice cannot create two. */
    @Transaction
    open suspend fun startOrResume(session: CountSession): CountSession {
        insert(session)
        return checkNotNull(session(session.storeId, session.weekOf, session.kind))
    }

    @Insert
    protected abstract suspend fun insert(tag: TagTotal)

    @Query(
        "UPDATE tag_reads SET hits = hits + 1, peakRssi = MAX(peakRssi, :rssi) " +
            "WHERE sessionId = :sessionId AND epc = :epc",
    )
    protected abstract suspend fun raise(sessionId: String, epc: String, rssi: Int): Int

    /** Saves a pulse as it happens. A finished count ignores late reads. */
    @Transaction
    open suspend fun record(sessionId: String, sku: String, epc: String, rssi: Int): Boolean {
        if (session(sessionId)?.state != CountState.COUNTING) return false
        if (raise(sessionId, epc, rssi) == 0) insert(TagTotal(sessionId, epc, sku, 1, rssi))
        return true
    }

    @Query("SELECT sku FROM products ORDER BY sku")
    protected abstract suspend fun skus(): List<String>

    @Query("UPDATE count_sessions SET state = 'READY', payload = :payload WHERE id = :id AND state = 'COUNTING'")
    protected abstract suspend fun freeze(id: String, payload: String)

    @Transaction
    open suspend fun finish(id: String) {
        val session = session(id)?.takeIf { it.state == CountState.COUNTING } ?: return
        val tags = tags(id)
        if (tags.isNotEmpty()) freeze(id, sessionCsv(session, tags, skus()))
    }

    @Query("UPDATE count_sessions SET state = 'SYNCED' WHERE id = :id AND state = 'READY'")
    abstract suspend fun markSynced(id: String)

    @Query("UPDATE count_sessions SET state = 'REJECTED', rejectionCode = :code WHERE id = :id AND state = 'READY'")
    abstract suspend fun markRejected(id: String, code: Int)

    @Query("DELETE FROM count_sessions WHERE id = :id AND state = 'REJECTED'")
    abstract suspend fun discardRejected(id: String)

    @Query("SELECT EXISTS(SELECT 1 FROM count_sessions WHERE state = 'COUNTING')")
    protected abstract suspend fun hasOpenCount(): Boolean

    @Query("DELETE FROM snapshots")
    protected abstract suspend fun clearSnapshots()

    @Query("DELETE FROM products")
    protected abstract suspend fun clearProducts()

    @Query("DELETE FROM server_tags")
    protected abstract suspend fun clearServerTags()

    @Query("DELETE FROM count_sessions WHERE state = 'SYNCED' AND weekOf != :weekOf")
    protected abstract suspend fun pruneSynced(weekOf: String)

    @Insert
    protected abstract suspend fun insert(snapshot: Snapshot)

    @Insert
    protected abstract suspend fun insertProducts(products: List<Product>)

    @Insert
    protected abstract suspend fun insertServerTags(tags: List<ServerTag>)

    /** Swaps the download in one step. An open count keeps the product list it started with. */
    @Transaction
    open suspend fun replaceSnapshot(snapshot: Snapshot, products: List<Product>, tags: List<ServerTag>) {
        if (hasOpenCount()) return
        clearSnapshots()
        clearProducts()
        clearServerTags()
        pruneSynced(snapshot.weekOf)
        insert(snapshot)
        insertProducts(products)
        insertServerTags(tags)
    }
}
