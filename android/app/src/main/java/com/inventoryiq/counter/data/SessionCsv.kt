package com.inventoryiq.counter.data

/**
 * Builds the file POST /stores/{id}/imports expects. A full count must mention every product,
 * so the ones without reads get an explicit zero row. A search lists only what it saw.
 */
fun sessionCsv(session: CountSession, tags: List<TagTotal>, skus: List<String>): String {
    val prefix = "${session.id},${session.storeId},${session.weekOf},${session.kind.wire}"
    return buildString {
        appendLine("session_id,store_id,week_of,kind,sku,epc,read_count,peak_rssi")
        tags.forEach { appendLine("$prefix,${it.sku},${it.epc},${it.hits},${it.peakRssi}") }
        if (session.kind == Kind.FULL) {
            (skus - tags.map { it.sku }.toSet()).forEach { appendLine("$prefix,$it,,0,") }
        }
    }
}
