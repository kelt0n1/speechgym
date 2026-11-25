package com.speechgym.common.error;

public class AnalysisUnavailableException extends RuntimeException {
    private final String code;

    public AnalysisUnavailableException(String code, String message) {
        super(message);
        this.code = code;
    }

    public String code() {
        return code;
    }
}
