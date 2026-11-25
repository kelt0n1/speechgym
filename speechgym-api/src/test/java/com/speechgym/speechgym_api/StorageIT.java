package com.speechgym.speechgym_api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.io.ByteArrayInputStream;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.transaction.PlatformTransactionManager;

import com.speechgym.common.error.ResourceNotFoundException;
import com.speechgym.storage.StoredObject;
import com.speechgym.uploads.UploadEntity;

class StorageIT extends AbstractIntegrationTest {
    @Autowired
    private PlatformTransactionManager transactionManager;

    @Test
    void binaryContentAndMetadataSurviveSeparateTransactions() {
        byte[] content = {0, 1, (byte) 255, 13, 10, 0};
        store("uploads", "audio.wav", content, "audio/wav");
        StoredObject stored = storageService.getObject("uploads", "audio.wav");
        assertThat(stored.content()).isEqualTo(content);
        assertThat(stored.sizeBytes()).isEqualTo(content.length);
        assertThat(stored.contentType()).isEqualTo("audio/wav");
        assertThat(storageObjectRepository.count()).isEqualTo(1);
    }

    @Test
    void overwriteUpdatesOneObjectAndKeepsNamespacesSeparate() {
        store("uploads", "same-key", new byte[] {1}, "audio/wav");
        store("artifacts", "same-key", new byte[] {2}, "application/pdf");
        store("uploads", "same-key", new byte[] {3, 4}, "audio/mpeg");
        assertThat(storageObjectRepository.count()).isEqualTo(2);
        assertThat(storageService.getObject("uploads", "same-key").content()).containsExactly(3, 4);
        assertThat(storageService.getObject("artifacts", "same-key").content()).containsExactly(2);
        assertThat(storageService.getObject("uploads", "same-key").contentType()).isEqualTo("audio/mpeg");
    }

    @Test
    void storedContentRollsBackWithItsBusinessTransaction() {
        new TransactionTemplate(transactionManager).executeWithoutResult(status -> {
            store("uploads", "rolled-back", new byte[] {1}, "audio/wav");
            status.setRollbackOnly();
        });
        assertThat(storageObjectRepository.count()).isZero();
    }

    @Test
    void missingObjectAndInvalidSizeAreReported() {
        assertThatThrownBy(() -> storageService.getObject("uploads", "missing"))
            .isInstanceOf(ResourceNotFoundException.class);
        assertThatThrownBy(() -> storageService.putObject(
            "uploads", "invalid", new ByteArrayInputStream(new byte[] {1, 2}), 1, "audio/wav"))
            .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> storageService.putObject(
            "uploads", "short", new ByteArrayInputStream(new byte[] {1}), 2, "audio/wav"))
            .isInstanceOf(IllegalArgumentException.class);
        assertThat(storageObjectRepository.count()).isZero();
    }

    @Test
    void multipartUploadUsesDatabaseStorageWithoutModels() throws Exception {
        String token = registerAndLogin("storage@example.com");
        String session = createSession(token, "Stored Audio");
        String uploadId = createUpload(token, session);
        UploadEntity upload = uploadRepository.findById(UUID.fromString(uploadId)).orElseThrow();
        assertThat(storageService.getObject(upload.getBucketName(), upload.getObjectKey()).content())
            .isEqualTo("fake-audio".getBytes(java.nio.charset.StandardCharsets.UTF_8));
    }

    @Test
    void actuatorLivenessIsAvailableWithoutAuthenticationOrModels() throws Exception {
        mockMvc.perform(get("/actuator/health/liveness"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.status").value("UP"));
    }

    private void store(String bucket, String key, byte[] content, String type) {
        storageService.putObject(bucket, key, new ByteArrayInputStream(content), content.length, type);
    }
}
