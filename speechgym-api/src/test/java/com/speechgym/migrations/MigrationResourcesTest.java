package com.speechgym.migrations;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.HashMap;
import java.util.Map;

import org.flywaydb.core.api.MigrationVersion;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.Resource;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;

class MigrationResourcesTest {
    @Test
    void versionedMigrationsHaveUniqueFlywayVersions() throws Exception {
        Resource[] migrations = new PathMatchingResourcePatternResolver()
            .getResources("classpath*:db/migration/V*__*.sql");
        assertThat(migrations).as("Versioned SQL migrations on the runtime classpath").isNotEmpty();

        Map<MigrationVersion, String> versions = new HashMap<>();
        for (Resource resource : migrations) {
            String filename = resource.getFilename();
            assertThat(filename).isNotNull();
            MigrationVersion version = MigrationVersion.fromVersion(filename.substring(1, filename.indexOf("__")));
            String previous = versions.putIfAbsent(version, resource.getDescription());
            assertThat(previous)
                .withFailMessage("Duplicate Flyway version %s: %s and %s", version, previous, resource.getDescription())
                .isNull();
        }
    }
}
