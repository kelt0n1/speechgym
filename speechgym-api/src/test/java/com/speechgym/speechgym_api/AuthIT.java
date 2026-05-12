package com.speechgym.speechgym_api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;

class AuthIT extends AbstractIntegrationTest {
    @Test
    void registerLoginRefreshAndMeFlowWorks() throws Exception {
        String registerResponse = mockMvc.perform(post("/api/v1/auth/register")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "email":"auth@example.com",
                      "password":"Password123",
                      "fullName":"Auth User"
                    }
                    """))
            .andExpect(status().isCreated())
            .andExpect(jsonPath("$.accessToken").exists())
            .andExpect(jsonPath("$.refreshToken").exists())
            .andReturn()
            .getResponse()
            .getContentAsString();

        String accessToken = com.jayway.jsonpath.JsonPath.read(registerResponse, "$.accessToken");
        String refreshToken = com.jayway.jsonpath.JsonPath.read(registerResponse, "$.refreshToken");

        mockMvc.perform(post("/api/v1/auth/login")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "email":"auth@example.com",
                      "password":"Password123"
                    }
                    """))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.email").value("auth@example.com"))
            .andExpect(jsonPath("$.theme").value("light"));

        mockMvc.perform(post("/api/v1/auth/refresh")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "refreshToken":"%s"
                    }
                    """.formatted(refreshToken)))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.accessToken").exists());

        mockMvc.perform(get("/api/v1/me").header("Authorization", "Bearer " + accessToken))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.email").value("auth@example.com"))
            .andExpect(jsonPath("$.fullName").value("Auth User"))
            .andExpect(jsonPath("$.profileBio").value(""))
            .andExpect(jsonPath("$.avatarUrl").value(""))
            .andExpect(jsonPath("$.theme").value("light"))
            .andExpect(jsonPath("$.subscriptionPlan").value("FREE"))
            .andExpect(jsonPath("$.subscriptionActive").value(true));
    }

    @Test
    void updateMePersistsProfileSettings() throws Exception {
        String accessToken = registerAndLogin("profile-settings@example.com");

        mockMvc.perform(patch("/api/v1/me")
                .header("Authorization", "Bearer " + accessToken)
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "email":"updated-profile@example.com",
                      "fullName":"Updated User",
                      "profileBio":"Founder and speaker",
                      "avatarUrl":"C:/Users/Alex/Pictures/avatar.png",
                      "theme":"dark"
                    }
                    """))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.email").value("updated-profile@example.com"))
            .andExpect(jsonPath("$.fullName").value("Updated User"))
            .andExpect(jsonPath("$.profileBio").value("Founder and speaker"))
            .andExpect(jsonPath("$.avatarUrl").value("C:/Users/Alex/Pictures/avatar.png"))
            .andExpect(jsonPath("$.theme").value("dark"));

        mockMvc.perform(get("/api/v1/me").header("Authorization", "Bearer " + accessToken))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.email").value("updated-profile@example.com"))
            .andExpect(jsonPath("$.fullName").value("Updated User"))
            .andExpect(jsonPath("$.profileBio").value("Founder and speaker"))
            .andExpect(jsonPath("$.avatarUrl").value("C:/Users/Alex/Pictures/avatar.png"))
            .andExpect(jsonPath("$.theme").value("dark"));
    }

    @Test
    void changePasswordFlowWorks() throws Exception {
        String registerResponse = mockMvc.perform(post("/api/v1/auth/register")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "email":"password-change@example.com",
                      "password":"Password123",
                      "fullName":"Password User"
                    }
                    """))
            .andExpect(status().isCreated())
            .andReturn()
            .getResponse()
            .getContentAsString();
        String accessToken = com.jayway.jsonpath.JsonPath.read(registerResponse, "$.accessToken");

        mockMvc.perform(post("/api/v1/auth/change-password")
                .header("Authorization", "Bearer " + accessToken)
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "currentPassword":"Password123",
                      "newPassword":"Password456"
                    }
                    """))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.accessToken").exists())
            .andExpect(jsonPath("$.refreshToken").exists());

        mockMvc.perform(post("/api/v1/auth/login")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "email":"password-change@example.com",
                      "password":"Password123"
                    }
                    """))
            .andExpect(status().isUnprocessableEntity());

        mockMvc.perform(post("/api/v1/auth/login")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "email":"password-change@example.com",
                      "password":"Password456"
                    }
                    """))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.email").value("password-change@example.com"));
    }

    @Test
    void changePasswordWithWrongCurrentPasswordReturns422() throws Exception {
        String registerResponse = mockMvc.perform(post("/api/v1/auth/register")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "email":"wrong-current@example.com",
                      "password":"Password123",
                      "fullName":"Wrong Current"
                    }
                    """))
            .andExpect(status().isCreated())
            .andReturn()
            .getResponse()
            .getContentAsString();
        String accessToken = com.jayway.jsonpath.JsonPath.read(registerResponse, "$.accessToken");

        mockMvc.perform(post("/api/v1/auth/change-password")
                .header("Authorization", "Bearer " + accessToken)
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "currentPassword":"WrongPassword123",
                      "newPassword":"Password456"
                    }
                    """))
            .andExpect(status().isUnprocessableEntity())
            .andExpect(jsonPath("$.detail").value("Current password is incorrect."));
    }

    @Test
    void deleteAccountRemovesUserAndOwnedData() throws Exception {
        String email = "delete-account@example.com";
        String token = registerAndLogin(email);

        // Main contract: authenticated user can delete own account and receives 204 No Content.
        mockMvc.perform(delete("/api/v1/me")
                .header("Authorization", "Bearer " + token))
            .andExpect(status().isNoContent());

        // After deletion, old credentials must stop working.
        mockMvc.perform(post("/api/v1/auth/login")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "email":"%s",
                      "password":"Password123"
                    }
                    """.formatted(email)))
            .andExpect(status().isUnprocessableEntity());

        // Sanity check: user record is removed from test database.
        assertThat(userRepository.count()).isZero();
    }
}
