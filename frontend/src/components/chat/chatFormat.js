export function formatRelativeTime(value) {
  if (!value) return '';
  const date = new Date(value);
  const diffSeconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (diffSeconds < 45) return 'Vừa xong';
  if (diffSeconds < 3600) return `${Math.round(diffSeconds / 60)} phút trước`;
  if (diffSeconds < 86400) return `${Math.round(diffSeconds / 3600)} giờ trước`;
  if (diffSeconds < 86400 * 7) return `${Math.round(diffSeconds / 86400)} ngày trước`;
  return new Intl.DateTimeFormat('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' }).format(date);
}

export function formatDate(value) {
  if (!value) return '';
  return new Intl.DateTimeFormat('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' }).format(new Date(value));
}

export function pageLabel(page) {
  if (!page) return null;
  return String(page).includes('-') ? `Trang ${String(page).replace('-', '–')}` : `Trang ${page}`;
}

/** Đổi marker "[n]" thành link markdown "#cite-n" để render thành chip (chỉ với n có trong danh sách nguồn). */
export function linkCitationMarkers(content, citations) {
  const valid = new Set((citations ?? []).filter((c) => !c.hidden).map((c) => String(c.n)));
  return content
    // "64 MB [1]." → "64 MB.[1]" để dấu câu không bị rớt dòng sau chip
    .replace(/\s*((?:\[\d+\])+)([.,;:!?])/g, '$2$1')
    .replace(/\[(\d+)\](?!\()/g, (match, n) => (valid.has(n) ? `[${n}](#cite-${n})` : match));
}
