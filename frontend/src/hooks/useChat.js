import { useCallback, useEffect, useRef, useState } from 'react';
import {
  createChatSession,
  deleteChatSession,
  fetchChatHealth,
  fetchChatMessages,
  fetchChatSessions,
  sendChatMessage,
} from '../services/chatApi';

export const MAX_QUESTION_CHARS = 1000;

function newClientId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => {
    const random = (Math.random() * 16) | 0;
    return (char === 'x' ? random : (random & 0x3) | 0x8).toString(16);
  });
}

/**
 * Trạng thái một phiên trợ lý (plan §2, §11.5).
 * - Phiên có scope cố định: { type: 'GROUP', groupId } hoặc { type: 'ALL' }.
 * - Phiên mới chỉ được tạo khi gửi câu hỏi đầu tiên.
 * - Gửi lại ("Thử lại") dùng CÙNG clientMessageId → server không gọi LLM hai lần nếu lần trước đã thành công.
 */
export default function useChat({ scopeType, groupId, enabled }) {
  const [available, setAvailable] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState(null);
  const clientIds = useRef(new Map()); // nội dung câu hỏi (theo message id) → clientMessageId để thử lại
  const scopeKey = `${scopeType}:${groupId ?? ''}`;

  const loadMessages = useCallback(async (sessionId) => {
    setIsLoadingHistory(true);
    try {
      const page = await fetchChatMessages(sessionId);
      setMessages(page.items);
      setError(null);
    } catch (loadError) {
      setError(loadError);
    } finally {
      setIsLoadingHistory(false);
    }
  }, []);

  const refreshSessions = useCallback(async () => {
    const page = await fetchChatSessions({ scopeType, groupId });
    setSessions(page.items);
    return page.items;
  }, [scopeType, groupId]);

  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    (async () => {
      try {
        const health = await fetchChatHealth();
        if (cancelled) return;
        setAvailable(Boolean(health?.available));
        if (!health?.available) return;
        const items = await refreshSessions();
        if (cancelled) return;
        if (items.length) {
          setActiveSessionId(items[0].id);
          await loadMessages(items[0].id);
        } else {
          setActiveSessionId(null);
          setMessages([]);
        }
      } catch (initError) {
        if (!cancelled) {
          setAvailable(false);
          setError(initError);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, scopeKey]);

  const ensureSession = useCallback(async () => {
    if (activeSessionId) return activeSessionId;
    const session = await createChatSession({ scopeType, groupId });
    setActiveSessionId(session.id);
    setSessions((current) => [session, ...current]);
    return session.id;
  }, [activeSessionId, scopeType, groupId]);

  const submit = useCallback(async (content, { subjectId, clientMessageId, replaceLocalId } = {}) => {
    const question = content.trim();
    if (!question || isSending) return;
    const clientId = clientMessageId ?? newClientId();
    const localId = `local-${clientId}`;

    setError(null);
    setIsSending(true);
    setMessages((current) => {
      const base = replaceLocalId ? current.filter((m) => m.id !== replaceLocalId && m.replyTo !== replaceLocalId) : current;
      return [
        ...base,
        { id: localId, role: 'user', content: question, status: 'SENDING', clientMessageId: clientId, subjectId },
        { id: `${localId}-pending`, role: 'assistant', status: 'PENDING', content: '', replyTo: localId },
      ];
    });

    try {
      const sessionId = await ensureSession();
      const result = await sendChatMessage(sessionId, { content: question, subjectId, clientMessageId: clientId });
      clientIds.current.set(result.userMessage.id, { clientId, question, subjectId });
      setMessages((current) => current
        .filter((m) => m.id !== `${localId}-pending`)
        .map((m) => (m.id === localId ? result.userMessage : m))
        .concat({ ...result.assistantMessage, replyTo: result.userMessage.id }));
      setSessions((current) => {
        const updated = current.map((s) => (s.id === sessionId
          ? { ...s, title: s.title || question.slice(0, 60), updatedAt: new Date().toISOString() }
          : s));
        return [...updated].sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt));
      });
    } catch (sendError) {
      setMessages((current) => current
        .filter((m) => m.id !== `${localId}-pending`)
        .map((m) => (m.id === localId ? { ...m, status: 'FAILED', error: sendError } : m)));
      setError(sendError);
    } finally {
      setIsSending(false);
    }
  }, [ensureSession, isSending]);

  /** Thử lại một câu hỏi gửi lỗi (local) hoặc một câu trả lời lỗi/SOURCES_ONLY (server). */
  const retry = useCallback((message) => {
    if (message.role === 'user' && message.status === 'FAILED') {
      return submit(message.content, {
        subjectId: message.subjectId,
        clientMessageId: message.clientMessageId,
        replaceLocalId: message.id,
      });
    }
    const original = clientIds.current.get(message.replyTo);
    const userMessage = messages.find((m) => m.id === message.replyTo);
    const question = original?.question ?? userMessage?.content;
    if (!question) return undefined;
    setMessages((current) => current.filter((m) => m.id !== message.id && m.id !== message.replyTo));
    return submit(question, { subjectId: original?.subjectId, clientMessageId: original?.clientId });
  }, [messages, submit]);

  const startNewSession = useCallback(() => {
    setActiveSessionId(null);
    setMessages([]);
    setError(null);
  }, []);

  const selectSession = useCallback(async (sessionId) => {
    setActiveSessionId(sessionId);
    await loadMessages(sessionId);
  }, [loadMessages]);

  const removeSession = useCallback(async (sessionId) => {
    await deleteChatSession(sessionId);
    setSessions((current) => current.filter((s) => s.id !== sessionId));
    if (sessionId === activeSessionId) {
      setActiveSessionId(null);
      setMessages([]);
    }
  }, [activeSessionId]);

  return {
    available,
    sessions,
    activeSessionId,
    messages,
    isLoadingHistory,
    isSending,
    error,
    submit,
    retry,
    startNewSession,
    selectSession,
    removeSession,
  };
}
