"use client";

/**
 * The mark for whoever answers a side chat: a partner's own avatar, a partner
 * group's emoji, a connected agent's glyph, Dito's speech bubbles. Tabs and the
 * composer's responder menu both draw it, so a side chat looks like the one
 * it is with wherever it shows.
 */

import { Bot, MessagesSquare, UsersRound } from "lucide-react";
import { agentGlyph } from "@/components/agents/agent-icons";
import PartnerAvatar from "@/components/partners/PartnerAvatar";
import { assistantAvatarAsset } from "@/lib/gamification-assets";
import type { SideChatResponder } from "@/lib/side-chat";

export default function ResponderFace({
  responder,
  agents = [],
  size = 14,
}: {
  responder: SideChatResponder;
  /** Connected agents, to tell one agent's kind (and glyph) from another's. */
  agents?: { name: string; kind?: string }[];
  size?: number;
}) {
  if (responder.kind === "partner") {
    return (
      <PartnerAvatar
        name={responder.name}
        size={size + 2}
        className="shrink-0"
      />
    );
  }
  if (responder.kind === "partner_group") {
    return (
      <UsersRound size={size} strokeWidth={1.8} className="shrink-0" />
    );
  }
  if (responder.kind === "subagent") {
    const kind = agents.find((item) => item.name === responder.id)?.kind;
    // Held in an object: the glyph is a module constant, not a component made here.
    const glyph = { Icon: agentGlyph(kind) ?? Bot };
    return <glyph.Icon size={size} className="shrink-0" />;
  }
  const ditoSrc = assistantAvatarAsset("dito");
  if (ditoSrc) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={ditoSrc}
        alt=""
        aria-hidden="true"
        width={size + 2}
        height={size + 2}
        className="shrink-0 rounded-full object-cover"
        style={{ width: size + 2, height: size + 2 }}
      />
    );
  }
  return <MessagesSquare size={size} strokeWidth={1.8} className="shrink-0" />;
}
