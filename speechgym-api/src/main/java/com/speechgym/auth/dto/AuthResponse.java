package com.speechgym.auth.dto;

import java.time.Instant;
import java.util.UUID;

public record AuthResponse(
    UUID userId,
    String email,
    String fullName,
    String profileBio,
    String avatarUrl,
    String theme,
    String role,
    String accessToken,
    Instant accessTokenExpiresAt,
    String refreshToken,
    Instant refreshTokenExpiresAt
) {
}
