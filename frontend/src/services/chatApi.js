// API của trợ lý học tập (plan §13.1). Mọi request đi qua Spring (/api/chat/**), không gọi thẳng rag-service.
import { clearAuthSession, getAuthToken } from './api';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8080/api';

export class ChatApiError extends Error {
  constructor(message, { status, code, retryable = false } = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryable = retryable;
  }
}

async function chatRequest(path, { method = 'GET', body } = {}) {
  const token = getAuthToken();
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers: {
        ...(body ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { 'X-Auth-Token': token } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ChatApiError('Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại.', {
      code: 'NETWORK_ERROR',
      retryable: true,
    });
  }

  if (response.status === 401) {
    clearAuthSession();
    window.location.assign('/login');
    throw new ChatApiError('Phiên đăng nhập đã hết hạn.', { status: 401, code: 'UNAUTHORIZED' });
  }
  if (response.status === 204) return null;

  const isJson = response.headers.get('content-type')?.includes('application/json');
  const payload = isJson ? await response.json() : await response.text();
  if (!response.ok) {
    const message = (isJson ? payload?.message : payload) || 'Trợ lý gặp lỗi, vui lòng thử lại.';
    throw new ChatApiError(message, {
      status: response.status,
      code: isJson ? payload?.code : undefined,
      retryable: isJson ? Boolean(payload?.retryable) : response.status >= 500,
    });
  }
  return payload;
}

export function fetchChatHealth() {
  return chatRequest('/chat/health');
}

export function createChatSession({ scopeType, groupId }) {
  return chatRequest('/chat/sessions', { method: 'POST', body: { scopeType, groupId: groupId ?? null } });
}

export function fetchChatSessions({ scopeType, groupId } = {}) {
  const params = new URLSearchParams();
  if (scopeType) params.set('scopeType', scopeType);
  if (groupId) params.set('groupId', groupId);
  const query = params.toString();
  return chatRequest(`/chat/sessions${query ? `?${query}` : ''}`);
}

export function fetchChatMessages(sessionId) {
  return chatRequest(`/chat/sessions/${sessionId}/messages`);
}

export function sendChatMessage(sessionId, { content, subjectId, clientMessageId }) {
  return chatRequest(`/chat/sessions/${sessionId}/messages`, {
    method: 'POST',
    body: { content, subjectId: subjectId ?? null, clientMessageId },
  });
}

export function deleteChatSession(sessionId) {
  return chatRequest(`/chat/sessions/${sessionId}`, { method: 'DELETE' });
}
