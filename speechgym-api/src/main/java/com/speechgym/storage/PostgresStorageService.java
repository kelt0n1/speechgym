package com.speechgym.storage;

import java.io.IOException;
import java.io.InputStream;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.speechgym.common.error.ResourceNotFoundException;

@Service
public class PostgresStorageService implements StorageService {
    private final StorageObjectRepository repository;

    public PostgresStorageService(StorageObjectRepository repository) {
        this.repository = repository;
    }

    @Override
    @Transactional
    public void putObject(String bucketName, String objectKey, InputStream inputStream, long sizeBytes, String contentType) {
        if (sizeBytes < 0 || sizeBytes >= Integer.MAX_VALUE) {
            throw new IllegalArgumentException("Invalid stored object size.");
        }
        byte[] content;
        try {
            content = inputStream.readNBytes((int) sizeBytes + 1);
        }
        catch (IOException exception) {
            throw new IllegalStateException("Unable to read stored object content.", exception);
        }
        if (content.length != sizeBytes) {
            throw new IllegalArgumentException("Stored object size does not match its content.");
        }
        StorageObjectEntity object = repository.findByBucketNameAndObjectKey(bucketName, objectKey)
            .orElseGet(() -> new StorageObjectEntity(bucketName, objectKey));
        object.replaceContent(content, contentType == null || contentType.isBlank()
            ? "application/octet-stream" : contentType);
        repository.save(object);
    }

    @Override
    @Transactional(readOnly = true)
    public StoredObject getObject(String bucketName, String objectKey) {
        return repository.findByBucketNameAndObjectKey(bucketName, objectKey)
            .map(StorageObjectEntity::toStoredObject)
            .orElseThrow(() -> new ResourceNotFoundException("Stored object was not found."));
    }
}
