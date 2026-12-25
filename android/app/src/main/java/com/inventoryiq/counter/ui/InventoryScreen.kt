package com.inventoryiq.counter.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.inventoryiq.counter.R
import com.inventoryiq.counter.data.CountSession
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.data.ProductCount
import com.inventoryiq.counter.data.TagTotal
import com.inventoryiq.counter.sync.SyncStatus
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/** Two screens do not need a navigation library. The open count decides which one makes sense. */
@Composable
fun InventoryScreen(viewModel: InventoryViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val tags by viewModel.tags.collectAsStateWithLifecycle()
    val scanning by viewModel.scanning.collectAsStateWithLifecycle()
    var counting by rememberSaveable { mutableStateOf(false) }

    val open = state.open
    if (counting && open != null) {
        val leave = {
            if (scanning) viewModel.toggleScan()
            counting = false
        }
        BackHandler(onBack = leave)
        CountScreen(
            kind = open.kind,
            tags = tags,
            scanning = scanning,
            onToggleScan = viewModel::toggleScan,
            onFinish = {
                viewModel.finish()
                counting = false
            },
            onBack = leave,
        )
    } else {
        ProductsScreen(
            state = state,
            onSync = viewModel::sync,
            onDiscard = viewModel::discardRejected,
            onCount = {
                viewModel.start(it)
                counting = true
            },
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ProductsScreen(
    state: InventoryState,
    onSync: () -> Unit,
    onDiscard: (CountSession) -> Unit,
    onCount: (Kind) -> Unit,
) {
    var onlyMissing by rememberSaveable { mutableStateOf(false) }
    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(stringResource(R.string.app_name))
                        state.snapshot?.let {
                            Text(
                                stringResource(R.string.store_week, it.storeName, localDate(it.weekOf)),
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                },
            )
        },
        bottomBar = { state.next?.let { NextCountButton(it, state.open != null, onCount) } },
    ) { padding ->
        if (state.loading) return@Scaffold
        LazyColumn(Modifier.fillMaxSize().padding(padding)) {
            item { SyncCard(state, onSync) }
            state.rejected?.let { item { RejectedCard(it, onDiscard) } }
            if (state.snapshot == null) {
                item { Message(stringResource(R.string.no_data)) }
                return@LazyColumn
            }
            item {
                Row(Modifier.padding(horizontal = 16.dp), Arrangement.spacedBy(8.dp)) {
                    FilterChip(!onlyMissing, { onlyMissing = false }, { Text(stringResource(R.string.filter_all)) })
                    FilterChip(onlyMissing, { onlyMissing = true }, { Text(stringResource(R.string.filter_missing)) })
                }
            }
            if (onlyMissing && !state.counted) {
                item { Message(stringResource(R.string.count_first)) }
                return@LazyColumn
            }
            val shown = if (onlyMissing) state.products.filter { it.missing > 0 } else state.products
            if (shown.isEmpty()) item { Message(stringResource(R.string.nothing_missing)) }
            items(shown, key = { it.sku }) {
                ProductRow(it, state.counted)
                HorizontalDivider()
            }
        }
    }
}

@Composable
private fun NextCountButton(kind: Kind, resume: Boolean, onCount: (Kind) -> Unit) {
    val label = when (kind) {
        Kind.FULL -> if (resume) R.string.resume_full else R.string.start_full
        Kind.SEARCH -> if (resume) R.string.resume_search else R.string.start_search
    }
    Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
        Button(
            onClick = { onCount(kind) },
            modifier = Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp),
        ) { Text(stringResource(label)) }
    }
}

