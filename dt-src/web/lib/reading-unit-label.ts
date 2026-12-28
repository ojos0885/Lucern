import type { UnitKind } from "./reading-api";

/** Counters for reader positions. Standalone labels like "Chapter" can mean a grouping action. */
export function unitLabel(unit: UnitKind): string {
  switch (unit) {
    case "chapter":
      return "reader.unit.chapter";
    case "slide":
      return "reader.unit.slide";
    case "section":
      return "reader.unit.section";
    case "segment":
      return "reader.unit.segment";
    default:
      return "Page";
  }
}
