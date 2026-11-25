package com.speechgym.jobs;

public record AnalysisAvailability(boolean available, String reason, String message) {
    public static AnalysisAvailability ready() {
        return new AnalysisAvailability(true, null, null);
    }

    public static AnalysisAvailability unavailable(String reason, String message) {
        return new AnalysisAvailability(false, reason, message);
    }
}
