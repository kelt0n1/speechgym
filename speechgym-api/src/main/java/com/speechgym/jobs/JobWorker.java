package com.speechgym.jobs;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.LinkedHashSet;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.speechgym.asr.AsrClient;
import com.speechgym.asr.AsrTranscription;
import com.speechgym.artifacts.ArtifactEntity;
import com.speechgym.artifacts.ArtifactRepository;
import com.speechgym.artifacts.ArtifactService;
import com.speechgym.artifacts.ArtifactType;
import com.speechgym.reports.PdfReportGenerator;
import com.speechgym.reports.ReportAnalysisResponse;
import com.speechgym.reports.ReportGenerationException;
import com.speechgym.reports.ReportEntity;
import com.speechgym.reports.ReportGenerationResult;
import com.speechgym.reports.ReportRepository;
import com.speechgym.reports.SpeechReportClient;
import com.speechgym.sessions.SessionEntity;
import com.speechgym.sessions.SessionRepository;
import com.speechgym.storage.StorageService;
import com.speechgym.storage.StoredObject;
import com.speechgym.uploads.UploadEntity;
import com.speechgym.uploads.UploadService;
import com.speechgym.voice.VoiceAnalysisClient;
import com.speechgym.voice.VoiceAnalysisRequest;
import com.speechgym.voice.VoiceAnalysisResponse;

@Component
public class JobWorker {
    private static final Logger log = LoggerFactory.getLogger(JobWorker.class);
    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {
    };
    private static final Pattern WORD_PATTERN = Pattern.compile("[\\p{L}\\p{N}]+(?:[-'][\\p{L}\\p{N}]+)?");
    private static final String DEFAULT_PITCH_TYPE = "thesis_defense";
    private static final Set<String> SINGLE_WORD_FILLERS = Set.of(
        "э",
        "ээ",
        "эээ",
        "эм",
        "ну",
        "типа",
        "значит",
        "короче",
        "собственно"
    );
    private static final List<List<String>> MULTI_WORD_FILLERS = List.of(
        List.of("как", "бы"),
        List.of("в", "общем"),
        List.of("так", "сказать"),
        List.of("на", "самом", "деле"),
        List.of("это", "самое")
    );

    private final JobService jobService;
    private final UploadService uploadService;
    private final StorageService storageService;
    private final AsrClient asrClient;
    private final SpeechReportClient speechReportClient;
    private final VoiceAnalysisClient voiceAnalysisClient;
    private final ArtifactService artifactService;
    private final ArtifactRepository artifactRepository;
    private final JobPublisher jobPublisher;
    private final ReportRepository reportRepository;
    private final SessionRepository sessionRepository;
    private final PdfReportGenerator pdfReportGenerator;
    private final ObjectMapper objectMapper;
    private final Executor analysisExecutor;

    public JobWorker(
        JobService jobService,
        UploadService uploadService,
        StorageService storageService,
        AsrClient asrClient,
        SpeechReportClient speechReportClient,
        VoiceAnalysisClient voiceAnalysisClient,
        ArtifactService artifactService,
        ArtifactRepository artifactRepository,
        JobPublisher jobPublisher,
        ReportRepository reportRepository,
        SessionRepository sessionRepository,
        PdfReportGenerator pdfReportGenerator,
        ObjectMapper objectMapper,
        @Qualifier("analysisExecutor") Executor analysisExecutor
    ) {
        this.jobService = jobService;
        this.uploadService = uploadService;
        this.storageService = storageService;
        this.asrClient = asrClient;
        this.speechReportClient = speechReportClient;
        this.voiceAnalysisClient = voiceAnalysisClient;
        this.artifactService = artifactService;
        this.artifactRepository = artifactRepository;
        this.jobPublisher = jobPublisher;
        this.reportRepository = reportRepository;
        this.sessionRepository = sessionRepository;
        this.pdfReportGenerator = pdfReportGenerator;
        this.objectMapper = objectMapper;
        this.analysisExecutor = analysisExecutor;
    }

