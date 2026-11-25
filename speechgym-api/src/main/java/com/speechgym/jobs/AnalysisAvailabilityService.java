package com.speechgym.jobs;

import java.util.Collection;

import org.springframework.amqp.rabbit.listener.MessageListenerContainer;
import org.springframework.amqp.rabbit.listener.RabbitListenerEndpointRegistry;
import org.springframework.amqp.rabbit.listener.SimpleMessageListenerContainer;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;

import com.fasterxml.jackson.databind.JsonNode;
import com.speechgym.common.config.AppProperties;
import com.speechgym.common.error.AnalysisUnavailableException;

@Service
public class AnalysisAvailabilityService {
    private final RabbitListenerEndpointRegistry listeners;
    private final AppProperties properties;
    private final RestClient healthClient;

    public AnalysisAvailabilityService(
        RabbitListenerEndpointRegistry listeners,
        AppProperties properties,
        @Qualifier("analysisHealthRestClient") RestClient healthClient
    ) {
        this.listeners = listeners;
        this.properties = properties;
        this.healthClient = healthClient;
    }

    public AnalysisAvailability status() {
        Collection<MessageListenerContainer> containers = listeners.getListenerContainers();
        if (containers.isEmpty() || containers.stream().noneMatch(MessageListenerContainer::isRunning)) {
            return AnalysisAvailability.unavailable("WORKERS_DISABLED",
                "Анализ записей временно отключен. Аудио сохранено. Повторите запуск позже.");
        }
        if (containers.stream().anyMatch(container -> !container.isRunning()
            || container instanceof SimpleMessageListenerContainer simple && simple.getActiveConsumerCount() == 0)) {
            return AnalysisAvailability.unavailable("WORKERS_UNAVAILABLE",
                "Сервис анализа временно недоступен. Аудио сохранено. Повторите запуск позже.");
        }
        if (!healthy(properties.asr().baseUrl(), properties.asr().healthPath())) {
            return AnalysisAvailability.unavailable("ASR_UNAVAILABLE",
                "Сервис распознавания речи не запущен или еще загружает модель. Аудио сохранено. Повторите запуск после готовности ASR.");
        }
        if (!healthy(properties.report().baseUrl(), properties.report().healthPath())) {
            return AnalysisAvailability.unavailable("TEXT_ANALYSIS_UNAVAILABLE",
                "Сервис текстовой аналитики недоступен. Аудио сохранено. Повторите запуск позже.");
        }
        return AnalysisAvailability.ready();
    }

    public void requireAvailable() {
        AnalysisAvailability availability = status();
        if (!availability.available()) {
            throw new AnalysisUnavailableException(availability.reason(), availability.message());
        }
    }

    private boolean healthy(String baseUrl, String path) {
        try {
            JsonNode response = healthClient.get().uri(baseUrl + path).retrieve().body(JsonNode.class);
            return response != null && "ok".equalsIgnoreCase(response.path("status").asText())
                && response.path("model_ready").asBoolean(true)
                && response.path("transcribe_ready").asBoolean(true);
        }
        catch (RuntimeException exception) {
            return false;
        }
    }
}
