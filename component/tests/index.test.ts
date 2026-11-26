// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AgingBuckets } from "../AgingBuckets/index";
import { FakeRow, fakeContext } from "./fakes";

const TODAY = new Date(2026, 2, 31, 15, 30);

let container: HTMLDivElement;
let control: AgingBuckets;

function start(): void {
    control.init(fakeContext([]).context, vi.fn(), {}, container);
}

function amounts(): (string | null)[] {
    return Array.from(container.querySelectorAll("tbody tr")).map((r) => r.children[2]?.textContent ?? null);
}

beforeEach(() => {
    container = document.createElement("div");
    control = new AgingBuckets(() => TODAY);
    start();
});

const rows: FakeRow[] = [
    { id: "1", vendor: "V1", dueDate: new Date(2026, 2, 30), amountCents: 2500 },
    { id: "2", vendor: "V2", dueDate: "2025-12-30", amountCents: 123_456 },
    { id: "3", vendor: "V3", dueDate: new Date(2026, 3, 10), amountCents: 1000 },
];

describe("updateView", () => {
    it("shows the buckets for the rows, using today from the clock", () => {
        control.updateView(fakeContext(rows).context);
        expect(amounts()).toEqual(["10.00", "25.00", "0.00", "0.00", "1,234.56"]);
    });

    it("gives the same result when called twice", () => {
        const { context } = fakeContext(rows);
        control.updateView(context);
        const first = container.innerHTML;
        control.updateView(context);
        expect(container.innerHTML).toBe(first);
        expect(container.querySelectorAll("table")).toHaveLength(1);
    });

    it("shows the empty state for no rows", () => {
        control.updateView(fakeContext([]).context);
        expect(container.querySelector("[role=status]")?.textContent).toBe("No open invoices.");
    });

    it("shows a loading line and no table while the dataset loads", () => {
        control.updateView(fakeContext(rows, { loading: true }).context);
        expect(container.querySelector("table")).toBeNull();
        expect(container.querySelector("[role=status]")?.textContent).toBe("Loading");
    });

    it("asks for the next page and shows loading when more pages exist", () => {
        const fake = fakeContext(rows, { hasNextPage: true });
        control.updateView(fake.context);
        expect(fake.loadNextPage).toHaveBeenCalledTimes(1);
        expect(container.querySelector("table")).toBeNull();
    });

    it("skips rows with a bad date or amount and says how many", () => {
        const bad: FakeRow[] = [
            ...rows,
            { id: "4", vendor: "V4", dueDate: "not a date", amountCents: 100 },
            { id: "5", vendor: "V5", dueDate: "2026-01-01", amountCents: 1.5 },
            { id: "6", vendor: "V6", dueDate: null, amountCents: 100 },
            { id: "7", vendor: "V7", dueDate: "2026-01-01", amountCents: "100" },
            { id: "8", vendor: "V8", dueDate: new Date(Number.NaN), amountCents: 100 },
        ];
        control.updateView(fakeContext(bad).context);
        expect(amounts()).toEqual(["10.00", "25.00", "0.00", "0.00", "1,234.56"]);
        expect(container.textContent).toContain("Rows skipped: 5");
    });

    it("counts an id with no record as skipped", () => {
        control.updateView(fakeContext(rows, { missingIds: ["ghost"] }).context);
        expect(container.textContent).toContain("Rows skipped: 1");
    });

    it("keeps a row with no vendor", () => {
        const noVendor: FakeRow[] = [
            { id: "9", vendor: null, dueDate: "2026-03-30", amountCents: 700 },
        ];
        control.updateView(fakeContext(noVendor).context);
        expect(amounts()[1]).toBe("7.00");
        expect(container.textContent).not.toContain("Rows skipped");
    });

    it("does nothing before init", () => {
        const late = new AgingBuckets(() => TODAY);
        expect(() => late.updateView(fakeContext(rows).context)).not.toThrow();
    });
});

describe("paging and loading", () => {
    const first = rows.slice(0, 1);

    it("sums the rows of every page once the dataset is complete", () => {
        const page = fakeContext(first, { hasNextPage: true });
        control.updateView(page.context);
        expect(page.loadNextPage).toHaveBeenCalledTimes(1);
        const done = fakeContext(rows);
        control.updateView(done.context);
        expect(done.loadNextPage).not.toHaveBeenCalled();
        expect(amounts()).toEqual(["10.00", "25.00", "0.00", "0.00", "1,234.56"]);
    });

    it("recovers after a loading state", () => {
        control.updateView(fakeContext(rows, { loading: true }).context);
        expect(container.querySelector("table")).toBeNull();
        control.updateView(fakeContext(rows).context);
        expect(container.querySelector("table")).not.toBeNull();
        expect(container.querySelector("[role=status]")).toBeNull();
    });
});

