package com.gr1.studynet_backend.service;

import com.gr1.studynet_backend.dto.FileUploadResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.Resource;
import org.springframework.core.io.UrlResource;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.io.InputStream;
import java.net.MalformedURLException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Locale;
import java.util.UUID;

@Service
public class FileStorageService {
    private final Path rootDirectory;

    public FileStorageService(@Value("${studynet.upload.dir:uploads}") String uploadDir) throws IOException {
        this.rootDirectory = Path.of(uploadDir).toAbsolutePath().normalize();
        Files.createDirectories(rootDirectory);
    }

    public FileUploadResponse store(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new IllegalArgumentException("Tệp tải lên đang trống.");
        }

        String originalName = sanitizeName(file.getOriginalFilename());
        String storedName = UUID.randomUUID() + extensionOf(originalName);
        String contentType = file.getContentType() != null ? file.getContentType() : "application/octet-stream";

        try (InputStream input = file.getInputStream()) {
            Files.copy(input, rootDirectory.resolve(storedName), StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException exception) {
            throw new IllegalStateException("Không thể lưu tệp đính kèm.", exception);
        }

        return new FileUploadResponse("/api/files/" + storedName, originalName, contentType);
    }

    public Resource load(String storedName) {
        Path target = rootDirectory.resolve(storedName).normalize();
        if (!target.startsWith(rootDirectory) || !Files.isRegularFile(target)) {
            throw new IllegalArgumentException("Không tìm thấy tệp.");
        }

        try {
            return new UrlResource(target.toUri());
        } catch (MalformedURLException exception) {
            throw new IllegalArgumentException("Không tìm thấy tệp.");
        }
    }

    private String sanitizeName(String name) {
        if (name == null || name.isBlank()) {
            return "attachment";
        }
        String base = Path.of(name.replace('\\', '/')).getFileName().toString();
        return base.isBlank() ? "attachment" : base;
    }

    private String extensionOf(String name) {
        int dot = name.lastIndexOf('.');
        if (dot < 0 || dot == name.length() - 1) {
            return "";
        }
        String extension = name.substring(dot).toLowerCase(Locale.ROOT);
        return extension.matches("\\.[a-z0-9]{1,10}") ? extension : "";
    }
}