    @RabbitListener(queues = "${app.rabbit.queue}")
    public void consume(ProcessJobMessage message) {
        try {
            runAsrStage(message);
        }
        catch (Exception exception) {
            failJob(message.jobId(), exception);
        }
    }

    @RabbitListener(queues = "${app.rabbit.post-asr-queue}")
    public void consumePostAsr(PostAsrJobMessage message) {
        try {
            runPostAsrStages(message);
        }
        catch (Exception exception) {
            failJob(message.jobId(), exception);
        }
    }

    private void failJob(UUID jobId, Exception exception) {
        Throwable failure = exception;
        while (failure instanceof java.util.concurrent.CompletionException && failure.getCause() != null) {
            failure = failure.getCause();
        }
        if (failure instanceof ReportGenerationException reportFailure) {
            jobService.markFailed(jobId, reportFailure.errorCode(), reportFailure.getMessage());
        }
        else {
            jobService.markFailed(jobId, "WORKER_ERROR", failure.getMessage() == null ? "Analysis failed." : failure.getMessage());
        }
    }

    private void runAsrStage(ProcessJobMessage message) {
        JobEntity job = jobService.markStage(message.jobId(), JobStatus.RUNNING_ASR, 15, "ASR stage started.");
        UploadEntity upload = uploadService.getUploadForWorker(message.uploadId());
        StoredObject storedAudio = storageService.getObject(upload.getBucketName(), upload.getObjectKey());
        if (storedAudio == null || storedAudio.content() == null || storedAudio.content().length == 0) {
            throw new IllegalStateException("Audio upload is missing in object storage.");
        }
        log.info("Submitting uploadId={} jobId={} to ASR service", upload.getId(), job.getId());
        AsrTranscription transcription;
        Map<String, Object> inputMetadata = new java.util.LinkedHashMap<>();
        inputMetadata.put("stage", "ASR");
        inputMetadata.put("uploadId", upload.getId());
        try {
            transcription = asrClient.transcribe(upload.getOriginalFilename(), upload.getContentType(), storedAudio.content());
        }
        catch (Exception exception) {
            // The model can still answer using the session context; do not invent a transcript.
            transcription = new AsrTranscription("", 0.0d, "und", 0.0d, List.of());
            inputMetadata.put("inputIssue", safeErrorMessage(exception));
            log.warn("ASR unavailable for jobId={}; continuing with file/session context", job.getId());
        }
        inputMetadata.put("language", transcription.language() == null ? "und" : transcription.language());
        byte[] transcript = jsonBytes(transcription);
        ArtifactEntity asrArtifact = artifactService.storeArtifact(job, ArtifactType.ASR_TRANSCRIPT_JSON, "application/json", transcript, inputMetadata);
        jobService.markStageCompleted(job.getId(), JobStatus.RUNNING_ASR, 30, "ASR stage completed.", Map.of(
            "language", transcription.language() == null ? "und" : transcription.language(),
            "segments", transcription.segments().size()
        ));
        jobPublisher.publishPostAsr(new PostAsrJobMessage(
            job.getId(),
            job.getUserId(),
            job.getSessionId(),
            upload.getId(),
            asrArtifact.getId()
        ));
        log.info("ASR stage completed jobId={} uploadId={}; post-ASR stage enqueued", job.getId(), upload.getId());
    }