describe("dates and the clock", () => {
    function totals(due: Date, now: Date): (string | null)[] {
        const local = new AgingBuckets(() => now);
        local.init(fakeContext([]).context, vi.fn(), {}, container);
        local.updateView(
            fakeContext([{ id: "d", vendor: "V", dueDate: due, amountCents: 100 }]).context,
        );
        return amounts();
    }

    const NONE = ["0.00", "0.00", "0.00", "0.00", "0.00"];

    it("reads the local day of a date at 23:59", () => {
        expect(totals(new Date(2026, 2, 30, 23, 59), new Date(2026, 2, 31, 9))).toEqual([
            "0.00",
            "1.00",
            ...NONE.slice(2),
        ]);
    });

    it("counts one day across the spring clock change", () => {
        expect(totals(new Date(2026, 2, 8), new Date(2026, 2, 9, 12))).toEqual([
            "0.00",
            "1.00",
            ...NONE.slice(2),
        ]);
    });

    it("counts one day across the autumn clock change", () => {
        expect(totals(new Date(2026, 10, 1), new Date(2026, 10, 2, 12))).toEqual([
            "0.00",
            "1.00",
            ...NONE.slice(2),
        ]);
    });

    it("moves an invoice to the next bucket at local midnight", () => {
        const due = new Date(2026, 2, 31);
        expect(totals(due, new Date(2026, 2, 31, 23, 59, 59))[0]).toBe("1.00");
        expect(totals(due, new Date(2026, 3, 1, 0, 0, 0))[1]).toBe("1.00");
    });

    it("runs in a time zone with clock changes", () => {
        expect(new Date(2026, 2, 8, 12).getTimezoneOffset()).not.toBe(
            new Date(2026, 0, 8, 12).getTimezoneOffset(),
        );
    });
});

describe("getOutputs and destroy", () => {
    it("has no outputs", () => {
        expect(control.getOutputs()).toEqual({});
    });

    it("destroy empties the container and later updates do nothing", () => {
        control.updateView(fakeContext(rows).context);
        control.destroy();
        expect(container.childNodes).toHaveLength(0);
        control.updateView(fakeContext(rows).context);
        expect(container.childNodes).toHaveLength(0);
    });
});

describe("default clock", () => {
    it("builds with no argument", () => {
        const plain = new AgingBuckets();
        plain.init(fakeContext([]).context, vi.fn(), {}, container);
        plain.updateView(fakeContext([]).context);
        expect(container.querySelector("[role=status]")).not.toBeNull();
    });
});

describe("dates far from today", () => {
    function early(year: number): Date {
        const date = new Date(2000, 0, 15);
        date.setFullYear(year);
        return date;
    }

    it.each([1, 50, 99, 999])("counts a date value in year %i", (year) => {
        control.updateView(fakeContext([{ id: "1", dueDate: early(year), amountCents: 700 }]).context);
        expect(amounts()).toEqual(["0.00", "0.00", "0.00", "0.00", "7.00"]);
        expect(container.textContent).not.toContain("Rows skipped");
    });

    it.each([0, -1, 10000])("skips a date value in year %i and keeps the rest", (year) => {
        const list: FakeRow[] = [
            { id: "1", dueDate: early(year), amountCents: 700 },
            { id: "2", dueDate: "2025-12-30", amountCents: 100 },
        ];
        control.updateView(fakeContext(list).context);
        expect(amounts()).toEqual(["0.00", "0.00", "0.00", "0.00", "1.00"]);
        expect(container.textContent).toContain("Rows skipped");
    });

    it("works when the clock is in a year below 1000", () => {
        const old = new AgingBuckets(() => early(99));
        old.init(fakeContext([]).context, vi.fn(), {}, container);
        old.updateView(fakeContext([{ id: "1", dueDate: "0100-01-15", amountCents: 700 }]).context);
        expect(amounts()).toEqual(["7.00", "0.00", "0.00", "0.00", "0.00"]);
    });
});
