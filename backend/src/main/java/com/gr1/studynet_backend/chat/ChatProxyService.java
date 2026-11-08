package com.gr1.studynet_backend.chat;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.gr1.studynet_backend.controller.ApiException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.util.UriBuilder;

import java.net.URI;
import java.net.http.HttpClient;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Function;

/**
 * Proxy mỏng tới rag-service (plan §4 nguyên tắc 1–2): Spring xác thực user, gắn userId + internal token;
 * rag-service tự kiểm tra quyền dữ liệu. Không tự retry (plan §11.5) để không nhân số lần gọi LLM.
 * Body JSON của rag-service (camelCase) được trả nguyên cho frontend.
 */
@Slf4j
@Service
public class ChatProxyService {
    private final RestClient client;
    private final RagServiceProperties properties;
    private final ObjectMapper objectMapper;

    public ChatProxyService(RagServiceProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        // HTTP/1.1: client JDK mặc định thử nâng cấp h2c trên http://, uvicorn (h11) bỏ body → 400.
        HttpClient httpClient = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(properties.getConnectTimeout())
            .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(httpClient);
        factory.setReadTimeout(properties.getReadTimeout());
        this.client = RestClient.builder()
            .baseUrl(properties.getBaseUrl())
            .requestFactory(factory)
            .defaultHeader("X-Internal-Token", properties.getInternalToken())
            .build();
        if (properties.getInternalToken() == null || properties.getInternalToken().isBlank()) {
            log.warn("studynet.rag.internal-token chưa cấu hình – chatbot sẽ trả 503.");
        }
    }

    public JsonNode get(Function<UriBuilder, URI> uri, String requestId) {
        return call(() -> client.get().uri(uri).header("X-Request-Id", requestId).retrieve().body(JsonNode.class));
    }

    public JsonNode post(String path, Object body, String requestId) {
        return call(() -> client.post().uri(path).header("X-Request-Id", requestId)
            .contentType(MediaType.APPLICATION_JSON).body(body).retrieve().body(JsonNode.class));
    }

    public void delete(Function<UriBuilder, URI> uri, String requestId) {
        call(() -> {
            client.delete().uri(uri).header("X-Request-Id", requestId).retrieve().toBodilessEntity();
            return null;
        });
    }

    public boolean isAvailable() {
        if (properties.getInternalToken() == null || properties.getInternalToken().isBlank()) {
            return false;
        }
        try {
            JsonNode health = client.get().uri("/internal/health").retrieve().body(JsonNode.class);
            return health != null && "ok".equalsIgnoreCase(health.path("status").asText());
        } catch (RuntimeException exception) {
            return false;
        }
    }

    public static Map<String, Object> body(Object... keyValues) {
        Map<String, Object> map = new LinkedHashMap<>();
        for (int i = 0; i + 1 < keyValues.length; i += 2) {
            map.put((String) keyValues[i], keyValues[i + 1]);
        }
        return map;
    }

    private <T> T call(java.util.function.Supplier<T> request) {
        if (properties.getInternalToken() == null || properties.getInternalToken().isBlank()) {
            throw unavailable();
        }
        try {
            return request.get();
        } catch (RestClientResponseException exception) {
            throw toApiException(exception);
        } catch (ResourceAccessException exception) {
            log.warn("Không kết nối được rag-service: {}", exception.getMessage());
            throw unavailable();
        }
    }

    private ApiException toApiException(RestClientResponseException exception) {
        HttpStatus status = HttpStatus.resolve(exception.getStatusCode().value());
        String code = "CHAT_ERROR";
        String message = "Trợ lý gặp lỗi, vui lòng thử lại.";
        try {
            JsonNode detail = objectMapper.readTree(exception.getResponseBodyAsString()).path("detail");
            if (detail.isObject()) {
                code = detail.path("code").asText(code);
                message = detail.path("message").asText(message);
            } else if (detail.isTextual()) {
                message = detail.asText();
            }
        } catch (Exception ignored) {
            // body không phải JSON → dùng thông điệp mặc định
        }
        if (status == null || status.is5xxServerError() || status == HttpStatus.UNAUTHORIZED) {
            // 401 ở đây = sai internal token → lỗi cấu hình phía server, không phải lỗi của user.
            log.error("rag-service trả {}: {}", exception.getStatusCode(), exception.getResponseBodyAsString());
            return unavailable();
        }
        return new ApiException(status, code, message, status == HttpStatus.TOO_MANY_REQUESTS, null);
    }

    private ApiException unavailable() {
        return new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "CHAT_UNAVAILABLE",
            "Trợ lý đang tạm thời gián đoạn, bạn vui lòng thử lại sau ít phút.", true, null);
    }
}
