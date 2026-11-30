package com.abcccc.maimaiqueue

import java.time.Instant
import java.time.ZoneId
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.pow
import kotlin.math.sqrt

/*
 * 推荐排序 of the profile library (docs/plans/recommended-order-2026-11.md, the third version,
 * approved 2026-11-30): the profiles by the chance that their player registers within the next
 * hour. How often the player came on days like today, at which times, and whether that time has
 * passed without them; then who usually comes with them, whether they were here today, and whether
 * the profile was only just created. Everything from the profile's own usage times, on this
 * terminal; the numbers are never shown.
 */

/** A registration made on site a short while ago, with the profile it was made with. */
internal data class RecentRegistration(val profile: PlayerProfile, val registeredAtMillis: Long)

/** Online registrations say nothing about who stands at the terminal. */
internal fun recentRegistrations(
    registrations: List<Registration>,
    profiles: List<PlayerProfile>
): List<RecentRegistration> {
    val profilesById = profiles.associateBy { it.id }
    return registrations.mapNotNull { registration ->
        if (registration.wasOnlineRegistration || registration.requiresOnSiteCheckIn) return@mapNotNull null
        profilesById[registration.playerProfileId]?.let { RecentRegistration(it, registration.createdAtMillis) }
    }
}

/** A business day runs from 5 in the morning. */
private const val BUSINESS_DAY_STARTS_AT_HOUR = 5
private const val HISTORY_DAYS = 120L
private const val HISTORY_HALF_LIFE_DAYS = 21.0

/** What a day says about today: the same weekday, both working days or both weekend, or neither. */
private const val SAME_WEEKDAY = 1.0
private const val SAME_KIND_OF_DAY = .4
private const val OTHER_KIND_OF_DAY = .15

/** What is known of somebody who came once or twice is drawn towards this, with the weight of a day. */
private const val USUAL_CHANCE = .06
private const val USUAL_CHANCE_DAYS = 1.0

/** This share of the chance may fall at any time of the twelve hours from half past ten. */
private const val ANY_TIME_SHARE = .2
private const val ANY_TIME_STARTS_AT_HOUR = 10.5
private const val ANY_TIME_HOURS = 12.0

/** How far a usual time reaches, in hours; by the player's own habit once enough days are known. */
private const val USUAL_TIME_WIDTH = 1.6
private const val NARROWEST_TIME_WIDTH = .8
private const val WIDEST_TIME_WIDTH = 3.0
private const val DAYS_FOR_OWN_WIDTH = 4

private const val HERE_TODAY = .3
private const val HERE_TODAY_HALF_LIFE_HOURS = 2.0
private const val JUST_CREATED = 1.2
private const val JUST_CREATED_HALF_LIFE_HOURS = 6.0
private const val LONG_GONE = .0001

private const val COMPANION = 2.0
private const val COMPANION_MINUTES = 20
private const val COMPANION_MIN_DAYS = 2
private const val COMPANION_MIN_SHARE = .4
private const val COMPANION_HALF_LIFE_MINUTES = 15.0
private const val COMPANION_RECENT_MINUTES = 30

private const val MILLIS_PER_MINUTE = 60_000L
private const val MILLIS_PER_HOUR = 3_600_000.0

/** The business day as a number, and the hour within it: 1 in the morning is hour 25 of the day before. */
private data class VisitTime(val day: Long, val hour: Double, val atMillis: Long)

internal fun businessDay(atMillis: Long, zone: ZoneId = ZoneId.systemDefault()): Long =
    Instant.ofEpochMilli(atMillis).atZone(zone).minusHours(BUSINESS_DAY_STARTS_AT_HOUR.toLong())
        .toLocalDate().toEpochDay()

private fun visitTime(atMillis: Long, zone: ZoneId): VisitTime {
    val shifted = Instant.ofEpochMilli(atMillis).atZone(zone).minusHours(BUSINESS_DAY_STARTS_AT_HOUR.toLong())
    return VisitTime(
        day = shifted.toLocalDate().toEpochDay(),
        hour = BUSINESS_DAY_STARTS_AT_HOUR + shifted.toLocalTime().toSecondOfDay() / 3_600.0,
        atMillis = atMillis
    )
}

/** The days the profile was used, each with its first time, the oldest first. */
private fun PlayerProfile.visits(nowMillis: Long, zone: ZoneId): List<VisitTime> =
    normalizeRecentUsageTimestamps(
        recentUsageAtMillis.map { it.coerceAtMost(nowMillis) },
        lastUsedAtMillis?.coerceAtMost(nowMillis),
        zone
    ).map { visitTime(it, zone) }

/** The scores of [profiles] at one moment; companions are compared once for the whole list. */
internal fun recommendedOrderScores(
    profiles: List<PlayerProfile>,
    nowMillis: Long,
    recentRegistrations: List<RecentRegistration> = emptyList(),
    zone: ZoneId = ZoneId.systemDefault()
): Map<String, Double> {
    val companions = recentRegistrations
        .filter { nowMillis - it.registeredAtMillis in 0..COMPANION_RECENT_MINUTES * MILLIS_PER_MINUTE }
        .map { Companion(it.profile.id, it.registeredAtMillis, it.profile.visits(nowMillis, zone)) }
    return profiles.associate { it.id to recommendedOrderScore(it, nowMillis, companions, zone) }
}

private data class Companion(val profileId: String, val registeredAtMillis: Long, val visits: List<VisitTime>)

