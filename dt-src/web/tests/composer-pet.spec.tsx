import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import ComposerPet from "@/components/chat/home/ComposerPet";
import {
  PET_GRID_H,
  PET_GRID_W,
  buildPetFrame,
  petRatioFromRight,
  petRightBounds,
  petRightFromRatio,
  readComposerPetEnabled,
  readComposerPetPosition,
  resolvePetMood,
  writeComposerPetEnabled,
  writeComposerPetPosition,
  type ComposerPetMood,
} from "@/lib/composer-pet";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

// jsdom has no PointerEvent; a MouseEvent with a pointerId is enough here.
if (typeof window !== "undefined" && !("PointerEvent" in window)) {
  class PointerEventPolyfill extends MouseEvent {
    pointerId: number;
    constructor(type: string, init: MouseEventInit & { pointerId?: number } = {}) {
      super(type, init);
      this.pointerId = init.pointerId ?? 1;
    }
  }
  (window as unknown as { PointerEvent: typeof PointerEventPolyfill }).PointerEvent = PointerEventPolyfill;
}

const idle = { petted: false, busy: false, justFinished: false, typing: false, hovered: false, sleepy: false };

describe("composer pet mood", () => {
  it("ranks a pat over model work, then celebration, typing, and sleep", () => {
    expect(resolvePetMood({ ...idle, carried: true, petted: true, busy: true })).toBe("carried");
    expect(resolvePetMood({ ...idle, landing: true, busy: true })).toBe("land");
    expect(resolvePetMood({ ...idle, petted: true, busy: true })).toBe("love");
    expect(resolvePetMood({ ...idle, busy: true, typing: true })).toBe("thinking");
    expect(resolvePetMood({ ...idle, justFinished: true, typing: true })).toBe("done");
    expect(resolvePetMood({ ...idle, typing: true, sleepy: true })).toBe("curious");
    expect(resolvePetMood({ ...idle, hovered: true, sleepy: true })).toBe("curious");
    expect(resolvePetMood({ ...idle, sleepy: true })).toBe("sleep");
    expect(resolvePetMood(idle)).toBe("idle");
  });

  it("keeps every sprite run inside the canvas for every mood and tick", () => {
    const moods: ComposerPetMood[] = ["idle", "curious", "thinking", "done", "sleep", "love", "carried", "land"];
    for (const mood of moods) {
      for (let t = 0; t < 48; t += 1) {
        const frame = buildPetFrame(mood, t, 0);
        expect(frame.runs.length).toBeGreaterThan(20);
        for (const run of frame.runs) {
          expect(run.x).toBeGreaterThanOrEqual(0);
          expect(run.y).toBeGreaterThanOrEqual(0);
          expect(run.x + run.w).toBeLessThanOrEqual(PET_GRID_W);
          expect(run.y).toBeLessThan(PET_GRID_H);
        }
        expect(frame.glow).toBeGreaterThanOrEqual(0);
        expect(frame.glow).toBeLessThanOrEqual(1);
      }
    }
  });

  it("only lights the lantern while thinking or celebrating", () => {
    expect(buildPetFrame("idle", 3).glow).toBe(0);
    expect(buildPetFrame("sleep", 3).glow).toBe(0);
    expect(buildPetFrame("thinking", 3).glow).toBeGreaterThan(0);
    expect(buildPetFrame("done", 3).glow).toBeGreaterThan(0);
  });

  it("shows awake eyes on the first frame so a frozen reduced-motion frame never looks asleep", () => {
    const awake = buildPetFrame("idle", 0);
    const blink = buildPetFrame("idle", 40);
    expect(JSON.stringify(awake.runs)).not.toBe(JSON.stringify(blink.runs));
    expect(JSON.stringify(buildPetFrame("idle", 1).runs)).toBe(JSON.stringify(awake.runs));
  });

  it("lifts the owl off the rim while carried and flaps its wings", () => {
    const sitting = buildPetFrame("idle", 0);
    const carriedA = buildPetFrame("carried", 0);
    const carriedB = buildPetFrame("carried", 2);
    const top = (runs: { y: number; fill: string | null }[]) => Math.min(...runs.filter((r) => r.fill === "#6e4b33").map((r) => r.y));
    expect(top(carriedA.runs)).toBeLessThan(top(sitting.runs));
    expect(JSON.stringify(carriedA.runs)).not.toBe(JSON.stringify(carriedB.runs));
    // A soft shadow stays on the rim row.
    expect(carriedA.runs.some((r) => r.y === PET_GRID_H - 1 && r.fill === null)).toBe(true);
  });
});

