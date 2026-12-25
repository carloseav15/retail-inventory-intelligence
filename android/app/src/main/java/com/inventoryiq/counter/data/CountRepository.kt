package com.inventoryiq.counter.data

import com.inventoryiq.counter.reader.TagReader
import com.inventoryiq.counter.sync.SyncScheduler
import java.util.UUID
import javax.inject.Inject
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.takeWhile

/** Everything here works from the local database. Only [SyncScheduler] ever needs a network. */
class CountRepository @Inject constructor(
    private val dao: InventoryDao,
    private val reader: TagReader,
    private val scheduler: SyncScheduler,
) {
    val snapshot = dao.watchSnapshot()
    val products = dao.watchProducts()
    val sessions = dao.watchSessions()
    val syncStatus = scheduler.status

    fun tags(sessionId: String) = dao.watchTags(sessionId)

    suspend fun start(kind: Kind): CountSession? {
        val cut = dao.snapshot() ?: return null
        val id = "DEMO-" + UUID.randomUUID().toString().uppercase()
        return dao.startOrResume(CountSession(id, cut.storeId, cut.weekOf, kind))
    }

    /** Runs until the reader has nothing else to say, the caller cancels or the count closes. */
    suspend fun scan(session: CountSession) {
        reader.reads(session.storeId, session.kind, dao.readCount(session.id))
            .takeWhile { dao.record(session.id, it.sku, it.epc, it.rssi) }
            .collect()
    }

    suspend fun finish(sessionId: String) {
        dao.finish(sessionId)
        scheduler.request()
    }

    suspend fun discardRejected(sessionId: String) {
        dao.discardRejected(sessionId)
        scheduler.request()
    }

    fun requestSync() = scheduler.request()
}
