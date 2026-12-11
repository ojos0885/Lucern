const consumers = [
  "/components/visualize/InteractiveMathLab.tsx",
  "/components/space/learning/PrerequisiteGraph.tsx",
];

const teachingTimeline = {
  meta: {
    type: "problem",
    schema: [],
    messages: {
      engine: "Teaching animations use the native Web Animations API. Remove this GSAP import.",
      scope: "Teaching timelines belong to the mastery graph and the interactive math lab.",
    },
  },
  create(context) {
    const file = context.filename.replaceAll("\\", "/");
    function check(node, source) {
      if (typeof source !== "string") return;
      if (/^(?:gsap|@gsap\/[^/]+)(?:\/|$)/.test(source)) {
        context.report({ node, messageId: "engine" });
      }
      if (/(^|\/)useTeachingTimeline(?:\.[jt]s)?$/.test(source) && !consumers.some(path => file.endsWith(path))) {
        context.report({ node, messageId: "scope" });
      }
    }
    return {
      ImportDeclaration: node => check(node, node.source.value),
      ImportExpression: node => check(node, node.source.value),
      ExportNamedDeclaration: node => check(node, node.source?.value),
      ExportAllDeclaration: node => check(node, node.source.value),
      CallExpression: node => {
        if (node.callee.type === "Identifier" && node.callee.name === "require") check(node, node.arguments[0]?.value);
      },
    };
  },
};

export default teachingTimeline;
