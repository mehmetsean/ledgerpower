import fc from "fast-check";
import { describe, expect, it } from "vitest";
import cases from "../../tests/aging-cases.json";
import {
    BUCKET_KEYS,
    Invoice,
    bucketFor,
    buildBuckets,
    daysPastDue,
    isDay,
} from "../AgingBuckets/aging";

const DAY_MS = 86_400_000;
const BASE = Date.UTC(2020, 0, 1);

function dayFrom(offset: number): string {
    return new Date(BASE + offset * DAY_MS).toISOString().slice(0, 10);
}

function invoice(id: string, dueDate: string, amountCents: number): Invoice {
    return { id, vendor: "V-" + id, dueDate, amountCents };
}

const invoiceArb = fc.record({
    id: fc.uuid(),
    vendor: fc.string({ maxLength: 8 }),
    dueDate: fc.integer({ min: 0, max: 2500 }).map(dayFrom),
    amountCents: fc.integer({ min: -1_000_000, max: 5_000_000 }),
});
const asOfArb = fc.integer({ min: 0, max: 2500 }).map(dayFrom);

describe("shared case file", () => {
    it.each(cases.cases)("$name", (c) => {
        expect(daysPastDue(c.dueDate, c.asOf)).toBe(c.daysPastDue);
        expect(bucketFor(c.daysPastDue)).toBe(c.bucket);
    });

    it.each(cases.cases)("buildBuckets puts one row in the same bucket: $name", (c) => {
        const result = buildBuckets([invoice("x", c.dueDate, 700)], c.asOf);
        for (const bucket of result) {
            expect(bucket.count).toBe(bucket.key === c.bucket ? 1 : 0);
            expect(bucket.totalCents).toBe(bucket.key === c.bucket ? 700 : 0);
        }
    });

    it("uses the labels of the case file", () => {
        const labels = buildBuckets([], "2026-03-31").map((b) => [b.key, b.label]);
        expect(Object.fromEntries(labels)).toEqual(cases.labels);
    });

    it("has a case on each side of every edge", () => {
        const days = cases.cases.map((c) => c.daysPastDue);
        for (const edge of [0, 1, 30, 31, 60, 61, 90, 91]) {
            expect(days).toContain(edge);
        }
    });
});

describe("isDay", () => {
    it("accepts real dates only", () => {
        expect(isDay("2024-02-29")).toBe(true);
        expect(isDay("2025-02-29")).toBe(false);
        expect(isDay("2026-13-01")).toBe(false);
        expect(isDay("2026-3-1")).toBe(false);
        expect(isDay("2026-03-01T00:00:00Z")).toBe(false);
        expect(isDay("")).toBe(false);
    });
});

describe("years 0001 to 9999", () => {
    function pad(value: number, width: number): string {
        return String(value).padStart(width, "0");
    }

    function dayNumber(year: number, month: number, day: number): number {
        const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
        const lengths = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
        const past = year - 1;
        const whole = 365 * past + Math.floor(past / 4) - Math.floor(past / 100) + Math.floor(past / 400);
        return whole + lengths.slice(0, month - 1).reduce((s, n) => s + n, 0) + day;
    }

    const anyDay = fc.record({
        year: fc.oneof(fc.integer({ min: 1, max: 120 }), fc.integer({ min: 1, max: 9999 })),
        month: fc.integer({ min: 1, max: 12 }),
        day: fc.integer({ min: 1, max: 28 }),
    });
    interface Parts { year: number; month: number; day: number }
    const text = (p: Parts): string => `${pad(p.year, 4)}-${pad(p.month, 2)}-${pad(p.day, 2)}`;

    it.each(cases.refusedDates)("refuses %s", (value) => {
        expect(isDay(value)).toBe(false);
        expect(() => daysPastDue(value, "2026-03-31")).toThrow(RangeError);
        expect(() => daysPastDue("2026-03-31", value)).toThrow(RangeError);
    });

    it("property: the day count equals a plain calendar count", () => {
        fc.assert(
            fc.property(anyDay, anyDay, (due, now) => {
                const wanted = dayNumber(now.year, now.month, now.day) - dayNumber(due.year, due.month, due.day);
                expect(daysPastDue(text(due), text(now))).toBe(wanted);
            }),
            { numRuns: 500 },
        );
    });
});

