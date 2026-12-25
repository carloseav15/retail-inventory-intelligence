package com.inventoryiq.counter

import android.app.Application
import android.content.Context
import androidx.hilt.work.HiltWorkerFactory
import androidx.work.Configuration
import com.inventoryiq.counter.data.InventoryDatabase
import com.inventoryiq.counter.reader.SimulatedReader
import com.inventoryiq.counter.reader.TagReader
import com.inventoryiq.counter.sync.InventoryApi
import com.inventoryiq.counter.sync.SyncScheduler
import com.inventoryiq.counter.sync.WorkManagerScheduler
import dagger.Binds
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.HiltAndroidApp
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import javax.inject.Inject
import javax.inject.Singleton

@HiltAndroidApp
class InventoryApp : Application(), Configuration.Provider {
    @Inject lateinit var workerFactory: HiltWorkerFactory

    @Inject lateinit var scheduler: SyncScheduler

    override val workManagerConfiguration: Configuration
        get() = Configuration.Builder().setWorkerFactory(workerFactory).build()

    /** Covers a process that died after saving a count but before scheduling its upload. */
    override fun onCreate() {
        super.onCreate()
        scheduler.ensureScheduled()
    }
}

@Module
@InstallIn(SingletonComponent::class)
abstract class AppModule {
    @Binds
    abstract fun reader(reader: SimulatedReader): TagReader

    @Binds
    @Singleton
    abstract fun scheduler(scheduler: WorkManagerScheduler): SyncScheduler

    companion object {
        @Provides
        @Singleton
        fun database(@ApplicationContext context: Context) = InventoryDatabase.open(context)

        @Provides
        fun dao(database: InventoryDatabase) = database.dao()

        @Provides
        @Singleton
        fun api() = InventoryApi.create(BuildConfig.API_URL, BuildConfig.READ_KEY, BuildConfig.IMPORT_KEY)
    }
}
