"use client";
import type * as React from "react";
import { ChatPage } from "@/components/chat/chat-page";

/** The chat list stays on screen while moving between chats, so only the open chat changes. */
export default function TeamChatLayout({ children }: { children: React.ReactNode }) { return <><ChatPage />{children}</>; }
