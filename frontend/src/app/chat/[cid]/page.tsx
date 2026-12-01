import type { Metadata } from "next";
import { ChatApp } from "@/components/chat/chat-app";

export const metadata: Metadata = { title: "Chat" };

export default async function ChatPage({ params }: { params: Promise<{ cid: string }> }) {
  const { cid } = await params;
  return <ChatApp conversationId={cid} />;
}
