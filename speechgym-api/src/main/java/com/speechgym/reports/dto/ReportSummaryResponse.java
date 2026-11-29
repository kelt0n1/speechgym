package com.speechgym.reports.dto;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import com.speechgym.reports.ReportAnalysisResponse.Terminology;

public record ReportSummaryResponse(
    UUID reportId,
    UUID jobId,
    UUID sessionId,
    int overallScore,
    int clarity,
    int paceWpm,
    int fillerWordsCount,
    int confidence,
    int structure,
    String emotionalTone,
    List<String> strengths,
    List<String> improvements,
    List<String> recommendations,
    List<String> nextVersionChanges,
    NextVersionResponse nextVersion,
    List<String> recommendationsSummary,
    List<RecommendationDetailResponse> recommendationDetails,
    AnalysisMetaResponse analysisMeta,
    VoiceAnalysisReportResponse voiceAnalysis,
    Terminology terminology,
    Map<String, Object> defenseAnalysis,
    Object modelOutput,
    Instant createdAt
) {
    public ReportSummaryResponse {
        strengths = strengths == null ? List.of() : List.copyOf(strengths);
        improvements = improvements == null ? List.of() : List.copyOf(improvements);
        recommendations = recommendations == null ? List.of() : List.copyOf(recommendations);
        nextVersionChanges = nextVersionChanges == null ? List.of() : List.copyOf(nextVersionChanges);
        nextVersion = nextVersion == null ? new NextVersionResponse(null, null, null) : nextVersion;
        recommendationsSummary = recommendationsSummary == null ? List.of() : List.copyOf(recommendationsSummary);
        recommendationDetails = recommendationDetails == null ? List.of() : List.copyOf(recommendationDetails);
        analysisMeta = analysisMeta == null ? new AnalysisMetaResponse(null, null, null, null, null, null, null, null) : analysisMeta;
        voiceAnalysis = voiceAnalysis == null ? VoiceAnalysisReportResponse.unavailable("UNAVAILABLE", "Voice analysis unavailable.") : voiceAnalysis;
        terminology = terminology == null ? new Terminology(false, null, null) : terminology;
        defenseAnalysis = defenseAnalysis == null ? Map.of() : java.util.Collections.unmodifiableMap(new java.util.LinkedHashMap<>(defenseAnalysis));
    }

    public record NextVersionResponse(
        String title,
        List<NextVersionBlockResponse> blocks,
        String fullText
    ) {
        public NextVersionResponse {
            blocks = blocks == null ? List.of() : List.copyOf(blocks);
        }
    }

    public record NextVersionBlockResponse(
        String label,
        String text
    ) {
    }

    public record RecommendationDetailResponse(
        String title,
        String before,
        String after,
        String whyBeforeWeaker,
        String whyAfterBetter,
        AudienceEffectResponse audienceEffect
    ) {
        public RecommendationDetailResponse {
            audienceEffect = audienceEffect == null ? new AudienceEffectResponse(null, null) : audienceEffect;
        }
    }

    public record AudienceEffectResponse(
        String understandsBetter,
        String feelsMore
    ) {
    }


    public record VoiceAnalysisReportResponse(
        boolean available,
        String errorCode,
        String errorMessage,
        Integer overallVoiceScore,
        String shortComment,
        List<String> mainStrengths,
        List<String> mainRisks,
        List<VoiceMetricResponse> metrics,
        List<VoiceSegmentResponse> segments,
        VoiceDiagnosticsResponse diagnostics
    ) {
        public VoiceAnalysisReportResponse {
            mainStrengths = mainStrengths == null ? List.of() : List.copyOf(mainStrengths);
            mainRisks = mainRisks == null ? List.of() : List.copyOf(mainRisks);
            metrics = metrics == null ? List.of() : List.copyOf(metrics);
            segments = segments == null ? List.of() : List.copyOf(segments);
            diagnostics = diagnostics == null ? new VoiceDiagnosticsResponse(0, 0, 0, null, 0) : diagnostics;
        }

        public static VoiceAnalysisReportResponse unavailable(String errorCode, String errorMessage) {
            return new VoiceAnalysisReportResponse(
                false,
                errorCode,
                errorMessage,
                0,
                errorMessage,
                List.of(),
                List.of(errorMessage),
                List.of(),
                List.of(),
                new VoiceDiagnosticsResponse(0, 0, 0, "WavLM", 0)
            );
        }
    }

    public record VoiceMetricResponse(
        String id,
        String title,
        String unit,
        boolean available,
        Double optimalThreshold,
        boolean higherIsBetter,
        VoiceAggregateResponse aggregate,
        List<VoicePointResponse> series
    ) {
        public VoiceMetricResponse {
            aggregate = aggregate == null ? new VoiceAggregateResponse(null, null, null, null) : aggregate;
            series = series == null ? List.of() : List.copyOf(series);
        }
    }

    public record VoiceAggregateResponse(
        Double mean,
        Double min,
        Double max,
        String band
    ) {
    }

    public record VoicePointResponse(
        Double timeSec,
        Double startSec,
        Double endSec,
        Double value,
        String band,
        Integer segmentId
    ) {
    }

    public record VoiceSegmentResponse(
        Integer segmentId,
        Double startSec,
        Double endSec,
        Double durationSec,
        boolean used,
        String skipReason,
        Map<String, Double> scores
    ) {
        public VoiceSegmentResponse {
            scores = scores == null ? Map.of() : Map.copyOf(scores);
        }
    }

    public record VoiceDiagnosticsResponse(
        Integer segmentsTotal,
        Integer segmentsUsed,
        Integer segmentsSkipped,
        String model,
        Integer processingTimeMs
    ) {
    }

    public record AnalysisMetaResponse(
        String pitchType,
        String language,
        Integer targetDurationSec,
        Double actualDurationSec,
        String actualDuration,
        Integer actualSpeakingRateWpm,
        Boolean notesUsed,
        String model
    ) {
    }
}
