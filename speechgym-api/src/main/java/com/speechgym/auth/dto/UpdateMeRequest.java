package com.speechgym.auth.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

public record UpdateMeRequest(
    @Email @NotBlank @Size(max = 320) String email,
    @NotBlank @Size(max = 120) String fullName,
    @Size(max = 2000) String profileBio,
    @Size(max = 1000) String avatarUrl,
    @NotBlank @Pattern(regexp = "light|dark") String theme
) {
}
