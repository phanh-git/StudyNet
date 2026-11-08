const API_ORIGIN = new URL(import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8080/api', window.location.origin).origin;

export const MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024;

// fileUrl do backend trả về là đường dẫn tương đối (/api/files/...); bài cũ có thể là data URL.
export function resolveFileUrl(fileUrl = '') {
  return fileUrl.startsWith('/api/') ? `${API_ORIGIN}${fileUrl}` : fileUrl;
}

export function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('Không thể đọc tệp đính kèm.'));
    reader.readAsDataURL(file);
  });
}

export function isImageAttachment(fileType = '', fileUrl = '') {
  return fileType.startsWith('image/') || fileUrl.startsWith('data:image/');
}
