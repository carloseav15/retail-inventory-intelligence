package com.inventoryiq.counter

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.work.Configuration
import androidx.work.ListenableWorker
import androidx.work.WorkManager
import androidx.work.WorkerFactory
import androidx.work.WorkerParameters
import androidx.work.testing.SynchronousExecutor
import androidx.work.testing.WorkManagerTestInitHelper
import com.inventoryiq.counter.FakeServer.Fault
import com.inventoryiq.counter.data.CountState
import com.inventoryiq.counter.data.Kind
import com.inventoryiq.counter.sync.SyncStatus
import com.inventoryiq.counter.sync.SyncWorker
import com.inventoryiq.counter.sync.Synchronizer
import com.inventoryiq.counter.sync.WorkManagerScheduler
import kotlin.time.Duration.Companion.seconds
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** Runs the real worker through WorkManager with its network constraint. */
@RunWith(AndroidJUnit4::class)
class SyncWorkerTest {
    private val context = ApplicationProvider.getApplicationContext<Context>()
    private val server = FakeServer()
    private val device = Device(server.api())

    @Before fun setUp() {
        val factory = object : WorkerFactory() {
            override fun createWorker(
                appContext: Context,
                workerClassName: String,
                workerParameters: WorkerParameters,
            ): ListenableWorker = SyncWorker(appContext, workerParameters, Synchronizer(server.api(), device.dao))
        }
        WorkManagerTestInitHelper.initializeTestWorkManager(
            context,
            Configuration.Builder().setExecutor(SynchronousExecutor()).setWorkerFactory(factory).build(),
        )
    }

    @After fun tearDown() {
        WorkManagerTestInitHelper.closeWorkDatabase()
        device.close()
        server.close()
    }

    private fun connect() {
        val work = WorkManager.getInstance(context).getWorkInfosForUniqueWork(WorkManagerScheduler.NAME).get().last()
        checkNotNull(WorkManagerTestInitHelper.getTestDriver(context)).setAllConstraintsMet(work.id)
    }

    @Test fun `waits for a network and then uploads`() = runBlocking {
        device.sync()
        val full = device.count(Kind.FULL)
        val scheduler = WorkManagerScheduler(context)

        scheduler.request()
        assertEquals(SyncStatus.WAITING_FOR_NETWORK, scheduler.status.first())
        assertEquals(0, server.uploadedBodies.size)

        connect()
        withTimeout(10.seconds) { scheduler.status.first { it == SyncStatus.IDLE } }
        assertEquals(CountState.SYNCED, device.state(full))
    }

    @Test fun `keeps the work scheduled when the receipt is lost`() = runBlocking {
        device.sync()
        val full = device.count(Kind.FULL)
        server.fault = Fault.LOSE_RECEIPT
        val scheduler = WorkManagerScheduler(context)

        scheduler.request()
        connect()
        withTimeout(10.seconds) { scheduler.status.first { it == SyncStatus.WILL_RETRY } }
        assertEquals(CountState.READY, device.state(full))

        server.fault = null
        // Asking again replaces the waiting retry and reuses the same session.
        scheduler.request()
        connect()
        withTimeout(10.seconds) { scheduler.status.first { it == SyncStatus.IDLE } }
        assertEquals(CountState.SYNCED, device.state(full))
        assertEquals(1, server.imports.size)
    }

    @Test fun `denied access is reported instead of retried`() = runBlocking {
        device.sync()
        device.count(Kind.FULL)
        server.fault = Fault.DENY
        val scheduler = WorkManagerScheduler(context)
        scheduler.request()
        connect()
        withTimeout(10.seconds) { scheduler.status.first { it == SyncStatus.DENIED } }
        assertEquals(1, device.repository.sessions.first().count { it.state == CountState.READY })
    }
}
