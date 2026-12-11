import { bookRoute } from "../lib/learning-routes";
import assert from "node:assert/strict";
import test from "node:test";

import {
  decodeResourceSegment,
  knowledgeBaseRoute,
  notebookRoute,
  favoriteRecordRoute,
} from "../lib/resource-routes";

test("resource identities are encoded as path segments", () => {
  assert.equal(bookRoute("book one"), "/learning/reading/materials");
  assert.equal(bookRoute("book one", "page/two"), "/learning/reading/materials");
  assert.equal(notebookRoute("notes/一"), "/notebooks/notes%2F%E4%B8%80");
  assert.equal(
    knowledgeBaseRoute("calculus / 微积分"),
    "/knowledge-bases/calculus%20%2F%20%E5%BE%AE%E7%A7%AF%E5%88%86",
  );
});

test("dynamic resource parameters decode back to stored identities", () => {
  assert.equal(
    decodeResourceSegment("%E5%9B%BD%E9%99%85%E5%8C%BB%E7%96%97"),
    "国际医疗",
  );
  assert.equal(decodeResourceSegment("calculus%20%2F%20%E5%BE%AE%E7%A7%AF%E5%88%86"), "calculus / 微积分");
  assert.equal(decodeResourceSegment("100%25%20coverage"), "100% coverage");
  assert.equal(decodeResourceSegment(null), null);
});

test("record selection remains query state rather than resource identity", () => {
  assert.equal(favoriteRecordRoute("", "record one"), "/notebooks?record=record%20one");
  assert.equal(
    favoriteRecordRoute("notes", "record one"),
    "/notebooks/notes?record=record%20one",
  );
});

test("notebook create, selection and return routes retain the current content workspace", () => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "window");
  try {
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: {
        location: {
          origin: "http://localhost:3782",
          search: "?dt_workspace=ws_probability",
        },
      },
    });
    for (const notebookId of [null, "created-note", "other-note"]) {
      const route = new URL(notebookRoute(notebookId), "http://localhost:3782");
      assert.equal(route.searchParams.get("dt_workspace"), "ws_probability");
      assert.equal(route.pathname, notebookId ? `/notebooks/${notebookId}` : "/notebooks");
    }
    const course = new URL(notebookRoute("notes/一", "course one"), "http://localhost:3782");
    assert.equal(course.pathname, "/notebooks/notes%2F%E4%B8%80");
    assert.equal(course.searchParams.get("course"), "course one");
    assert.equal(course.searchParams.get("dt_workspace"), "ws_probability");
    // An explicit default-workspace destination must not borrow the current one.
    assert.equal(notebookRoute("notes", null, ""), "/notebooks/notes");
    assert.equal(new URL(notebookRoute("notes", null, "ws_other"), "http://localhost:3782").searchParams.get("dt_workspace"), "ws_other");
  } finally {
    if (previous) Object.defineProperty(globalThis, "window", previous);
    else Reflect.deleteProperty(globalThis, "window");
  }
});

test("legacy workspace query is preserved when opening a notebook", () => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "window");
  try {
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: { location: { origin: "http://localhost:3782", search: "?workspace=ws_legacy" } },
    });
    assert.equal(notebookRoute("notes"), "/notebooks/notes?dt_workspace=ws_legacy");
  } finally {
    if (previous) Object.defineProperty(globalThis, "window", previous);
    else Reflect.deleteProperty(globalThis, "window");
  }
});
