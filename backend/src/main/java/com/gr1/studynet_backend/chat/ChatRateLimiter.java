package com.gr1.studynet_backend.chat;

import com.gr1.studynet_backend.controller.ApiException;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;

/** Rate limit theo user bằng Redis INCR + EXPIRE (plan §5.2 bước ③, NFR-04). */
@Component
@RequiredArgsConstructor
public class ChatRateLimiter {
    private static final DateTimeFormatter HOUR = DateTimeFormatter.ofPattern("yyyyMMddHH");
    private static final DateTimeFormatter DAY = DateTimeFormatter.ofPattern("yyyyMMdd");

    private final StringRedisTemplate redis;
    private final RagServiceProperties properties;

    public void checkAndConsume(Long userId) {
        LocalDateTime now = LocalDateTime.now();
        long hourCount = increment("chat:rl:" + userId + ":h:" + now.format(HOUR), Duration.ofHours(1));
        if (hourCount > properties.getRateLimitPerHour()) {
            long retryAfter = Duration.between(now, now.truncatedTo(ChronoUnit.HOURS).plusHours(1)).toSeconds();
            throw limited(retryAfter, "Bạn đã hỏi quá " + properties.getRateLimitPerHour() + " câu trong giờ này. ");
        }
        long dayCount = increment("chat:rl:" + userId + ":d:" + now.format(DAY), Duration.ofDays(1));
        if (dayCount > properties.getRateLimitPerDay()) {
            long retryAfter = Duration.between(now, now.truncatedTo(ChronoUnit.DAYS).plusDays(1)).toSeconds();
            throw limited(retryAfter, "Bạn đã hỏi quá " + properties.getRateLimitPerDay() + " câu hôm nay. ");
        }
    }

    private long increment(String key, Duration ttl) {
        Long value = redis.opsForValue().increment(key);
        if (value != null && value == 1L) {
            redis.expire(key, ttl);
        }
        return value == null ? 0 : value;
    }

    private ApiException limited(long retryAfterSeconds, String prefix) {
        long minutes = Math.max(1, (retryAfterSeconds + 59) / 60);
        return new ApiException(HttpStatus.TOO_MANY_REQUESTS, "RATE_LIMITED",
            prefix + "Thử lại sau khoảng " + minutes + " phút.", true, retryAfterSeconds);
    }
}
