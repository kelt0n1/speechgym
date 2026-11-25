package com.speechgym.storage;

import java.io.InputStream;

public interface StorageService {
    void putObject(String bucketName, String objectKey, InputStream inputStream, long sizeBytes, String contentType);

    StoredObject getObject(String bucketName, String objectKey);
}
