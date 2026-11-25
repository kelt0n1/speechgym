package com.speechgym.speechgym_api;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.when;

import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import com.speechgym.jobs.AnalysisAvailability;

class JobIT extends AbstractIntegrationTest {
    @Test
    void unavailableAnalysisDoesNotCreateQueuedJobsAndRetainsAudioForRetry() throws Exception {
        String token = registerAndLogin("job-unavailable@example.com");
        String session = createSession(token, "Saved audio");
        String upload = createUpload(token, session);
        String key = UUID.randomUUID().toString();
        String body = "{\"uploadId\":\"" + upload + "\"}";
        when(analysisAvailability.status()).thenReturn(AnalysisAvailability.unavailable(
            "WORKERS_DISABLED", "Analysis workers are disabled. Audio is saved."));

        mockMvc.perform(post("/api/v1/sessions/{sessionId}/jobs", session)
                .header("Authorization", "Bearer " + token)
                .header("Idempotency-Key", key)
                .contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isServiceUnavailable())
            .andExpect(jsonPath("$.errorCode").value("WORKERS_DISABLED"));
        assertThat(jobRepository.count()).isZero();
        assertThat(uploadRepository.count()).isEqualTo(1);
        assertThat(storageObjectRepository.count()).isEqualTo(1);

        when(analysisAvailability.status()).thenReturn(AnalysisAvailability.ready());
        mockMvc.perform(post("/api/v1/sessions/{sessionId}/jobs", session)
                .header("Authorization", "Bearer " + token)
                .header("Idempotency-Key", key)
                .contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isAccepted());
        assertThat(jobRepository.count()).isEqualTo(1);
        assertThat(uploadRepository.count()).isEqualTo(1);
    }

    @Test
    void createJobReturns202PollsAndHidesForeignObjects() throws Exception {
        String ownerToken = registerAndLogin("job-owner@example.com");
        String otherToken = registerAndLogin("job-other@example.com");
        String sessionId = createSession(ownerToken, "Job Session");
        String uploadId = createUpload(ownerToken, sessionId);

        String jobResponse = mockMvc.perform(post("/api/v1/sessions/{sessionId}/jobs", sessionId)
                .header("Authorization", "Bearer " + ownerToken)
                .header("Idempotency-Key", UUID.randomUUID().toString())
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "uploadId":"%s",
                      "options":{"generatePdf":true}
                    }
                    """.formatted(uploadId)))
            .andExpect(status().isAccepted())
            .andExpect(header().string("Location", org.hamcrest.Matchers.containsString("/api/v1/jobs/")))
            .andExpect(header().string("Retry-After", "2"))
            .andExpect(jsonPath("$.status").value("QUEUED"))
            .andReturn()
            .getResponse()
            .getContentAsString();

        String jobId = com.jayway.jsonpath.JsonPath.read(jobResponse, "$.jobId");

        when(analysisAvailability.status()).thenReturn(AnalysisAvailability.unavailable(
            "WORKERS_DISABLED", "Analysis workers are disabled. Audio is saved."));

        mockMvc.perform(get("/api/v1/jobs/{jobId}", jobId)
                .header("Authorization", "Bearer " + ownerToken))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.status").value("QUEUED"))
            .andExpect(jsonPath("$.processingAvailable").value(false))
            .andExpect(jsonPath("$.waitingReason").value("WORKERS_DISABLED"))
            .andExpect(jsonPath("$.progress").value(0));

        mockMvc.perform(get("/api/v1/jobs/{jobId}", jobId)
                .header("Authorization", "Bearer " + otherToken))
            .andExpect(status().isNotFound());
    }
}
