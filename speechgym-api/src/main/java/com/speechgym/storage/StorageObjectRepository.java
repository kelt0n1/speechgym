package com.speechgym.storage;

import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

public interface StorageObjectRepository extends JpaRepository<StorageObjectEntity, UUID> {
    Optional<StorageObjectEntity> findByBucketNameAndObjectKey(String bucketName, String objectKey);
}
