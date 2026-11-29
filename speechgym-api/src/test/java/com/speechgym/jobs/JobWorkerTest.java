package com.speechgym.jobs;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.when;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.speechgym.asr.AsrClient;
import com.speechgym.asr.AsrTranscription;
import com.speechgym.artifacts.ArtifactEntity;
import com.speechgym.artifacts.ArtifactRepository;
import com.speechgym.artifacts.ArtifactService;
import com.speechgym.artifacts.ArtifactType;
import com.speechgym.reports.PdfReportGenerator;
import com.speechgym.reports.ReportAnalysisResponse;
import com.speechgym.reports.ReportEntity;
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

@ExtendWith(MockitoExtension.class)
class JobWorkerTest {
    @Mock
    private JobService jobService;

    @Mock
    private UploadService uploadService;

    @Mock
    private StorageService storageService;

    @Mock
    private AsrClient asrClient;

    @Mock
    private SpeechReportClient speechReportClient;

    @Mock
    private VoiceAnalysisClient voiceAnalysisClient;

    @Mock
    private ArtifactService artifactService;

    @Mock
    private ArtifactRepository artifactRepository;

    @Mock
    private JobPublisher jobPublisher;

    @Mock
    private ReportRepository reportRepository;

    @Mock
    private SessionRepository sessionRepository;

    @Mock
    private PdfReportGenerator pdfReportGenerator;

    @Test
    void videoWithoutRecognizableAudioStillProceedsToDeepSeek() throws Exception {
        UUID jobId = UUID.randomUUID(), uploadId = UUID.randomUUID(), artifactId = UUID.randomUUID();
        JobEntity job = new JobEntity();
        ReflectionTestUtils.setField(job, "id", jobId);
        job.setUserId(UUID.randomUUID()); job.setSessionId(UUID.randomUUID()); job.setUploadId(uploadId);
        UploadEntity upload = new UploadEntity();
        ReflectionTestUtils.setField(upload, "id", uploadId);
        upload.setOriginalFilename("silent-video.mp4"); upload.setContentType("video/mp4");
        upload.setBucketName("uploads"); upload.setObjectKey("video");
        ArtifactEntity artifact = new ArtifactEntity();
        ReflectionTestUtils.setField(artifact, "id", artifactId);
        when(jobService.markStage(eq(jobId), eq(JobStatus.RUNNING_ASR), eq(15), any())).thenReturn(job);
        when(uploadService.getUploadForWorker(uploadId)).thenReturn(upload);
        when(storageService.getObject("uploads", "video")).thenReturn(new StoredObject(new byte[]{1}, "video/mp4", 1));
        when(asrClient.transcribe(any(), any(), any())).thenThrow(new IllegalStateException("No audio stream"));
        when(artifactService.storeArtifact(eq(job), eq(ArtifactType.ASR_TRANSCRIPT_JSON), any(), any(), any())).thenReturn(artifact);
        JobWorker worker = new JobWorker(jobService, uploadService, storageService, asrClient, speechReportClient,
            voiceAnalysisClient, artifactService, artifactRepository, jobPublisher, reportRepository, sessionRepository,
            pdfReportGenerator, new ObjectMapper(), Runnable::run);
        worker.consume(new ProcessJobMessage(jobId, job.getUserId(), job.getSessionId(), uploadId));
        verify(jobPublisher).publishPostAsr(new PostAsrJobMessage(jobId, job.getUserId(), job.getSessionId(), uploadId, artifactId));
        verify(jobService, never()).markFailed(any(), any(), any());
        ArgumentCaptor<byte[]> content = ArgumentCaptor.forClass(byte[].class);
        ArgumentCaptor<Map<String, Object>> meta = ArgumentCaptor.forClass(Map.class);
        verify(artifactService).storeArtifact(eq(job), eq(ArtifactType.ASR_TRANSCRIPT_JSON), any(), content.capture(), meta.capture());
        assertThat(new ObjectMapper().readTree(content.getValue()).get("text").asText()).isEmpty();
        assertThat(meta.getValue()).containsEntry("inputIssue", "No audio stream");
    }

