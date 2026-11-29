package com.speechgym.reports;

import java.io.IOException;
import java.util.Map;
import java.util.UUID;
import java.util.List;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.speechgym.artifacts.ArtifactEntity;
import com.speechgym.artifacts.ArtifactRepository;
import com.speechgym.artifacts.ArtifactType;
import com.speechgym.common.error.ResourceNotFoundException;
import com.speechgym.reports.dto.ReportSummaryResponse;
import com.speechgym.sessions.SessionService;
import com.speechgym.storage.StoredObject;
import com.speechgym.storage.StorageService;
import com.speechgym.voice.VoiceAnalysisResponse;
import com.fasterxml.jackson.databind.ObjectMapper;

@Service
public class ReportService {
    private static final Logger log = LoggerFactory.getLogger(ReportService.class);

    private final ReportRepository reportRepository;
    private final ArtifactRepository artifactRepository;
    private final StorageService storageService;
    private final SessionService sessionService;
    private final ObjectMapper objectMapper;
    private final PdfReportGenerator pdfReportGenerator;

    public ReportService(
        ReportRepository reportRepository,
        ArtifactRepository artifactRepository,
        StorageService storageService,
        SessionService sessionService,
        ObjectMapper objectMapper,
        PdfReportGenerator pdfReportGenerator
    ) {
        this.reportRepository = reportRepository;
        this.artifactRepository = artifactRepository;
        this.storageService = storageService;
        this.sessionService = sessionService;
        this.objectMapper = objectMapper;
        this.pdfReportGenerator = pdfReportGenerator;
    }

    @Transactional(readOnly = true)
    public ReportSummaryResponse get(UUID userId, UUID reportId) {
        ReportEntity report = requireOwnedReport(userId, reportId);
        return toResponse(report);
    }

    @Transactional(readOnly = true)
    public List<ReportSummaryResponse> listBySession(UUID userId, UUID sessionId) {
        sessionService.requireOwnedSession(userId, sessionId);
        return reportRepository.findBySessionIdAndUserIdOrderByCreatedAtAsc(sessionId, userId).stream()
            .map(this::toResponse)
            .toList();
    }

    @Transactional(readOnly = true)
    public ResponseEntity<byte[]> downloadPdf(UUID userId, UUID reportId) {
        ReportEntity report = requireOwnedReport(userId, reportId);
        StoredAnalysis stored = loadDetailedAnalysis(userId, report.getJobId())
            .orElseGet(() -> new StoredAnalysis(new ReportAnalysisResponse(null, null), entityModelContent(report)));
        ReportAnalysisResponse.ReportPayload payload = stored.analysis().report();
        Map<String, Object> defense = new java.util.LinkedHashMap<>(payload.defense());
        defense.put("modelOutput", stored.output());
        ReportAnalysisResponse analysis = new ReportAnalysisResponse(new ReportAnalysisResponse.ReportPayload(
            payload.passportPitch(), payload.nextPitch(), payload.recommendations(), payload.terminology(), defense), stored.analysis().meta());
        ReportGenerationResult result = new ReportGenerationResult(report.getOverallScore(), report.getClarity(),
            report.getPaceWpm(), report.getFillerWordsCount(), report.getConfidence(), report.getStructureScore(),
            report.getEmotionalTone(), report.getStrengths(), report.getImprovements(), report.getRecommendations());
        byte[] pdf = pdfReportGenerator.generate("", result, analysis,
            loadVoiceAnalysis(userId, report.getJobId()).orElse(null));
        return ResponseEntity.ok()
            .contentType(MediaType.APPLICATION_PDF)
            .header(
                HttpHeaders.CONTENT_DISPOSITION,
                ContentDisposition.attachment().filename("speechthesis-report-" + reportId + ".pdf").build().toString()
            )
            .body(pdf);
    }

    ReportSummaryResponse toResponse(ReportEntity report) {
        StoredAnalysis stored = loadDetailedAnalysis(report.getUserId(), report.getJobId())
            .orElseGet(() -> new StoredAnalysis(new ReportAnalysisResponse(null, null), entityModelContent(report)));
        ReportAnalysisResponse analysis = stored.analysis();
        ReportAnalysisResponse.PassportPitch passportPitch = analysis.report().passportPitch();
        ReportAnalysisResponse.NextPitch nextPitch = analysis.report().nextPitch();
        ReportAnalysisResponse.Recommendations detailedRecommendations = analysis.report().recommendations();
        VoiceAnalysisResponse voiceAnalysis = loadVoiceAnalysis(report.getUserId(), report.getJobId()).orElse(null);
        return new ReportSummaryResponse(
            report.getId(),
            report.getJobId(),
            report.getSessionId(),
            report.getOverallScore(),
            report.getClarity(),
            report.getPaceWpm(),
            report.getFillerWordsCount(),
            report.getConfidence(),
            report.getStructureScore(),
            report.getEmotionalTone(),
            report.getStrengths(),
            report.getImprovements(),
            report.getRecommendations(),
            passportPitch.nextVersionChanges(),
            mapNextVersion(nextPitch),
            detailedRecommendations.summary(),
            mapRecommendationDetails(detailedRecommendations.changes()),
            mapAnalysisMeta(analysis.meta()),
            mapVoiceAnalysis(voiceAnalysis),
            analysis.report().terminology(),
            analysis.report().defense(),
            stored.output(),
            report.getCreatedAt()
        );
    }

