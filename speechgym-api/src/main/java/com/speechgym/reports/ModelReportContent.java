package com.speechgym.reports;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.List;
import com.fasterxml.jackson.databind.ObjectMapper;

/** The model's saved payload, independent of DTO versions and display defaults. */
public final class ModelReportContent {
    private static final Set<String> GENERATED = Set.of("schemaVersion", "delivery", "sources", "provenance",
        "scores", "scoreNote", "limitations", "coaching", "rewrite", "modelOutput");

    private ModelReportContent() {}

    private static final Map<String, Map<String, String>> LABELS = loadLabels();

    private static Map<String, Map<String, String>> loadLabels() {
        try (var source = ModelReportContent.class.getResourceAsStream("/report-labels.json")) {
            if (source == null) return Map.of();
            return new ObjectMapper().readValue(source, new com.fasterxml.jackson.core.type.TypeReference<>() {});
        }
        catch (java.io.IOException exception) { return Map.of(); }
    }

    public static String label(Object key) {
        return LABELS.getOrDefault("labels", Map.of()).getOrDefault(String.valueOf(key), String.valueOf(key));
    }

    public static boolean hasContent(Object value) {
        if (value == null) return false;
        if (value instanceof String text) return !text.isBlank();
        if (value instanceof Map<?, ?> map) return map.entrySet().stream()
            .anyMatch(entry -> !"available".equals(entry.getKey()) && hasContent(entry.getValue()));
        if (value instanceof List<?> list) return list.stream().anyMatch(ModelReportContent::hasContent);
        return true;
    }

    public static String text(Object value) {
        if (value == null) return "";
        if (value instanceof Map<?, ?> map) {
            StringBuilder body = new StringBuilder();
            map.forEach((key, child) -> {
                if ("available".equals(key) || !hasContent(child)) return;
                String heading = label(key);
                if (!heading.isBlank()) body.append(heading).append(": ");
                body.append(text(child)).append('\n');
            });
            return body.toString().strip();
        }
        if (value instanceof List<?> list) {
            StringBuilder body = new StringBuilder();
            for (int index = 0; index < list.size(); index++) {
                if (hasContent(list.get(index))) body.append(index + 1).append(". ").append(text(list.get(index))).append('\n');
            }
            return body.toString().strip();
        }
        if (value instanceof Boolean flag) return flag ? "Да" : "Нет";
        return LABELS.getOrDefault("values", Map.of()).getOrDefault(value.toString(), value.toString());
    }

    public static Object extract(Object value) {
        if (!(value instanceof Map<?, ?> root)) return value;
        Object body = root.get("report");
        Map<?, ?> report = body instanceof Map<?, ?> map ? map : root;
        if (report.get("defense") instanceof Map<?, ?> defense && !defense.isEmpty()) {
            if (defense.get("modelOutput") != null) return defense.get("modelOutput");
            Map<String, Object> diagnosis = new LinkedHashMap<>();
            defense.forEach((key, text) -> { if (!GENERATED.contains(key.toString())) diagnosis.put(key.toString(), text); });
            Map<String, Object> stages = new LinkedHashMap<>();
            stages.put("diagnosis", diagnosis);
            stages.put("coaching", defense.get("coaching"));
            if (defense.get("rewrite") instanceof Map<?, ?> rewrite) {
                Map<String, Object> speech = new LinkedHashMap<>();
                rewrite.forEach((key, text) -> {
                    if (!Set.of("wordCount", "estimatedDurationSec", "timingNote").contains(key.toString())) speech.put(key.toString(), text);
                });
                stages.put("rewrite", speech);
            }
            return stages;
        }
        return report;
    }
}
