package com.speechgym.auth.dto;

import java.time.Instant;
import java.util.UUID;

public record MeResponse(
    UUID userId,
    String email,
    String fullName,
    String profileBio,
    String avatarUrl,
    String theme,
    String role,
    String subscriptionPlan,
    boolean subscriptionActive,
    Instant subscriptionValidUntil,
    Instant createdAt
) {
}
