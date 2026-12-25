package com.inventoryiq.counter

import com.inventoryiq.counter.sync.InventoryApi
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import mockwebserver3.SocketEffect

/**
 * Follows the import rules of app/rfid.py closely enough to detect duplicates: one session per
 * store, week and kind, "unchanged" for an identical replay and 409 for anything else.
 */
class FakeServer : AutoCloseable {
    enum class Fault { LOSE_REQUEST, LOSE_RECEIPT, UNAVAILABLE, DENY, INVALID }

    data class Import(val id: String, val rows: Set<List<String>>)

    private val server = MockWebServer()

    /** Lasts until a test clears it, because OkHttp repairs a single dropped connection by itself. */
    @Volatile var fault: Fault? = null

    val imports = linkedMapOf<String, Import>()
    val uploadedBodies = mutableListOf<String>()
    var products = listOf(Triple("CHR-100", "Desk chair", 10), Triple("TBL-200", "Table", 0))
    var week = "2026-01-19"

    init {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = synchronized(this@FakeServer) {
                val path = request.url.encodedPath
                if (request.method == "POST") return upload(request)
                check(request.headers["Authorization"] == "Bearer read") { "Wrong token for a read" }
                val body = when (path) {
                    "/stores" -> """[{"store_id":1,"name":"Demo store 1"}]"""
                    "/stores/1/inventory" -> page(
                        products.map { (sku, name, onHand) ->
                            """{"store_id":1,"week_of":"$week","sku":"$sku","product":"$name","on_hand":$onHand}"""
                        },
                        request,
                    )
                    "/stores/1/sessions" -> page(imports.keys.map { """{"kind":"$it"}""" }, request)
                    "/stores/1/readings" -> page(
                        imports.values.flatMap { it.rows }.filter { it[5].isNotEmpty() }
                            .map { """{"sku":"${it[4]}","epc":"${it[5]}"}""" },
                        request,
                    )
                    else -> error("Unexpected request to $path")
                }
                json(200, body)
            }
        }
        server.start()
    }

    fun api(): InventoryApi = InventoryApi.create(server.url("/").toString(), "read", "import")

    override fun close() = server.close()

    private fun upload(request: RecordedRequest): MockResponse {
        check(request.headers["Authorization"] == "Bearer import") { "Wrong token for an upload" }
        check(request.headers["Content-Type"] == "text/csv")
        val fault = fault
        when (fault) {
            Fault.LOSE_REQUEST -> return dropped()
            Fault.UNAVAILABLE -> return json(503, """{"detail":"Database unavailable"}""")
            Fault.DENY -> return json(403, """{"detail":"Import not allowed"}""")
            Fault.INVALID -> return json(422, """{"detail":"Unknown EPC"}""")
            else -> Unit
        }
        val body = checkNotNull(request.body).utf8()
        uploadedBodies += body
        val rows = body.trim().lines().drop(1).map { it.split(",") }.toSet()
        val id = rows.first()[0]
        val kind = rows.first()[3]
        val sent = Import(id, rows)
        val saved = imports[kind]
        if (kind == "search" && "full" !in imports || saved != null && saved != sent) {
            return json(409, """{"detail":"Conflict"}""")
        }
        imports[kind] = sent
        if (fault == Fault.LOSE_RECEIPT) return dropped()
        val tags = rows.filter { it[5].isNotEmpty() }
        return json(
            200,
            """{"status":"${if (saved == null) "imported" else "unchanged"}","store_id":1,"week_of":"${rows.first()[2]}",
            "kind":"$kind","session_id":"$id","unique_tags":${tags.size},
            "total_reads":${tags.sumOf { it[6].toInt() }},"duplicate_rows":0}""",
        )
    }

    private fun page(records: List<String>, request: RecordedRequest): String {
        val offset = request.url.queryParameter("offset")?.toInt() ?: 0
        val limit = request.url.queryParameter("limit")?.toInt() ?: 20
        val next = (offset + limit).takeIf { it < records.size }
        return """{"records":[${records.drop(offset).take(limit).joinToString()}],"next_offset":$next}"""
    }

    private fun json(code: Int, body: String) =
        MockResponse.Builder().code(code).setHeader("Content-Type", "application/json").body(body).build()

    private fun dropped() = MockResponse.Builder().onResponseStart(SocketEffect.ShutdownConnection).build()
}
