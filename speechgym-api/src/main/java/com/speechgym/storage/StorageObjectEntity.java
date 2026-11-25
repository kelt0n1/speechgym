package com.speechgym.storage;

import java.util.UUID;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.annotations.UuidGenerator;
import org.hibernate.type.SqlTypes;

import com.speechgym.common.persistence.AbstractAuditableEntity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;

@Entity
@Table(name = "storage_objects", uniqueConstraints =
    @UniqueConstraint(name = "uq_storage_objects_bucket_key", columnNames = {"bucket_name", "object_key"}))
public class StorageObjectEntity extends AbstractAuditableEntity {
    @Id
    @GeneratedValue
    @UuidGenerator
    private UUID id;

    @Column(name = "bucket_name", nullable = false, length = 120)
    private String bucketName;

    @Column(name = "object_key", nullable = false, length = 500)
    private String objectKey;

    @Column(name = "content_type", nullable = false, length = 120)
    private String contentType;

    @Column(name = "size_bytes", nullable = false)
    private long sizeBytes;

    // VARBINARY binds byte[] to PostgreSQL bytea without Large Object/OID handling.
    @JdbcTypeCode(SqlTypes.VARBINARY)
    @Column(nullable = false, columnDefinition = "bytea")
    private byte[] content;

    protected StorageObjectEntity() {
    }

    StorageObjectEntity(String bucketName, String objectKey) {
        this.bucketName = bucketName;
        this.objectKey = objectKey;
    }

    void replaceContent(byte[] bytes, String type) {
        content = bytes;
        sizeBytes = bytes.length;
        contentType = type;
    }

    StoredObject toStoredObject() {
        return new StoredObject(content, contentType, sizeBytes);
    }
}
