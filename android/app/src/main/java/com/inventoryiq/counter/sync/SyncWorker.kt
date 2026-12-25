package com.inventoryiq.counter.sync

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkInfo
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dagger.hilt.android.qualifiers.ApplicationContext
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

@HiltWorker
class SyncWorker @AssistedInject constructor(
    @Assisted context: Context,
    @Assisted parameters: WorkerParameters,
    private val synchronizer: Synchronizer,
) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result = when (synchronizer.run()) {
        SyncResult.DONE -> Result.success()
        SyncResult.RETRY -> Result.retry()
        SyncResult.DENIED -> Result.failure()
    }
}

enum class SyncStatus { IDLE, WAITING_FOR_NETWORK, RUNNING, WILL_RETRY, DENIED }

interface SyncScheduler {
    val status: Flow<SyncStatus>

    /** Syncs as soon as there is a network. */
    fun request()

    /** Makes sure something is scheduled without disturbing a retry that is already waiting. */
    fun ensureScheduled()
}

class WorkManagerScheduler @Inject constructor(@ApplicationContext context: Context) : SyncScheduler {
    private val work = WorkManager.getInstance(context)

    override val status = work.getWorkInfosForUniqueWorkFlow(NAME).map { it.lastOrNull().toStatus() }

    /**
     * REPLACE makes a new request skip any pending backoff. It may cancel an upload in flight,
     * which is safe because the replacement resends the same session ID.
     */
    override fun request() = enqueue(ExistingWorkPolicy.REPLACE)

    override fun ensureScheduled() = enqueue(ExistingWorkPolicy.KEEP)

    private fun enqueue(policy: ExistingWorkPolicy) {
        val request = OneTimeWorkRequestBuilder<SyncWorker>()
            .setConstraints(Constraints(requiredNetworkType = NetworkType.CONNECTED))
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 10, TimeUnit.SECONDS)
            .build()
        work.enqueueUniqueWork(NAME, policy, request)
    }

    private fun WorkInfo?.toStatus() = when (this?.state) {
        WorkInfo.State.RUNNING -> SyncStatus.RUNNING
        WorkInfo.State.FAILED -> SyncStatus.DENIED
        WorkInfo.State.ENQUEUED, WorkInfo.State.BLOCKED ->
            if (runAttemptCount == 0) SyncStatus.WAITING_FOR_NETWORK else SyncStatus.WILL_RETRY
        WorkInfo.State.SUCCEEDED, WorkInfo.State.CANCELLED, null -> SyncStatus.IDLE
    }

    companion object {
        const val NAME = "sync"
    }
}
