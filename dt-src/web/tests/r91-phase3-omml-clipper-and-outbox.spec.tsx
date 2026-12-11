import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  enqueueOfflinePhoto,
  listOfflinePhotos,
  pruneAckedOutbox,
  removeOfflinePhoto,
} from "../lib/pocket-offline-queue";

describe("R91 Phase 3: Ack-Filtered Outbox & Offline Photo Queue", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("RT-28: prunes ONLY server-confirmed acked_ids and preserves concurrent mid-flight captures", () => {
    const outbox = [
      { id: "cap-1", title: "Synced item" },
      { id: "cap-2", title: "Added concurrently mid-flight" },
      { id: "cap-3", title: "Also synced" },
    ];
    const remaining = pruneAckedOutbox(outbox, ["cap-1", "cap-3"]);
    expect(remaining).toEqual([{ id: "cap-2", title: "Added concurrently mid-flight" }]);
  });

  it("RT-16: persists offline photo Blobs cleanly and removes them only after sync", async () => {
    const blob = new Blob(["jpeg-bytes"], { type: "image/jpeg" });
    await enqueueOfflinePhoto({
      id: "photo-offline-1",
      filename: "board.jpg",
      title: "Lecture Board",
      content: "Verify theorem 3",
      deviceId: "dev-1",
      createdAt: 100,
      blob,
    });
    const list1 = await listOfflinePhotos();
    expect(list1.some((p) => p.id === "photo-offline-1")).toBe(true);

    await removeOfflinePhoto("photo-offline-1");
    const list2 = await listOfflinePhotos();
    expect(list2.some((p) => p.id === "photo-offline-1")).toBe(false);
  });
});
