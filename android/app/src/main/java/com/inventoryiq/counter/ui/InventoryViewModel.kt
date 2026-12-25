package com.inventoryiq.counter.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.inventoryiq.counter.data.CountRepository
import com.inventoryiq.counter.data.CountSession
import com.inventoryiq.counter.data.CountState
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.data.ProductCount
import com.inventoryiq.counter.data.Snapshot
import com.inventoryiq.counter.data.TagTotal
import com.inventoryiq.counter.sync.SyncStatus
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

data class InventoryState(
    val loading: Boolean = true,
    val snapshot: Snapshot? = null,
    val products: List<ProductCount> = emptyList(),
    val sessions: List<CountSession> = emptyList(),
    val sync: SyncStatus = SyncStatus.IDLE,
) {
    private fun current(kind: Kind) = sessions.find {
        it.kind == kind && it.weekOf == snapshot?.weekOf && it.storeId == snapshot.storeId
    }

    val open = Kind.entries.firstNotNullOfOrNull { kind ->
        current(kind)?.takeIf { it.state == CountState.COUNTING }
    }
    val pending = sessions.count { it.state == CountState.READY }
    val rejected = sessions.firstOrNull { it.state == CountState.REJECTED }

    /** Until a full count is finished nobody knows what is missing. */
    val counted = snapshot?.fullOnServer == true ||
        current(Kind.FULL)?.state in setOf(CountState.READY, CountState.SYNCED)

    /** The next thing this week allows: one full count, then one search if something is missing. */
    val next: Kind? = when {
        snapshot == null -> null
        open != null -> open.kind
        !counted -> Kind.FULL.takeIf { current(it) == null }
        snapshot.searchOnServer || current(Kind.SEARCH) != null -> null
        else -> Kind.SEARCH.takeIf { products.any { it.missing > 0 } }
    }
}

@HiltViewModel
class InventoryViewModel @Inject constructor(private val repository: CountRepository) : ViewModel() {
    val state: StateFlow<InventoryState> = combine(
        repository.snapshot,
        repository.products,
        repository.sessions,
        repository.syncStatus,
    ) { snapshot, products, sessions, sync -> InventoryState(false, snapshot, products, sessions, sync) }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), InventoryState())

    @OptIn(ExperimentalCoroutinesApi::class)
    val tags: StateFlow<List<TagTotal>> = state
        .map { it.open?.id }
        .distinctUntilChanged()
        .flatMapLatest { id -> id?.let(repository::tags) ?: flowOf(emptyList()) }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    private val _scanning = MutableStateFlow(false)
    val scanning: StateFlow<Boolean> = _scanning
    private var scan: Job? = null

    fun start(kind: Kind) {
        viewModelScope.launch { repository.start(kind) }
    }

    fun toggleScan() {
        if (scan?.isActive == true) {
            scan?.cancel()
            return
        }
        val session = state.value.open ?: return
        scan = viewModelScope.launch {
            _scanning.value = true
            try {
                repository.scan(session)
            } finally {
                _scanning.value = false
            }
        }
    }

    fun finish() {
        val session = state.value.open ?: return
        scan?.cancel()
        viewModelScope.launch { repository.finish(session.id) }
    }

    fun discardRejected(session: CountSession) {
        viewModelScope.launch { repository.discardRejected(session.id) }
    }

    fun sync() = repository.requestSync()
}
