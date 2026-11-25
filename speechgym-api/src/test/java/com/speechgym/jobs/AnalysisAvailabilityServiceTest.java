package com.speechgym.jobs;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServiceUnavailable;

import java.time.Duration;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.rabbit.listener.MessageListenerContainer;
import org.springframework.amqp.rabbit.listener.RabbitListenerEndpointRegistry;
import org.springframework.amqp.rabbit.listener.SimpleMessageListenerContainer;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import com.speechgym.common.config.AppProperties;
import com.speechgym.common.error.AnalysisUnavailableException;

class AnalysisAvailabilityServiceTest {
    private RabbitListenerEndpointRegistry registry;
    private MessageListenerContainer container;
    private MockRestServiceServer server;
    private AnalysisAvailabilityService service;

    @BeforeEach
    void setUp() {
        registry = mock(RabbitListenerEndpointRegistry.class);
        container = mock(MessageListenerContainer.class);
        when(registry.getListenerContainers()).thenReturn(List.of(container));
        when(container.isRunning()).thenReturn(true);
        RestClient.Builder builder = RestClient.builder();
        server = MockRestServiceServer.bindTo(builder).build();
        AppProperties properties = new AppProperties(null, null, null, null, null,
            new AppProperties.AsrProperties("http://asr:8000", "/transcribe", "/health",
                Duration.ofSeconds(1), Duration.ofSeconds(1), 1, Duration.ZERO, Duration.ZERO),
            new AppProperties.ReportProperties("http://nlp:8000", "/report", "/health",
                Duration.ofSeconds(1), Duration.ofSeconds(1), 1, Duration.ZERO, Duration.ZERO), null);
        service = new AnalysisAvailabilityService(registry, properties, builder.build());
    }

    @Test
    void disabledWorkersAreReportedWithoutCallingModels() {
        when(container.isRunning()).thenReturn(false);
        assertThat(service.status().reason()).isEqualTo("WORKERS_DISABLED");
        assertThatThrownBy(service::requireAvailable).isInstanceOf(AnalysisUnavailableException.class);
        server.verify();
    }

    @Test
    void runningListenerWithoutConsumersIsNotReady() {
        SimpleMessageListenerContainer simple = new SimpleMessageListenerContainer();
        ReflectionTestUtils.setField(simple, "running", true);
        when(registry.getListenerContainers()).thenReturn(List.of(simple));
        assertThat(service.status().reason()).isEqualTo("WORKERS_UNAVAILABLE");
        server.verify();
    }

    @Test
    void unavailableAsrRejectsAnalysisBeforeCheckingTextService() {
        server.expect(requestTo("http://asr:8000/health")).andRespond(withServiceUnavailable());
        assertThat(service.status().reason()).isEqualTo("ASR_UNAVAILABLE");
        server.verify();
    }

    @Test
    void uninitializedAsrModelIsNotReady() {
        server.expect(requestTo("http://asr:8000/health"))
            .andRespond(withSuccess("{\"status\":\"ok\",\"model_ready\":false}", MediaType.APPLICATION_JSON));
        assertThat(service.status().reason()).isEqualTo("ASR_UNAVAILABLE");
        server.verify();
    }

    @Test
    void networkTimeoutIsReportedAsUnavailable() {
        server.expect(requestTo("http://asr:8000/health"))
            .andRespond(request -> { throw new ResourceAccessException("Read timed out"); });
        assertThat(service.status().reason()).isEqualTo("ASR_UNAVAILABLE");
        server.verify();
    }

    @Test
    void missingTextServiceIsReportedSeparately() {
        expectAsrReady();
        server.expect(requestTo("http://nlp:8000/health")).andRespond(withServiceUnavailable());
        assertThat(service.status().reason()).isEqualTo("TEXT_ANALYSIS_UNAVAILABLE");
        server.verify();
    }

    @Test
    void readyAsrAndTextServiceAllowAnalysisWithoutCheckingVoice() {
        expectAsrReady();
        server.expect(requestTo("http://nlp:8000/health"))
            .andRespond(withSuccess("{\"status\":\"ok\"}", MediaType.APPLICATION_JSON));
        assertThat(service.status().available()).isTrue();
        server.verify();
    }

    private void expectAsrReady() {
        server.expect(requestTo("http://asr:8000/health"))
            .andRespond(withSuccess("{\"status\":\"ok\",\"model_ready\":true}", MediaType.APPLICATION_JSON));
    }
}
