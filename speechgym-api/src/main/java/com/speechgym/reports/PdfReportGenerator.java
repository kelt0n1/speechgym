package com.speechgym.reports;

import java.awt.Color;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;

import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.common.PDRectangle;
import org.apache.pdfbox.pdmodel.font.PDFont;
import org.apache.pdfbox.pdmodel.font.PDType0Font;
import org.apache.pdfbox.pdmodel.font.PDType1Font;
import org.apache.pdfbox.pdmodel.font.Standard14Fonts;
import org.springframework.stereotype.Service;

import com.speechgym.voice.VoiceAnalysisResponse;

@Service
public class PdfReportGenerator {
    private static final PDRectangle PAGE_SIZE = PDRectangle.A4;
    private static final float PAGE_WIDTH = PAGE_SIZE.getWidth();
    private static final float PAGE_HEIGHT = PAGE_SIZE.getHeight();
    private static final float MARGIN = 42f;
    private static final float CONTENT_WIDTH = PAGE_WIDTH - (MARGIN * 2f);
    private static final float BOTTOM_MARGIN = 46f;
    private static final DateTimeFormatter DATE_FORMAT = DateTimeFormatter.ofPattern("dd.MM.yyyy");

    private static final Color WHITE = Color.WHITE;
    private static final Color SLATE_50 = new Color(248, 250, 252);
    private static final Color SLATE_100 = new Color(241, 245, 249);
    private static final Color SLATE_200 = new Color(226, 232, 240);
    private static final Color SLATE_500 = new Color(100, 116, 139);
    private static final Color SLATE_600 = new Color(71, 85, 105);
    private static final Color SLATE_700 = new Color(51, 65, 85);
    private static final Color SLATE_900 = new Color(15, 23, 42);
    private static final Color INDIGO_50 = new Color(238, 242, 255);
    private static final Color INDIGO_200 = new Color(199, 210, 254);
    private static final Color INDIGO_600 = new Color(79, 70, 229);
    private static final Color GREEN_50 = new Color(240, 253, 244);
    private static final Color GREEN_200 = new Color(187, 247, 208);
    private static final Color GREEN_700 = new Color(21, 128, 61);
    private static final Color AMBER_50 = new Color(255, 251, 235);
    private static final Color AMBER_200 = new Color(253, 230, 138);
    private static final Color AMBER_700 = new Color(180, 83, 9);
    private static final Color RED_50 = new Color(254, 242, 242);
    private static final Color RED_200 = new Color(254, 202, 202);
    private static final Color RED_700 = new Color(185, 28, 28);
    private static final Color VIOLET_50 = new Color(245, 243, 255);
    private static final Color VIOLET_200 = new Color(221, 214, 254);
    private static final Color VIOLET_700 = new Color(109, 40, 217);

    public byte[] generate(String sessionTitle, ReportGenerationResult result) {
        return generate(sessionTitle, result, null);
    }

    public byte[] generate(String sessionTitle, ReportGenerationResult result, ReportAnalysisResponse analysis) {
        return generate(sessionTitle, result, analysis, null);
    }

    public byte[] generate(
        String sessionTitle,
        ReportGenerationResult result,
        ReportAnalysisResponse analysis,
        VoiceAnalysisResponse voiceAnalysis
    ) {
        try (PDDocument document = new PDDocument();
             ByteArrayOutputStream outputStream = new ByteArrayOutputStream()) {
            PdfFonts fonts = loadFonts(document);
            ReportPdfWriter writer = new ReportPdfWriter(document, fonts);
            writer.render(sessionTitle, result, analysis, voiceAnalysis);
            document.save(outputStream);
            return outputStream.toByteArray();
        }
        catch (IOException exception) {
            throw new IllegalStateException("Unable to generate PDF report.", exception);
        }
    }

    private PdfFonts loadFonts(PDDocument document) {
        for (FontCandidate candidate : fontCandidates()) {
            if (!Files.isRegularFile(candidate.regular())) {
                continue;
            }
            try {
                PDFont regular = loadUnicodeFont(document, candidate.regular());
                PDFont bold = Files.isRegularFile(candidate.bold())
                    ? loadUnicodeFont(document, candidate.bold())
                    : regular;
                return new PdfFonts(regular, bold, true);
            }
            catch (IOException ignored) {
                // Try the next known system font path.
            }
        }

        return new PdfFonts(
            new PDType1Font(Standard14Fonts.FontName.HELVETICA),
            new PDType1Font(Standard14Fonts.FontName.HELVETICA_BOLD),
            false
        );
    }

    private PDFont loadUnicodeFont(PDDocument document, Path path) throws IOException {
        try (InputStream inputStream = Files.newInputStream(path)) {
            return PDType0Font.load(document, inputStream, true);
        }
    }

