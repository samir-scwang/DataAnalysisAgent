"use client";

import { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  FileCode2,
  Package,
  Terminal,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { CommandHistoryEvent } from "@/lib/workspaces";

interface CommandHistoryTimelineProps {
  entries: CommandHistoryEvent[];
  loading?: boolean;
  source?: "structured" | "derived" | "empty";
  uiLanguage: "en" | "zh";
  onApprovalAction?: (event: CommandHistoryEvent, action: "approve" | "reject") => void;
}

function formatWhen(value?: string | null) {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function statusVariant(entry: CommandHistoryEvent) {
  if (entry.status === "failed") return "destructive" as const;
  if (entry.status === "prepared") return "secondary" as const;
  return "outline" as const;
}

function entryIcon(entry: CommandHistoryEvent) {
  if (entry.command_kind === "approval") return SparklesIcon;
  if (entry.command_kind === "pip") return Package;
  if (entry.generated_file_relpath || entry.event_type === "script_generated") return FileCode2;
  return Terminal;
}

function SparklesIcon(props: { className?: string }) {
  // Lazy import avoidance: just render Terminal-ish fallback via lucide if needed.
  // We keep this as a tiny component to avoid changing existing import lists broadly.
  return <Terminal {...props} />;
}

function tryParseMetadata(entry: CommandHistoryEvent): Record<string, unknown> | null {
  if (!entry.metadata_json) return null;
  try {
    const parsed = JSON.parse(entry.metadata_json);
    return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

export function CommandHistoryTimeline({
  entries,
  loading = false,
  source = "empty",
  uiLanguage,
  onApprovalAction,
}: CommandHistoryTimelineProps) {
  const [expanded, setExpanded] = useState(true);
  const copy = useMemo(
    () => ({
      title: uiLanguage === "zh" ? "命令历史" : "Command history",
      hint:
        uiLanguage === "zh"
          ? "当前会话中的命令、脚本生成和环境动作会显示在这里。"
          : "Commands, script generation, and environment actions for this session appear here.",
      empty:
        uiLanguage === "zh"
          ? "当前还没有结构化命令事件；后续 workspace-aware 执行会显示在这里。"
          : "No structured command events yet. Workspace-aware execution will surface here.",
      loading: uiLanguage === "zh" ? "加载命令历史中..." : "Loading command history...",
      sourceStructured: uiLanguage === "zh" ? "结构化事件" : "Structured events",
      sourceDerived: uiLanguage === "zh" ? "从现有消息推断" : "Derived from current messages",
      stdout: uiLanguage === "zh" ? "输出摘录" : "Stdout excerpt",
      stderr: uiLanguage === "zh" ? "错误摘录" : "Stderr excerpt",
      generated: uiLanguage === "zh" ? "生成脚本" : "Generated script",
      approval: uiLanguage === "zh" ? "需要审批" : "Approval required",
      approve: uiLanguage === "zh" ? "批准" : "Approve",
      reject: uiLanguage === "zh" ? "拒绝" : "Reject",
    }),
    [uiLanguage]
  );

  return (
    <Card className="rounded-2xl border-gray-200/80 bg-white/90 p-3 dark:border-gray-800/80 dark:bg-gray-950/60">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-sm font-medium text-gray-900 dark:text-gray-100">
            <Terminal className="h-4 w-4" />
            <span>{copy.title}</span>
            {source === "structured" ? <Badge variant="outline">{copy.sourceStructured}</Badge> : null}
            {source === "derived" ? <Badge variant="secondary">{copy.sourceDerived}</Badge> : null}
          </div>
          <div className="mt-1 text-xs text-gray-500 dark:text-gray-400">{copy.hint}</div>
        </div>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="h-8 w-8 rounded-full p-0"
          onClick={() => setExpanded((prev) => !prev)}
          aria-label={copy.title}
        >
          {expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        </Button>
      </div>

      {expanded ? (
        <div className="mt-3 space-y-2">
          {loading ? (
            <div className="rounded-xl border border-dashed border-gray-200 px-3 py-3 text-xs text-gray-500 dark:border-gray-800 dark:text-gray-400">
              {copy.loading}
            </div>
          ) : entries.length ? (
            entries.map((entry) => {
              const Icon = entryIcon(entry);
              const meta = tryParseMetadata(entry);
              const approvalPrompt =
                entry.command_kind === "approval" && meta && typeof meta.prompt === "string"
                  ? (meta.prompt as string)
                  : null;
              return (
                <div
                  key={entry.event_id}
                  className="rounded-2xl border border-gray-200/80 bg-gray-50/80 px-3 py-3 dark:border-gray-800/80 dark:bg-gray-900/60"
                >
                  <div className="flex flex-wrap items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
                    <Icon className="h-3.5 w-3.5" />
                    <span className="font-medium text-gray-800 dark:text-gray-200">{entry.command_kind}</span>
                    <Badge variant={statusVariant(entry)}>{entry.status}</Badge>
                    {entry.exit_code !== null && entry.exit_code !== undefined ? (
                      <span>exit {entry.exit_code}</span>
                    ) : null}
                    {formatWhen(entry.finished_at || entry.started_at) ? (
                      <span>{formatWhen(entry.finished_at || entry.started_at)}</span>
                    ) : null}
                  </div>
                  <pre className="mt-2 overflow-x-auto whitespace-pre-wrap rounded-xl bg-black px-3 py-2 text-[11px] text-white dark:bg-black/80">
                    {entry.command_text || "(no command text)"}
                  </pre>
                  {entry.command_kind === "approval" && approvalPrompt ? (
                    <div className="mt-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                      <div className="mb-1 font-medium">{copy.approval}</div>
                      <div className="whitespace-pre-wrap break-words">{approvalPrompt}</div>
                      {onApprovalAction ? (
                        <div className="mt-2 flex flex-wrap gap-2">
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            onClick={() => onApprovalAction(entry, "approve")}
                          >
                            {copy.approve}
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => onApprovalAction(entry, "reject")}
                          >
                            {copy.reject}
                          </Button>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                  {entry.generated_file_relpath ? (
                    <div className="mt-2 text-xs text-emerald-700 dark:text-emerald-300">
                      {copy.generated}: {entry.generated_file_relpath}
                    </div>
                  ) : null}
                  {entry.stdout_excerpt ? (
                    <div className="mt-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700 dark:border-emerald-900/60 dark:bg-emerald-950/30 dark:text-emerald-200">
                      <div className="mb-1 font-medium">{copy.stdout}</div>
                      <div className="whitespace-pre-wrap break-words">{entry.stdout_excerpt}</div>
                    </div>
                  ) : null}
                  {entry.stderr_excerpt ? (
                    <div className="mt-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900/60 dark:bg-rose-950/30 dark:text-rose-200">
                      <div className="mb-1 font-medium">{copy.stderr}</div>
                      <div className="whitespace-pre-wrap break-words">{entry.stderr_excerpt}</div>
                    </div>
                  ) : null}
                </div>
              );
            })
          ) : (
            <div className="rounded-xl border border-dashed border-gray-200 px-3 py-3 text-xs text-gray-500 dark:border-gray-800 dark:text-gray-400">
              {copy.empty}
            </div>
          )}
        </div>
      ) : null}
    </Card>
  );
}
