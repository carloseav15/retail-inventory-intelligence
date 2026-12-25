package com.inventoryiq.counter.sync

import java.util.concurrent.TimeUnit
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.RequestBody
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

@Serializable
data class StoreDto(@SerialName("store_id") val storeId: Int, val name: String)

@Serializable
data class PageDto<T>(val records: List<T>, @SerialName("next_offset") val nextOffset: Int? = null)

@Serializable
data class InventoryDto(
    @SerialName("week_of") val weekOf: String,
    val sku: String,
    val product: String,
    @SerialName("on_hand") val onHand: Int,
)

@Serializable
data class SessionDto(val kind: String)

@Serializable
data class ReadingDto(val sku: String, val epc: String)

@Serializable
data class ReceiptDto(
    val status: String,
    @SerialName("session_id") val sessionId: String,
    @SerialName("store_id") val storeId: Int,
    @SerialName("week_of") val weekOf: String,
    val kind: String,
    @SerialName("unique_tags") val uniqueTags: Int,
    @SerialName("total_reads") val totalReads: Int,
)

interface InventoryApi {
    @GET("stores")
    suspend fun stores(): List<StoreDto>

    @GET("stores/{store}/inventory")
    suspend fun inventory(
        @Path("store") store: Int,
        @Query("offset") offset: Int,
        @Query("limit") limit: Int = PAGE,
    ): PageDto<InventoryDto>

    @GET("stores/{store}/sessions")
    suspend fun sessions(@Path("store") store: Int, @Query("week_of") weekOf: String): PageDto<SessionDto>

    @GET("stores/{store}/readings")
    suspend fun readings(
        @Path("store") store: Int,
        @Query("week_of") weekOf: String,
        @Query("offset") offset: Int,
        @Query("limit") limit: Int = PAGE,
    ): PageDto<ReadingDto>

    @POST("stores/{store}/imports")
    suspend fun import(@Path("store") store: Int, @Body csv: RequestBody): Response<ReceiptDto>

    companion object {
        private const val PAGE = 100

        /** Reading and importing need different tokens. The API refuses one used for the other. */
        fun create(
            url: String,
            readKey: String,
            importKey: String,
            vararg interceptors: Interceptor,
        ): InventoryApi {
            val client = OkHttpClient.Builder()
                .callTimeout(30, TimeUnit.SECONDS)
                .followRedirects(false)
                .addInterceptor { chain ->
                    val key = if (chain.request().method == "POST") importKey else readKey
                    chain.proceed(chain.request().newBuilder().header("Authorization", "Bearer $key").build())
                }
                .apply { interceptors.forEach(::addInterceptor) }
                .build()
            val json = Json { ignoreUnknownKeys = true }
            return Retrofit.Builder()
                .baseUrl(url)
                .client(client)
                .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
                .build()
                .create(InventoryApi::class.java)
        }
    }
}
