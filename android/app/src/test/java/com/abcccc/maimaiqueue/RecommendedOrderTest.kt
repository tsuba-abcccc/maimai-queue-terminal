package com.abcccc.maimaiqueue

import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import kotlin.math.abs
import kotlin.math.max
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class RecommendedOrderTest {
    private val china = ZoneId.of("Asia/Shanghai")

    /** Monday 2026-11-02 is week 0; [weekday] 1 is Monday. */
    private fun at(week: Int, weekday: Int, hour: Int, minute: Int = 0): Long =
        LocalDateTime.of(2026, 11, 2, hour, minute)
            .plusDays(week * 7L + (weekday - 1)).atZone(china).toInstant().toEpochMilli()

    private val fridayEvening = at(6, 5, 19)

    private fun profile(
        id: String,
        used: List<Long> = emptyList(),
        createdAtMillis: Long = at(0, 1, 12),
        lastUsedAtMillis: Long? = used.maxOrNull()
    ) = PlayerProfile(
        id = id,
        nickname = id,
        gender = PlayerGender.UNDISCLOSED,
        defaultPreference = ProfilePlayPreference.OPEN_TO_JOIN,
        usageCount = used.size,
        lastUsedAtMillis = lastUsedAtMillis,
        recentUsageAtMillis = used,
        createdAtMillis = createdAtMillis
    )

    private fun scores(vararg profiles: PlayerProfile, recent: List<RecentRegistration> = emptyList()) =
        recommendedOrderScores(profiles.toList(), fridayEvening, recent, china)

    @Test
    fun theScoresAreThoseOfTheAlgorithmThatWasTriedOut() {
        val cases = JSONArray(
            checkNotNull(javaClass.classLoader!!.getResource("recommended-order-cases.json")).readText()
        )
        fun times(source: JSONArray) = List(source.length()) { source.getLong(it) }
        assertEquals(300, cases.length())
        for (index in 0 until cases.length()) {
            val case = cases.getJSONObject(index)
            val now = case.getLong("now")
            val subject = profile(
                "subject",
                times(case.getJSONArray("used")),
                case.getLong("created"),
                if (case.isNull("last")) null else case.getLong("last")
            )
            val companions = case.getJSONArray("companions")
            val recent = List(companions.length()) {
                val companion: JSONObject = companions.getJSONObject(it)
                RecentRegistration(
                    profile("companion-$it", times(companion.getJSONArray("used"))),
                    companion.getLong("at")
                )
            }
            val expected = case.getDouble("score")
            val actual = recommendedOrderScores(listOf(subject), now, recent, ZoneOffset.UTC).getValue("subject")
            assertTrue("case $index: $expected, $actual", abs(expected - actual) <= max(1e-6, expected * .002))
        }
    }

    @Test
    fun whoUsuallyComesAtThisTimeComesFirst() {
        val everyFriday = profile("everyFriday", (0..5).map { at(it, 5, 19) })
        val fridayAfternoons = profile("fridayAfternoons", (0..5).map { at(it, 5, 14) })
        val weekends = profile("weekends", (0..5).flatMap { listOf(at(it, 6, 14), at(it, 7, 14)) })
        val result = scores(everyFriday, fridayAfternoons, weekends)
        assertEquals(
            listOf("everyFriday", "fridayAfternoons", "weekends"),
            result.entries.sortedByDescending { it.value }.map { it.key }
        )
    }

    @Test
    fun severalRegistrationsOnOneDayAreOneVisit() {
        val once = profile("once", listOf(at(6, 4, 13)))
        val fiveTimes = profile("fiveTimes", (0..4).map { at(6, 4, 13, it * 10) })
        val result = scores(once, fiveTimes)
        assertEquals(result.getValue("once"), result.getValue("fiveTimes"), 1e-9)
    }

    @Test
    fun theCompanionOfSomebodyWhoJustRegisteredComesForward() {
        val regular = profile("regular", (0..5).map { at(it, 5, 19) })
        val friend = profile("friend", listOf(1, 2, 4, 5).map { at(it, 5, 19, 6) })
        val stranger = profile("stranger", listOf(1, 2, 4, 5).map { at(it, 5, 17, 30) })
        val justNow = listOf(RecentRegistration(regular, fridayEvening - 10 * 60_000L))
        val alone = scores(friend, stranger)
        val together = scores(friend, stranger, recent = justNow)
        assertTrue(together.getValue("friend") > alone.getValue("friend") + .5)
        assertEquals(alone.getValue("stranger"), together.getValue("stranger"), 1e-9)
        // Half an hour later it no longer tells anything.
        val longAgo = listOf(RecentRegistration(regular, fridayEvening - 31 * 60_000L))
        assertEquals(alone.getValue("friend"), scores(friend, recent = longAgo).getValue("friend"), 1e-9)
    }

    @Test
    fun aNightUntilFiveBelongsToTheDayBefore() {
        val night = at(6, 5, 1, 30)
        assertEquals(businessDay(at(6, 4, 22), china), businessDay(night, china))
        assertEquals(
            listOf(at(6, 4, 22), at(6, 5, 12)),
            normalizeRecentUsageTimestamps(listOf(at(6, 4, 22), night, at(6, 5, 12), at(6, 5, 18)), null, china)
        )
    }

    @Test
    fun historyKeepsSixteenDaysAndNotSixteenRegistrations() {
        val days = (0 until 20).map { at(0, 1 + it, 12) }
        val registrations = days.flatMap { listOf(it, it + 3_600_000L) }
        assertEquals(days.takeLast(16), normalizeRecentUsageTimestamps(registrations, registrations.last(), china))
    }

    @Test
    fun aJustCreatedProfileIsNearTheTopAndADayLaterIsNot() {
        val regular = profile("regular", (0..5).map { at(it, 5, 19) })
        val fresh = profile("fresh", createdAtMillis = fridayEvening - 600_000L)
        val yesterday = profile("yesterday", createdAtMillis = fridayEvening - 36 * 3_600_000L)
        val result = scores(regular, fresh, yesterday)
        assertTrue(result.getValue("fresh") > result.getValue("regular"))
        assertTrue(result.getValue("regular") > result.getValue("yesterday"))
    }

    @Test
    fun oddTimesNeitherFailNorWin() {
        val future = profile("future", listOf(Long.MAX_VALUE), createdAtMillis = Long.MAX_VALUE)
        val zero = profile("zero", listOf(0L, -5L), createdAtMillis = 0L, lastUsedAtMillis = 0L)
        val result = scores(future, zero)
        assertTrue(result.values.all { it.isFinite() && it >= 0.0 && it < 5.0 })
    }

    @Test
    fun profilesThatAreQueueingComeLastAndTheSearchStillComesFirst() {
        val queueing = profile("rin", (0..5).map { at(it, 5, 19) })
        val other = profile("rinka", listOf(at(5, 2, 13)))
        assertEquals(
            listOf("rinka", "rin"),
            filterAndSortPlayerProfiles(
                listOf(queueing, other), "", ProfileSortMode.RECOMMENDED, fridayEvening, unavailable = { it.id == "rin" }
            ).map { it.id }
        )
        assertEquals(
            listOf("rin", "rinka"),
            filterAndSortPlayerProfiles(
                listOf(queueing, other), "rin", ProfileSortMode.RECOMMENDED, fridayEvening, unavailable = { it.id == "rin" }
            ).map { it.id }
        )
    }

    @Test
    fun nothingMovesWhileThePageIsOpen() {
        val a = profile("a")
        val b = profile("b")
        val c = profile("c")
        val added = profile("added", createdAtMillis = fridayEvening)
        assertEquals(listOf(c, a, b), playerProfilesInOpenedOrder(listOf(a, b, c), listOf("c", "a", "b")))
        // Created meanwhile: at the top; removed meanwhile: gone.
        assertEquals(listOf(added, c, b), playerProfilesInOpenedOrder(listOf(b, c, added), listOf("c", "a", "b")))
    }
}
