package com.inventoryiq.counter

import androidx.test.core.app.ApplicationProvider
import com.inventoryiq.counter.data.CountRepository
import com.inventoryiq.counter.data.CountSession
import com.inventoryiq.counter.data.InventoryDatabase
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.data.ProductCount
import com.inventoryiq.counter.reader.SimulatedReader
import com.inventoryiq.counter.reader.TagReader
import com.inventoryiq.counter.sync.InventoryApi
import com.inventoryiq.counter.sync.SyncScheduler
import com.inventoryiq.counter.sync.SyncStatus
import com.inventoryiq.counter.sync.Synchronizer
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.take

class FakeScheduler : SyncScheduler {
    override val status = MutableStateFlow(SyncStatus.IDLE)
    var requests = 0

    override fun request() {
        requests++
    }

    override fun ensureScheduled() = request()
}

/** A handheld with a real database file, so [restart] behaves like a killed process. */
class Device(private val api: InventoryApi, private val reader: TagReader = SimulatedReader()) : AutoCloseable {
    val scheduler = FakeScheduler()
    private var database = open()
    val dao get() = database.dao()
    val repository get() = CountRepository(dao, reader, scheduler)

    suspend fun sync() = Synchronizer(api, dao).run()

    fun restart() {
        database.close()
        database = open()
    }

    /** Reads [pulses] pulses, or all of them, without closing the count. */
    suspend fun scan(kind: Kind, pulses: Int? = null): CountSession {
        val session = checkNotNull(repository.start(kind))
        val limited = if (pulses == null) reader else object : TagReader {
            override fun reads(storeId: Int, kind: Kind, alreadyRead: Int) =
                reader.reads(storeId, kind, alreadyRead).take(pulses)
        }
        CountRepository(dao, limited, scheduler).scan(session)
        return session
    }

    suspend fun count(kind: Kind) = scan(kind).also { repository.finish(it.id) }

    suspend fun product(sku: String): ProductCount = repository.products.first().single { it.sku == sku }

    suspend fun state(session: CountSession) = checkNotNull(dao.session(session.id)).state

    override fun close() = database.close()

    private fun open() = InventoryDatabase.open(ApplicationProvider.getApplicationContext())
}