private fun recommendedOrderScore(
    profile: PlayerProfile,
    nowMillis: Long,
    companions: List<Companion>,
    zone: ZoneId
): Double {
    val now = visitTime(nowMillis, zone)
    val visits = profile.visits(nowMillis, zone)
    val lastUsedAtMillis = profile.lastUsedAtMillis?.coerceAtMost(nowMillis) ?: visits.lastOrNull()?.atMillis
    if (lastUsedAtMillis == null) {
        val hours = (nowMillis - profile.createdAtMillis).coerceAtLeast(0L) / MILLIS_PER_HOUR
        return JUST_CREATED * halved(hours, JUST_CREATED_HALF_LIFE_HOURS)
    }
    if (businessDay(lastUsedAtMillis, zone) == now.day) {
        val hours = (nowMillis - lastUsedAtMillis) / MILLIS_PER_HOUR
        return HERE_TODAY * halved(hours, HERE_TODAY_HALF_LIFE_HOURS)
    }
    val recent = visits.filter { now.day - it.day <= HISTORY_DAYS }
    if (recent.isEmpty()) return LONG_GONE
    val firstDay = if (visits.size >= MAX_RECENT_PLAYER_USAGE_EVENTS) {
        // Older days are not kept: before the first of these nothing is known.
        recent.first().day
    } else {
        maxOf(
            businessDay(profile.createdAtMillis.coerceIn(0L, nowMillis), zone),
            now.day - HISTORY_DAYS,
            recent.first().day - 7L
        )
    }
    val weights = recent.map { dayWeight(now.day, it.day) }
    val totalWeight = weights.sum()
    val daysLikeToday = (firstDay until now.day).sumOf { dayWeight(now.day, it) }
    val chanceToday = minOf(
        .95,
        (totalWeight + USUAL_CHANCE_DAYS * USUAL_CHANCE) / (daysLikeToday + USUAL_CHANCE_DAYS)
    )
    val width = usualTimeWidth(recent, weights, totalWeight)
    var density = 0.0
    var passed = 0.0
    recent.forEachIndexed { index, visit ->
        val distance = (now.hour - visit.hour) / width
        density += weights[index] * exp(-distance * distance / 2.0) / (SQRT_TWO_PI * width)
        passed += weights[index] * normalDistribution(distance)
    }
    val anyTimePassed = ((now.hour - ANY_TIME_STARTS_AT_HOUR) / ANY_TIME_HOURS).coerceIn(0.0, 1.0)
    density = (1.0 - ANY_TIME_SHARE) * density / totalWeight + ANY_TIME_SHARE / ANY_TIME_HOURS
    passed = (1.0 - ANY_TIME_SHARE) * passed / totalWeight + ANY_TIME_SHARE * anyTimePassed
    // Not here yet today: the chance that is left, at this time of it.
    val chanceNow = chanceToday * density / maxOf(.05, 1.0 - chanceToday * passed)
    return chanceNow + COMPANION * companionShare(profile.id, recent, companions, nowMillis)
}

private fun halved(elapsed: Double, halfLife: Double): Double = 0.5.pow(elapsed / halfLife)

private fun dayWeight(today: Long, day: Long): Double {
    val weekday = Math.floorMod(today + 3L, 7L)
    val other = Math.floorMod(day + 3L, 7L)
    val kind = when {
        weekday == other -> SAME_WEEKDAY
        (weekday >= 5L) == (other >= 5L) -> SAME_KIND_OF_DAY
        else -> OTHER_KIND_OF_DAY
    }
    return kind * halved((today - day).toDouble(), HISTORY_HALF_LIFE_DAYS)
}

private fun usualTimeWidth(visits: List<VisitTime>, weights: List<Double>, totalWeight: Double): Double {
    if (visits.size < DAYS_FOR_OWN_WIDTH) return USUAL_TIME_WIDTH
    val mean = visits.indices.sumOf { weights[it] * visits[it].hour } / totalWeight
    val variance = visits.indices.sumOf { weights[it] * (visits[it].hour - mean).pow(2) } / totalWeight
    return (.6 * sqrt(variance) + .5).coerceIn(NARROWEST_TIME_WIDTH, WIDEST_TIME_WIDTH)
}

/** On how large a share of this player's days somebody who registered just now came along. */
private fun companionShare(
    profileId: String,
    visits: List<VisitTime>,
    companions: List<Companion>,
    nowMillis: Long
): Double {
    if (visits.size < COMPANION_MIN_DAYS) return 0.0
    return companions.filter { it.profileId != profileId }.maxOfOrNull { companion ->
        val together = visits.count { visit ->
            companion.visits.any { abs(it.atMillis - visit.atMillis) <= COMPANION_MINUTES * MILLIS_PER_MINUTE }
        }
        val share = together / visits.size.toDouble()
        if (together < COMPANION_MIN_DAYS || share < COMPANION_MIN_SHARE) {
            0.0
        } else {
            val minutes = (nowMillis - companion.registeredAtMillis) / MILLIS_PER_MINUTE.toDouble()
            share * halved(minutes, COMPANION_HALF_LIFE_MINUTES)
        }
    } ?: 0.0
}

private val SQRT_TWO_PI = sqrt(2.0 * Math.PI)

/** The share of a normal distribution below [x] (Abramowitz and Stegun 7.1.26, to 1.5e-7). */
private fun normalDistribution(x: Double): Double {
    val z = abs(x) / sqrt(2.0)
    val t = 1.0 / (1.0 + .3275911 * z)
    val polynomial = t * (.254829592 + t * (-.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    val erf = 1.0 - polynomial * exp(-z * z)
    return if (x >= 0) .5 * (1.0 + erf) else .5 * (1.0 - erf)
}
