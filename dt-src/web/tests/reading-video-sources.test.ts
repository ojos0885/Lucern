import test from "node:test";
import assert from "node:assert/strict";

import {
  parseMediaTimestamp,
  youtubeEntryTime,
  youtubeVideoId,
} from "../lib/reading-video-sources";

test("parses supported YouTube source shapes", () => {
  assert.equal(
    youtubeVideoId("https://youtu.be/abc123xyz00?t=82"),
    "abc123xyz00",
  );
  assert.equal(
    youtubeVideoId("https://youtube.com/shorts/abc123xyz00"),
    "abc123xyz00",
  );
  assert.equal(youtubeEntryTime("https://youtu.be/abc123xyz00?t=1m2s"), 62);
});

test("rejects retired and invalid sources", () => {
  assert.equal(youtubeVideoId("https://www.bilibili.com/video/BV1E7wtzaEdq"), "");
  assert.equal(youtubeVideoId("ftp://youtu.be/JGeTcRfKgBo"), "");
});

test("parses media timestamps without accepting arbitrary text", () => {
  assert.equal(parseMediaTimestamp("1h2m3s"), 3723);
  assert.equal(parseMediaTimestamp("90"), 90);
  assert.equal(parseMediaTimestamp("later"), 0);
});
