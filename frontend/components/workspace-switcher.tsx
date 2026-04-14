"use client";

import { FolderKanban, Plus, RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { WorkspaceSummary } from "@/lib/workspaces";

interface WorkspaceSwitcherProps {
  workspaces: WorkspaceSummary[];
  selectedWorkspaceId: string;
  loading?: boolean;
  canCreate?: boolean;
  mode?: "legacy" | "scoped";
  onSelect: (workspaceId: string) => void;
  onCreate?: () => void;
  onRefresh?: () => void;
  labels: {
    title: string;
    hint: string;
    create: string;
    refresh: string;
    legacyBadge: string;
    empty: string;
  };
}

export function WorkspaceSwitcher({
  workspaces,
  selectedWorkspaceId,
  loading = false,
  canCreate = false,
  mode = "legacy",
  onSelect,
  onCreate,
  onRefresh,
  labels,
}: WorkspaceSwitcherProps) {
  return (
    <Card className="rounded-2xl border-gray-200/80 dark:border-gray-800/80 p-3 space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-sm font-medium text-gray-900 dark:text-gray-100">
            <FolderKanban className="h-4 w-4" />
            <span>{labels.title}</span>
            {mode === "legacy" ? (
              <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                {labels.legacyBadge}
              </span>
            ) : null}
          </div>
          <div className="mt-1 text-xs text-gray-500 dark:text-gray-400">{labels.hint}</div>
        </div>
        <div className="flex items-center gap-1">
          {onRefresh ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-8 w-8 rounded-full p-0"
              onClick={onRefresh}
              disabled={loading}
              title={labels.refresh}
              aria-label={labels.refresh}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            </Button>
          ) : null}
          {canCreate && onCreate ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded-xl"
              onClick={onCreate}
              disabled={loading}
            >
              <Plus className="mr-1 h-4 w-4" />
              {labels.create}
            </Button>
          ) : null}
        </div>
      </div>

      {workspaces.length ? (
        <Select value={selectedWorkspaceId} onValueChange={onSelect}>
          <SelectTrigger className="w-full rounded-xl">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {workspaces.map((workspace) => (
              <SelectItem key={workspace.workspace_id} value={workspace.workspace_id}>
                {workspace.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <div className="rounded-xl border border-dashed border-gray-200 px-3 py-4 text-xs text-gray-500 dark:border-gray-800 dark:text-gray-400">
          {labels.empty}
        </div>
      )}
    </Card>
  );
}
