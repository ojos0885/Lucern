function cleanMermaidToken(
  token: string,
  nodeLabels?: Map<string, string>,
): string {
  const trimmed = token.trim().replace(/;+$/, "").trim();
  const bracketed = trimmed.match(
    /^([A-Za-z0-9_.-]+)\s*(?:\[\[|\(\[|\{\{|\(\(|\[\(|\[|\(|\{)([\s\S]*?)(?:\]\]|\)\)|\}\}|\]\)|\)|\]|\})$/,
  );
  if (bracketed) {
    const nodeId = bracketed[1];
    const cleanLabel = bracketed[2]
      .replace(/^["'`]+|["'`]+$/g, "")
      .replace(/\s+/g, " ")
      .trim();
    if (nodeId && cleanLabel) {
      nodeLabels?.set(nodeId, cleanLabel);
    }
    return cleanLabel || nodeId;
  }
  const bare = trimmed.replace(/^["'`]+|["'`]+$/g, "").replace(/\s+/g, " ").trim();
  return nodeLabels?.get(bare) ?? bare;
}

/**
 * Deterministic structured plain-text step-list parser for Mermaid diagrams.
 * Used as a clean fallback when Mermaid syntax fails to render.
 */
export function extractMermaidSteps(chart: string): string[] {
  const lines = (chart || "").split(/\r?\n/);
  const steps: string[] = [];
  const seen = new Set<string>();
  const nodeLabels = new Map<string, string>();

  const pushStep = (step: string) => {
    if (steps.length >= 16) return;
    const clean = step.trim();
    if (!clean || seen.has(clean)) return;
    seen.add(clean);
    steps.push(clean);
  };

  for (const rawLine of lines) {
    if (steps.length >= 16) break;
    const line = rawLine.trim();
    if (
      !line ||
      line.startsWith("%%") ||
      /^(?:flowchart|graph|sequenceDiagram|classDiagram|stateDiagram|erDiagram|mindmap|end)\b/i.test(line)
    ) {
      continue;
    }

    const subgraph = line.match(/^subgraph\s+(?:[A-Za-z0-9_.-]+\s+\[([^\]]+)\]|(.+))$/i);
    if (subgraph) {
      const title = cleanMermaidToken(subgraph[1] || subgraph[2] || "");
      if (title) pushStep(title);
      continue;
    }

    // Sequence diagram: A->>B: message  or  A->B: message
    const seq = line.match(/^([^:\-]+?)\s*-{1,2}>{1,2}[+\-]?\s*([^:]+?)\s*:\s*(.+)$/);
    if (seq) {
      const from = cleanMermaidToken(seq[1], nodeLabels);
      const to = cleanMermaidToken(seq[2], nodeLabels);
      const msg = cleanMermaidToken(seq[3]);
      if (from && to && msg) {
        pushStep(`${from} → ${to}: ${msg}`);
        continue;
      }
    }

    // Flowchart edge with inline label: A -->|label| B  or  A -- label --> B
    const labeledEdge =
      line.match(/^(.+?)\s*[-=.]+>\s*\|([^|]+)\|\s*(.+)$/) ||
      line.match(/^(.+?)\s*--\s*([^>-][^>]*?)\s*-->\s*(.+)$/);
    if (labeledEdge) {
      const from = cleanMermaidToken(labeledEdge[1], nodeLabels);
      const label = cleanMermaidToken(labeledEdge[2]);
      const to = cleanMermaidToken(labeledEdge[3], nodeLabels);
      if (from && to) {
        pushStep(label ? `${from} —(${label})→ ${to}` : `${from} → ${to}`);
        continue;
      }
    }

    // Plain arrow: A --> B  or  A ==> B  or  A -.-> B
    const plainEdge = line.match(/^(.+?)\s*(?:-->|==>|-.->|->)\s*(.+)$/);
    if (plainEdge) {
      const from = cleanMermaidToken(plainEdge[1], nodeLabels);
      const to = cleanMermaidToken(plainEdge[2], nodeLabels);
      if (from && to) {
        pushStep(`${from} → ${to}`);
        continue;
      }
    }

    // Standalone labeled node: A[Label]
    const node = line.match(/^[A-Za-z0-9_.-]+\s*(?:\[|\(|\{)([^\]\)\}]+)(?:\]|\)|\})/);
    if (node) {
      const label = cleanMermaidToken(node[1]);
      if (label) pushStep(label);
    }

    if (steps.length >= 16) break;
  }

  return steps;
}
