package com.speechgym.voice;

import java.util.List;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

@JsonIgnoreProperties(ignoreUnknown = true)
public record VoiceAnalysisResponse(
    String version,
    @JsonProperty("session_id") String sessionId,
    Boolean available,
    AudioInfo audio,
    Summary summary,
    List<Metric> metrics,
    List<Segment> segments,
    Diagnostics diagnostics,
    String error,
    String message
) {
    public VoiceAnalysisResponse {
        version = version == null || version.isBlank() ? "1.0" : version;
        metrics = metrics == null ? List.of() : List.copyOf(metrics);
        segments = segments == null ? List.of() : List.copyOf(segments);
    }

    public boolean isAvailable() {
        return !Boolean.FALSE.equals(available) && error == null && summary != null;
    }

    public static VoiceAnalysisResponse unavailable(String sessionId, String error, String message) {
        return new VoiceAnalysisResponse(
            "1.0",
            sessionId,
            false,
            null,
            new Summary(
                0,
                List.of(),
                List.of("Голосовой анализ временно недоступен"),
                "Голосовой анализ временно недоступен."
            ),
            List.of(),
            List.of(),
            new Diagnostics(0, 0, 0, "WavLM", 0),
            error,
            message
        );
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record AudioInfo(
        @JsonProperty("duration_sec") Double durationSec,
        @JsonProperty("sample_rate") Integer sampleRate,
        Integer channels
    ) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Summary(
        @JsonProperty("overall_voice_score") Integer overallVoiceScore,
        @JsonProperty("main_strengths") List<String> mainStrengths,
        @JsonProperty("main_risks") List<String> mainRisks,
        @JsonProperty("short_comment") String shortComment
    ) {
        public Summary {
            mainStrengths = mainStrengths == null ? List.of() : List.copyOf(mainStrengths);
            mainRisks = mainRisks == null ? List.of() : List.copyOf(mainRisks);
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Metric(
        String id,
        String title,
        String unit,
        Boolean available,
        @JsonProperty("optimal_threshold") Double optimalThreshold,
        @JsonProperty("higher_is_better") Boolean higherIsBetter,
        Aggregate aggregate,
        List<Point> series
    ) {
        public Metric {
            series = series == null ? List.of() : List.copyOf(series);
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Aggregate(
        Double mean,
        Double min,
        Double max,
        String band
    ) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Point(
        @JsonProperty("time_sec") Double timeSec,
        @JsonProperty("start_sec") Double startSec,
        @JsonProperty("end_sec") Double endSec,
        Double value,
        String band,
        @JsonProperty("segment_id") Integer segmentId
    ) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Segment(
        @JsonProperty("segment_id") Integer segmentId,
        @JsonProperty("start_sec") Double startSec,
        @JsonProperty("end_sec") Double endSec,
        @JsonProperty("duration_sec") Double durationSec,
        Boolean used,
        @JsonProperty("skip_reason") String skipReason,
        Map<String, Double> scores
    ) {
        public Segment {
            scores = scores == null ? Map.of() : Map.copyOf(scores);
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Diagnostics(
        @JsonProperty("segments_total") Integer segmentsTotal,
        @JsonProperty("segments_used") Integer segmentsUsed,
        @JsonProperty("segments_skipped") Integer segmentsSkipped,
        String model,
        @JsonProperty("processing_time_ms") Integer processingTimeMs
    ) {
    }
}
