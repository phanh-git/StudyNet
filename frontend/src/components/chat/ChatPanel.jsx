import { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useNavigate } from 'react-router-dom';
import { AlertCircle, ArrowUp, History, Lock, ShieldCheck, Sparkles, SquarePen, WifiOff, X } from 'lucide-react';
import useChat, { MAX_QUESTION_CHARS } from '../../hooks/useChat';
import ChatMessageItem from './ChatMessageItem';
import SessionList from './SessionList';

const SUGGESTIONS = {
  GROUP: [
    'Tóm tắt các ý chính trong tài liệu nhóm đã chia sẻ',
    'Nhóm có thông báo hay lịch nào sắp tới không?',
    'Giải thích giúp mình một khái niệm quan trọng trong tài liệu',
  ],
  ALL: [
    'Có ai chia sẻ tài liệu về chủ đề mình đang học không?',
    'Các nhóm của mình có thông báo nào mới?',
    'So sánh giúp mình hai khái niệm trong tài liệu các nhóm',
  ],
};

/**
 * Trợ lý học tập (KB2: scope GROUP – mở từ trang nhóm; KB3: scope ALL – mở từ Feed).
 * Panel trượt từ phải (desktop) / toàn màn hình (mobile).
 */
export default function ChatPanel({ open, onClose, scopeType, groupId, groupName, subjects = [], groups = [], onAskGroup }) {
  const navigate = useNavigate();
  const chat = useChat({ scopeType, groupId, enabled: open });
  const [input, setInput] = useState('');
  const [subjectId, setSubjectId] = useState(null);
  const [showHistory, setShowHistory] = useState(false);
  const scrollRef = useRef(null);
  const inputRef = useRef(null);

  const scopeLabel = scopeType === 'GROUP' ? groupName || 'Nhóm học tập' : 'Tất cả nhóm bạn đã tham gia';
  const lastMessageId = chat.messages[chat.messages.length - 1]?.id;

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 250);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.clearTimeout(timer);
    };
  }, [open, onClose]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [lastMessageId, chat.messages.length, showHistory]);

  const questionFor = useMemo(() => {
    const byId = new Map(chat.messages.map((m) => [m.id, m]));
    return (message) => {
      if (message.replyTo && byId.get(message.replyTo)) return byId.get(message.replyTo).content;
      const index = chat.messages.indexOf(message);
      for (let i = index - 1; i >= 0; i -= 1) {
        if (chat.messages[i].role === 'user') return chat.messages[i].content;
      }
      return '';
    };
  }, [chat.messages]);

  const send = (text = input) => {
    const content = text.trim();
    if (!content || chat.isSending || content.length > MAX_QUESTION_CHARS) return;
    chat.submit(content, { subjectId: scopeType === 'ALL' ? subjectId : null });
    setInput('');
    setShowHistory(false);
  };

  const openCitation = (citation) => {
    navigate(citation.link);
    if (window.innerWidth < 1024) onClose();
  };

  const askGroup = (question, targetGroupId) => {
    if (!onAskGroup) return;
    onAskGroup(question, targetGroupId);
    if (scopeType === 'ALL' || window.innerWidth < 1024) onClose();
  };

  const blockingError = chat.error && ['NOT_GROUP_MEMBER', 'RATE_LIMITED'].includes(chat.error.code) ? chat.error : null;
  const tooLong = input.length > MAX_QUESTION_CHARS;

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            key="chat-backdrop"
            className="fixed inset-0 z-40 bg-slate-950/30 lg:hidden"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.aside
            key="chat-panel"
            role="dialog"
            aria-label="Trợ lý học tập"
            className="fixed inset-y-0 right-0 z-50 flex w-full flex-col bg-slate-100 shadow-2xl sm:w-[440px] sm:border-l sm:border-slate-200"
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', damping: 30, stiffness: 300 }}
          >
            <header className="border-b border-slate-200 bg-white px-5 pt-4 pb-3">
              <div className="flex items-start gap-3">
                <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-500 text-white shadow-sm">
                  <Sparkles className="h-5 w-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 className="text-base font-bold text-slate-900">Trợ lý học tập</h2>
                  <p className="flex items-center gap-1.5 truncate text-xs text-slate-500" title={scopeLabel}>
                    <Lock className="h-3 w-3 shrink-0" />
                    <span className="truncate">Chỉ dùng tài liệu trong: {scopeLabel}</span>
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setShowHistory((value) => !value)}
                    className={`inline-flex h-9 w-9 items-center justify-center rounded-full transition ${showHistory ? 'bg-indigo-50 text-indigo-600' : 'text-slate-500 hover:bg-slate-100'}`}
                    title="Lịch sử trò chuyện"
                    aria-label="Lịch sử trò chuyện"
                  >
                    <History className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => { chat.startNewSession(); setShowHistory(false); inputRef.current?.focus(); }}
                    className="inline-flex h-9 w-9 items-center justify-center rounded-full text-slate-500 transition hover:bg-slate-100"
                    title="Cuộc trò chuyện mới"
                    aria-label="Cuộc trò chuyện mới"
                  >
                    <SquarePen className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onClick={onClose}
                    className="inline-flex h-9 w-9 items-center justify-center rounded-full text-slate-500 transition hover:bg-slate-100"
                    title="Đóng (Esc)"
                    aria-label="Đóng trợ lý"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              </div>

              {scopeType === 'ALL' && subjects.length > 0 && (
                <div className="-mx-1 mt-3 flex gap-2 overflow-x-auto px-1 pb-1">
                  {[{ id: null, name: 'Tất cả môn' }, ...subjects].map((subject) => (
                    <button
                      key={subject.id ?? 'all'}
                      type="button"
                      onClick={() => setSubjectId(subject.id)}
                      className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-semibold transition ${
                        subjectId === subject.id ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                      }`}
                    >
                      {subject.name}
                    </button>
                  ))}
                </div>
              )}
            </header>

            <div ref={scrollRef} className="flex-1 overflow-y-auto">
              {chat.available === false ? (
                <div className="flex h-full flex-col items-center justify-center px-8 text-center">
                  <span className="inline-flex h-14 w-14 items-center justify-center rounded-3xl bg-white text-slate-400 shadow-sm">
                    <WifiOff className="h-6 w-6" />
                  </span>
                  <p className="mt-4 font-semibold text-slate-800">Trợ lý đang tạm thời gián đoạn</p>
                  <p className="mt-1 text-sm text-slate-500">Bạn vẫn dùng StudyNet bình thường. Vui lòng thử lại sau ít phút.</p>
                </div>
              ) : showHistory ? (
                <SessionList
                  sessions={chat.sessions}
                  activeSessionId={chat.activeSessionId}
                  onSelect={(id) => { chat.selectSession(id); setShowHistory(false); }}
                  onDelete={chat.removeSession}
                  onNew={() => { chat.startNewSession(); setShowHistory(false); }}
                />
              ) : (
                <div className="space-y-5 px-4 py-5">
                  {chat.messages.length === 0 && !chat.isLoadingHistory && (
                    <div className="rounded-[28px] bg-white p-5 shadow-sm">
                      <p className="text-sm font-semibold text-slate-900">Xin chào 👋</p>
                      <p className="mt-1 text-sm leading-6 text-slate-600">
                        Mình trả lời dựa trên bài viết, bình luận và tài liệu mà các thành viên đã chia sẻ
                        {scopeType === 'GROUP' ? ' trong nhóm này' : ' trong các nhóm của bạn'}, kèm nguồn để bạn kiểm tra lại.
                      </p>
                      <div className="mt-4 space-y-2">
                        {SUGGESTIONS[scopeType].map((suggestion) => (
                          <button
                            key={suggestion}
                            type="button"
                            onClick={() => send(suggestion)}
                            className="block w-full rounded-2xl border border-slate-200 px-4 py-2.5 text-left text-sm text-slate-700 transition hover:border-indigo-200 hover:bg-indigo-50 hover:text-indigo-700"
                          >
                            {suggestion}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {chat.isLoadingHistory && (
                    <div className="space-y-3">
                      {[0, 1].map((i) => (
                        <div key={i} className="h-16 animate-pulse rounded-3xl bg-white" />
                      ))}
                    </div>
                  )}

                  {chat.messages.map((message) => (
                    <ChatMessageItem
                      key={message.id}
                      message={message}
                      question={message.role === 'assistant' ? questionFor(message) : undefined}
                      scopeType={scopeType}
                      groups={groups}
                      onRetry={chat.retry}
                      onOpenCitation={openCitation}
                      onAskGroup={onAskGroup ? askGroup : undefined}
                    />
                  ))}
                </div>
              )}
            </div>

            {chat.available !== false && !showHistory && (
              <footer className="border-t border-slate-200 bg-white px-4 pt-3 pb-4">
                {blockingError && (
                  <div className="mb-3 flex items-start gap-2 rounded-2xl bg-rose-50 px-3 py-2.5 text-xs text-rose-600">
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    {blockingError.message}
                  </div>
                )}
                <div className="flex items-end gap-2 rounded-3xl border border-slate-200 bg-slate-50 px-3 py-2 transition focus-within:border-indigo-300 focus-within:bg-white">
                  <textarea
                    ref={inputRef}
                    value={input}
                    onChange={(event) => setInput(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                        event.preventDefault();
                        send();
                      }
                    }}
                    rows={1}
                    placeholder={scopeType === 'GROUP' ? 'Hỏi về tài liệu của nhóm…' : 'Hỏi về tài liệu trong các nhóm của bạn…'}
                    className="max-h-36 min-h-[40px] flex-1 resize-none bg-transparent py-2 text-sm leading-6 text-slate-700 outline-none [field-sizing:content]"
                    aria-label="Câu hỏi cho trợ lý"
                  />
                  <button
                    type="button"
                    onClick={() => send()}
                    disabled={!input.trim() || chat.isSending || tooLong}
                    className="mb-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-indigo-600 text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                    aria-label="Gửi câu hỏi"
                  >
                    <ArrowUp className="h-4 w-4" />
                  </button>
                </div>
                <div className="mt-2 flex items-center justify-between gap-3 px-1 text-[11px] text-slate-400">
                  <span className="flex items-center gap-1">
                    <ShieldCheck className="h-3 w-3 shrink-0" />
                    Trợ lý dùng dịch vụ AI bên thứ ba và có thể sai, hãy kiểm tra nguồn.
                  </span>
                  {input.length > MAX_QUESTION_CHARS * 0.8 && (
                    <span className={tooLong ? 'font-semibold text-rose-500' : ''}>{input.length}/{MAX_QUESTION_CHARS}</span>
                  )}
                </div>
              </footer>
            )}
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
