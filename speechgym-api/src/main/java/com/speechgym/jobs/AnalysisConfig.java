package com.speechgym.jobs;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

@Configuration
public class AnalysisConfig {
    @Bean
    RestClient analysisHealthRestClient(RestClient.Builder builder) {
        // Availability checks must not inherit the ten-minute inference timeout.
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(1000);
        factory.setReadTimeout(1000);
        return builder.requestFactory(factory).build();
    }
}
