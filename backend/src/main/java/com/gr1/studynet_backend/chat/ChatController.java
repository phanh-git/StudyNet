package com.gr1.studynet_backend.chat;

import com.fasterxml.jackson.databind.JsonNode;
import com.gr1.studynet_backend.chat.dto.CreateChatSessionRequest;
import com.gr1.studynet_backend.chat.dto.SendChatMessageRequest;
import com.gr1.studynet_backend.controller.ApiException;
import com.gr1.studynet_backend.service.CurrentUserService;
import com.gr1.studynet_backend.service.FeedService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;
import java.util.UUID;

/** Public API của chatbot (plan §13.1). Mọi endpoint yêu cầu X-Auth-Token (SecurityConfig: anyRequest authenticated). */
@RestController
@RequestMapping("/api/chat")
@RequiredArgsConstructor
public class ChatController {
    private final ChatProxyService proxy;
    private final ChatRateLimiter rateLimiter;
    private final CurrentUserService currentUserService;
    private final FeedService feedService;

    /** FE dùng để ẩn/vô hiệu nút trợ lý khi rag-service không chạy (plan §17 X10). */
    @GetMapping("/health")
    public Map<String, Object> health() {
        return Map.of("available", proxy.isAvailable());
    }

    @PostMapping("/sessions")
    public ResponseEntity<JsonNode> createSession(@Valid @RequestBody CreateChatSessionRequest request) {
        Long userId = currentUserService.getCurrentUserId();
        if ("GROUP".equals(request.getScopeType())) {
            if (request.getGroupId() == null) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Thiếu groupId cho phiên chat của nhóm.");
            }
            // Kiểm tra sớm (plan §12.1 S4); rag-service vẫn kiểm tra lại.
            if (!feedService.isApprovedMember(request.getGroupId(), userId)) {
                throw new ApiException(HttpStatus.FORBIDDEN, "NOT_GROUP_MEMBER",
                    "Bạn cần là thành viên đã được duyệt của nhóm để dùng trợ lý.");
            }
        }
        JsonNode session = proxy.post("/internal/sessions", ChatProxyService.body(
            "userId", userId, "scopeType", request.getScopeType(), "groupId", request.getGroupId()
        ), requestId());
        return ResponseEntity.status(HttpStatus.CREATED).body(session);
    }

    @GetMapping("/sessions")
    public JsonNode listSessions(
        @RequestParam(required = false) String scopeType,
        @RequestParam(required = false) Long groupId,
        @RequestParam(required = false) Long cursor
    ) {
        Long userId = currentUserService.getCurrentUserId();
        return proxy.get(uri -> {
            var builder = uri.path("/internal/sessions").queryParam("userId", userId);
            if (scopeType != null) builder.queryParam("scopeType", scopeType);
            if (groupId != null) builder.queryParam("groupId", groupId);
            if (cursor != null) builder.queryParam("cursor", cursor);
            return builder.build();
        }, requestId());
    }

    @GetMapping("/sessions/{sessionId}/messages")
    public JsonNode listMessages(@PathVariable Long sessionId, @RequestParam(required = false) Long cursor) {
        Long userId = currentUserService.getCurrentUserId();
        return proxy.get(uri -> {
            var builder = uri.path("/internal/sessions/{sid}/messages").queryParam("userId", userId);
            if (cursor != null) builder.queryParam("cursor", cursor);
            return builder.build(sessionId);
        }, requestId());
    }

    @PostMapping("/sessions/{sessionId}/messages")
    public JsonNode sendMessage(@PathVariable Long sessionId, @Valid @RequestBody SendChatMessageRequest request) {
        Long userId = currentUserService.getCurrentUserId();
        rateLimiter.checkAndConsume(userId);
        return proxy.post("/internal/chat/answer", ChatProxyService.body(
            "userId", userId,
            "sessionId", sessionId,
            "content", request.getContent().trim(),
            "subjectId", request.getSubjectId(),
            "clientMessageId", request.getClientMessageId()
        ), requestId());
    }

    @DeleteMapping("/sessions/{sessionId}")
    public ResponseEntity<Void> deleteSession(@PathVariable Long sessionId) {
        Long userId = currentUserService.getCurrentUserId();
        proxy.delete(uri -> uri.path("/internal/sessions/{sid}").queryParam("userId", userId).build(sessionId), requestId());
        return ResponseEntity.noContent().build();
    }

    private String requestId() {
        return UUID.randomUUID().toString();
    }
}