    private void runPostAsrStages(PostAsrJobMessage message) {
        JobEntity job = jobService.getJobForWorker(message.jobId());
        ArtifactEntity asrArtifact = loadAsrArtifact(message);
        AsrTranscription transcription = readAsrTranscription(asrArtifact);
        UploadEntity upload = uploadService.getUploadForWorker(message.uploadId());
        SessionEntity session = sessionRepository.findById(job.getSessionId())
            .orElseThrow(() -> new IllegalStateException("Session missing for job."));
        Map<String, Object> whisperJson = objectMapper.convertValue(transcription, MAP_TYPE);
        String pitchType = resolvePitchType(job);
        int targetDurationSec = resolveTargetDurationSec(job, session, transcription);
        String notes = resolveAnalysisNotes(job, session)
            + "\nФайл выступления: " + upload.getOriginalFilename() + ". Тип: " + upload.getContentType();
        if (asrArtifact.getMetadataJson() != null && asrArtifact.getMetadataJson().get("inputIssue") != null) {
            notes += "\nРаспознавание речи недоступно: " + asrArtifact.getMetadataJson().get("inputIssue")
                + ". Не приписывай пользователю непрозвучавшую речь. Дай полезный ответ по доступному контексту.";
        }
        final String analysisNotes = notes;

        JobEntity baseJob = job;
        jobService.markStage(message.jobId(), JobStatus.RUNNING_NLP, 45, "NLP stage started.");
        CompletableFuture<ReportAnalysisResponse> nlpFuture = CompletableFuture.supplyAsync(
            () -> runNlpStage(baseJob, whisperJson, pitchType, targetDurationSec, analysisNotes),
            analysisExecutor
        );

        jobService.markStage(message.jobId(), JobStatus.RUNNING_VOICE, 65, "Voice stage started.");
        CompletableFuture<VoiceStageResult> voiceFuture = CompletableFuture.supplyAsync(
            () -> runVoiceStage(baseJob, upload, asrArtifact),
            analysisExecutor
        );

        // NLP is required: report its failure immediately, even if voice is still
        // downloading a model. Only this thread updates completion statuses.
        ReportAnalysisResponse analysis = nlpFuture.join();
        jobService.markStageCompleted(job.getId(), JobStatus.RUNNING_NLP, 60,
            "NLP stage completed.", buildNlpStageMetadata(analysis));
        VoiceStageResult voiceStage = voiceFuture.join();
        jobService.markStageCompleted(job.getId(), JobStatus.RUNNING_VOICE, 85,
            voiceStage.analysis().isAvailable() ? "Voice stage completed." : "Voice stage completed with warning.",
            Map.of("segmentsUsed", voiceSegmentsUsed(voiceStage.analysis()),
                "status", voiceStage.analysis().isAvailable() ? "OK" : "FAILED"));

        job = jobService.markStage(message.jobId(), JobStatus.RUNNING_REPORT, 92, "Report stage started.");
        VoiceMetrics voiceMetrics = buildVoiceMetrics(transcription, analysis, voiceStage.analysis());
        ReportGenerationResult result = buildReportResult(analysis, voiceMetrics);
        byte[] pdf = pdfReportGenerator.generate(session.getTitle(), result, analysis, voiceStage.analysis());
        ArtifactEntity pdfArtifact = artifactService.storeArtifact(
            job,
            ArtifactType.REPORT_PDF,
            "application/pdf",
            pdf,
            Map.of("stage", "REPORT")
        );
        upsertReport(job, pdfArtifact.getId(), result);
        jobService.markStageCompleted(job.getId(), JobStatus.RUNNING_REPORT, 98, "Report generated.", Map.of());
        jobService.markDone(job.getId());
    }

    private ReportAnalysisResponse runNlpStage(
        JobEntity job,
        Map<String, Object> whisperJson,
        String pitchType,
        int targetDurationSec,
        String notes
    ) {
        log.info(
            "Submitting jobId={} to report service with pitchType={} targetDurationSec={}",
            job.getId(),
            pitchType,
            targetDurationSec
        );
        ReportAnalysisResponse analysis = speechReportClient.generateReport(whisperJson, pitchType, targetDurationSec, notes);
        byte[] nlp = jsonBytes(analysis);
        artifactService.storeArtifact(job, ArtifactType.NLP_ANALYSIS_JSON, "application/json", nlp, Map.of(
            "stage", "NLP",
            "source", "speechgym-report-service",
            "pitchType", pitchType,
            "targetDurationSec", targetDurationSec
        ));
        return analysis;
    }


