"use client";

import { browserStorage } from "@/shared/storage";

export type SpatialCardKind = "pdf_excerpt" | "video_slide" | "specimen" | "concept";

export interface SpatialBoardCard {
  id: string;
  kind: SpatialCardKind;
  title: string;
  body: string;
  sourceRef?: string;
  x: number;
  y: number;
}

export interface SpatialBoardEdge {
  id: string;
  from: string;
  to: string;
  label?: string;
}

export interface SpatialBoardSnapshot {
  cards: SpatialBoardCard[];
  edges: SpatialBoardEdge[];
  updatedAt: number;
}

const STORAGE_PREFIX = "dt.spatial_board.v1.";

export function createDefaultSpatialBoard(): SpatialBoardSnapshot {
  return {
    cards: [
      {
        id: "card-pdf-1",
        kind: "pdf_excerpt",
        title: "教材摘录 · 缩放点积注意力",
        body: "除以 √d_k 保持点积方差为 1，避免 Softmax 进入梯度消失饱和区。",
        sourceRef: "Transformer 讲义 · p.1",
        x: 24,
        y: 30,
      },
      {
        id: "card-slide-1",
        kind: "video_slide",
        title: "视频板书 · 梯度方差推导",
        body: "若 q, k 分量独立零均值单位方差，则 Var(q·k) = d_k。",
        sourceRef: "01:42 板书定格",
        x: 296,
        y: 30,
      },
      {
        id: "card-specimen-1",
        kind: "specimen",
        title: "思想标本 · 因果边界核查",
        body: "普通可对角化仅保证线性无关，实对称矩阵才保证特征向量正交。",
        sourceRef: "FSRS 鲜活度 96%",
        x: 158,
        y: 222,
      },
    ],
    edges: [
      { id: "edge-1", from: "card-pdf-1", to: "card-slide-1", label: "方差推导印证" },
      { id: "edge-2", from: "card-slide-1", to: "card-specimen-1", label: "迁移至边界检查" },
    ],
    updatedAt: Date.now(),
  };
}

export function loadSpatialBoard(workspaceId = "default"): SpatialBoardSnapshot {
  try {
    const raw = browserStorage.readRaw("local", `${STORAGE_PREFIX}${workspaceId}`);
    if (!raw) return createDefaultSpatialBoard();
    const parsed = JSON.parse(raw) as Partial<SpatialBoardSnapshot>;
    if (!Array.isArray(parsed.cards) || parsed.cards.length === 0) {
      return createDefaultSpatialBoard();
    }
    return {
      cards: parsed.cards,
      edges: Array.isArray(parsed.edges) ? parsed.edges : [],
      updatedAt: Number(parsed.updatedAt) || Date.now(),
    };
  } catch {
    return createDefaultSpatialBoard();
  }
}

export function saveSpatialBoard(
  snapshot: SpatialBoardSnapshot,
  workspaceId = "default",
): void {
  try {
    browserStorage.writeRaw(
      "local",
      `${STORAGE_PREFIX}${workspaceId}`,
      JSON.stringify({ ...snapshot, updatedAt: Date.now() }),
    );
  } catch {
    // Ignore storage quota errors.
  }
}

export function addSpatialCard(
  board: SpatialBoardSnapshot,
  input: Omit<SpatialBoardCard, "id" | "x" | "y"> & { x?: number; y?: number },
): SpatialBoardSnapshot {
  const idx = board.cards.length;
  const card: SpatialBoardCard = {
    id: `card-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    kind: input.kind,
    title: input.title.trim() || "未命名研习卡片",
    body: input.body.trim(),
    sourceRef: input.sourceRef?.trim() || undefined,
    x: input.x ?? 72 + (idx % 3) * 290,
    y: input.y ?? 64 + Math.floor(idx / 3) * 180,
  };
  return {
    ...board,
    cards: [...board.cards, card],
    updatedAt: Date.now(),
  };
}

export function connectSpatialCards(
  board: SpatialBoardSnapshot,
  from: string,
  to: string,
  label = "",
): SpatialBoardSnapshot {
  if (!from || !to || from === to) return board;
  if (board.edges.some((e) => e.from === from && e.to === to)) return board;
  return {
    ...board,
    edges: [
      ...board.edges,
      { id: `edge-${Date.now()}-${Math.random().toString(36).slice(2, 5)}`, from, to, label },
    ],
    updatedAt: Date.now(),
  };
}

export function autoLayoutSpatialBoard(board: SpatialBoardSnapshot): SpatialBoardSnapshot {
  return {
    ...board,
    cards: board.cards.map((card, idx) => ({
      ...card,
      x: 56 + (idx % 3) * 296,
      y: 52 + Math.floor(idx / 3) * 176,
    })),
    updatedAt: Date.now(),
  };
}

export function exportSpatialBoardMarkdown(board: SpatialBoardSnapshot): string {
  const byId = new Map(board.cards.map((c) => [c.id, c]));
  const lines: string[] = ["# 澄灯空间研习白板导图", ""];
  lines.push("## 知识卡片");
  for (const card of board.cards) {
    const src = card.sourceRef ? `（来源：${card.sourceRef}）` : "";
    lines.push(`- **${card.title}**${src}：${card.body}`);
  }
  if (board.edges.length > 0) {
    lines.push("", "## 推理连线");
    for (const edge of board.edges) {
      const a = byId.get(edge.from)?.title ?? edge.from;
      const b = byId.get(edge.to)?.title ?? edge.to;
      const tag = edge.label ? ` --[${edge.label}]--> ` : " --> ";
      lines.push(`- ${a}${tag}${b}`);
    }
  }
  return lines.join("\n");
}
