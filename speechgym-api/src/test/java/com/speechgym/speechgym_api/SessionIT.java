package com.speechgym.speechgym_api;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;

class SessionIT extends AbstractIntegrationTest {
    @Test
    void scientificGlossaryLongerThanOldLimitIsPreserved() throws Exception {
        String token = registerAndLogin("defense-glossary@example.com");
        String notes = "Термин: точное определение и научный источник. ".repeat(150);
        String body = new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(java.util.Map.of(
            "title", "Защита ВКР со словарём", "goal", "Защита ВКР", "scenario", "THESIS_DEFENSE",
            "languageCode", "ru", "audienceType", "ГЭК", "durationTargetSeconds", 600,
            "presentationStyle", "Научный", "notes", notes, "difficultyLevel", "INTERMEDIATE",
            "coachingMode", "BALANCED"));
        mockMvc.perform(post("/api/v1/sessions")
                .header("Authorization", "Bearer " + token)
                .header("Idempotency-Key", java.util.UUID.randomUUID().toString())
                .contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isCreated())
            .andExpect(jsonPath("$.notes").value(notes));
    }

    @Test
    void createListAndOwnershipRulesWork() throws Exception {
        String userOneToken = registerAndLogin("one@example.com");
        String userTwoToken = registerAndLogin("two@example.com");

        String userOneSessionId = createSession(userOneToken, "Investor Pitch");
        createSession(userTwoToken, "Other Session");

        mockMvc.perform(get("/api/v1/sessions")
                .header("Authorization", "Bearer " + userOneToken))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.items.length()").value(1))
            .andExpect(jsonPath("$.items[0].sessionId").value(userOneSessionId));

        mockMvc.perform(get("/api/v1/sessions/{sessionId}", userOneSessionId)
                .header("Authorization", "Bearer " + userTwoToken))
            .andExpect(status().isNotFound());
    }
}
