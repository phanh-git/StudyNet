package com.gr1.studynet_backend.chat.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import lombok.Data;

@Data
public class CreateChatSessionRequest {
    @NotBlank(message = "Thiếu phạm vi phiên chat.")
    @Pattern(regexp = "GROUP|ALL", message = "Phạm vi phiên chat phải là GROUP hoặc ALL.")
    private String scopeType;

    /** Bắt buộc khi scopeType = GROUP. */
    private Long groupId;
}
