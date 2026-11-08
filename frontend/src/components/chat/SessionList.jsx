import { useState } from 'react';
import { MessagesSquare, Plus, Trash2 } from 'lucide-react';
import { formatRelativeTime } from './chatFormat';

export default function SessionList({ sessions, activeSessionId, onSelect, onDelete, onNew }) {
  const [confirmId, setConfirmId] = useState(null);

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-5 pt-4 pb-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Cuộc trò chuyện gần đây</p>
        <button
          type="button"
          onClick={onNew}
          className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-indigo-700"
        >
          <Plus className="h-3.5 w-3.5" /> Cuộc trò chuyện mới
        </button>
      </div>
      <div className="flex-1 space-y-2 overflow-y-auto px-4 pb-4">
        {sessions.length === 0 && (
          <div className="mt-6 rounded-3xl border border-dashed border-slate-200 bg-white px-5 py-8 text-center text-sm text-slate-500">
            Chưa có cuộc trò chuyện nào.
          </div>
        )}
        {sessions.map((session) => (
          <div
            key={session.id}
            className={`group flex items-center gap-3 rounded-2xl border px-3 py-3 transition ${
              session.id === activeSessionId
                ? 'border-indigo-200 bg-indigo-50'
                : 'border-transparent bg-white hover:border-slate-200'
            }`}
          >
            <button type="button" onClick={() => onSelect(session.id)} className="flex min-w-0 flex-1 items-center gap-3 text-left">
              <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
                <MessagesSquare className="h-4 w-4" />
              </span>
              <span className="min-w-0">
                <span className="block truncate text-sm font-semibold text-slate-800">{session.title || 'Cuộc trò chuyện mới'}</span>
                <span className="block text-xs text-slate-500">{formatRelativeTime(session.updatedAt)}</span>
              </span>
            </button>
            {confirmId === session.id ? (
              <span className="flex shrink-0 items-center gap-1">
                <button
                  type="button"
                  onClick={() => { onDelete(session.id); setConfirmId(null); }}
                  className="rounded-full bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-rose-700"
                >
                  Xóa
                </button>
                <button type="button" onClick={() => setConfirmId(null)} className="rounded-full px-2 py-1 text-[11px] font-semibold text-slate-500 hover:bg-slate-100">
                  Hủy
                </button>
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmId(session.id)}
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-slate-400 opacity-0 transition hover:bg-rose-50 hover:text-rose-600 group-hover:opacity-100 focus:opacity-100"
                title="Xóa cuộc trò chuyện"
                aria-label="Xóa cuộc trò chuyện"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
