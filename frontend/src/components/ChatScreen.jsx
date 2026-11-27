import React, { useState } from 'react';
import { BookOpen, Bot, Send } from 'lucide-react';
import { api } from '../api';

const SAMPLE_PROMPTS = [
  'Is it safe to go for a morning run right now?',
  'Should I open my windows tonight while cooking?',
  'We do not have an air purifier. How can we lower room PM2.5?',
  'My child has outdoor sports tomorrow. What precautions should we take?',
];

export default function ChatScreen({ cityId, profile, liveCoords }) {
  const [question, setQuestion] = useState('');
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(false);

  const ask = async (qText) => {
    const q = (qText ?? question).trim();
    if (!q) return;
    setLoading(true);
    setQuestion('');
    setHistory((prev) => [...prev, { role: 'user', text: q }]);
    try {
      const res = await api.chat({
        city_id: cityId,
        lat: liveCoords?.lat ?? null,
        lon: liveCoords?.lon ?? null,
        location_name: liveCoords?.name ?? null,
        question: q,
        profile,
      });
      setHistory((prev) => [...prev, { role: 'assistant', data: res }]);
    } catch (err) {
      setHistory((prev) => [
        ...prev,
        { role: 'assistant', error: err.message || 'Unable to reach assistant.' },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              <Bot className="w-5 h-5 text-sky-400" />
              Evidence-Grounded AI Clean Air Assistant
            </h2>
              <p className="text-xs text-slate-400">
              Powered by our trained Outdoor &amp; Indoor ML models, deterministic exposure/impact engines, and Gemini explanations grounded in WHO/CPCB guidelines.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {SAMPLE_PROMPTS.map((p) => (
            <button
              key={p}
              onClick={() => ask(p)}
              disabled={loading}
              className="text-xs px-3 py-1.5 rounded-full bg-slate-950 hover:bg-slate-800 border border-slate-800 text-slate-300 transition cursor-pointer"
            >
              {p}
            </button>
          ))}
        </div>
      </div>

      {/* Conversation */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4 min-h-[340px] max-h-[540px] overflow-y-auto">
        {history.length === 0 && (
          <div className="text-center text-sm text-slate-400 py-14">
            Ask any question about today&apos;s outdoor air, window timing, cooking fumes, masks, or commute options.
          </div>
        )}

        {history.map((item, idx) =>
          item.role === 'user' ? (
            <div key={idx} className="flex justify-end">
              <div className="max-w-xl rounded-2xl bg-sky-500 text-slate-950 px-4 py-2.5 text-sm font-medium">
                {item.text}
              </div>
            </div>
          ) : item.error ? (
            <div key={idx} className="rounded-xl bg-red-500/10 border border-red-500/30 p-3 text-sm text-red-300">
              {item.error}
            </div>
          ) : (
            <div key={idx} className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <span className="text-slate-400">{item.data.situation_summary}</span>
                <span className={`px-2 py-0.5 rounded-full font-medium ${
                  item.data.used_gemini
                    ? 'bg-emerald-500/20 text-emerald-300'
                    : 'bg-amber-500/20 text-amber-300'
                }`}>
                  {item.data.used_gemini ? 'Gemini + ML Grounded' : 'ML + Rule Engine Mode'}
                </span>
              </div>

              <div className="text-sm text-slate-100 whitespace-pre-wrap leading-relaxed">
                {item.data.answer}
              </div>

              {/* Citations */}
              <div className="border-t border-slate-800 pt-3 space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-400 flex items-center gap-1.5">
                  <BookOpen className="w-3.5 h-3.5 text-sky-400" />
                  Supporting Evidence ({item.data.confidence_level})
                </div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                  {item.data.citations.map((c) => (
                    <div key={c.document_id} className="rounded-lg bg-slate-900 border border-slate-800 p-2.5 text-[11px] space-y-1">
                      <div className="font-semibold text-sky-300">{c.source} ({c.year})</div>
                      <div className="text-slate-200 font-medium">{c.title}</div>
                      <div className="text-slate-400">{c.evidence_level}</div>
                    </div>
                  ))}
                </div>
                <p className="text-[11px] text-slate-500">{item.data.disclaimer}</p>
              </div>
            </div>
          )
        )}
        {loading && <div className="text-xs text-sky-300 animate-pulse">Synthesizing grounded response...</div>}
      </div>

      {/* Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask();
        }}
        className="flex gap-2"
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about window timing, exercise safety, indoor hacks, or why an action is recommended..."
          className="flex-1 rounded-xl bg-slate-900 border border-slate-700 px-4 py-3 text-sm text-white focus:outline-none focus:border-sky-500"
        />
        <button
          type="submit"
          disabled={loading}
          className="px-5 py-3 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-sm flex items-center gap-2 transition cursor-pointer disabled:opacity-50"
        >
          <Send className="w-4 h-4" />
          Ask
        </button>
      </form>
    </div>
  );
}