    private record StoredAnalysis(ReportAnalysisResponse analysis, Object output) {}

    private Object entityModelContent(ReportEntity report) {
        Map<String, Object> text = new java.util.LinkedHashMap<>();
        text.put("strengths", report.getStrengths());
        text.put("blockers", report.getImprovements());
        text.put("recommendations", report.getRecommendations());
        return text;
    }

    private Optional<StoredAnalysis> loadDetailedAnalysis(UUID userId, UUID jobId) {
        return artifactRepository.findByJobIdAndTypeAndUserId(jobId, ArtifactType.NLP_ANALYSIS_JSON, userId)
            .flatMap(this::readAnalysisArtifact);
    }

    private Optional<VoiceAnalysisResponse> loadVoiceAnalysis(UUID userId, UUID jobId) {
        return artifactRepository.findByJobIdAndTypeAndUserId(jobId, ArtifactType.VOICE_ANALYSIS_JSON, userId)
            .flatMap(this::readVoiceArtifact);
    }

    private Optional<VoiceAnalysisResponse> readVoiceArtifact(ArtifactEntity artifact) {
        StoredObject storedObject;
        try { storedObject = storageService.getObject(artifact.getBucketName(), artifact.getObjectKey()); }
        catch (ResourceNotFoundException exception) { return Optional.empty(); }
        if (storedObject == null || storedObject.content() == null || storedObject.content().length == 0) {
            return Optional.empty();
        }
        try {
            return Optional.of(objectMapper.readValue(storedObject.content(), VoiceAnalysisResponse.class));
        }
        catch (IOException exception) {
            log.warn(
                "Unable to parse voice analysis artifact artifactId={} jobId={}",
                artifact.getId(),
                artifact.getJobId(),
                exception
            );
            return Optional.empty();
        }
    }

    private Optional<StoredAnalysis> readAnalysisArtifact(ArtifactEntity artifact) {
        StoredObject storedObject;
        try { storedObject = storageService.getObject(artifact.getBucketName(), artifact.getObjectKey()); }
        catch (ResourceNotFoundException exception) { return Optional.empty(); }
        if (storedObject == null || storedObject.content() == null || storedObject.content().length == 0) {
            return Optional.empty();
        }
        try {
            Object raw = objectMapper.readValue(storedObject.content(), Object.class);
            Object output = ModelReportContent.extract(raw);
            ReportAnalysisResponse analysis;
            try {
                analysis = objectMapper.convertValue(raw, ReportAnalysisResponse.class);
            }
            catch (IllegalArgumentException exception) {
                // Preserve the real response even when an older DTO cannot decode it.
                log.info("Serving saved model content without DTO conversion artifactId={} jobId={}", artifact.getId(), artifact.getJobId());
                analysis = new ReportAnalysisResponse(null, null);
            }
            return Optional.of(new StoredAnalysis(analysis, output));
        }
        catch (IOException exception) {
            log.info("Serving saved model text artifactId={} jobId={}", artifact.getId(), artifact.getJobId());
            return Optional.of(new StoredAnalysis(new ReportAnalysisResponse(null, null),
                new String(storedObject.content(), java.nio.charset.StandardCharsets.UTF_8)));
        }
    }

    private ReportSummaryResponse.NextVersionResponse mapNextVersion(ReportAnalysisResponse.NextPitch nextPitch) {
        return new ReportSummaryResponse.NextVersionResponse(
            nextPitch.title(),
            nextPitch.blocks().stream()
                .map(block -> new ReportSummaryResponse.NextVersionBlockResponse(block.label(), block.text()))
                .toList(),
            nextPitch.fullText()
        );
    }

