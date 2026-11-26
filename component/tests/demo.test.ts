import { readFileSync } from "node:fs";
// @ts-expect-error jsdom ships no types
import { JSDOM } from "jsdom";
import { describe, expect, it } from "vitest";

const page = readFileSync(new URL("../../demo/index.html", import.meta.url), "utf-8");

function open(): Document {
    const dom = new JSDOM(page, { runScripts: "dangerously" });
    return dom.window.document as Document;
}

function cells(rows: Iterable<Element>): string[][] {
    return [...rows].map((row) => [...row.children].map((cell) => cell.textContent ?? ""));
}

function pick(document: Document, day: string): void {
    const picker = document.querySelector("input");
    if (picker === null || document.defaultView === null) {
        throw new Error("no date picker");
    }
    picker.value = day;
    picker.dispatchEvent(new document.defaultView.Event("change"));
}

describe("demo page", () => {
    it("draws the same totals as the Python tables on every fixed date", () => {
        const document = open();
        const sections = [...document.querySelectorAll("section")].filter((s) =>
            s.querySelector("h2")?.textContent?.startsWith("As of "),
        );
        expect(sections).toHaveLength(4);
        for (const section of sections) {
            const day = section.querySelector("h2")?.textContent?.slice("As of ".length) ?? "";
            pick(document, day);
            const drawn = cells(document.querySelectorAll("#component tbody tr"));
            const python = cells(section.querySelectorAll("tbody tr"));
            expect(drawn).toEqual(python);
            const open = drawn.reduce((sum, row) => sum + Number(row[1]), 0);
            expect(open).toBeGreaterThan(0);
            expect(document.querySelector("#shown")?.textContent).toBe(
                `${open} open invoices on ${day} (synthetic data).`,
            );
        }
    });

    it("starts on 30 June 2025 and clears for an empty date", () => {
        const document = open();
        expect(document.querySelector("#shown")?.textContent).toContain("on 2025-06-30");
        expect(document.querySelectorAll("#component tbody tr")).toHaveLength(5);
        pick(document, "");
        expect(document.querySelector("#component")?.children).toHaveLength(0);
        expect(document.querySelector("#shown")?.textContent).toBe("Pick a date.");
    });

    it("shows the empty state before the first invoice", () => {
        const document = open();
        pick(document, "2000-01-01");
        expect(document.querySelector("#component")?.textContent).toBe("No open invoices.");
    });
});
