package com.speechgym.reports;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.charset.StandardCharsets;
import java.util.List;
import com.fasterxml.jackson.databind.ObjectMapper;

import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfSystemProperty;
import java.nio.file.Path;
import javax.imageio.ImageIO;
import org.apache.pdfbox.rendering.PDFRenderer;

class PdfReportGeneratorTest {
    private final PdfReportGenerator generator = new PdfReportGenerator();

    @Test
    void plainTextModelAnswersAreIncludedInPdfWithoutSectionRequirements() throws Exception {
        ReportAnalysisResponse analysis = new ObjectMapper().readValue("""
            {"report":{"defense":{"schemaVersion":"defense-v2.0",
             "executiveSummary":"Основной разбор научного доклада.",
             "coaching":{"rawText":"Объясните личный вклад и отрепетируйте ответы комиссии."},
             "rewrite":{"blocks":[{"label":"Речь","text":"Цель моей работы состоит в сравнении методов."}]}}}}
            """, ReportAnalysisResponse.class);
        ReportGenerationResult result = new ReportGenerationResult(0, 0, 0, 0, 0, 0,
            "not_measured", List.of(), List.of(), List.of());
        try (PDDocument document = Loader.loadPDF(generator.generate("Защита ВКР", result, analysis))) {
            assertThat(new PDFTextStripper().getText(document)).contains("Основной разбор научного доклада",
                "Объясните личный вклад", "Цель моей работы состоит в сравнении методов");
        }
    }

    @Test
    @EnabledIfSystemProperty(named = "speechgym.defense.pdf", matches = ".+")
    void realDockerPipelinePdfContainsFullDefenseAnalysis() throws Exception {
        Path path = Path.of(System.getProperty("speechgym.defense.pdf"));
        try (PDDocument document = Loader.loadPDF(path.toFile())) {
            String text = new PDFTextStripper().getText(document);
            assertThat(document.getNumberOfPages()).isGreaterThan(3);
            assertThat(text).contains("Разбор", "Критерии", "Темп и ясность речи",
                "Научные термины", "Вопросы комиссии", "План репетиции", "Следующая версия", "DeepSeek");
            assertThat(text.length()).isGreaterThan(10000);
            PDFRenderer renderer = new PDFRenderer(document);
            ImageIO.write(renderer.renderImageWithDPI(0, 110), "PNG", path.resolveSibling("pdf-first-page.png").toFile());
            ImageIO.write(renderer.renderImageWithDPI(document.getNumberOfPages() - 2, 110), "PNG", path.resolveSibling("pdf-methodology-page.png").toFile());
        }
    }

    @Test
    void terminologyFromAnalysisJsonIsIncludedInPdfAndLegacyReportsRemainReadable() throws Exception {
        ObjectMapper mapper = new ObjectMapper();
        ReportAnalysisResponse analysis = mapper.readValue("""
            {"report":{"terminology":{"available":true,"summary":"Проверен один термин","items":[{
              "term":"Корреляция","quote":"Корреляция доказывает причинную связь.",
              "status":"incorrect","definition":"Корреляция — статистическая связь.",
              "referenceQuote":"Корреляция — статистическая связь.",
              "source":"Определение из заметок пользователя",
              "explanation":"Связь не доказывает причину.","suggestion":"Уточните вывод."
            }]}}}
            """, ReportAnalysisResponse.class);
        assertThat(analysis.report().terminology().items().getFirst().referenceQuote())
            .isEqualTo("Корреляция — статистическая связь.");
        assertThat(mapper.readValue("{\"report\":{}}", ReportAnalysisResponse.class)
            .report().terminology().available()).isFalse();
        ReportGenerationResult result = new ReportGenerationResult(
            80, 80, 140, 0, 80, 80, "steady", List.of(), List.of(), List.of());
        try (PDDocument document = Loader.loadPDF(generator.generate("Защита НИР", result, analysis))) {
            String text = new PDFTextStripper().getText(document);
            assertThat(text).contains("SpeechThesis", "Научные термины", "Корреляция", "Есть расхождение", "Уточните вывод.");
            assertThat(text).doesNotContain("Запустите новый анализ", "проверка терминов отсутствует");
        }
    }

    @Test
    void generateBuildsPdfForCurrentReportSummaryContract() throws Exception {
        ReportGenerationResult result = new ReportGenerationResult(
            84,
            88,
            142,
            3,
            81,
            86,
            "steady",
            List.of("Strong opening", "Clear problem"),
            List.of("Make the ask more concrete"),
            List.of("Add traction numbers", "Finish with one specific action")
        );

        byte[] pdf = generator.generate("Demo session", result);

        assertThat(new String(pdf, 0, 4, StandardCharsets.US_ASCII)).isEqualTo("%PDF");
        assertThat(pdf.length).isGreaterThan(500);
        try (PDDocument document = Loader.loadPDF(pdf)) {
            String text = new PDFTextStripper().getText(document);
            assertThat(text).contains("SpeechThesis");
        }
    }
}
