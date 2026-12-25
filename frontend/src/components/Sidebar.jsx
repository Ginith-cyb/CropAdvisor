import React, { useState } from "react";
import { PlusIcon, SproutIcon } from "./Icons.jsx";

export default function Sidebar({
  isOpen,
  onClose,
  user,
  isOnline,
  appMode,
  onChangeMode,
  chats,
  activeChatId,
  hasMoreChats,
  onLoadMoreChats,
  onSelectChat,
  onNewChat,
  onRenameChat,
  onDeleteChat,
  onSyncKnowledge,
  syncStatus,
  onLogout,
  onLogoutAll,
  onOpenLogin
}) {
  const [editingId, setEditingId] = useState(null);
  const [draftTitle, setDraftTitle] = useState("");

  const startRename = (chat) => {
    setEditingId(chat.conversation_id);
    setDraftTitle(chat.title || "");
  };

  const commitRename = async (conversationId) => {
    const trimmed = draftTitle.trim();
    setEditingId(null);
    if (!trimmed) return;
    await onRenameChat(conversationId, trimmed);
  };

  return (
    <aside className={`sidebar ${isOpen ? "open" : ""}`} aria-label="Navigation">
      <div className="sidebar-header">
        <div className="sidebar-brand-row">
          <div className="sidebar-brand">
            <SproutIcon size={22} />
            <span>CropAdvisor</span>
          </div>
          <button
            type="button"
            className="icon-btn mobile-menu-btn"
            onClick={onClose}
            aria-label="Close sidebar"
          >
            ✕
          </button>
        </div>

        <div className="mode-switch" role="tablist" aria-label="Advisor mode">
          <button
            type="button"
            role="tab"
            aria-selected={appMode === "online"}
            className={appMode === "online" ? "active" : ""}
            onClick={() => {
              onChangeMode("online");
              onClose();
            }}
          >
            Online Chat
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={appMode === "offline"}
            className={appMode === "offline" ? "active" : ""}
            onClick={() => {
              onChangeMode("offline");
              onClose();
            }}
          >
            Offline (18)
          </button>
        </div>

        {appMode === "online" && user && (
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              onNewChat();
              onClose();
            }}
            disabled={!isOnline}
          >
            <PlusIcon size={17} />
            New Chat
          </button>
        )}
      </div>

      <div className="sidebar-list">
        {appMode === "online" && user ? (
          <>
            {chats.length === 0 ? (
              <p className="small-note" style={{ padding: "0.5rem" }}>
                No conversations yet. Start a New Chat to ask a question.
              </p>
            ) : (
              chats.map((chat) => {
                const isActive = chat.conversation_id === activeChatId;
                const isEditing = editingId === chat.conversation_id;
                return (
                  <div
                    key={chat.conversation_id}
                    className={`chat-item ${isActive ? "active" : ""}`}
                  >
                    {isEditing ? (
                      <form
                        style={{ display: "flex", flex: 1, gap: "0.25rem" }}
                        onSubmit={(e) => {
                          e.preventDefault();
                          commitRename(chat.conversation_id);
                        }}
                      >
                        <input
                          type="text"
                          value={draftTitle}
                          maxLength={100}
                          autoFocus
                          onChange={(e) => setDraftTitle(e.target.value)}
                          onBlur={() => commitRename(chat.conversation_id)}
                          aria-label="Rename conversation"
                          style={{ width: "100%", padding: "0.2rem 0.4rem" }}
                        />
                      </form>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="chat-item-title"
                          onClick={() => {
                            onSelectChat(chat.conversation_id);
                            onClose();
                          }}
                          title={chat.title}
                        >
                          {chat.title || "New Chat"}
                        </button>
                        <div className="chat-item-actions">
                          <button
                            type="button"
                            className="icon-btn"
                            title="Rename chat"
                            aria-label={`Rename ${chat.title}`}
                            onClick={() => startRename(chat)}
                          >
                            ✎
                          </button>
                          <button
                            type="button"
                            className="icon-btn"
                            title="Delete chat"
                            aria-label={`Delete ${chat.title}`}
                            onClick={() => onDeleteChat(chat.conversation_id)}
                          >
                            🗑
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                );
              })
            )}

            {hasMoreChats && (
              <button
                type="button"
                className="btn-outline btn-sm"
                onClick={onLoadMoreChats}
              >
                Load more chats
              </button>
            )}
          </>
        ) : (
          <div style={{ padding: "0.5rem" }}>
            <p className="small-note">
              Offline Guidance works without internet using 18 source-checked
              crop records (agricultural expert review pending) in English,
              Tamil, and Kannada.
            </p>
          </div>
        )}
      </div>

      <div className="sidebar-footer">
        {user ? (
          <>
            <div className="user-chip">
              <strong>{user.name || "Farmer"}</strong>
              <span>{user.email}</span>
            </div>
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={onSyncKnowledge}
              disabled={!isOnline}
            >
              {syncStatus === "syncing"
                ? "Syncing knowledge..."
                : "Sync Offline Knowledge"}
            </button>
            {syncStatus && syncStatus !== "syncing" && (
              <span className="small-note">{syncStatus}</span>
            )}
            <div style={{ display: "flex", gap: "0.4rem" }}>
              <button
                type="button"
                className="btn-outline btn-sm"
                style={{ flex: 1 }}
                onClick={onLogout}
              >
                Sign out
              </button>
              <button
                type="button"
                className="btn-outline btn-sm"
                title="Sign out from all devices"
                onClick={onLogoutAll}
              >
                All devices
              </button>
            </div>
          </>
        ) : (
          <button type="button" className="btn-primary" onClick={onOpenLogin}>
            Sign in with Google
          </button>
        )}
      </div>
    </aside>
  );
}
