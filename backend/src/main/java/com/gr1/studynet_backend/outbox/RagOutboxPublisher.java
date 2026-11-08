package com.gr1.studynet_backend.outbox;

import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Map;

/**
 * Ghi event outbox. Propagation.MANDATORY: bắt buộc chạy trong transaction của nghiệp vụ, để event và
 * thay đổi dữ liệu cùng commit hoặc cùng rollback (không mất event, không có event "ma").
 * Payload chỉ chứa id – worker luôn đọc TRẠNG THÁI HIỆN TẠI từ DB (state-based, idempotent).
 */
@Component
@RequiredArgsConstructor
@Transactional(propagation = Propagation.MANDATORY)
public class RagOutboxPublisher {
    public static final String POST_UPSERTED = "POST_UPSERTED";
    public static final String POST_DELETED = "POST_DELETED";
    public static final String COMMENT_UPSERTED = "COMMENT_UPSERTED";
    public static final String COMMENT_DELETED = "COMMENT_DELETED";
    public static final String GROUP_DELETED = "GROUP_DELETED";

    private final RagOutboxRepository repository;

    public void postUpserted(Long postId) {
        publish(POST_UPSERTED, postId, Map.of("postId", postId));
    }

    public void postDeleted(Long postId) {
        publish(POST_DELETED, postId, Map.of("postId", postId));
    }

    public void commentUpserted(Long commentId, Long postId) {
        publish(COMMENT_UPSERTED, commentId, Map.of("commentId", commentId, "postId", postId));
    }

    public void commentDeleted(Long commentId, Long postId) {
        publish(COMMENT_DELETED, commentId, Map.of("commentId", commentId, "postId", postId));
    }

    public void groupDeleted(Long groupId, List<Long> postIds) {
        publish(GROUP_DELETED, groupId, Map.of("groupId", groupId, "postIds", postIds));
    }

    private void publish(String type, Long aggregateId, Map<String, Object> payload) {
        RagOutboxEvent event = new RagOutboxEvent();
        event.setEventType(type);
        event.setAggregateId(aggregateId);
        event.setPayload(payload);
        repository.save(event);
    }
}