    private List<ReportSummaryResponse.RecommendationDetailResponse> mapRecommendationDetails(
        List<ReportAnalysisResponse.RecommendationChange> changes
    ) {
        return changes.stream()
            .map(change -> new ReportSummaryResponse.RecommendationDetailResponse(
                change.title(),
                change.before(),
                change.after(),
                change.whyBeforeWeaker(),
                change.whyAfterBetter(),
                new ReportSummaryResponse.AudienceEffectResponse(
                    change.audienceEffect().understandsBetter(),
                    change.audienceEffect().feelsMore()
                )
            ))
            .toList();
    }

    private ReportSummaryResponse.VoiceAnalysisReportResponse mapVoiceAnalysis(VoiceAnalysisResponse voiceAnalysis) {
        if (voiceAnalysis == null) {
            return ReportSummaryResponse.VoiceAnalysisReportResponse.unavailable(
                "UNAVAILABLE",
                "Voice analysis unavailable."
            );
        }
        VoiceAnalysisResponse.Summary summary = voiceAnalysis.summary();
        if (!voiceAnalysis.isAvailable()) {
            return ReportSummaryResponse.VoiceAnalysisReportResponse.unavailable(
                voiceAnalysis.error() == null ? "VOICE_ANALYSIS_FAILED" : voiceAnalysis.error(),
                voiceAnalysis.message() == null ? "Voice analysis is temporarily unavailable." : voiceAnalysis.message()
            );
        }
        return new ReportSummaryResponse.VoiceAnalysisReportResponse(
            true,
            null,
            null,
            summary == null ? 0 : summary.overallVoiceScore(),
            summary == null ? null : summary.shortComment(),
            summary == null ? List.of() : summary.mainStrengths(),
            summary == null ? List.of() : summary.mainRisks(),
            voiceAnalysis.metrics().stream().map(this::mapVoiceMetric).toList(),
            voiceAnalysis.segments().stream().map(this::mapVoiceSegment).toList(),
            mapVoiceDiagnostics(voiceAnalysis.diagnostics())
        );
    }

    private ReportSummaryResponse.VoiceMetricResponse mapVoiceMetric(VoiceAnalysisResponse.Metric metric) {
        return new ReportSummaryResponse.VoiceMetricResponse(
            metric.id(),
            metric.title(),
            metric.unit(),
            !Boolean.FALSE.equals(metric.available()),
            metric.optimalThreshold(),
            !Boolean.FALSE.equals(metric.higherIsBetter()),
            metric.aggregate() == null
                ? new ReportSummaryResponse.VoiceAggregateResponse(null, null, null, null)
                : new ReportSummaryResponse.VoiceAggregateResponse(
                    metric.aggregate().mean(),
                    metric.aggregate().min(),
                    metric.aggregate().max(),
                    metric.aggregate().band()
                ),
            metric.series().stream()
                .map(point -> new ReportSummaryResponse.VoicePointResponse(
                    point.timeSec(),
                    point.startSec(),
                    point.endSec(),
                    point.value(),
                    point.band(),
                    point.segmentId()
                ))
                .toList()
        );
    }

    private ReportSummaryResponse.VoiceSegmentResponse mapVoiceSegment(VoiceAnalysisResponse.Segment segment) {
        return new ReportSummaryResponse.VoiceSegmentResponse(
            segment.segmentId(),
            segment.startSec(),
            segment.endSec(),
            segment.durationSec(),
            Boolean.TRUE.equals(segment.used()),
            segment.skipReason(),
            segment.scores()
        );
    }

    private ReportSummaryResponse.VoiceDiagnosticsResponse mapVoiceDiagnostics(VoiceAnalysisResponse.Diagnostics diagnostics) {
        if (diagnostics == null) {
            return new ReportSummaryResponse.VoiceDiagnosticsResponse(0, 0, 0, "WavLM", 0);
        }
        return new ReportSummaryResponse.VoiceDiagnosticsResponse(
            diagnostics.segmentsTotal(),
            diagnostics.segmentsUsed(),
            diagnostics.segmentsSkipped(),
            diagnostics.model(),
            diagnostics.processingTimeMs()
        );
    }

    private ReportSummaryResponse.AnalysisMetaResponse mapAnalysisMeta(ReportAnalysisResponse.Meta meta) {
        return new ReportSummaryResponse.AnalysisMetaResponse(
            meta.pitchType(),
            meta.language(),
            meta.targetDurationSec(),
            meta.actualDurationSec(),
            meta.actualDuration(),
            meta.actualSpeakingRateWpm(),
            meta.notesUsed(),
            meta.model()
        );
    }

    ReportEntity requireOwnedReport(UUID userId, UUID reportId) {
        return reportRepository.findByIdAndUserId(reportId, userId)
            .orElseThrow(() -> new ResourceNotFoundException("Report was not found."));
    }
}
