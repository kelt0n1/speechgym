package com.speechgym.reports;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;

import java.time.Duration;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.http.HttpStatus;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;
import com.speechgym.common.config.AppProperties;

class SpeechReportHttpClientTest {
    @Test
    void providerTimeoutKeepsItsPublicError() {
        RestClient.Builder builder = RestClient.builder().baseUrl("http://report");
        MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
        server.expect(requestTo("http://report/report")).andRespond(withStatus(HttpStatus.BAD_GATEWAY)
            .contentType(MediaType.APPLICATION_JSON).body("{\"detail\":{\"error\":\"MODEL_TIMEOUT\"}}"));
        AppProperties properties = new AppProperties(null, null, null, null, null, null,
            new AppProperties.ReportProperties("http://report", "/report", "/health", Duration.ofSeconds(1),
                Duration.ofSeconds(1), 1, Duration.ZERO, Duration.ZERO), null);
        SpeechReportHttpClient client = new SpeechReportHttpClient(builder.build(), properties);
        assertThatThrownBy(() -> client.generateReport(Map.of(), "thesis_defense", 300, ""))
            .isInstanceOf(ReportGenerationException.class).hasMessageContaining("Аудио сохранено")
            .satisfies(error -> org.assertj.core.api.Assertions.assertThat(((ReportGenerationException) error).errorCode())
                .isEqualTo("MODEL_TIMEOUT"));
        server.verify();
    }

    @Test
    void acceptsModelReportWithoutContentSectionRequirements() {
        RestClient.Builder builder = RestClient.builder().baseUrl("http://report");
        MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
        server.expect(requestTo("http://report/report")).andRespond(withSuccess(
            "{\"report\":{\"passport_pitch\":{\"strengths\":[\"General advice\"]},\"defense\":{\"schemaVersion\":\"custom\",\"criteria\":[],\"optional\":null}}}", MediaType.APPLICATION_JSON));
        AppProperties properties = new AppProperties(null, null, null, null, null, null,
            new AppProperties.ReportProperties("http://report", "/report", "/health", Duration.ofSeconds(1),
                Duration.ofSeconds(1), 1, Duration.ZERO, Duration.ZERO), null);
        SpeechReportHttpClient client = new SpeechReportHttpClient(builder.build(), properties);
        var response = client.generateReport(Map.of("text", "Scientific talk"), "thesis_defense", 300, "");
        assertThat(response.report().passportPitch().strengths()).containsExactly("General advice");
        assertThat(response.report().defense()).containsEntry("optional", null);
        server.verify();
    }
}
