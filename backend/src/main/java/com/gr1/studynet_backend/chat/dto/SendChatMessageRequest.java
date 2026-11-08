package com.gr1.studynet_backend.chat.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import lombok.Data;

import java.util.UUID;

@Data
public class SendChatMessageRequest {
    @NotBlank(message = "Câu hỏi không được để trống.")
    @Size(max = 1000, message = "Câu hỏi tối đa 1000 ký tự.")
    private String content;

    /** Lọc theo môn học (chỉ có ý nghĩa với phiên scope ALL). */
    private Long subjectId;

    /** UUID do frontend sinh; gửi lại cùng giá trị khi bấm "Thử lại" để không gọi LLM hai lần. */
    @NotNull(message = "Thiếu clientMessageId.")
    private UUID clientMessageId;
}