    @Test
    void nlpFailureIsReportedImmediatelyAndLateVoiceCannotRestoreRunningStatus() throws Exception {
        UUID jobId = UUID.randomUUID();
        UUID sessionId = UUID.randomUUID();
        UUID uploadId = UUID.randomUUID();
        UUID artifactId = UUID.randomUUID();
        JobEntity job = new JobEntity();
        ReflectionTestUtils.setField(job, "id", jobId);
        job.setSessionId(sessionId);
        UploadEntity upload = new UploadEntity();
        upload.setBucketName("uploads");
        upload.setObjectKey("demo.wav");
        upload.setOriginalFilename("demo.wav");
        upload.setContentType("audio/wav");
        ArtifactEntity artifact = new ArtifactEntity();
        artifact.setJobId(jobId);
        artifact.setBucketName("artifacts");
        artifact.setObjectKey("transcript.json");
        SessionEntity session = new SessionEntity();
        session.setDurationTargetSeconds(60);
        ObjectMapper objectMapper = new ObjectMapper();
        byte[] transcript = objectMapper.writeValueAsBytes(new AsrTranscription(1.0, "ru", 1.0, List.of()));
        when(jobService.getJobForWorker(jobId)).thenReturn(job);
        when(artifactRepository.findById(artifactId)).thenReturn(Optional.of(artifact));
        when(uploadService.getUploadForWorker(uploadId)).thenReturn(upload);
        when(sessionRepository.findById(sessionId)).thenReturn(Optional.of(session));
        when(storageService.getObject("artifacts", "transcript.json"))
            .thenReturn(new StoredObject(transcript, "application/json", transcript.length));
        when(storageService.getObject("uploads", "demo.wav"))
            .thenReturn(new StoredObject(new byte[] {1}, "audio/wav", 1));

        CountDownLatch voiceStarted = new CountDownLatch(1);
        CountDownLatch releaseVoice = new CountDownLatch(1);
        CountDownLatch nlpFailed = new CountDownLatch(1);
        when(voiceAnalysisClient.analyze(any())).thenAnswer(invocation -> {
            voiceStarted.countDown();
            if (!releaseVoice.await(5, TimeUnit.SECONDS)) {
                throw new IllegalStateException("Test did not release voice analysis.");
            }
            return VoiceAnalysisResponse.unavailable(sessionId.toString(), "OFFLINE", "Voice unavailable.");
        });
        when(speechReportClient.generateReport(any(), any(), anyInt(), any())).thenAnswer(invocation -> {
            if (!voiceStarted.await(5, TimeUnit.SECONDS)) {
                throw new IllegalStateException("Voice analysis did not start.");
            }
            nlpFailed.countDown();
            throw new com.speechgym.reports.ReportGenerationException("MODEL_TIMEOUT", "Report service timed out.", null);
        });

        ExecutorService analysisExecutor = Executors.newFixedThreadPool(2);
        ExecutorService consumerExecutor = Executors.newSingleThreadExecutor();
        try {
            JobWorker worker = new JobWorker(
                jobService, uploadService, storageService, asrClient, speechReportClient,
                voiceAnalysisClient, artifactService, artifactRepository, jobPublisher,
                reportRepository, sessionRepository, pdfReportGenerator, objectMapper, analysisExecutor
            );
            CompletableFuture<Void> processing = CompletableFuture.runAsync(
                () -> worker.consumePostAsr(new PostAsrJobMessage(jobId, UUID.randomUUID(), sessionId, uploadId, artifactId)),
                consumerExecutor
            );
            assertThat(nlpFailed.await(5, TimeUnit.SECONDS)).isTrue();
            processing.get(5, TimeUnit.SECONDS);
            verify(jobService).markFailed(eq(jobId), eq("MODEL_TIMEOUT"), eq("Report service timed out."));
            releaseVoice.countDown();
            analysisExecutor.shutdown();
            assertThat(analysisExecutor.awaitTermination(5, TimeUnit.SECONDS)).isTrue();
            verify(jobService, never()).markStageCompleted(any(), any(), anyInt(), any(), any());
            verify(jobService, never()).markDone(any());
        }
        finally {
            releaseVoice.countDown();
            consumerExecutor.shutdownNow();
            analysisExecutor.shutdownNow();
            assertThat(consumerExecutor.awaitTermination(5, TimeUnit.SECONDS)).isTrue();
            assertThat(analysisExecutor.awaitTermination(5, TimeUnit.SECONDS)).isTrue();
        }
    }