 /*
  * @app.post("/analyze", response_model=AnalysisResponse,response_model_by_alias=True)
  * async def analyze(
  * session_id: str = Form(...),
  * audio: UploadFile = File(...),
  * whisper_json: UploadFile = File(...),
  * ):
  */

    private VoiceStageResult runVoiceStage(JobEntity job, UploadEntity upload, ArtifactEntity asrArtifact) {
        try {
            StoredObject storedAudio = storageService.getObject(upload.getBucketName(), upload.getObjectKey());
            if (storedAudio == null || storedAudio.content() == null || storedAudio.content().length == 0) {
                throw new IllegalStateException("Audio upload is missing in object storage.");
            }
            StoredObject storedTranscript = storageService.getObject(asrArtifact.getBucketName(), asrArtifact.getObjectKey());
            if (storedTranscript == null || storedTranscript.content() == null || storedTranscript.content().length == 0) {
                throw new IllegalStateException("ASR transcript artifact content is missing in object storage.");
            }
            VoiceAnalysisResponse voiceAnalysis = voiceAnalysisClient.analyze(new VoiceAnalysisRequest(
                job.getSessionId().toString(),
                upload.getOriginalFilename(),
                upload.getContentType(),
                storedAudio.content(),
                storedTranscript.content()
            ));
            artifactService.storeArtifact(job, ArtifactType.VOICE_ANALYSIS_JSON, "application/json", jsonBytes(voiceAnalysis), Map.of(
                "stage", "VOICE_ANALYSIS",
                "source", "speechgym-voice-analyzer",
                "model", voiceModelName(voiceAnalysis),
                "segmentsUsed", voiceSegmentsUsed(voiceAnalysis),
                "status", voiceAnalysis.isAvailable() ? "OK" : "FAILED"
            ));
            return new VoiceStageResult(voiceAnalysis);
        }
        catch (Exception exception) {
            log.warn("Voice analysis failed jobId={}. Continuing without voice section.", job.getId(), exception);
            VoiceAnalysisResponse unavailable = VoiceAnalysisResponse.unavailable(
                job.getSessionId().toString(),
                "VOICE_ANALYSIS_FAILED",
                safeErrorMessage(exception)
            );
            artifactService.storeArtifact(job, ArtifactType.VOICE_ANALYSIS_JSON, "application/json", jsonBytes(unavailable), Map.of(
                "stage", "VOICE_ANALYSIS",
                "source", "speechgym-voice-analyzer",
                "model", "WavLM",
                "segmentsUsed", 0,
                "status", "FAILED",
                "errorCode", "VOICE_ANALYSIS_FAILED"
            ));
            return new VoiceStageResult(unavailable);
        }
    }

    private ArtifactEntity loadAsrArtifact(PostAsrJobMessage message) {
        ArtifactEntity artifact = artifactRepository.findById(message.asrArtifactId())
            .orElseThrow(() -> new IllegalStateException("ASR transcript artifact is missing."));
        if (!message.jobId().equals(artifact.getJobId())) {
            throw new IllegalStateException("ASR transcript artifact belongs to another job.");
        }
        return artifact;
    }

    private AsrTranscription readAsrTranscription(ArtifactEntity artifact) {
        StoredObject storedTranscript = storageService.getObject(artifact.getBucketName(), artifact.getObjectKey());
        if (storedTranscript == null || storedTranscript.content() == null || storedTranscript.content().length == 0) {
            throw new IllegalStateException("ASR transcript artifact content is missing in object storage.");
        }
        try {
            return objectMapper.readValue(storedTranscript.content(), AsrTranscription.class);
        }
        catch (IOException exception) {
            throw new IllegalStateException("Unable to deserialize ASR transcript artifact.", exception);
        }
    }

