package com.speechgym.voice;

import java.io.ByteArrayInputStream;
import java.time.Duration;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.io.InputStreamResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.MediaTypeFactory;
import org.springframework.stereotype.Service;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientResponseException;

import com.speechgym.common.config.AppProperties;

@Service
public class VoiceAnalysisHttpClient implements VoiceAnalysisClient {
    private static final Logger log = LoggerFactory.getLogger(VoiceAnalysisHttpClient.class);

    private final RestClient restClient;
    private final AppProperties.VoiceAnalyzerProperties properties;

    public VoiceAnalysisHttpClient(
        @Qualifier("voiceAnalysisRestClient") RestClient voiceAnalysisRestClient,
        AppProperties appProperties
    ) {
        this.restClient = voiceAnalysisRestClient;
        this.properties = appProperties.voiceAnalyzer();
    }

    @Override
    public VoiceAnalysisResponse analyze(VoiceAnalysisRequest request) {
        int maxAttempts = Math.max(1, properties.maxAttempts());
        Duration backoff = normalizeDuration(properties.initialBackoff());
        Duration maxBackoff = normalizeDuration(properties.maxBackoff());

        for (int attempt = 1; attempt <= maxAttempts; attempt++) {
            try {
                return executeAnalyze(request);
            }
            catch (Exception exception) {
                if (!isRetriable(exception) || attempt == maxAttempts) {
                    log.error(
                        "Voice analysis request failed sessionId={} attempt={}/{}",
                        request.sessionId(),
                        attempt,
                        maxAttempts,
                        exception
                    );
                    throw new IllegalStateException("Unable to analyze voice.", exception);
                }
                pauseBeforeRetry(backoff);
                backoff = nextBackoff(backoff, maxBackoff);
            }
        }

        throw new IllegalStateException("Unable to analyze voice.");
    }

    private VoiceAnalysisResponse executeAnalyze(VoiceAnalysisRequest request) {
        if (request.audioBytes() == null || request.audioBytes().length == 0) {
            throw new IllegalArgumentException("Voice analysis audio is empty.");
        }
        if (request.whisperJsonBytes() == null || request.whisperJsonBytes().length == 0) {
            throw new IllegalArgumentException("Voice analysis whisper JSON is empty.");
        }

        HttpHeaders audioHeaders = new HttpHeaders();
        audioHeaders.setContentType(resolveContentType(request.contentType(), request.filename()));

        HttpHeaders whisperHeaders = new HttpHeaders();
        whisperHeaders.setContentType(MediaType.APPLICATION_JSON);

        MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
        body.add("session_id", request.sessionId());
        body.add(
            "audio",
            new HttpEntity<>(new NamedInputStreamResource(request.audioBytes(), request.filename(), "audio.bin"), audioHeaders)
        );
        body.add(
            "whisper_json",
            new HttpEntity<>(new NamedInputStreamResource(request.whisperJsonBytes(), "whisper.json", "whisper.json"), whisperHeaders)
        );

        VoiceAnalysisResponse response = restClient.post()
            .uri(properties.analyzePath())
            .contentType(MediaType.MULTIPART_FORM_DATA)
            .body(body)
            .retrieve()
            .body(VoiceAnalysisResponse.class);
        if (response == null) {
            throw new IllegalStateException("Voice analyzer returned an empty body.");
        }
        return response;
    }

    private boolean isRetriable(Exception exception) {
        if (exception instanceof ResourceAccessException) {
            return true;
        }
        if (exception instanceof RestClientResponseException responseException) {
            return responseException.getStatusCode().is5xxServerError();
        }
        return false;
    }

    private Duration normalizeDuration(Duration duration) {
        if (duration == null || duration.isNegative()) {
            return Duration.ZERO;
        }
        return duration;
    }

    private Duration nextBackoff(Duration currentBackoff, Duration maxBackoff) {
        long currentMs = currentBackoff.toMillis();
        if (currentMs <= 0L) {
            return Duration.ZERO;
        }
        long nextMs = currentMs * 2L;
        long maxMs = maxBackoff.toMillis();
        if (maxMs > 0L) {
            nextMs = Math.min(nextMs, maxMs);
        }
        return Duration.ofMillis(nextMs);
    }

    private void pauseBeforeRetry(Duration backoff) {
        long delayMs = backoff.toMillis();
        if (delayMs <= 0L) {
            return;
        }
        try {
            Thread.sleep(delayMs);
        }
        catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Voice analysis retry interrupted.", exception);
        }
    }

    private MediaType resolveContentType(String contentType, String filename) {
        if (contentType != null && !contentType.isBlank()) {
            try {
                return MediaType.parseMediaType(contentType);
            }
            catch (Exception ignored) {
                // Fall back to extension-based detection below.
            }
        }
        return MediaTypeFactory.getMediaType(filename).orElse(MediaType.APPLICATION_OCTET_STREAM);
    }

    private static final class NamedInputStreamResource extends InputStreamResource {
        private final String filename;

        private NamedInputStreamResource(byte[] bytes, String filename, String fallbackFilename) {
            super(new ByteArrayInputStream(bytes));
            this.filename = filename == null || filename.isBlank() ? fallbackFilename : filename;
        }

        @Override
        public String getFilename() {
            return filename;
        }

        @Override
        public long contentLength() {
            return -1;
        }
    }
}