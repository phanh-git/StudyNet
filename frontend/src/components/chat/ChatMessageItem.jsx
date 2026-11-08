import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { AlertTriangle, RotateCcw, SearchX, Sparkles, WifiOff } from 'lucide-react';
import CitationList from './CitationList';
import NoAnswerActions from './NoAnswerActions';
import { linkCitationMarkers } from './chatFormat';

const UNVERIFIED_NOTICE = 'Câu trả lời này chưa gắn được nguồn cụ thể, hãy kiểm tra lại với tài liệu gốc.';

function ThinkingBubble() {
  return (
    <div className="flex items-center gap-3 rounded-3xl rounded-tl-lg bg-white px-4 py-3 shadow-sm ring-1 ring-slate-100">
      <span className="flex gap-1" aria-hidden="true">
        {[0, 150, 300].map((delay) => (
          <span
            key={delay}
            className="h-2 w-2 animate-bounce rounded-full bg-indigo-400"
            style={{ animationDelay: `${delay}ms` }}
          />
        ))}
      </span>
      <span className="text-sm text-slate-500">Đang tìm trong tài liệu và soạn câu trả lời…</span>
    </div>
  );
}

function AssistantAvatar() {
  return (
    <span className="mt-1 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-500 text-white shadow-sm">
      <Sparkles className="h-4 w-4" />
    </span>
  );
}

function Markdown({ content, citations, onCite }) {
  return (
    <ReactMarkdown
      components={{
        p: ({ children }) => <p className="my-1.5 first:mt-0 last:mb-0">{children}</p>,
        ul: ({ children }) => <ul className="my-2 list-disc space-y-1 pl-5 marker:text-indigo-400">{children}</ul>,
        ol: ({ children }) => <ol className="my-2 list-decimal space-y-1 pl-5 marker:text-indigo-400">{children}</ol>,
        li: ({ children }) => <li className="pl-0.5">{children}</li>,
        strong: ({ children }) => <strong className="font-semibold text-slate-900">{children}</strong>,
        h1: ({ children }) => <p className="mt-2 font-semibold text-slate-900">{children}</p>,
        h2: ({ children }) => <p className="mt-2 font-semibold text-slate-900">{children}</p>,
        h3: ({ children }) => <p className="mt-2 font-semibold text-slate-900">{children}</p>,
        code: ({ children }) => (
          <code className="rounded-md bg-slate-100 px-1.5 py-0.5 font-mono text-[12.5px] text-slate-800">{children}</code>
        ),
        a: ({ href, children }) => {
          if (href?.startsWith('#cite-')) {
            const n = Number(href.slice(6));
            return (
              <button
                type="button"
                onClick={() => onCite(n)}
                className="mx-0.5 inline-flex h-[18px] min-w-[18px] -translate-y-px items-center justify-center rounded-full bg-indigo-100 px-1 align-middle text-[10.5px] font-bold text-indigo-700 transition hover:bg-indigo-600 hover:text-white"
                title={citations.find((c) => c.n === n)?.fileName || 'Xem nguồn'}
              >
                {n}
              </button>
            );
          }
          return (
            <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium text-indigo-600 underline underline-offset-2">
              {children}
            </a>
          );
        },
      }}
    >
      {linkCitationMarkers(content, citations)}
    </ReactMarkdown>
  );
}

export default function ChatMessageItem({ message, question, scopeType, groups, onRetry, onOpenCitation, onAskGroup }) {
  const [highlighted, setHighlighted] = useState(null);

  if (message.role === 'user') {
    return (
      <div className="flex flex-col items-end gap-1.5">
        <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-3xl rounded-tr-lg bg-indigo-600 px-4 py-2.5 text-sm leading-6 text-white shadow-sm">
          {message.content}
        </div>
        {message.status === 'FAILED' && (
          <div className="flex items-center gap-2 text-xs text-rose-600">
            <WifiOff className="h-3.5 w-3.5" />
            <span>{message.error?.message || 'Gửi không thành công.'}</span>
            {message.error?.retryable !== false && (
              <button type="button" onClick={() => onRetry(message)} className="inline-flex items-center gap-1 font-semibold hover:underline">
                <RotateCcw className="h-3 w-3" /> Thử lại
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  if (message.status === 'PENDING') {
    return (
      <div className="flex items-start gap-2.5">
        <AssistantAvatar />
        <ThinkingBubble />
      </div>
    );
  }

  const citations = message.citations ?? [];
  const isNoAnswer = message.status === 'NO_ANSWER';
  const isSourcesOnly = message.status === 'SOURCES_ONLY';
  const isError = message.status === 'ERROR';
  const canRetry = isSourcesOnly || (isError && message.errorCode !== 'SAFETY_BLOCKED');

  const cite = (n) => {
    setHighlighted(n);
    document.getElementById(`cite-${message.id}-${n}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    window.setTimeout(() => setHighlighted((current) => (current === n ? null : current)), 1800);
  };

  return (
    <div className="flex items-start gap-2.5">
      <AssistantAvatar />
      <div className="min-w-0 flex-1">
        <div
          className={`rounded-3xl rounded-tl-lg px-4 py-3 text-sm leading-6 text-slate-700 shadow-sm ring-1 ${
            isError ? 'bg-rose-50 ring-rose-100' : isNoAnswer || isSourcesOnly ? 'bg-amber-50 ring-amber-100' : 'bg-white ring-slate-100'
          }`}
        >
          {(isNoAnswer || isSourcesOnly || isError) && (
            <p className={`mb-1.5 flex items-center gap-1.5 text-xs font-semibold ${isError ? 'text-rose-600' : 'text-amber-700'}`}>
              {isNoAnswer ? <SearchX className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
              {isNoAnswer ? 'Chưa tìm thấy trong tài liệu' : isSourcesOnly ? 'Trợ lý đang gián đoạn' : 'Không trả lời được'}
            </p>
          )}
          <Markdown content={message.content} citations={citations} onCite={cite} />
          {message.unverified && (
            <p className="mt-2 flex items-start gap-1.5 rounded-xl bg-amber-50 px-2.5 py-1.5 text-xs text-amber-700">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {UNVERIFIED_NOTICE}
            </p>
          )}
          {canRetry && (
            <button
              type="button"
              onClick={() => onRetry(message)}
              className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-sm ring-1 ring-slate-200 transition hover:bg-slate-50"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Thử lại
            </button>
          )}
          {isNoAnswer && message.suggestPostQuestion && (
            <NoAnswerActions question={question} scopeType={scopeType} groups={groups} onAskGroup={onAskGroup} />
          )}
        </div>
        <CitationList
          citations={citations}
          highlighted={highlighted}
          showGroup={scopeType === 'ALL'}
          onOpen={onOpenCitation}
          idPrefix={`cite-${message.id}`}
          title={isSourcesOnly ? 'Nội dung có thể liên quan' : 'Nguồn tham khảo'}
        />
      </div>
    </div>
  );
}
