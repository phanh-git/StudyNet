package com.gr1.studynet_backend.controller;

import lombok.Getter;
import org.springframework.http.HttpStatus;

/**
 * Lỗi có mã HTTP + mã lỗi máy đọc được (dùng cho /api/chat/** và các kiểm tra quyền).
 * Body trả về: {"code": "...", "message": "...", "retryable": bool}.
 */
@Getter
public class ApiException extends RuntimeException {
    private final HttpStatus status;
    private final String code;
    private final boolean retryable;
    private final Long retryAfterSeconds;

    public ApiException(HttpStatus status, String code, String message) {
        this(status, code, message, false, null);
    }

    public ApiException(HttpStatus status, String code, String message, boolean retryable, Long retryAfterSeconds) {
        super(message);
        this.status = status;
        this.code = code;
        this.retryable = retryable;
        this.retryAfterSeconds = retryAfterSeconds;
    }
}
