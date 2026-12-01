import type { Metadata } from "next";
import { ChatApp } from "@/components/chat/chat-app";

export const metadata: Metadata = { title: "Chat" };

export default function NewChatPage() {
  return <ChatApp />;
}
