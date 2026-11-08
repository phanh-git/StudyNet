package com.gr1.studynet_backend.outbox;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;
import lombok.Data;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDateTime;
import java.util.Map;

/**
 * Event đồng bộ dữ liệu sang rag-service (transactional outbox – plan §6.2, §7.1).
 * Được ghi trong CÙNG transaction với thao tác nghiệp vụ; worker Python poll bảng này.
 * Bảng được tạo sẵn bởi docker/postgres/init (để cấp quyền UPDATE theo cột cho rag_service).
 */
@Entity
@Table(name = "rag_outbox")
@Data
public class RagOutboxEvent {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "event_type", nullable = false, length = 40)
    private String eventType;

    @Column(name = "aggregate_id", nullable = false)
    private Long aggregateId;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false, columnDefinition = "jsonb")
    private Map<String, Object> payload;

    @Column(name = "created_at", nullable = false)
    private LocalDateTime createdAt;

    @Column(name = "processed_at")
    private LocalDateTime processedAt;

    @Column(nullable = false)
    private Integer attempts = 0;

    @Column(name = "next_attempt_at")
    private LocalDateTime nextAttemptAt;

    @Column(name = "last_error", columnDefinition = "TEXT")
    private String lastError;

    @Column(nullable = false, length = 10)
    private String status = "PENDING";

    @PrePersist
    protected void onCreate() {
        this.createdAt = LocalDateTime.now();
    }
}
