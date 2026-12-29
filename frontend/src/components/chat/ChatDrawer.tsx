import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  Loader2,
  MessageSquare,
  Send,
  Sparkles,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { api, streamChat, type ChatMessagePayload } from '../../services/api';
import type { ShoeSnapshot } from '../../types/blackjack';
import { Badge, Button } from '../ui/primitives';

interface ChatMessage extends ChatMessagePayload {
  id: string;
}

interface ChatDrawerProps {
  snapshot: ShoeSnapshot | null;
}

const QUICK_PROMPTS = [
  'Explain the current turn decision & any index deviation.',
  'Analyze my bet spread, live edge, and Wong-out point.',
  'Are any side bets (+EV) worth taking right now?',
  'How do I calibrate RAM-only vision OCR for my table?',
];

export const ChatDrawer: React.FC<ChatDrawerProps> = ({ snapshot }) => {
  const [open, setOpen] = useState(false);
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [modelName, setModelName] = useState<string>('deepseek/deepseek-v4.1-flash-1214');
  const [includeContext, setIncludeContext] = useState(true);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    api
      .chatStatus()
      .then((res) => {
        if (!cancelled) {
          setConfigured(res.configured);
          setModelName(res.model);
        }
      })
      .catch(() => {
        if (!cancelled) setConfigured(null);
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages, streaming, open]);

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  const stopStreaming = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
  }, []);

  const sendMessage = useCallback(
    async (textOverride?: string) => {
      const content = (textOverride ?? input).trim();
      if (!content || streaming) return;

      setError(null);
      if (!textOverride) setInput('');

      const userMsg: ChatMessage = {
        id: `u-${Date.now()}`,
        role: 'user',
        content,
      };
      const assistantId = `a-${Date.now() + 1}`;
      const assistantMsg: ChatMessage = {
        id: assistantId,
        role: 'assistant',
        content: '',
      };

      const historyPayload: ChatMessagePayload[] = [
        ...messages.map((m) => ({ role: m.role, content: m.content })),
        { role: 'user', content },
      ];

      setMessages((prev) => [...prev, userMsg, assistantMsg]);
      setStreaming(true);

      const controller = new AbortController();
      abortRef.current = controller;

      try {
        await streamChat(
          historyPayload,
          includeContext,
          (delta) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + delta } : m))
            );
          },
          controller.signal
        );
      } catch (err: unknown) {
        if ((err as Error)?.name === 'AbortError') {
          // User stopped generation; keep partial response
        } else {
          const msg = err instanceof Error ? err.message : 'Failed to reach AP Coach.';
          setError(msg);
          setMessages((prev) =>
            prev.filter((m) => !(m.id === assistantId && m.content.trim() === ''))
          );
        }
      } finally {
        abortRef.current = null;
        setStreaming(false);
      }
    },
    [input, streaming, messages, includeContext]
  );

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void sendMessage();
    }
  };

  const handleClear = () => {
    stopStreaming();
    setMessages([]);
    setError(null);
  };

  const tc = snapshot?.true_count;

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        data-testid="chat-toggle-btn"
        className="fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 rounded-full border border-emerald-500/40 bg-stealth-panel/95 px-4 py-2.5 text-sm font-medium text-emerald-300 shadow-lg shadow-black/50 backdrop-blur transition hover:border-emerald-400/70 hover:bg-stealth-elevated"
        aria-label="Open AP Coach AI Chat"
      >
        <MessageSquare className="h-4 w-4" />
        <span>AP Coach</span>
      </button>
    );
  }

  return (
    <section
      aria-label="Blackjack AP Coach Chat"
      data-testid="chat-drawer"
      className="fixed bottom-4 right-4 z-50 flex h-[540px] max-h-[82vh] w-[calc(100vw-2rem)] sm:w-[410px] flex-col overflow-hidden rounded-xl border border-stealth-border bg-stealth-panel shadow-2xl shadow-black/70"
    >
      {/* Header */}
      <div className="flex items-center justify-between border-b border-stealth-border bg-stealth-elevated/80 px-3.5 py-2.5">
        <div className="flex items-center gap-2 min-w-0">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-emerald-500/40 bg-emerald-950/70 text-emerald-300">
            <Bot className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <h2 className="text-sm font-semibold text-stealth-text truncate">AP Coach</h2>
              <Badge tone="info" className="text-[10px] py-0 px-1.5">
                AI
              </Badge>
            </div>
            <p className="text-[10px] font-mono text-stealth-muted truncate">{modelName}</p>
          </div>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setIncludeContext((v) => !v)}
            title="Attach live shoe counts, rules, and current hand to your questions"
            className={`rounded border px-2 py-0.5 text-[10px] font-mono transition ${
              includeContext
                ? 'border-emerald-600/60 bg-emerald-950/70 text-emerald-300'
                : 'border-stealth-border bg-stealth-bg text-stealth-muted'
            }`}
          >
            {includeContext
              ? `CTX ON${typeof tc === 'number' ? ` · TC ${tc >= 0 ? '+' : ''}${tc.toFixed(1)}` : ''}`
              : 'CTX OFF'}
          </button>
          {messages.length > 0 && (
            <Button
              variant="ghost"
              size="xs"
              onClick={handleClear}
              title="Clear conversation"
              aria-label="Clear conversation"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          )}
          <Button
            variant="ghost"
            size="xs"
            onClick={() => setOpen(false)}
            title="Close chat (Esc)"
            aria-label="Close chat"
          >
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {/* Missing API Key Banner */}
      {configured === false && (
        <div className="flex items-start gap-2 border-b border-amber-700/50 bg-amber-950/60 px-3.5 py-2 text-xs text-amber-200">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
          <span>
            <code className="font-mono text-amber-100">OPENROUTER_API_KEY</code> is not set. Add your
            key to the project <code className="font-mono">.env</code> file to enable responses.
          </span>
        </div>
      )}

      {/* Messages */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-3.5 py-3 space-y-3">
        {messages.length === 0 ? (
          <div className="space-y-3 pt-2">
            <div className="rounded-lg border border-stealth-border bg-stealth-bg/70 p-3 text-xs text-stealth-muted leading-relaxed">
              <div className="flex items-center gap-1.5 text-stealth-text font-medium mb-1">
                <Sparkles className="h-3.5 w-3.5 text-emerald-400" />
                Blackjack Advantage Play Assistant
              </div>
              Ask about count deviations, bet spreads, RoR, side-bet edges, or app calibration.
              {includeContext && (
                <span className="block mt-1 text-[11px] text-emerald-400/90 font-mono">
                  Live shoe telemetry is automatically attached.
                </span>
              )}
            </div>

            <div className="space-y-1.5">
              <div className="text-[10px] font-mono uppercase tracking-wider text-stealth-muted px-0.5">
                Quick Prompts
              </div>
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={streaming}
                  onClick={() => void sendMessage(prompt)}
                  className="w-full text-left rounded-md border border-stealth-border bg-stealth-elevated/60 px-2.5 py-2 text-xs text-stealth-text transition hover:border-emerald-600/50 hover:bg-stealth-elevated disabled:opacity-40"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div
              key={m.id}
              className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[88%] rounded-lg px-3 py-2 text-xs leading-relaxed whitespace-pre-wrap break-words ${
                  m.role === 'user'
                    ? 'bg-emerald-800/40 border border-emerald-600/40 text-emerald-50'
                    : 'bg-stealth-bg border border-stealth-border text-stealth-text'
                }`}
              >
                {m.content || (
                  <span className="inline-flex items-center gap-1.5 text-stealth-muted font-mono">
                    <Loader2 className="h-3 w-3 animate-spin" />
                    Thinking...
                  </span>
                )}
              </div>
            </div>
          ))
        )}

        {error && (
          <div
            role="alert"
            className="rounded-md border border-rose-700/60 bg-rose-950/70 px-3 py-2 text-xs text-rose-200 flex items-start gap-2"
          >
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
            <span className="flex-1">{error}</span>
          </div>
        )}
      </div>

      {/* Input */}
      <div className="border-t border-stealth-border bg-stealth-elevated/50 p-2.5">
        <div className="flex items-end gap-2">
          <textarea
            ref={inputRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask about strategy, counts, RoR, or setup..."
            disabled={streaming}
            className="flex-1 resize-none rounded-md border border-stealth-border bg-stealth-bg px-2.5 py-2 text-xs text-stealth-text placeholder:text-stealth-muted/60 focus:border-emerald-600/70 focus:outline-none max-h-24"
          />
          {streaming ? (
            <Button
              variant="danger"
              size="sm"
              onClick={stopStreaming}
              title="Stop generating"
              aria-label="Stop generating"
              className="h-8 px-2.5"
            >
              <Square className="h-3.5 w-3.5" />
            </Button>
          ) : (
            <Button
              variant="primary"
              size="sm"
              onClick={() => void sendMessage()}
              disabled={!input.trim()}
              title="Send message (Enter)"
              aria-label="Send message"
              className="h-8 px-2.5"
            >
              <Send className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      </div>
    </section>
  );
};
