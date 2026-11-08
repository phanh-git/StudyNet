package com.gr1.studynet_backend.outbox;

import org.springframework.data.jpa.repository.JpaRepository;

public interface RagOutboxRepository extends JpaRepository<RagOutboxEvent, Long> {
}