    @Transactional
    protected void upsertReport(JobEntity job, UUID pdfArtifactId, ReportGenerationResult result) {
        ReportEntity report = reportRepository.findByJobId(job.getId()).orElseGet(ReportEntity::new);
        report.setJobId(job.getId());
        report.setUserId(job.getUserId());
        report.setSessionId(job.getSessionId());
        report.setPdfArtifactId(pdfArtifactId);
        report.setOverallScore(result.overallScore());
        report.setClarity(result.clarity());
        report.setPaceWpm(result.paceWpm());
        report.setFillerWordsCount(result.fillerWordsCount());
        report.setConfidence(result.confidence());
        report.setStructureScore(result.structureScore());
        report.setEmotionalTone(result.emotionalTone());
        report.setStrengths(result.strengths());
        report.setImprovements(result.improvements());
        report.setRecommendations(result.recommendations());
        reportRepository.save(report);
    }

    private byte[] jsonBytes(Object payload) {
        try {
            return objectMapper.writeValueAsBytes(payload);
        }
        catch (JsonProcessingException exception) {
            throw new IllegalStateException("Unable to serialize worker artifact payload.", exception);
        }
    }

    private Map<String, Object> buildNlpStageMetadata(ReportAnalysisResponse analysis) {
        ReportAnalysisResponse.PassportPitch passportPitch = analysis.report().passportPitch();
        ReportAnalysisResponse.NextPitch nextPitch = analysis.report().nextPitch();
        return Map.of(
            "strengths", passportPitch.strengths().size(),
            "blockers", passportPitch.blockers().size(),
            "nextPitchBlocks", nextPitch.blocks().size()
        );
    }

    private VoiceMetrics buildFallbackVoiceMetrics(AsrTranscription transcription, ReportAnalysisResponse analysis) {
        List<String> tokens = tokenizeWords(transcription.text());
        int wordCount = tokens.size();
        int fillerWordsCount = countFillerWords(tokens);
        int paceWpm = calculatePaceWpm(wordCount, estimateDurationSec(transcription));
        // Missing acoustics are unknown; never manufacture confidence from list lengths.
        return new VoiceMetrics(paceWpm, fillerWordsCount, 0, 0);
    }

    private VoiceMetrics buildVoiceMetrics(
        AsrTranscription transcription,
        ReportAnalysisResponse analysis,
        VoiceAnalysisResponse voiceAnalysis
    ) {
        VoiceMetrics fallback = buildFallbackVoiceMetrics(transcription, analysis);
        if (voiceAnalysis == null || !voiceAnalysis.isAvailable()) {
            return fallback;
        }
        Integer clarity = metricScore(voiceAnalysis, "clarity");
        Integer confidence = metricScore(voiceAnalysis, "confidence");
        // Whole-recording pace includes pauses; averaging voiced segments does not.
        return new VoiceMetrics(
            fallback.paceWpm(),
            fallback.fillerWordsCount(),
            clarity == null ? fallback.clarity() : clarity,
            confidence == null ? fallback.confidence() : confidence
        );
    }

    private Integer metricScore(VoiceAnalysisResponse voiceAnalysis, String metricId) {
        Double mean = metricMean(voiceAnalysis, metricId);
        if (mean == null) {
            return null;
        }
        return clamp((int) Math.round(mean * 100.0d), 0, 100);
    }

    private Double metricMean(VoiceAnalysisResponse voiceAnalysis, String metricId) {
        for (VoiceAnalysisResponse.Metric metric : voiceAnalysis.metrics()) {
            if (metricId.equals(metric.id()) && metric.aggregate() != null) {
                return metric.aggregate().mean();
            }
        }
        return null;
    }

