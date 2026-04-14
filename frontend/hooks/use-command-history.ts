import { useEffect, useMemo, useState } from "react";

import { inferCommandHistoryFromMessages, type CommandHistoryMessageLike } from "@/lib/command-history";
import {
  isLegacyWorkspaceId,
  listCommandEventsForSession,
  type CommandHistoryEvent,
} from "@/lib/workspaces";

export function useCommandHistory(
  workspaceId: string | undefined,
  sessionId: string,
  messages: CommandHistoryMessageLike[]
) {
  const [events, setEvents] = useState<CommandHistoryEvent[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let active = true;
    if (!workspaceId || !sessionId || isLegacyWorkspaceId(workspaceId)) {
      setEvents([]);
      return () => {
        active = false;
      };
    }

    setLoading(true);
    void listCommandEventsForSession(workspaceId, sessionId)
      .then((nextEvents) => {
        if (!active) return;
        setEvents(nextEvents);
      })
      .catch((error) => {
        if (!active) return;
        console.warn("Failed to load structured command history:", error);
        setEvents([]);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [sessionId, workspaceId]);

  const fallbackEvents = useMemo(() => inferCommandHistoryFromMessages(messages), [messages]);

  return {
    entries: events.length ? events : fallbackEvents,
    loading,
    source: events.length ? "structured" : fallbackEvents.length ? "derived" : "empty",
  } as const;
}
