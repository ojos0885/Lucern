import assert from "node:assert/strict";
import test from "node:test";
import rehypeTaggedMath from "../lib/rehype-tagged-math";

test("only actual equation tags promote a parsed inline formula", () => {
  for (const [value, expected] of [
    [String.raw`x=1\tag{2}`, "math-display"],
    [String.raw`x=1\tag*{A}`, "math-display"],
    [String.raw`x=1\\tag`, "math-inline"],
    [String.raw`x=1 % \tag{2}`, "math-inline"],
    [String.raw`x=1\tagged`, "math-inline"],
    [String.raw`x=1\text{tag}`, "math-inline"],
  ]) {
    const node = {type:"element", properties:{className:["language-math", "math-inline"]}, children:[{type:"text", value}]};
    rehypeTaggedMath()(node);
    assert.ok(node.properties.className.includes(expected), value);
    assert.equal(node.children[0].value, value);
  }
});

test("leaves code examples and regular display math untouched", () => {
  for (const classes of [["language-tex"], ["math-display"]]) {
    const node = {type:"element", properties:{className:classes}, children:[{type:"text", value:String.raw`\tag{5.2}`}]};
    const before = structuredClone(node);
    rehypeTaggedMath()(node);
    assert.deepEqual(node, before);
  }
});
