package com.speechgym.reports;

public class ReportGenerationException extends IllegalStateException {
    private final String errorCode;

    public ReportGenerationException(String errorCode, String message, Throwable cause) {
        super(message, cause);
        this.errorCode = errorCode;
    }

    public String errorCode() {
        return errorCode;
    }
}
