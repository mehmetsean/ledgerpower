// @vitest-environment jsdom
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { Bucket, buildBuckets } from "../AgingBuckets/aging";
import { Labels, formatCents, render, renderMessage } from "../AgingBuckets/view";

const labels: Labels = {
    title: "Open invoices by age",
    bucket: "Age",
    count: "Invoices",
    total: "Amount",
    empty: "No open invoices.",
    skipped: "Rows skipped",
};

let container: HTMLElement;

beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
});

afterEach(() => {
    container.remove();
});

function sample(): Bucket[] {
    return buildBuckets(
        [
            { id: "a", vendor: "V1", dueDate: "2026-03-30", amountCents: 2500 },
            { id: "b", vendor: "V2", dueDate: "2025-12-30", amountCents: 123_456 },
        ],
        "2026-03-31",
    );
}

function cellText(row: number, col: number): string | null {
    const rows = container.querySelectorAll("tbody tr");
    return rows[row]?.children[col]?.textContent ?? null;
}

describe("formatCents", () => {
    it.each([
        [0, "0.00"],
        [5, "0.05"],
        [100, "1.00"],
        [123_456, "1,234.56"],
        [100_000_000, "1,000,000.00"],
        [-100, "-1.00"],
        [-250, "-2.50"],
        [-5, "-0.05"],
    ])("%i becomes %s", (cents, text) => {
        expect(formatCents(cents)).toBe(text);
    });
});

describe("render", () => {
    it("writes one row per bucket with count and amount", () => {
        render(container, sample(), labels);
        expect(container.querySelectorAll("tbody tr")).toHaveLength(5);
        expect(cellText(1, 0)).toBe("1 to 30 days late");
        expect(cellText(1, 1)).toBe("1");
        expect(cellText(1, 2)).toBe("25.00");
        expect(cellText(4, 1)).toBe("1");
        expect(cellText(4, 2)).toBe("1,234.56");
        expect(cellText(2, 2)).toBe("0.00");
    });

    it("uses the labels for the title and headers", () => {
        render(container, sample(), labels);
        expect(container.querySelector("caption")?.textContent).toBe(labels.title);
        const heads = Array.from(container.querySelectorAll("thead th")).map((h) => h.textContent);
        expect(heads).toEqual(["Age", "Invoices", "Amount"]);
    });

    it("shows the empty state when no bucket has a row", () => {
        render(container, buildBuckets([], "2026-03-31"), labels);
        expect(container.querySelector("table")).toBeNull();
        expect(container.querySelector("[role=status]")?.textContent).toBe(labels.empty);
    });

    it("replaces the old content on a second call", () => {
        render(container, sample(), labels);
        render(container, sample(), labels);
        expect(container.querySelectorAll("table")).toHaveLength(1);
    });

    it("shows a skipped count only when it is above zero", () => {
        render(container, sample(), labels, 0);
        expect(container.textContent).not.toContain("Rows skipped");
        render(container, sample(), labels, 3);
        expect(container.textContent).toContain("Rows skipped: 3");
    });

    it("writes row text as text, not as markup", () => {
        const bad: Bucket[] = [
            { key: "current", label: "<img src=x onerror=1>", count: 1, totalCents: 1 },
        ];
        render(container, bad, labels);
        expect(container.querySelector("img")).toBeNull();
        expect(cellText(0, 0)).toBe("<img src=x onerror=1>");
    });
});

describe("renderMessage", () => {
    it("replaces the content with one status line", () => {
        render(container, sample(), labels);
        renderMessage(container, "Loading");
        expect(container.children).toHaveLength(1);
        expect(container.querySelector("[role=status]")?.textContent).toBe("Loading");
    });
});

describe("accessibility", () => {
    async function violations(): Promise<string[]> {
        const result = await axe.run(container, { rules: { region: { enabled: false }, "color-contrast": { enabled: false } } });
        return result.violations.map((v) => v.id);
    }

    it("has no axe violations with data", async () => {
        render(container, sample(), labels, 2);
        expect(await violations()).toEqual([]);
    });

    it("has no axe violations when empty", async () => {
        render(container, buildBuckets([], "2026-03-31"), labels);
        expect(await violations()).toEqual([]);
    });

    it("has no axe violations in the loading state", async () => {
        renderMessage(container, "Loading");
        expect(await violations()).toEqual([]);
    });

    it("axe does see a real problem (control)", async () => {
        container.innerHTML = "<table><tr><td>a</td></tr></table><img src='x.png'>";
        expect(await violations()).toContain("image-alt");
    });
});