@Composable
private fun SyncCard(state: InventoryState, onSync: () -> Unit) {
    val detail = when (state.sync) {
        SyncStatus.RUNNING -> stringResource(R.string.sync_running)
        SyncStatus.WAITING_FOR_NETWORK -> stringResource(R.string.sync_waiting)
        SyncStatus.WILL_RETRY -> stringResource(R.string.sync_retry)
        SyncStatus.DENIED -> stringResource(R.string.sync_denied)
        SyncStatus.IDLE -> null
    }
    Card(
        Modifier.fillMaxWidth().padding(16.dp),
        colors = CardDefaults.cardColors(MaterialTheme.colorScheme.secondaryContainer),
    ) {
        Row(Modifier.padding(start = 16.dp, top = 8.dp, end = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite }) {
                if (state.pending > 0) {
                    Text(
                        pluralStringResource(R.plurals.sync_pending, state.pending, state.pending),
                        style = MaterialTheme.typography.titleMedium,
                    )
                } else if (detail == null && state.snapshot != null && state.rejected == null) {
                    Text(stringResource(R.string.sync_up_to_date), style = MaterialTheme.typography.titleMedium)
                }
                detail?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
            }
            TextButton(onSync, enabled = state.sync != SyncStatus.RUNNING) { Text(stringResource(R.string.sync_now)) }
        }
    }
}

@Composable
private fun RejectedCard(session: CountSession, onDiscard: (CountSession) -> Unit) {
    Card(
        Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 16.dp),
        colors = CardDefaults.cardColors(MaterialTheme.colorScheme.errorContainer),
    ) {
        Column(Modifier.padding(16.dp)) {
            val title = if (session.kind == Kind.FULL) R.string.full_count else R.string.search_count
            val reason = if (session.rejectionCode == 409) R.string.rejected_conflict else R.string.rejected_invalid
            Text(stringResource(title), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(reason))
            TextButton({ onDiscard(session) }) { Text(stringResource(R.string.discard_count)) }
        }
    }
}

@Composable
private fun ProductRow(product: ProductCount, counted: Boolean) {
    val status = when {
        !counted -> stringResource(R.string.product_not_counted)
        product.missing > 0 -> pluralStringResource(R.plurals.product_missing, product.missing, product.missing)
        product.extra > 0 -> pluralStringResource(R.plurals.product_extra, product.extra, product.extra)
        else -> stringResource(R.string.product_complete)
    }
    val detail = if (counted) {
        stringResource(R.string.product_expected_found, product.onHand, product.found)
    } else {
        stringResource(R.string.product_expected, product.onHand)
    }
    ListItem(
        supportingContent = { Text("${product.sku}\n$detail") },
        trailingContent = {
            Text(
                status,
                style = MaterialTheme.typography.labelLarge,
                color = if (counted && product.missing > 0) {
                    MaterialTheme.colorScheme.error
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
            )
        },
    ) { Text(product.name) }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CountScreen(
    kind: Kind,
    tags: List<TagTotal>,
    scanning: Boolean,
    onToggleScan: () -> Unit,
    onFinish: () -> Unit,
    onBack: () -> Unit,
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Text(stringResource(if (kind == Kind.FULL) R.string.full_count else R.string.search_count))
                },
                actions = { TextButton(onBack) { Text(stringResource(R.string.back)) } },
            )
        },
        bottomBar = {
            Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
                Row(
                    Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp),
                    Arrangement.spacedBy(12.dp),
                ) {
                    OutlinedButton(onToggleScan, Modifier.weight(1f)) {
                        Text(stringResource(if (scanning) R.string.pause else R.string.scan))
                    }
                    Button(onFinish, Modifier.weight(1f), enabled = tags.isNotEmpty() && !scanning) {
                        Text(stringResource(R.string.finish_count))
                    }
                }
            }
        },
    ) { padding ->
        LazyColumn(Modifier.fillMaxSize().padding(padding)) {
            item {
                Column(Modifier.padding(16.dp)) {
                    val reads = tags.sumOf { it.hits }
                    Text(
                        pluralStringResource(R.plurals.units_seen, tags.size, tags.size),
                        style = MaterialTheme.typography.displaySmall,
                    )
                    Text(pluralStringResource(R.plurals.reads_received, reads, reads))
                    Text(
                        stringResource(R.string.simulated_reader),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            items(tags, key = { it.epc }) {
                ListItem(
                    trailingContent = { Text(stringResource(R.string.tag_detail, it.hits, it.peakRssi)) },
                ) { Text(it.epc, fontFamily = FontFamily.Monospace) }
            }
        }
    }
}

@Composable
private fun Message(text: String) = Text(text, Modifier.padding(16.dp))

private fun localDate(iso: String): String =
    LocalDate.parse(iso).format(DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM))
