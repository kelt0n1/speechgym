package com.speechgym.speechgym_api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;

import org.apache.pdfbox.Loader;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfSystemProperty;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jayway.jsonpath.JsonPath;
import com.speechgym.artifacts.ArtifactType;
import com.speechgym.asr.AsrClient;
import com.speechgym.asr.AsrTranscription;
import com.speechgym.jobs.JobStatus;
import com.speechgym.jobs.JobWorker;
import com.speechgym.jobs.PostAsrJobMessage;
import com.speechgym.jobs.ProcessJobMessage;
import com.speechgym.reports.ReportAnalysisResponse;
import com.speechgym.reports.SpeechReportClient;
import com.speechgym.voice.VoiceAnalysisClient;

// Reuses a live synthetic report without making further paid API calls.
@EnabledIfSystemProperty(named = "speechgym.deepseek.report", matches = ".+")
class DeepSeekScenarioIT extends AbstractIntegrationTest {
    @Autowired
    private JobWorker worker;

    @Autowired
    private ObjectMapper objectMapper;

    @MockBean
    private AsrClient asrClient;

    @MockBean
    private SpeechReportClient reportClient;

    @MockBean
    private VoiceAnalysisClient voiceClient;

    @Test
    void liveDeepSeekReportCompletesPipelineAndIsAvailableAsJsonAndPdf() throws Exception {
        Path liveReport = Path.of(System.getProperty("speechgym.deepseek.report"));
        ReportAnalysisResponse analysis = objectMapper.readValue(Files.readAllBytes(liveReport), ReportAnalysisResponse.class);
        var request = objectMapper.readTree(Files.readString(Path.of("../speech_analytics/tests/fixtures/pitch_request.json")));
        AsrTranscription transcription = objectMapper.treeToValue(request.get("whisper_json"), AsrTranscription.class);
        assertThat(analysis.meta().model()).isEqualTo("deepseek-flash");
        assertThat(analysis.report().recommendations().changes()).isNotEmpty();
        when(asrClient.transcribe(any(), any(), any())).thenReturn(transcription);
        when(reportClient.generateReport(any(), any(), anyInt(), any())).thenReturn(analysis);
        when(voiceClient.analyze(any())).thenThrow(new IllegalStateException("Voice model intentionally not started."));

        String token = registerAndLogin("deepseek-scenario@example.com");
        String sessionId = createSession(token, "DeepSeek synthetic scenario");
        String uploadId = createUpload(token, sessionId);
        String response = mockMvc.perform(post("/api/v1/sessions/{sessionId}/jobs", sessionId)
                .header("Authorization", "Bearer " + token)
                .header("Idempotency-Key", UUID.randomUUID().toString())
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsBytes(java.util.Map.of(
                    "uploadId", uploadId,
                    "options", java.util.Map.of("targetDurationSec", 60, "notes", request.get("notes").asText())
                ))))
            .andExpect(status().isAccepted()).andReturn().getResponse().getContentAsString();
        UUID jobId = UUID.fromString(JsonPath.read(response, "$.jobId"));
        var job = jobRepository.findById(jobId).orElseThrow();

        worker.consume(new ProcessJobMessage(jobId, job.getUserId(), job.getSessionId(), job.getUploadId()));
        var asr = artifactRepository.findByJobIdAndType(jobId, ArtifactType.ASR_TRANSCRIPT_JSON).orElseThrow();
        worker.consumePostAsr(new PostAsrJobMessage(jobId, job.getUserId(), job.getSessionId(), job.getUploadId(), asr.getId()));

        assertThat(jobRepository.findById(jobId).orElseThrow().getStatus()).isEqualTo(JobStatus.DONE);
        var report = reportRepository.findByJobId(jobId).orElseThrow();
        mockMvc.perform(get("/api/v1/jobs/{jobId}", jobId).header("Authorization", "Bearer " + token))
            .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("DONE"))
            .andExpect(jsonPath("$.progress").value(100));
        byte[] apiJson = mockMvc.perform(get("/api/v1/reports/{reportId}", report.getId())
                .header("Authorization", "Bearer " + token))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.analysisMeta.model").value("deepseek-flash"))
            .andExpect(jsonPath("$.nextVersion.fullText").value(analysis.report().nextPitch().fullText()))
            .andExpect(jsonPath("$.recommendationDetails.length()").value(analysis.report().recommendations().changes().size()))
            .andReturn().getResponse().getContentAsByteArray();
        byte[] pdf = mockMvc.perform(get("/api/v1/reports/{reportId}/pdf", report.getId())
                .header("Authorization", "Bearer " + token))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray();
        try (var document = Loader.loadPDF(pdf)) {
            assertThat(document.getNumberOfPages()).isGreaterThan(0);
        }
        Files.write(liveReport.resolveSibling("deepseek_api_report.json"), apiJson);
        Files.write(liveReport.resolveSibling("deepseek_api_report.pdf"), pdf);
    }
}