    private ReportGenerationResult buildReportResult(ReportAnalysisResponse analysis, VoiceMetrics voiceMetrics) {
        ReportAnalysisResponse.PassportPitch passportPitch = analysis.report().passportPitch();
        ReportAnalysisResponse.NextPitch nextPitch = analysis.report().nextPitch();
        ReportAnalysisResponse.Recommendations recommendations = analysis.report().recommendations();

        List<String> strengths = mergeOrderedUnique(passportPitch.strengths());
        List<String> improvements = mergeOrderedUnique(passportPitch.blockers());
        List<String> recommendationTitles = recommendations.changes().stream()
            .map(ReportAnalysisResponse.RecommendationChange::title)
            .toList();
        List<String> mergedRecommendations = mergeOrderedUnique(
            passportPitch.nextVersionChanges(),
            recommendations.summary(),
            recommendationTitles
        );

        int structureScore = defenseScore(analysis, "structure");
        int overallScore = defenseScore(analysis, "overall");
        String emotionalTone = voiceMetrics.confidence() > 0 ? resolveEmotionalTone(voiceMetrics.confidence()) : "not_measured";

        return new ReportGenerationResult(
            overallScore,
            defenseScore(analysis, "spoken_clarity"),
            voiceMetrics.paceWpm(),
            voiceMetrics.fillerWordsCount(),
            voiceMetrics.confidence(),
            structureScore,
            emotionalTone,
            strengths,
            improvements,
            mergedRecommendations
        );
    }

    private int defenseScore(ReportAnalysisResponse analysis, String key) {
        Object scores = analysis.report().defense().get("scores");
        if (scores instanceof Map<?, ?> map && map.get(key) instanceof Number value) {
            return clamp(value.intValue(), 0, 100);
        }
        return 0;
    }

    private String voiceModelName(VoiceAnalysisResponse voiceAnalysis) {
        if (voiceAnalysis == null || voiceAnalysis.diagnostics() == null || voiceAnalysis.diagnostics().model() == null) {
            return "WavLM";
        }
        return voiceAnalysis.diagnostics().model();
    }

    private int voiceSegmentsUsed(VoiceAnalysisResponse voiceAnalysis) {
        if (voiceAnalysis == null || voiceAnalysis.diagnostics() == null || voiceAnalysis.diagnostics().segmentsUsed() == null) {
            return 0;
        }
        return voiceAnalysis.diagnostics().segmentsUsed();
    }

    private String safeErrorMessage(Exception exception) {
        String message = exception.getMessage();
        if (message == null || message.isBlank()) {
            return exception.getClass().getSimpleName();
        }
        return message;
    }

    private String resolvePitchType(JobEntity job) {
        String optionValue = readStringOption(job, "pitchType", "pitch_type");
        if (optionValue == null || optionValue.isBlank()) {
            return DEFAULT_PITCH_TYPE;
        }
        String normalized = optionValue.trim()
            .toLowerCase(Locale.ROOT)
            .replace('-', '_')
            .replace(' ', '_')
            .replaceAll("[^a-z0-9_]+", "");
        return normalized.isBlank() ? DEFAULT_PITCH_TYPE : normalized;
    }

    private int resolveTargetDurationSec(JobEntity job, SessionEntity session, AsrTranscription transcription) {
        Integer optionValue = readIntOption(job, "targetDurationSec", "target_duration_sec");
        if (optionValue != null) {
            return clamp(optionValue, 30, 7200);
        }
        if (session != null && session.getDurationTargetSeconds() > 0) {
            return clamp(session.getDurationTargetSeconds(), 30, 7200);
        }
        int derivedDuration = (int) Math.round(Math.max(estimateDurationSec(transcription), 30.0d));
        return clamp(derivedDuration, 30, 7200);
    }

    private String resolveAnalysisNotes(JobEntity job, SessionEntity session) {
        String notes = readStringOption(job, "notes", "userNotes", "user_notes", "sessionNotes", "session_notes");
        if (notes == null || notes.isBlank()) notes = session == null || session.getNotes() == null ? "" : session.getNotes().trim();
        if (session == null) return notes;
        return notes + "\n\nКонтекст выступления: " + session.getTitle()
            + ". Цель: " + (session.getGoal() == null ? "защита ВКР" : session.getGoal())
            + ". Аудитория: " + session.getAudienceType() + ". Формат: " + session.getScenario();
    }

