package com.speechgym.voice;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

import com.speechgym.common.config.AppProperties;

@Configuration
public class VoiceAnalysisConfig {
    @Bean
    RestClient voiceAnalysisRestClient(RestClient.Builder builder, AppProperties properties) {
        SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
        requestFactory.setConnectTimeout((int) properties.voiceAnalyzer().connectTimeout().toMillis());
        requestFactory.setReadTimeout((int) properties.voiceAnalyzer().readTimeout().toMillis());
        return builder
            .baseUrl(properties.voiceAnalyzer().baseUrl())
            .requestFactory(requestFactory)
            .build();
    }
}
