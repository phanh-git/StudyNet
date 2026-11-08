import { EyeOff, FileText, MessageSquareText, Newspaper } from 'lucide-react';
import { formatDate, pageLabel } from './chatFormat';

const SOURCE_META = {
  ATTACHMENT: { icon: FileText, tone: 'bg-indigo-50 text-indigo-600' },
  COMMENT: { icon: MessageSquareText, tone: 'bg-emerald-50 text-emerald-600' },
  POST: { icon: Newspaper, tone: 'bg-amber-50 text-amber-600' },
};

function sourceTitle(citation) {
  if (citation.sourceType === 'ATTACHMENT') return citation.fileName || 'Tài liệu đính kèm';
  if (citation.sourceType === 'COMMENT') return `Bình luận của ${citation.authorName || 'thành viên'}`;
  return `Bài viết của ${citation.authorName || 'thành viên'}`;
}

export default function CitationList({ citations, highlighted, showGroup, onOpen, idPrefix, title = 'Nguồn tham khảo' }) {
  if (!citations?.length) return null;
  return (
    <div className="mt-3 space-y-2">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{title}</p>
      {citations.map((citation) => {
        if (citation.hidden) {
          return (
            <div
              key={`hidden-${citation.n}`}
              className="flex items-center gap-3 rounded-2xl border border-dashed border-slate-200 px-3 py-2.5 text-xs text-slate-400"
            >
              <span className="inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-slate-100 px-1.5 font-semibold">
                {citation.n}
              </span>
              <EyeOff className="h-3.5 w-3.5 shrink-0" />
              Nguồn đã được ẩn vì bạn không còn là thành viên của nhóm chứa nó.
            </div>
          );
        }
        const meta = SOURCE_META[citation.sourceType] ?? SOURCE_META.POST;
        const Icon = meta.icon;
        const page = pageLabel(citation.page);
        return (
          <button
            key={citation.n}
            id={`${idPrefix}-${citation.n}`}
            type="button"
            onClick={() => onOpen(citation)}
            className={`group flex w-full items-start gap-3 rounded-2xl border bg-white px-3 py-2.5 text-left transition hover:border-indigo-200 hover:bg-indigo-50/70 ${
              highlighted === citation.n ? 'border-indigo-300 ring-2 ring-indigo-200' : 'border-slate-200'
            }`}
          >
            <span className="mt-0.5 inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-indigo-600 px-1.5 text-[11px] font-bold text-white">
              {citation.n}
            </span>
            <span className={`mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xl ${meta.tone}`}>
              <Icon className="h-3.5 w-3.5" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                <span className="truncate text-sm font-semibold text-slate-800 group-hover:text-indigo-600">
                  {sourceTitle(citation)}
                </span>
                {page && <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">{page}</span>}
              </span>
              <span className="mt-0.5 block text-xs text-slate-500">
                {[showGroup ? citation.groupName : null, citation.authorName && citation.sourceType === 'ATTACHMENT' ? citation.authorName : null, formatDate(citation.createdAt)]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
              {citation.snippet && (
                <span className="mt-1.5 line-clamp-2 block text-xs leading-5 text-slate-500">“{citation.snippet}”</span>
              )}
            </span>
          </button>
        );
      })}
    </div>
  );
}
