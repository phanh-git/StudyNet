import { useState } from 'react';
import { CircleHelp, PenLine } from 'lucide-react';

/**
 * FR-06: không tìm thấy câu trả lời → đưa người dùng quay lại mạng xã hội học tập.
 * - Phiên GROUP: điền sẵn câu hỏi vào ô soạn bài QUESTION của nhóm hiện tại.
 * - Phiên ALL: chọn một nhóm đã tham gia để đăng câu hỏi.
 */
export default function NoAnswerActions({ question, scopeType, groups, onAskGroup }) {
  const [groupId, setGroupId] = useState(groups?.[0]?.id ?? '');
  if (!question || !onAskGroup) return null;

  if (scopeType === 'GROUP') {
    return (
      <button
        type="button"
        onClick={() => onAskGroup(question)}
        className="mt-3 inline-flex items-center gap-2 rounded-full bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700"
      >
        <PenLine className="h-3.5 w-3.5" />
        Đăng câu hỏi lên nhóm
      </button>
    );
  }

  if (!groups?.length) return null;
  return (
    <div className="mt-3 rounded-2xl border border-slate-200 bg-slate-50 p-3">
      <p className="flex items-center gap-2 text-xs font-semibold text-slate-600">
        <CircleHelp className="h-3.5 w-3.5 text-indigo-500" />
        Hỏi các thành viên trong một nhóm của bạn
      </p>
      <div className="mt-2 flex gap-2">
        <select
          value={groupId}
          onChange={(event) => setGroupId(event.target.value)}
          className="min-w-0 flex-1 rounded-full border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700 outline-none focus:border-indigo-300"
        >
          {groups.map((group) => (
            <option key={group.id} value={group.id}>{group.name}</option>
          ))}
        </select>
        <button
          type="button"
          onClick={() => groupId && onAskGroup(question, Number(groupId))}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-indigo-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700"
        >
          <PenLine className="h-3.5 w-3.5" />
          Đăng câu hỏi
        </button>
      </div>
    </div>
  );
}