    private String readStringOption(JobEntity job, String... keys) {
        Map<String, Object> options = job.getOptionsJson();
        if (options == null || options.isEmpty()) {
            return null;
        }
        for (String key : keys) {
            Object value = options.get(key);
            if (value instanceof String stringValue && !stringValue.isBlank()) {
                return stringValue;
            }
        }
        return null;
    }

    private Integer readIntOption(JobEntity job, String... keys) {
        Map<String, Object> options = job.getOptionsJson();
        if (options == null || options.isEmpty()) {
            return null;
        }
        for (String key : keys) {
            Object value = options.get(key);
            if (value instanceof Number numberValue) {
                return numberValue.intValue();
            }
            if (value instanceof String stringValue) {
                try {
                    return Integer.parseInt(stringValue.trim());
                }
                catch (NumberFormatException ignored) {
                    // Ignore malformed option values and fall back to derived duration.
                }
            }
        }
        return null;
    }

    private List<String> tokenizeWords(String text) {
        String source = text == null ? "" : text.toLowerCase(Locale.ROOT);
        java.util.regex.Matcher matcher = WORD_PATTERN.matcher(source);
        List<String> tokens = new ArrayList<>();
        while (matcher.find()) {
            tokens.add(matcher.group());
        }
        return tokens;
    }

    private int countFillerWords(List<String> tokens) {
        int count = 0;
        for (int index = 0; index < tokens.size(); index++) {
            if (SINGLE_WORD_FILLERS.contains(tokens.get(index))) {
                count++;
            }
            for (List<String> phrase : MULTI_WORD_FILLERS) {
                if (matchesPhrase(tokens, index, phrase)) {
                    count++;
                }
            }
        }
        return count;
    }

    private boolean matchesPhrase(List<String> tokens, int startIndex, List<String> phrase) {
        if (startIndex + phrase.size() > tokens.size()) {
            return false;
        }
        for (int offset = 0; offset < phrase.size(); offset++) {
            if (!phrase.get(offset).equals(tokens.get(startIndex + offset))) {
                return false;
            }
        }
        return true;
    }

    private int calculatePaceWpm(int wordCount, double durationSec) {
        if (wordCount <= 0 || durationSec <= 0.0d) {
            return 0;
        }
        return (int) Math.round((wordCount * 60.0d) / durationSec);
    }

    private double estimateDurationSec(AsrTranscription transcription) {
        if (transcription.duration() > 0.0d) {
            return transcription.duration();
        }
        double minStart = Double.MAX_VALUE;
        double maxEnd = 0.0d;
        for (AsrTranscription.AsrSegment segment : transcription.segments()) {
            minStart = Math.min(minStart, segment.start());
            maxEnd = Math.max(maxEnd, segment.end());
        }
        if (minStart == Double.MAX_VALUE || maxEnd <= minStart) {
            return 0.0d;
        }
        return maxEnd;
    }

    private List<String> mergeOrderedUnique(List<String>... lists) {
        LinkedHashSet<String> values = new LinkedHashSet<>();
        for (List<String> list : lists) {
            if (list == null) {
                continue;
            }
            for (String value : list) {
                if (value == null) {
                    continue;
                }
                String cleaned = value.trim();
                if (!cleaned.isBlank()) {
                    values.add(cleaned);
                }
            }
        }
        return List.copyOf(values);
    }

    private String resolveEmotionalTone(int confidence) {
        if (confidence >= 85) {
            return "confident";
        }
        if (confidence >= 72) {
            return "steady";
        }
        if (confidence >= 58) {
            return "neutral";
        }
        return "uncertain";
    }

    private int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }

    private record VoiceStageResult(
        VoiceAnalysisResponse analysis
    ) {
    }

    private record VoiceMetrics(
        int paceWpm,
        int fillerWordsCount,
        int clarity,
        int confidence
    ) {
    }
}
