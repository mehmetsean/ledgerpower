import { BUCKET_KEYS, BucketKey, Invoice, bucketFor, daysPastDue } from "../AgingBuckets/aging";

export interface Total {
    key: BucketKey;
    count: number;
    totalCents: number;
}

export function filterBuckets(rows: readonly Invoice[], asOf: string): Total[] {
    return BUCKET_KEYS.map((key) => {
        const found = rows.filter((row) => bucketFor(daysPastDue(row.dueDate, asOf)) === key);
        const totalCents = found.reduce((sum, row) => sum + row.amountCents, 0);
        return { key, count: found.length, totalCents };
    });
}