describe("composer pet perch position", () => {
  it("maps a stored ratio onto the usable edge and back", () => {
    const { min, max } = petRightBounds(600);
    expect(min).toBe(28);
    expect(max).toBe(600 - 75 - 28);
    expect(petRightFromRatio(null, 600)).toBe(56);
    expect(petRightFromRatio(0, 600)).toBe(min);
    expect(petRightFromRatio(1, 600)).toBe(max);
    expect(petRatioFromRight(petRightFromRatio(0.4, 600), 600)).toBeCloseTo(0.4);
    // A narrow composer still keeps the owl on the flat edge.
    expect(petRightFromRatio(null, 120)).toBe(28);
  });

  it("persists and clears the perch", () => {
    localStorage.clear();
    expect(readComposerPetPosition()).toBeNull();
    writeComposerPetPosition(0.25);
    expect(readComposerPetPosition()).toBe(0.25);
    writeComposerPetPosition(null);
    expect(readComposerPetPosition()).toBeNull();
  });
});

describe("composer pet preference", () => {
  beforeEach(() => localStorage.clear());

  it("defaults on and persists an explicit off", () => {
    expect(readComposerPetEnabled()).toBe(true);
    writeComposerPetEnabled(false);
    expect(readComposerPetEnabled()).toBe(false);
    writeComposerPetEnabled(true);
    expect(readComposerPetEnabled()).toBe(true);
  });
});

describe("<ComposerPet />", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("follows typing, model work, the finish celebration, and a pat", () => {
    const { rerender } = render(<ComposerPet busy={false} typing={false} />);
    const pet = screen.getByRole("button", { name: "Pat the study owl" });
    expect(pet).toHaveAttribute("data-state", "idle");

    rerender(<ComposerPet busy={false} typing />);
    expect(pet).toHaveAttribute("data-state", "curious");

    rerender(<ComposerPet busy typing={false} />);
    expect(pet).toHaveAttribute("data-state", "thinking");

    rerender(<ComposerPet busy={false} typing={false} />);
    expect(pet).toHaveAttribute("data-state", "done");
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(pet).toHaveAttribute("data-state", "idle");

    fireEvent.click(pet);
    expect(pet).toHaveAttribute("data-state", "love");
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(pet).toHaveAttribute("data-state", "idle");
  });

  it("dozes off after a quiet minute and wakes when the learner types", () => {
    const { rerender } = render(<ComposerPet busy={false} typing={false} />);
    const pet = screen.getByRole("button", { name: "Pat the study owl" });
    act(() => {
      vi.advanceTimersByTime(61_000);
    });
    expect(pet).toHaveAttribute("data-state", "sleep");
    rerender(<ComposerPet busy={false} typing />);
    expect(pet).toHaveAttribute("data-state", "curious");
  });

  it("never steals focus from the composer input", () => {
    render(<ComposerPet busy={false} typing={false} />);
    const pet = screen.getByRole("button", { name: "Pat the study owl" });
    expect(pet).toHaveAttribute("tabindex", "-1");
  });

  it("is carried along the edge, lands with a squash, remembers the perch, and a drag is not a pat", () => {
    localStorage.clear();
    const { container } = render(
      <div data-testid="host">
        <ComposerPet busy={false} typing={false} />
      </div>,
    );
    const host = container.firstElementChild as HTMLElement;
    host.getBoundingClientRect = () =>
      ({ width: 600, height: 100, left: 0, right: 600, top: 0, bottom: 100, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;
    act(() => {
      vi.advanceTimersByTime(20);
    });
    const pet = screen.getByRole("button", { name: "Pat the study owl" });
    expect(pet.style.right).toBe("56px");

    fireEvent.pointerDown(pet, { button: 0, pointerId: 1, clientX: 500 });
    fireEvent.pointerMove(pet, { pointerId: 1, clientX: 498 });
    expect(pet).not.toHaveAttribute("data-state", "carried");
    fireEvent.pointerMove(pet, { pointerId: 1, clientX: 400 });
    expect(pet).toHaveAttribute("data-state", "carried");
    expect(pet.style.right).toBe("156px");

    fireEvent.pointerUp(pet, { pointerId: 1, clientX: 400 });
    fireEvent.click(pet);
    expect(pet).toHaveAttribute("data-state", "land");
    expect(readComposerPetPosition()).toBeCloseTo((156 - 28) / (600 - 75 - 56));
    act(() => {
      vi.advanceTimersByTime(800);
    });
    expect(pet).toHaveAttribute("data-state", "idle");
    expect(pet.style.right).toBe("156px");

    // A plain click afterwards is a pat again.
    fireEvent.click(pet);
    expect(pet).toHaveAttribute("data-state", "love");
  });
});
