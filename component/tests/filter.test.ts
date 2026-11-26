import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { filterBuckets } from "../bench/filter";
import { buildBuckets } from "../AgingBuckets/aging";

const day = fc
    .integer({ min: -200, max: 200 })
    .map((offset) => new Date(Date.UTC(2025, 5, 30) + offset * 86_400_000).toISOString().slice(0, 10));
const rows = fc.array(
    fc.record({
        id: fc.string(),
        vendor: fc.string(),
        dueDate: day,
        amountCents: fc.integer({ min: -1_000_000, max: 1_000_000 }),
    }),
    { maxLength: 60 },
);

describe("filter per bucket baseline", () => {
    it("counts a small case by hand", () => {
        const found = filterBuckets(
            [
                { id: "a", vendor: "v", dueDate: "2025-06-30", amountCents: 5 },
                { id: "b", vendor: "v", dueDate: "2025-06-29", amountCents: 7 },
                { id: "c", vendor: "v", dueDate: "2025-01-01", amountCents: 11 },
            ],
            "2025-06-30",
        );
        expect(found.map((b) => [b.count, b.totalCents])).toEqual([
            [1, 5],
            [1, 7],
            [0, 0],
            [0, 0],
            [1, 11],
        ]);
    });

    it("gives the totals of buildBuckets", () => {
        fc.assert(
            fc.property(rows, (found) => {
                const wanted = buildBuckets(found, "2025-06-30").map(({ key, count, totalCents }) => ({
                    key,
                    count,
                    totalCents,
                }));
                expect(filterBuckets(found, "2025-06-30")).toEqual(wanted);
            }),
        );
    });
});
