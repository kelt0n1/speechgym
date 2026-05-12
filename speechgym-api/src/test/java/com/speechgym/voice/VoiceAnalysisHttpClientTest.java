package com.speechgym.voice;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.http.HttpMethod.POST;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

import java.nio.charset.StandardCharsets;
import java.time.Duration;

import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.mock.http.client.MockClientHttpRequest;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import com.speechgym.common.config.AppProperties;

class VoiceAnalysisHttpClientTest {
    @Test
    void analyzeSendsWhisperJsonAsNamedMultipartFile() {
        RestClient.Builder builder = RestClient.builder();
        MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
        server.expect(requestTo("http://localhost:8002/analyze"))
            .andExpect(method(POST))
            .andExpect(request -> {
                MockClientHttpRequest mockRequest = (MockClientHttpRequest) request;
                String body = mockRequest.getBodyAsString(StandardCharsets.UTF_8);
                assertThat(body)
                    .contains("name=\"session_id\"")
                    .contains("session-1")
                    .contains("name=\"audio\"; filename=\"demo.wav\"")
                    .contains("audio-bytes")
                    .contains("name=\"whisper_json\"; filename=\"whisper.json\"")
                    .contains("{\"segments\":[]}");
            })
            .andRespond(withSuccess("""
                {
                  "version": "1.0",
                  "session_id": "session-1",
                  "available": false,
                  "summary": {
                    "overall_voice_score": 0,
                    "main_strengths": [],
                    "main_risks": [],
                    "short_comment": "Voice analysis unavailable."
                  },
                  "metrics": [],
                  "segments": [],
                  "diagnostics": {
                    "segments_total": 0,
                    "segments_used": 0,
                    "segments_skipped": 0,
                    "model": "WavLM",
                    "processing_time_ms": 0
                  },
                  "error": null,
                  "message": null
                }
                """, MediaType.APPLICATION_JSON));
        VoiceAnalysisHttpClient client = new VoiceAnalysisHttpClient(
            builder.baseUrl("http://localhost:8002").build(),
            appProperties()
        );

        VoiceAnalysisResponse response = client.analyze(new VoiceAnalysisRequest(
            "session-1",
            "demo.wav",
            "audio/wav",
            "audio-bytes".getBytes(StandardCharsets.UTF_8),
            "{\"segments\":[]}".getBytes(StandardCharsets.UTF_8)
        ));

        assertThat(response.sessionId()).isEqualTo("session-1");
        server.verify();
    }

    private AppProperties appProperties() {
        return new AppProperties(
            "/api/v1",
            new AppProperties.IdempotencyProperties(Duration.ofHours(24)),
            new AppProperties.JwtProperties("issuer", "secret", Duration.ofMinutes(15), Duration.ofDays(14)),
            new AppProperties.RabbitProperties("exchange", "queue", "routing", "post-asr-queue", "post-asr-routing"),
            new AppProperties.StorageProperties(
                "uploads",
                "artifacts",
                Duration.ofMinutes(15),
                new AppProperties.MinioProperties("http://localhost:9000", "key", "secret", false)
            ),
            new AppProperties.AsrProperties(
                "http://localhost:8000",
                "/transcribe",
                "/health",
                Duration.ofSeconds(5),
                Duration.ofMinutes(10),
                5,
                Duration.ofSeconds(2),
                Duration.ofSeconds(15)
            ),
            new AppProperties.ReportProperties(
                "http://localhost:8001",
                "/report",
                "/health",
                Duration.ofSeconds(5),
                Duration.ofMinutes(10),
                3,
                Duration.ofSeconds(2),
                Duration.ofSeconds(10)
            ),
            new AppProperties.VoiceAnalyzerProperties(
                "http://localhost:8002",
                "/analyze",
                "/health",
                Duration.ofSeconds(5),
                Duration.ofMinutes(3),
                2,
                Duration.ofSeconds(2),
                Duration.ofSeconds(10)
            )
        );
    }
}
