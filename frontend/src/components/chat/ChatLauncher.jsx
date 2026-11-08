import { Sparkles } from 'lucide-react';

/** Nút nổi mở trợ lý trên trang Feed (KB3). */
export default function ChatLauncher({ onClick, hidden }) {
  if (hidden) return null;
  return (
    <button
      type="button"
      onClick={onClick}
      className="fixed right-5 bottom-5 z-30 inline-flex items-center gap-2 rounded-full bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-3.5 text-sm font-semibold text-white shadow-lg shadow-indigo-600/30 transition hover:-translate-y-0.5 hover:shadow-xl hover:shadow-indigo-600/30 focus:outline-none focus-visible:ring-4 focus-visible:ring-indigo-300"
      aria-label="Mở trợ lý học tập"
    >
      <Sparkles className="h-4 w-4" />
      Hỏi trợ lý
    </button>
  );
}
