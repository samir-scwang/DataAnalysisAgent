import { useCallback, useEffect, useMemo, useState } from "react";

import {
  createLegacyWorkspace,
  createWorkspace,
  type WorkspaceSummary,
  LEGACY_WORKSPACE_ID,
  listWorkspaces,
} from "@/lib/workspaces";

const SELECTED_WORKSPACE_STORAGE_KEY = "deepanalyze.selectedWorkspace";

function buildStorageKey(userId?: string | null) {
  return `${SELECTED_WORKSPACE_STORAGE_KEY}.${userId || "anonymous"}`;
}

export function useWorkspaces(userId?: string | null) {
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string>(LEGACY_WORKSPACE_ID);
  const [loading, setLoading] = useState(false);
  const [mode, setMode] = useState<"legacy" | "scoped">("legacy");

  const persistSelection = useCallback(
    (workspaceId: string) => {
      if (typeof window === "undefined") return;
      window.localStorage.setItem(buildStorageKey(userId), workspaceId);
    },
    [userId]
  );

  const selectWorkspace = useCallback(
    (workspaceId: string) => {
      setSelectedWorkspaceId(workspaceId);
      persistSelection(workspaceId);
    },
    [persistSelection]
  );

  const refreshWorkspaces = useCallback(async () => {
    if (!userId) {
      setMode("legacy");
      setWorkspaces([createLegacyWorkspace()]);
      setSelectedWorkspaceId(LEGACY_WORKSPACE_ID);
      return [createLegacyWorkspace()];
    }

    setLoading(true);
    try {
      const result = await listWorkspaces();
      const nextWorkspaces = result.workspaces.length
        ? result.workspaces
        : [createLegacyWorkspace()];
      setMode(result.mode);
      setWorkspaces(nextWorkspaces);

      const storageKey = buildStorageKey(userId);
      const saved = typeof window !== "undefined" ? window.localStorage.getItem(storageKey) : "";
      const preferred =
        saved && nextWorkspaces.some((workspace) => workspace.workspace_id === saved)
          ? saved
          : nextWorkspaces[0]?.workspace_id || LEGACY_WORKSPACE_ID;
      setSelectedWorkspaceId(preferred);
      if (typeof window !== "undefined") {
        window.localStorage.setItem(storageKey, preferred);
      }
      return nextWorkspaces;
    } finally {
      setLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    void refreshWorkspaces();
  }, [refreshWorkspaces]);

  const handleCreateWorkspace = useCallback(
    async (name: string) => {
      if (!userId) {
        throw new Error("Authentication required");
      }
      const created = await createWorkspace(name);
      setMode("scoped");
      setWorkspaces((prev) => {
        const next = [created, ...prev.filter((item) => item.workspace_id !== created.workspace_id)];
        return next;
      });
      selectWorkspace(created.workspace_id);
      return created;
    },
    [selectWorkspace, userId]
  );

  const selectedWorkspace = useMemo(
    () =>
      workspaces.find((workspace) => workspace.workspace_id === selectedWorkspaceId) ||
      workspaces[0] ||
      createLegacyWorkspace(),
    [selectedWorkspaceId, workspaces]
  );

  return {
    workspaces,
    selectedWorkspace,
    selectedWorkspaceId,
    selectWorkspace,
    createWorkspace: handleCreateWorkspace,
    refreshWorkspaces,
    loading,
    mode,
    canCreateWorkspaces: Boolean(userId),
  };
}
