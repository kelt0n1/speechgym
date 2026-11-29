package com.speechgym.reports;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.speechgym.artifacts.*;
import com.speechgym.sessions.SessionService;
import com.speechgym.storage.*;

class ReportServiceTest {
    @Test
    void dtoMismatchDoesNotReplaceSavedModelTextWithAnEmptyReport() throws Exception {
        ArtifactRepository artifacts = mock(ArtifactRepository.class);
        StorageService storage = mock(StorageService.class);
        UUID job = UUID.randomUUID(), user = UUID.randomUUID();
        ArtifactEntity artifact = new ArtifactEntity();
        artifact.setJobId(job); artifact.setBucketName("reports"); artifact.setObjectKey("model");
        when(artifacts.findByJobIdAndTypeAndUserId(job, ArtifactType.NLP_ANALYSIS_JSON, user)).thenReturn(Optional.of(artifact));
        byte[] bytes = "{\"report\":{\"passport_pitch\":{\"strengths\":\"Текст DeepSeek в старом формате.\"},\"extra\":\"Дополнительный вывод модели.\"}}".getBytes(StandardCharsets.UTF_8);
        when(storage.getObject("reports", "model")).thenReturn(new StoredObject(bytes, "application/json", bytes.length));
        ReportService service = new ReportService(mock(ReportRepository.class), artifacts, storage,
            mock(SessionService.class), new ObjectMapper(), new PdfReportGenerator());
        ReportEntity report = new ReportEntity();
        report.setJobId(job); report.setUserId(user);
        Object first = service.toResponse(report).modelOutput();
        Object reopened = service.toResponse(report).modelOutput();
        assertThat(first).isEqualTo(reopened);
        assertThat(new ObjectMapper().writeValueAsString(first)).contains("Текст DeepSeek в старом формате", "Дополнительный вывод модели");
        assertThat(service.toResponse(report).defenseAnalysis()).isEmpty();
    }
}
