package com.gr1.studynet_backend.controller;

import com.gr1.studynet_backend.dto.FileUploadResponse;
import com.gr1.studynet_backend.service.FileStorageService;
import lombok.RequiredArgsConstructor;
import org.springframework.core.io.Resource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.MediaTypeFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/files")
@RequiredArgsConstructor
public class FileController {
    private final FileStorageService fileStorageService;

    @PostMapping
    public FileUploadResponse upload(@RequestParam("file") MultipartFile file) {
        return fileStorageService.store(file);
    }

    // Công khai để thẻ <img> tải được ảnh (không gửi được header X-Auth-Token); tên tệp là UUID khó đoán.
    @GetMapping("/{storedName:.+}")
    public ResponseEntity<Resource> download(@PathVariable String storedName) {
        Resource resource = fileStorageService.load(storedName);
        MediaType mediaType = MediaTypeFactory.getMediaType(resource).orElse(MediaType.APPLICATION_OCTET_STREAM);

        // Chỉ hiển thị inline với ảnh; các loại khác (html, svg...) buộc tải về để tránh chạy script.
        boolean inline = mediaType.getType().equals("image") && !mediaType.getSubtype().contains("svg");
        return ResponseEntity.ok()
            .contentType(mediaType)
            .header("X-Content-Type-Options", "nosniff")
            .header(HttpHeaders.CONTENT_DISPOSITION,
                (inline ? ContentDisposition.inline() : ContentDisposition.attachment()).filename(storedName).build().toString())
            .body(resource);
    }
}
