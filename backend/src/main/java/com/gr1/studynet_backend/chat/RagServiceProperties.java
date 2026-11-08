package com.gr1.studynet_backend.chat;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;

import java.time.Duration;

/** Cấu hình kết nối tới rag-service (plan §12.3, §13). */
@Data
@ConfigurationProperties(prefix = "studynet.rag")
public class RagServiceProperties {
    /** Địa chỉ nội bộ của rag-service (bind 127.0.0.1, không public). */
    private String baseUrl = "http://127.0.0.1:8001";
    /** Secret dùng chung, gửi qua header X-Internal-Token. Phải trùng INTERNAL_TOKEN của rag-service. */
    private String internalToken = "";
    private Duration connectTimeout = Duration.ofSeconds(3);
    /** > deadline LLM của rag-service (30s) để rag-service kịp trả SOURCES_ONLY thay vì Spring timeout. */
    private Duration readTimeout = Duration.ofSeconds(45);
    private int rateLimitPerHour = 20;
    private int rateLimitPerDay = 100;
    private int maxQuestionChars = 1000;
}