    @Test
    void consumeLoadsAudioFromStorageAndStoresRawAsrTranscript() throws Exception {
        ObjectMapper objectMapper = new ObjectMapper();
        JobWorker worker = new JobWorker(
            jobService,
            uploadService,
            storageService,
            asrClient,
            speechReportClient,
            voiceAnalysisClient,
            artifactService,
            artifactRepository,
            jobPublisher,
            reportRepository,
            sessionRepository,
            pdfReportGenerator,
            objectMapper,
            Runnable::run
        );

        UUID jobId = UUID.randomUUID();
        UUID userId = UUID.randomUUID();
        UUID sessionId = UUID.randomUUID();
        UUID uploadId = UUID.randomUUID();

        JobEntity job = new JobEntity();
        ReflectionTestUtils.setField(job, "id", jobId);
        job.setUserId(userId);
        job.setSessionId(sessionId);
        job.setUploadId(uploadId);

        UploadEntity upload = new UploadEntity();
        ReflectionTestUtils.setField(upload, "id", uploadId);
        upload.setBucketName("speechgym-uploads");
        upload.setObjectKey("user/session/uploads/demo.wav");
        upload.setContentType("audio/wav");
        upload.setOriginalFilename("demo.wav");

        SessionEntity session = new SessionEntity();
        ReflectionTestUtils.setField(session, "id", sessionId);
        session.setTitle("Demo session");
        session.setDurationTargetSeconds(420);
        session.setNotes("Focus on traction and the closing ask.");

        ArtifactEntity storedArtifact = new ArtifactEntity();
        ReflectionTestUtils.setField(storedArtifact, "id", UUID.randomUUID());
        storedArtifact.setJobId(jobId);
        storedArtifact.setBucketName("speechgym-artifacts");
        storedArtifact.setObjectKey("user/session/job/asr_transcript_json");

        when(jobService.markStage(eq(jobId), eq(JobStatus.RUNNING_ASR), eq(15), any())).thenReturn(job);
        when(jobService.markStage(eq(jobId), eq(JobStatus.RUNNING_NLP), eq(45), any())).thenReturn(job);
        when(jobService.markStage(eq(jobId), eq(JobStatus.RUNNING_VOICE), eq(65), any())).thenReturn(job);
        when(jobService.markStage(eq(jobId), eq(JobStatus.RUNNING_REPORT), eq(92), any())).thenReturn(job);
        when(uploadService.getUploadForWorker(uploadId)).thenReturn(upload);
        when(storageService.getObject(upload.getBucketName(), upload.getObjectKey()))
            .thenReturn(new StoredObject("audio-bytes".getBytes(StandardCharsets.UTF_8), "audio/wav", 11));
        when(asrClient.transcribe(eq("demo.wav"), eq("audio/wav"), any()))
            .thenReturn(new AsrTranscription(
                1.2,
                "ru",
                0.99,
                List.of(new AsrTranscription.AsrSegment(
                    0.0,
                    1.2,
                    "privet mir",
                    List.of(new AsrTranscription.AsrWord(0.0, 0.5, "privet"))
                ))
            ));
        when(speechReportClient.generateReport(any(), eq("thesis_defense"), anyInt(), any()))
            .thenReturn(new ReportAnalysisResponse(
                new ReportAnalysisResponse.ReportPayload(
                    new ReportAnalysisResponse.PassportPitch(
                        List.of("Strong opening"),
                        List.of("Sharpen the ask"),
                        List.of("Add a clearer closing ask")
                    ),
                    new ReportAnalysisResponse.NextPitch(
                        "Next version",
                        List.of(
                            new ReportAnalysisResponse.NextPitchBlock("Intro", "Demo intro"),
                            new ReportAnalysisResponse.NextPitchBlock("Ask", "Demo ask")
                        ),
                        "Demo full text"
                    ),
                    new ReportAnalysisResponse.Recommendations(
                        List.of("Open with a stronger market hook"),
                        List.of(
                            new ReportAnalysisResponse.RecommendationChange(
                                "Opening",
                                "Old opening",
                                "New opening",
                                "Old opening is too vague",
                                "New opening is clearer",
                                new ReportAnalysisResponse.AudienceEffect(
                                    "Audience understands faster",
                                    "Audience feels more confidence"
                                )
                            )
                        )
                    )
                ),
                new ReportAnalysisResponse.Meta("thesis_defense", "ru", 420, 1.2, "0:01", 100, true, "deepseek-flash")
            ));
        when(voiceAnalysisClient.analyze(any()))
            .thenReturn(new VoiceAnalysisResponse(
                "1.0",
                sessionId.toString(),
                true,
                new VoiceAnalysisResponse.AudioInfo(1.2, 16000, 1),
                new VoiceAnalysisResponse.Summary(82, List.of("Stable energy"), List.of(), "Voice is stable."),
                List.of(
                    new VoiceAnalysisResponse.Metric(
                        "clarity",
                        "Clarity",
                        "score",
                        true,
                        0.68,
                        true,
                        new VoiceAnalysisResponse.Aggregate(0.82, 0.8, 0.84, "good"),
                        List.of()
                    ),
                    new VoiceAnalysisResponse.Metric(
                        "confidence",
                        "Confidence",
                        "score",
                        true,
                        0.70,
                        true,
                        new VoiceAnalysisResponse.Aggregate(0.80, 0.78, 0.82, "good"),
                        List.of()
                    ),
                    new VoiceAnalysisResponse.Metric(
                        "pace",
                        "Pace",
                        "wpm",
                        true,
                        145.0,
                        false,
                        new VoiceAnalysisResponse.Aggregate(145.0, 145.0, 145.0, "ok"),
                        List.of()
                    )
                ),
                List.of(),
                new VoiceAnalysisResponse.Diagnostics(1, 1, 0, "WavLM", 25),
                null,
                null
            ));
        when(reportRepository.findByJobId(jobId)).thenReturn(Optional.empty());
        when(jobService.getJobForWorker(jobId)).thenReturn(job);
        when(artifactRepository.findById(storedArtifact.getId())).thenReturn(Optional.of(storedArtifact));
        when(storageService.getObject(storedArtifact.getBucketName(), storedArtifact.getObjectKey()))
            .thenReturn(new StoredObject(objectMapper.writeValueAsBytes(new AsrTranscription(
                1.2,
                "ru",
                0.99,
                List.of(new AsrTranscription.AsrSegment(
                    0.0,
                    1.2,
                    "privet mir",
                    List.of(new AsrTranscription.AsrWord(0.0, 0.5, "privet"))
                ))
            )), "application/json", 128));
        when(sessionRepository.findById(sessionId)).thenReturn(Optional.of(session));
        when(pdfReportGenerator.generate(eq("Demo session"), any(), any(), any()))
            .thenReturn("pdf".getBytes(StandardCharsets.UTF_8));
        when(artifactService.storeArtifact(eq(job), any(), any(), any(), any())).thenReturn(storedArtifact);

        worker.consume(new ProcessJobMessage(jobId, userId, sessionId, uploadId));
        worker.consumePostAsr(new PostAsrJobMessage(jobId, userId, sessionId, uploadId, storedArtifact.getId()));

        ArgumentCaptor<ArtifactType> typeCaptor = ArgumentCaptor.forClass(ArtifactType.class);
        ArgumentCaptor<byte[]> bytesCaptor = ArgumentCaptor.forClass(byte[].class);
        verify(artifactService, org.mockito.Mockito.atLeastOnce())
            .storeArtifact(eq(job), typeCaptor.capture(), eq("application/json"), bytesCaptor.capture(), any());

        int asrCallIndex = typeCaptor.getAllValues().indexOf(ArtifactType.ASR_TRANSCRIPT_JSON);
        assertThat(asrCallIndex).isGreaterThanOrEqualTo(0);
        String storedTranscript = new String(bytesCaptor.getAllValues().get(asrCallIndex), StandardCharsets.UTF_8);
        assertThat(storedTranscript).contains("\"language\":\"ru\"");
        assertThat(storedTranscript).contains("\"text\":\"privet mir\"");
        assertThat(storedTranscript).contains("privet mir");
        ArgumentCaptor<PostAsrJobMessage> postAsrMessageCaptor = ArgumentCaptor.forClass(PostAsrJobMessage.class);
        verify(jobPublisher).publishPostAsr(postAsrMessageCaptor.capture());
        assertThat(postAsrMessageCaptor.getValue().asrArtifactId()).isEqualTo(storedArtifact.getId());
        ArgumentCaptor<Map<String, Object>> whisperCaptor = ArgumentCaptor.forClass(Map.class);
        verify(speechReportClient).generateReport(
            whisperCaptor.capture(),
            eq("thesis_defense"),
            eq(420),
            org.mockito.ArgumentMatchers.startsWith("Focus on traction and the closing ask.")
        );
        assertThat(whisperCaptor.getValue()).containsEntry("language", "ru");
        assertThat(whisperCaptor.getValue().get("text")).isEqualTo("privet mir");
        ArgumentCaptor<VoiceAnalysisRequest> voiceRequestCaptor = ArgumentCaptor.forClass(VoiceAnalysisRequest.class);
        verify(voiceAnalysisClient).analyze(voiceRequestCaptor.capture());
        VoiceAnalysisRequest voiceRequest = voiceRequestCaptor.getValue();
        assertThat(voiceRequest.sessionId()).isEqualTo(sessionId.toString());
        assertThat(voiceRequest.filename()).isEqualTo("demo.wav");
        assertThat(voiceRequest.contentType()).isEqualTo("audio/wav");
        assertThat(new String(voiceRequest.audioBytes(), StandardCharsets.UTF_8)).isEqualTo("audio-bytes");
        assertThat(new String(voiceRequest.whisperJsonBytes(), StandardCharsets.UTF_8)).contains("\"language\":\"ru\"");
        ArgumentCaptor<ReportEntity> reportCaptor = ArgumentCaptor.forClass(ReportEntity.class);
        verify(reportRepository).save(reportCaptor.capture());
        assertThat(reportCaptor.getValue().getPaceWpm()).isEqualTo(100);
        verify(jobService).markDone(jobId);
    }
}
