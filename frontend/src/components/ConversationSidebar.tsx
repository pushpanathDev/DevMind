"use client";

import { useRef, useState } from "react";
import {
  MessageSquare,
  Plus,
  Trash2,
  ChevronLeft,
  ChevronRight,
  X,
  Clock,
  Pencil,
} from "lucide-react";
import { deleteConversation, renameConversation } from "@/lib/api";
import type { ConversationOut } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

interface Props {
  conversations: ConversationOut[];
  activeId: string | null;
  onSelect: (conv: ConversationOut) => void;
  onNew: () => void;
  onDeleted: (id: string) => void;
  onRenamed: (id: string, title: string) => void;
  mobileOpen?: boolean;
  onMobileClose?: () => void;
}

export function ConversationSidebar({
  conversations,
  activeId,
  onSelect,
  onNew,
  onDeleted,
  onRenamed,
  mobileOpen = false,
  onMobileClose,
}: Props) {
  const [collapsed, setCollapsed] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [savingRenameId, setSavingRenameId] = useState<string | null>(null);
  const renameInFlightRef = useRef<string | null>(null);
  const cancelledRenameRef = useRef<string | null>(null);

  const handleSelect = (conv: ConversationOut) => {
    onSelect(conv);
    onMobileClose?.();
  };

  const handleDelete = async (
    e: React.MouseEvent,
    id: string,
    repoId: string,
  ) => {
    e.stopPropagation();
    setDeletingId(id);
    try {
      await deleteConversation(repoId, id);
      onDeleted(id);
    } finally {
      setDeletingId(null);
    }
  };

  const startRename = (e: React.MouseEvent, conv: ConversationOut) => {
    e.stopPropagation();
    cancelledRenameRef.current = null;
    setEditingId(conv.id);
    setEditTitle(conv.title);
  };

  const commitRename = async (conv: ConversationOut) => {
    if (renameInFlightRef.current === conv.id) return;
    const title = editTitle.trim();
    if (!title || title === conv.title) {
      setEditingId(null);
      setEditTitle(conv.title);
      return;
    }

    renameInFlightRef.current = conv.id;
    setSavingRenameId(conv.id);
    try {
      const updated = await renameConversation(conv.repo_id, conv.id, title);
      onRenamed(conv.id, updated.title);
      setEditingId(null);
      setEditTitle(updated.title);
    } catch {
      // The list still has the original title until the request succeeds.
      setEditTitle(conv.title);
      setEditingId(null);
    } finally {
      renameInFlightRef.current = null;
      setSavingRenameId(null);
    }
  };

  const MobileWrapper = ({ children }: { children: React.ReactNode }) => (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm lg:hidden"
          onClick={onMobileClose}
        />
      )}
      <div
        className={`fixed inset-y-0 left-0 z-50 transform transition-transform duration-200 ease-out lg:hidden ${mobileOpen ? "translate-x-0" : "-translate-x-full"}`}
      >
        {children}
      </div>
      <div className="hidden lg:flex">{children}</div>
    </>
  );

  /* ── Collapsed icon rail ─────────────────────── */
  if (collapsed) {
    return (
      <MobileWrapper>
        <div className="flex-shrink-0 w-11 border-r border-dm-border bg-dm-base flex flex-col items-center pt-3 pb-2 gap-1">
          <button
            onClick={() => setCollapsed(false)}
            className="h-7 w-7 rounded-md flex items-center justify-center text-dm-text-3 hover:text-dm-text-1 hover:bg-dm-elevated transition-colors mb-1"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
          <div className="w-5 h-px bg-dm-border" />
          <div className="flex-1 flex flex-col items-center gap-1 overflow-hidden pt-1">
            {conversations.slice(0, 10).map((c) => (
              <button
                key={c.id}
                onClick={() => onSelect(c)}
                title={c.title}
                className={`h-7 w-7 rounded-md flex items-center justify-center transition-colors ${
                  activeId === c.id
                    ? "bg-dm-accent/10 text-dm-accent"
                    : "text-dm-text-3/50 hover:bg-dm-elevated hover:text-dm-text-2"
                }`}
              >
                <MessageSquare className="h-3 w-3" />
              </button>
            ))}
          </div>
          <button
            onClick={onNew}
            className="h-7 w-7 rounded-md flex items-center justify-center text-dm-text-3 hover:text-dm-accent hover:bg-dm-accent/10 transition-colors"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>
      </MobileWrapper>
    );
  }

  /* ── Expanded sidebar ────────────────────────── */
  return (
    <MobileWrapper>
      <div className="flex-shrink-0 w-56 border-r border-dm-border bg-dm-base flex flex-col h-full">
        {/* Header */}
        <div className="px-3 py-2.5 border-b border-dm-border flex items-center justify-between">
          <span className="text-[10px] font-bold uppercase tracking-widest text-dm-text-3/70">
            Chats
          </span>
          <div className="flex items-center gap-0.5">
            <button
              onClick={onNew}
              title="New conversation"
              className="h-6 w-6 rounded-md flex items-center justify-center text-dm-text-3 hover:text-dm-accent hover:bg-dm-accent/10 transition-colors"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => {
                setCollapsed(true);
                onMobileClose?.();
              }}
              className="h-6 w-6 rounded-md flex items-center justify-center text-dm-text-3 hover:text-dm-text-1 hover:bg-dm-elevated transition-colors hidden lg:flex"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={onMobileClose}
              className="h-6 w-6 rounded-md flex items-center justify-center text-dm-text-3 hover:text-dm-text-1 hover:bg-dm-elevated transition-colors lg:hidden"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* List */}
        <div className="flex-1 overflow-y-auto">
          {conversations.length === 0 ? (
            <div className="px-4 py-12 text-center">
              <MessageSquare className="h-6 w-6 text-dm-text-3/20 mx-auto mb-3" />
              <p className="text-[11px] font-medium text-dm-text-3">
                No conversations
              </p>
              <p className="text-[10px] text-dm-text-3/40 mt-0.5">
                Ask a question to begin
              </p>
            </div>
          ) : (
            <div className="py-1">
              {conversations.map((conv) => {
                const isActive = conv.id === activeId;
                return (
                  <div
                    key={conv.id}
                    onClick={() => handleSelect(conv)}
                    className={`group w-full text-left px-3 py-2.5 flex items-start gap-2.5 border-l-2 transition-all cursor-pointer ${
                      isActive
                        ? "border-dm-accent bg-dm-accent/5"
                        : "border-transparent hover:bg-dm-elevated/40 hover:border-dm-border"
                    }`}
                  >
                    {/* Icon */}
                    <div
                      className={`mt-0.5 flex-shrink-0 ${
                        isActive
                          ? "text-dm-accent"
                          : "text-dm-text-3/40 group-hover:text-dm-text-3"
                      }`}
                    >
                      <MessageSquare className="h-3 w-3" />
                    </div>

                    {/* Content */}
                    <div className="flex-1 min-w-0">
                      {editingId === conv.id ? (
                        <input
                          autoFocus
                          value={editTitle}
                          disabled={savingRenameId === conv.id}
                          aria-label="Rename conversation"
                          className="w-full rounded border border-dm-accent/50 bg-dm-base px-1.5 py-0.5 text-[11px] font-medium text-dm-text-1 outline-none focus:ring-1 focus:ring-dm-accent/30"
                          onClick={(e) => e.stopPropagation()}
                          onChange={(e) => setEditTitle(e.target.value)}
                          onBlur={() => {
                            if (cancelledRenameRef.current === conv.id) {
                              cancelledRenameRef.current = null;
                              return;
                            }
                            void commitRename(conv);
                          }}
                          onKeyDown={(e) => {
                            e.stopPropagation();
                            if (e.key === "Enter") {
                              e.preventDefault();
                              void commitRename(conv);
                            } else if (e.key === "Escape") {
                              e.preventDefault();
                              cancelledRenameRef.current = conv.id;
                              setEditTitle(conv.title);
                              setEditingId(null);
                            }
                          }}
                        />
                      ) : (
                        <p
                          className={`text-[11px] font-medium truncate leading-snug ${
                            isActive ? "text-dm-text-1" : "text-dm-text-2"
                          }`}
                        >
                          {conv.title}
                        </p>
                      )}

                      <div className="flex items-center gap-1.5 mt-0.5">
                        <Clock className="h-2.5 w-2.5 text-dm-text-3/30 flex-shrink-0" />
                        <p className="text-[9px] text-dm-text-3/40 truncate">
                          {timeAgo(conv.updated_at)}
                          {conv.message_count > 0
                            ? ` · ${conv.message_count} msgs`
                            : ""}
                        </p>
                      </div>
                    </div>

                    {/* Rename and delete actions */}
                    {editingId !== conv.id && (
                      <div className="flex flex-shrink-0 items-center gap-0.5">
                        <button
                          onClick={(e) => startRename(e, conv)}
                          className="h-5 w-5 rounded flex items-center justify-center text-gray-400 hover:text-dm-accent hover:bg-dm-accent/10 transition-colors opacity-100"
                          title="Rename conversation"
                          aria-label={`Rename ${conv.title}`}
                        >
                          <Pencil className="h-3 w-3" />
                        </button>

                        {isActive && deletingId !== conv.id && (
                          <button
                            onClick={(e) =>
                              handleDelete(e, conv.id, conv.repo_id)
                            }
                            className="h-5 w-5 rounded flex items-center justify-center text-gray-400 hover:text-red-400 hover:bg-red-500/10 transition-colors opacity-100"
                            title="Delete conversation"
                            aria-label={`Delete ${conv.title}`}
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Footer hint */}
        <div className="px-3 py-2 border-t border-dm-border">
          <p className="text-[9px] text-dm-text-3/30 font-mono text-center">
            Ctrl+K to search repos
          </p>
        </div>
      </div>
    </MobileWrapper>
  );
}