describe("daysPastDue", () => {
    it("throws on a bad date", () => {
        expect(() => daysPastDue("nope", "2026-03-31")).toThrow(RangeError);
        expect(() => daysPastDue("2026-03-31", "2026-02-30")).toThrow(RangeError);
    });
});

describe("buildBuckets", () => {
    const asOf = "2026-03-31";
    const rows = [
        invoice("a", "2026-04-10", 1000),
        invoice("b", "2026-03-30", 2500),
        invoice("c", "2026-03-01", 500),
        invoice("d", "2026-01-29", 10_000),
        invoice("e", "2025-12-30", 123_456),
    ];

    it("matches totals worked out by hand", () => {
        const result = buildBuckets(rows, asOf);
        expect(result.map((b) => [b.key, b.count, b.totalCents])).toEqual([
            ["current", 1, 1000],
            ["d1_30", 2, 3000],
            ["d31_60", 0, 0],
            ["d61_90", 1, 10_000],
            ["d91_plus", 1, 123_456],
        ]);
    });

    it("always returns the five buckets in order, even for no rows", () => {
        const result = buildBuckets([], asOf);
        expect(result.map((b) => b.key)).toEqual([...BUCKET_KEYS]);
        expect(result.every((b) => b.count === 0 && b.totalCents === 0)).toBe(true);
    });

    it("does not change its input", () => {
        const copy = rows.map((r) => ({ ...r }));
        buildBuckets(rows, asOf);
        expect(rows).toEqual(copy);
    });

    it("counts zero and negative amounts in the bucket of their due date", () => {
        const result = buildBuckets(
            [invoice("z", "2026-03-30", 0), invoice("n", "2026-03-29", -400)],
            asOf,
        );
        expect(result[1]?.count).toBe(2);
        expect(result[1]?.totalCents).toBe(-400);
    });

    it("throws on a row with a bad due date", () => {
        expect(() => buildBuckets([invoice("x", "bad", 1)], asOf)).toThrow(RangeError);
    });

    it("property: bucket totals add up to the input total", () => {
        fc.assert(
            fc.property(fc.array(invoiceArb, { maxLength: 40 }), asOfArb, (list, day) => {
                const result = buildBuckets(list, day);
                const sum = list.reduce((s, r) => s + r.amountCents, 0);
                expect(result.reduce((s, b) => s + b.totalCents, 0)).toBe(sum);
            }),
        );
    });

    it("property: every invoice is counted in exactly one bucket", () => {
        fc.assert(
            fc.property(fc.array(invoiceArb, { maxLength: 40 }), asOfArb, (list, day) => {
                const result = buildBuckets(list, day);
                expect(result.reduce((s, b) => s + b.count, 0)).toBe(list.length);
                for (const row of list) {
                    const key = bucketFor(daysPastDue(row.dueDate, day));
                    const own = list.filter(
                        (r) => bucketFor(daysPastDue(r.dueDate, day)) === key,
                    );
                    const bucket = result.find((b) => b.key === key);
                    expect(bucket?.count).toBe(own.length);
                }
            }),
        );
    });

    it("property: row order does not change the result", () => {
        fc.assert(
            fc.property(
                fc.array(invoiceArb, { maxLength: 40 }).chain((list) =>
                    fc.tuple(fc.constant(list), fc.shuffledSubarray(list, { minLength: list.length })),
                ),
                asOfArb,
                ([list, shuffled], day) => {
                    expect(buildBuckets(shuffled, day)).toEqual(buildBuckets(list, day));
                },
            ),
        );
    });

    it("property: a later as-of date never moves an invoice to a younger bucket", () => {
        fc.assert(
            fc.property(invoiceArb, fc.integer({ min: 0, max: 2499 }), (row, offset) => {
                const daysBefore = daysPastDue(row.dueDate, dayFrom(offset));
                const daysAfter = daysPastDue(row.dueDate, dayFrom(offset + 1));
                expect(daysAfter - daysBefore).toBe(1);
                const before = bucketFor(daysBefore);
                const after = bucketFor(daysAfter);
                expect(BUCKET_KEYS.indexOf(after)).toBeGreaterThanOrEqual(
                    BUCKET_KEYS.indexOf(before),
                );
            }),
        );
    });
});
