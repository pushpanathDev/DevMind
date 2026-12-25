import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  deleteConversation, getConversation, listConversations, renameConversation,
} from "@/lib/api";
import type { ConversationOut, ConversationWithMessages } from "@/lib/types";

/** The conversations of one repo and the open one, which is also kept in the URL. */
export function useConversations(repoId: string) {
  const router = useRouter();
  const [conversations, setConversations] = useState<ConversationOut[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [loaded, setLoaded] = useState<ConversationWithMessages | null>(null);
  const [loading, setLoading] = useState(
    () => new URLSearchParams(window.location.search).has("conversation"),
  );
  /** The open conversation could not be loaded. */
  const [loadFailed, setLoadFailed] = useState(false);
  const [listStatus, setListStatus] = useState<"loading" | "ready" | "failed">("loading");
  // Counts the fresh chats, so "New conversation" also clears a chat started in this visit.
  const [freshChats, setFreshChats] = useState(0);
  // A conversation that arrives after the user opened another one is ignored.
  const loadRef = useRef(0);
  // The list and the open chat as they are now, for code that runs after a request.
  const listRef = useRef(conversations);
  listRef.current = conversations;
  const activeIdRef = useRef(activeId);
  activeIdRef.current = activeId;

  const refresh = useCallback(async () => {
    try {
      // Nothing comes back when the login has expired: the login page opens.
      setConversations((await listConversations(repoId)) ?? []);
      setListStatus("ready");
    } catch {
      setListStatus((old) => (old === "ready" ? old : "failed"));
    }
  }, [repoId]);

  const showInUrl = (conversationId: string) => {
    const params = new URLSearchParams(window.location.search);
    params.set("conversation", conversationId);
    router.replace(`${window.location.pathname}?${params.toString()}`, { scroll: false });
  };

  const clearUrl = () => router.replace(window.location.pathname, { scroll: false });

  const load = async (conversationId: string, onFailed: () => void) => {
    const loadId = ++loadRef.current;
    setActiveId(conversationId);
    setLoadFailed(false);
    setLoading(true);
    try {
      const conversation = await getConversation(repoId, conversationId);
      if (loadId === loadRef.current) setLoaded(conversation);
    } catch {
      if (loadId === loadRef.current) onFailed();
    } finally {
      if (loadId === loadRef.current) setLoading(false);
    }
  };

  /** Show a conversation without loading it: a new one, or none. */
  const showUnloaded = (conversationId: string | null) => {
    ++loadRef.current;
    setActiveId(conversationId);
    setLoaded(null);
    setLoadFailed(false);
    setLoading(false);
  };

  const open = (conversation: ConversationOut) => {
    if (conversation.id === activeIdRef.current && !loadFailed) return;
    showInUrl(conversation.id);
    void load(conversation.id, () => {
      setLoaded(null);
      setLoadFailed(true);
    });
  };

  const startNew = () => {
    showUnloaded(null);
    setFreshChats((count) => count + 1);
    clearUrl();
  };

  /** The chat created a conversation for its first question. */
  const addCreated = (conversation: ConversationOut) => {
    showUnloaded(conversation.id);
    setConversations((items) => [conversation, ...items.filter((item) => item.id !== conversation.id)]);
    showInUrl(conversation.id);
  };

  const rename = async (id: string, title: string) => {
    const updated = await renameConversation(repoId, id, title);
    if (!updated) return;      // the login has expired
    setConversations((items) => items.map((item) =>
      item.id === id ? { ...item, title: updated.title } : item,
    ));
  };

  const remove = async (id: string) => {
    await deleteConversation(repoId, id);
    const list = listRef.current;
    setConversations((items) => items.filter((item) => item.id !== id));
    if (id !== activeIdRef.current) return;

    // Open the neighbour of the deleted conversation.
    const index = list.findIndex((item) => item.id === id);
    const remaining = list.filter((item) => item.id !== id);
    const next = remaining[Math.min(index, remaining.length - 1)];
    if (next) open(next);
    else startNew();
  };

  // A chat keeps its key when the first question creates its conversation.
  const chatKey = loaded?.id ?? `new-${freshChats}`;

  useEffect(() => {
    void refresh();
    const initialId = new URLSearchParams(window.location.search).get("conversation");
    if (!initialId) return;
    void load(initialId, () => {
      setActiveId(null);
      setLoaded(null);
      clearUrl();
    });
  }, [repoId]);

  return {
    conversations, activeId, loaded, loading, loadFailed, listStatus, chatKey,
    refresh, open, startNew, addCreated, rename, remove,
  };
}
