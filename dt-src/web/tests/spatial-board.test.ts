import assert from "node:assert/strict";
import test from "node:test";
import {
  addSpatialCard,
  autoLayoutSpatialBoard,
  connectSpatialCards,
  createDefaultSpatialBoard,
  exportSpatialBoardMarkdown,
} from "@/lib/spatial-board-store";

test("Spatial study board supports card creation, deduped connectors, auto-layout, and Markdown export", () => {
  let board = createDefaultSpatialBoard();
  const initialCount = board.cards.length;
  board = addSpatialCard(board, {
    kind: "concept",
    title: "贝叶斯后验直觉",
    body: "先验乘似然再归一化。",
    sourceRef: "笔记",
  });
  assert.equal(board.cards.length, initialCount + 1);

  const firstId = board.cards[0].id;
  const lastId = board.cards[board.cards.length - 1].id;
  board = connectSpatialCards(board, firstId, lastId, "印证");
  const edgeCountAfter = board.edges.length;
  // Duplicate connection is ignored
  board = connectSpatialCards(board, firstId, lastId, "印证");
  assert.equal(board.edges.length, edgeCountAfter);

  const arranged = autoLayoutSpatialBoard(board);
  assert.equal(arranged.cards[0].x, 56);
  assert.equal(arranged.cards[0].y, 52);

  const md = exportSpatialBoardMarkdown(arranged);
  assert.ok(md.includes("贝叶斯后验直觉"));
  assert.ok(md.includes("--[印证]-->"));
});
