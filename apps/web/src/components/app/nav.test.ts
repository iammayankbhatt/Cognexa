import { describe, expect, it } from "vitest";

import { isFullHeightRoute } from "./nav";

describe("isFullHeightRoute", () => {
  it("locks the tutor to the viewport", () => {
    expect(isFullHeightRoute("/app/tutor")).toBe(true);
    expect(isFullHeightRoute("/app/tutor/anything")).toBe(true);
  });
  it("leaves normal pages scrollable", () => {
    expect(isFullHeightRoute("/app")).toBe(false);
    expect(isFullHeightRoute("/app/tutorials")).toBe(false);
    expect(isFullHeightRoute("/app/learn/stack")).toBe(false);
  });
});