    private List<FontCandidate> fontCandidates() {
        return List.of(
            new FontCandidate(Path.of("C:\\Windows\\Fonts\\arial.ttf"), Path.of("C:\\Windows\\Fonts\\arialbd.ttf")),
            new FontCandidate(Path.of("C:\\Windows\\Fonts\\segoeui.ttf"), Path.of("C:\\Windows\\Fonts\\segoeuib.ttf")),
            new FontCandidate(Path.of("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path.of("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
            new FontCandidate(Path.of("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"), Path.of("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf")),
            new FontCandidate(Path.of("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"), Path.of("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"))
        );
    }

    private record FontCandidate(Path regular, Path bold) {
    }

    private record PdfFonts(PDFont regular, PDFont bold, boolean unicode) {
        String safeText(String value) {
            if (value == null || value.isBlank()) {
                return "";
            }
            String normalized = value.replaceAll("\\s+", " ").trim();
            return unicode ? normalized : transliterate(normalized);
        }
    }

    private static class ReportPdfWriter {
        private final PDDocument document;
        private final PdfFonts fonts;
        private PDPage page;
        private PDPageContentStream stream;
        private float y;
        private int pageNumber;

        ReportPdfWriter(PDDocument document, PdfFonts fonts) {
            this.document = document;
            this.fonts = fonts;
        }

        void render(
            String sessionTitle,
            ReportGenerationResult result,
            ReportAnalysisResponse analysis,
            VoiceAnalysisResponse voiceAnalysis
        ) throws IOException {
            startPage();
            renderHero(sessionTitle);
            Object output;
            if (analysis != null) {
                output = ModelReportContent.extract(new com.fasterxml.jackson.databind.ObjectMapper().convertValue(analysis, Object.class));
            }
            else {
                Map<String, Object> saved = new java.util.LinkedHashMap<>();
                saved.put("strengths", result.strengths());
                saved.put("blockers", result.improvements());
                saved.put("recommendations", result.recommendations());
                output = saved;
            }
            renderModelOutput(output);
            closePage();
        }

        private void renderHero(String sessionTitle) throws IOException {
            float height = 126f;
            ensureSpace(height + 16f);
            drawPanel(MARGIN, y - height, CONTENT_WIDTH, height, SLATE_50, SLATE_200);

            writeText("SpeechThesis", MARGIN + 20f, y - 26f, 10f, fonts.bold(), SLATE_500);
            writeText("Разбор научного доклада", MARGIN + 20f, y - 50f, 20f, fonts.bold(), SLATE_900);
            writeWrapped(
                "Что исправить перед следующим выступлением",
                MARGIN + 20f,
                y - 70f,
                CONTENT_WIDTH - 40f,
                11f,
                fonts.regular(),
                SLATE_600,
                14f
            );

            writeText("Сформировано " + LocalDate.now().format(DATE_FORMAT), MARGIN + 20f, y - 106f, 9f, fonts.regular(), SLATE_500);
            y -= height + 18f;
        }

        private Map<?, ?> object(Object value) {
            return value instanceof Map<?, ?> map ? map : Map.of();
        }

        private List<?> array(Object value) {
            return value instanceof List<?> list ? list : List.of();
        }

        private String value(Map<?, ?> map, String key) {
            Object result = map.get(key);
            return result == null ? "" : result.toString();
        }

        // Every block is bounded to a page; long model answers must never clip.
        private void defenseText(String title, String text) throws IOException {
            if (blank(text)) return;
            if (title.length() > 70) {
                text = title + ". " + text;
                title = title.substring(0, 67) + "...";
            }
            List<String> lines = wrap(text, CONTENT_WIDTH - 36f, 10f, fonts.regular());
            for (int i = 0; i < lines.size(); i += 34) {
                String chunk = String.join(" ", lines.subList(i, Math.min(i + 34, lines.size())));
                renderTextBlock(title + (i > 0 ? " (продолжение)" : ""), chunk, SLATE_50, SLATE_200, SLATE_900);
            }
        }

        private void renderModelOutput(Object output) throws IOException {
            if (output instanceof Map<?, ?> stages &&
                (stages.containsKey("diagnosis") || stages.containsKey("coaching") || stages.containsKey("rewrite"))) {
                for (var stage : stages.entrySet()) {
                    if (!ModelReportContent.hasContent(stage.getValue())) continue;
                    sectionTitle(ModelReportContent.label(stage.getKey()));
                    renderModelFields(stage.getValue());
                }
            }
            else {
                renderModelFields(output);
            }
        }

        private void renderModelFields(Object output) throws IOException {
            if (output instanceof Map<?, ?> fields) {
                for (var field : fields.entrySet()) {
                    if ("available".equals(field.getKey()) || !ModelReportContent.hasContent(field.getValue())) continue;
                    defenseText(ModelReportContent.label(field.getKey()), ModelReportContent.text(field.getValue()));
                }
            }
            else {
                defenseText("", ModelReportContent.text(output));
            }
        }

        private void renderTextBlock(String title, String text, Color bg, Color border, Color accent) throws IOException {
            String safeText = text == null ? "" : text;
            if (safeText.isBlank()) {
                return;
            }
            float textHeight = wrappedHeight(safeText, CONTENT_WIDTH - 36f, 10f, fonts.regular(), 13f);
            float height = Math.max(84f, textHeight + 58f);
            ensureSpace(height + 12f);
            drawPanel(MARGIN, y - height, CONTENT_WIDTH, height, WHITE, border);
            drawPanel(MARGIN, y - 34f, CONTENT_WIDTH, 34f, bg, border);
            writeText(title, MARGIN + 16f, y - 22f, 12f, fonts.bold(), accent);
            writeWrapped(safeText, MARGIN + 18f, y - 54f, CONTENT_WIDTH - 36f, 10f, fonts.regular(), SLATE_700, 13f);
            y -= height + 14f;
        }

        private void sectionTitle(String title) throws IOException {
            ensureSpace(40f);
            writeText(title, MARGIN, y - 12f, 15f, fonts.bold(), SLATE_900);
            line(MARGIN, y - 22f, MARGIN + CONTENT_WIDTH, y - 22f, SLATE_200, 0.8f);
            y -= 36f;
        }

        private void startPage() throws IOException {
            page = new PDPage(PAGE_SIZE);
            document.addPage(page);
            pageNumber++;
            stream = new PDPageContentStream(document, page);
            y = PAGE_HEIGHT - MARGIN;
        }

        private void closePage() throws IOException {
            if (stream == null) {
                return;
            }
            renderFooter();
            stream.close();
            stream = null;
        }

        private void ensureSpace(float needed) throws IOException {
            if (y - needed >= BOTTOM_MARGIN) {
                return;
            }
            closePage();
            startPage();
        }

        private void renderFooter() throws IOException {
            line(MARGIN, 34f, MARGIN + CONTENT_WIDTH, 34f, SLATE_200, 0.6f);
            writeText("SpeechThesis · DeepSeek", MARGIN, 22f, 8.5f, fonts.regular(), SLATE_500);
            writeText("Страница " + pageNumber, MARGIN + CONTENT_WIDTH - 60f, 22f, 8.5f, fonts.regular(), SLATE_500);
        }

        private void drawPanel(float x, float yBottom, float width, float height, Color fill, Color stroke) throws IOException {
            stream.setNonStrokingColor(fill);
            stream.addRect(x, yBottom, width, height);
            stream.fill();
            stream.setStrokingColor(stroke);
            stream.setLineWidth(0.8f);
            stream.addRect(x, yBottom, width, height);
            stream.stroke();
        }

        private void drawCircle(float centerX, float centerY, float radius, Color fill) throws IOException {
            float magic = radius * 0.55228475f;
            stream.setNonStrokingColor(fill);
            stream.moveTo(centerX + radius, centerY);
            stream.curveTo(centerX + radius, centerY + magic, centerX + magic, centerY + radius, centerX, centerY + radius);
            stream.curveTo(centerX - magic, centerY + radius, centerX - radius, centerY + magic, centerX - radius, centerY);
            stream.curveTo(centerX - radius, centerY - magic, centerX - magic, centerY - radius, centerX, centerY - radius);
            stream.curveTo(centerX + magic, centerY - radius, centerX + radius, centerY - magic, centerX + radius, centerY);
            stream.fill();
        }

        private void line(float x1, float y1, float x2, float y2, Color color, float width) throws IOException {
            stream.setStrokingColor(color);
            stream.setLineWidth(width);
            stream.moveTo(x1, y1);
            stream.lineTo(x2, y2);
            stream.stroke();
        }

        private void writeText(String text, float x, float baseline, float size, PDFont font, Color color) throws IOException {
            String safeText = fonts.safeText(text);
            if (safeText.isBlank()) {
                return;
            }
            stream.beginText();
            stream.setNonStrokingColor(color);
            stream.setFont(font, size);
            stream.newLineAtOffset(x, baseline);
            stream.showText(safeText);
            stream.endText();
        }

        private float writeWrapped(String text, float x, float top, float width, float size, PDFont font, Color color, float leading) throws IOException {
            List<String> lines = wrap(text, width, size, font);
            float cursor = top;
            for (String line : lines) {
                writeText(line, x, cursor, size, font, color);
                cursor -= leading;
            }
            return Math.max(leading, lines.size() * leading);
        }

        private List<String> wrap(String text, float width, float size, PDFont font) throws IOException {
            String safeText = fonts.safeText(text);
            if (safeText.isBlank()) {
                return List.of("");
            }

            List<String> lines = new ArrayList<>();
            for (String paragraph : safeText.split("\\n+")) {
                String[] words = paragraph.replaceAll("\\s+", " ").trim().split(" ");
                StringBuilder line = new StringBuilder();
                for (String word : words) {
                    if (textWidth(word, size, font) > width) {
                        if (!line.isEmpty()) lines.add(line.toString());
                        line = new StringBuilder();
                        while (textWidth(word, size, font) > width) {
                            int end = 0;
                            while (end < word.length()) {
                                int next = word.offsetByCodePoints(end, 1);
                                if (textWidth(word.substring(0, next), size, font) > width && end > 0) break;
                                end = next;
                            }
                            lines.add(word.substring(0, end));
                            word = word.substring(end);
                        }
                    }
                    String candidate = line.isEmpty() ? word : line + " " + word;
                    if (textWidth(candidate, size, font) <= width) {
                        line = new StringBuilder(candidate);
                        continue;
                    }
                    if (!line.isEmpty()) {
                        lines.add(line.toString());
                    }
                    line = new StringBuilder(word);
                }
                if (!line.isEmpty()) {
                    lines.add(line.toString());
                }
            }
            return lines.isEmpty() ? List.of("") : lines;
        }

        private float wrappedHeight(String text, float width, float size, PDFont font, float leading) throws IOException {
            return Math.max(leading, wrap(text, width, size, font).size() * leading);
        }

        private float quoteHeight(String text, float width) throws IOException {
            return Math.max(58f, wrappedHeight(text, width - 20f, 9.2f, fonts.regular(), 12f) + 34f);
        }

        private float textPanelHeight(String text, float width) throws IOException {
            return Math.max(58f, wrappedHeight(text, width - 20f, 9.2f, fonts.regular(), 12f) + 34f);
        }

        private float textWidth(String text, float size, PDFont font) throws IOException {
            return font.getStringWidth(fonts.safeText(text)) / 1000f * size;
        }

        private boolean blank(String value) {
            return value == null || value.isBlank();
        }

        private record MetricCard(String label, String value, Color color) {
        }
    }

    private static String transliterate(String value) {
        StringBuilder builder = new StringBuilder();
        for (char character : value.toCharArray()) {
            if (character >= 32 && character <= 126) {
                builder.append(character);
                continue;
            }
            builder.append(transliterate(character));
        }
        return builder.toString().replaceAll("\\s+", " ").trim();
    }

    private static String transliterate(char character) {
        return switch (Character.toLowerCase(character)) {
            case 'а' -> preserveCase(character, "a");
            case 'б' -> preserveCase(character, "b");
            case 'в' -> preserveCase(character, "v");
            case 'г' -> preserveCase(character, "g");
            case 'д' -> preserveCase(character, "d");
            case 'е' -> preserveCase(character, "e");
            case 'ё' -> preserveCase(character, "e");
            case 'ж' -> preserveCase(character, "zh");
            case 'з' -> preserveCase(character, "z");
            case 'и' -> preserveCase(character, "i");
            case 'й' -> preserveCase(character, "y");
            case 'к' -> preserveCase(character, "k");
            case 'л' -> preserveCase(character, "l");
            case 'м' -> preserveCase(character, "m");
            case 'н' -> preserveCase(character, "n");
            case 'о' -> preserveCase(character, "o");
            case 'п' -> preserveCase(character, "p");
            case 'р' -> preserveCase(character, "r");
            case 'с' -> preserveCase(character, "s");
            case 'т' -> preserveCase(character, "t");
            case 'у' -> preserveCase(character, "u");
            case 'ф' -> preserveCase(character, "f");
            case 'х' -> preserveCase(character, "kh");
            case 'ц' -> preserveCase(character, "ts");
            case 'ч' -> preserveCase(character, "ch");
            case 'ш' -> preserveCase(character, "sh");
            case 'щ' -> preserveCase(character, "sch");
            case 'ъ' -> "";
            case 'ы' -> preserveCase(character, "y");
            case 'ь' -> "";
            case 'э' -> preserveCase(character, "e");
            case 'ю' -> preserveCase(character, "yu");
            case 'я' -> preserveCase(character, "ya");
            default -> " ";
        };
    }

    private static String preserveCase(char sourceCharacter, String latin) {
        if (!Character.isUpperCase(sourceCharacter) || latin.isBlank()) {
            return latin;
        }
        if (latin.length() == 1) {
            return latin.toUpperCase(Locale.ROOT);
        }
        return Character.toUpperCase(latin.charAt(0)) + latin.substring(1);
    }
}
