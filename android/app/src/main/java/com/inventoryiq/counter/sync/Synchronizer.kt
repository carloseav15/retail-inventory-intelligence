package com.inventoryiq.counter.sync

import com.inventoryiq.counter.data.CountSession
import com.inventoryiq.counter.data.InventoryDao
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.data.Product
import com.inventoryiq.counter.data.ServerTag
import com.inventoryiq.counter.data.Snapshot
import java.io.IOException
import javax.inject.Inject
import kotlinx.serialization.SerializationException
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import retrofit2.HttpException

enum class SyncResult {
    DONE,

    /** The connection or the server failed. Trying again later can work. */
    RETRY,

    /** The server refused this device. Counts stay saved until someone fixes the access. */
    DENIED,
}

/**
 * Uploads finished counts, then downloads the current week. A count leaves the queue only after
 * a receipt that describes it. Losing the receipt is safe: the next attempt sends the same bytes
 * with the same session ID and the server answers "unchanged".
 */
class Synchronizer @Inject constructor(private val api: InventoryApi, private val dao: InventoryDao) {

    suspend fun run(): SyncResult = try {
        while (true) upload(dao.nextToUpload() ?: break)
        download()
        SyncResult.DONE
    } catch (_: IOException) {
        SyncResult.RETRY
    } catch (_: SerializationException) {
        SyncResult.RETRY
    } catch (error: HttpException) {
        if (error.code() in TEMPORARY || error.code() >= 500) SyncResult.RETRY else SyncResult.DENIED
    }

    private suspend fun upload(session: CountSession) {
        val csv = checkNotNull(session.payload)
        // A byte body keeps the media type exactly text/csv.
        val response = api.import(session.storeId, csv.toByteArray().toRequestBody("text/csv".toMediaType()))
        val receipt = response.body()
        when {
            response.isSuccessful && receipt != null && receipt.describes(session) -> dao.markSynced(session.id)
            response.isSuccessful -> throw IOException("The receipt does not match the count")
            // Conflict and invalid content are verdicts about the count, not about the connection.
            response.code() == 409 || response.code() == 422 -> dao.markRejected(session.id, response.code())
            else -> throw HttpException(response)
        }
    }

    private suspend fun ReceiptDto.describes(session: CountSession): Boolean {
        val tags = dao.tags(session.id)
        return status in setOf("imported", "unchanged") &&
            sessionId == session.id &&
            storeId == session.storeId &&
            weekOf == session.weekOf &&
            kind == session.kind.wire &&
            uniqueTags == tags.size &&
            totalReads == tags.sumOf { it.hits }
    }

    private suspend fun download() {
        val store = api.stores().firstOrNull() ?: return
        val stock = allPages { api.inventory(store.storeId, it) }
        val week = stock.firstOrNull()?.weekOf ?: return
        val kinds = api.sessions(store.storeId, week).records.map { it.kind }
        val tags = allPages { api.readings(store.storeId, week, it) }
        dao.replaceSnapshot(
            Snapshot(store.storeId, store.name, week, Kind.FULL.wire in kinds, Kind.SEARCH.wire in kinds),
            stock.map { Product(it.sku, it.product, it.onHand) },
            tags.map { ServerTag(it.epc, it.sku) }.distinct(),
        )
    }

    private suspend fun <T> allPages(load: suspend (Int) -> PageDto<T>): List<T> = buildList {
        var offset: Int? = 0
        while (offset != null) {
            val page = load(offset)
            addAll(page.records)
            offset = page.nextOffset
        }
    }

    private companion object {
        val TEMPORARY = setOf(408, 429)
    }
}
