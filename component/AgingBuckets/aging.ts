export const BUCKET_KEYS = ["current", "d1_30", "d31_60", "d61_90", "d91_plus"] as const;

export type BucketKey = (typeof BUCKET_KEYS)[number];

export interface Invoice {
    id: string;
    vendor: string;
    dueDate: string;
    amountCents: number;
}

export interface Bucket {
    key: BucketKey;
    label: string;
    count: number;
    totalCents: number;
}

const LABELS: Record<BucketKey, string> = {
    current: "Not yet due",
    d1_30: "1 to 30 days late",
    d31_60: "31 to 60 days late",
    d61_90: "61 to 90 days late",
    d91_plus: "Over 90 days late",
};

const DAY_MS = 86_400_000;
const DAY_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;

function toUtcDay(text: string): number | null {
    const match = DAY_PATTERN.exec(text);
    if (match === null) {
        return null;
    }
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    const date = new Date(0);
    date.setUTCFullYear(year, month - 1, day);
    const same =
        year > 0 &&
        date.getUTCFullYear() === year &&
        date.getUTCMonth() === month - 1 &&
        date.getUTCDate() === day;
    return same ? date.getTime() : null;
}

export function isDay(text: string): boolean {
    return toUtcDay(text) !== null;
}

export function bucketFor(daysPastDue: number): BucketKey {
    if (daysPastDue <= 0) {
        return "current";
    }
    if (daysPastDue <= 30) {
        return "d1_30";
    }
    if (daysPastDue <= 60) {
        return "d31_60";
    }
    if (daysPastDue <= 90) {
        return "d61_90";
    }
    return "d91_plus";
}

export function daysPastDue(dueDate: string, asOf: string): number {
    const due = toUtcDay(dueDate);
    const now = toUtcDay(asOf);
    if (due === null || now === null) {
        throw new RangeError("date must be a real day written as YYYY-MM-DD");
    }
    return Math.round((now - due) / DAY_MS);
}

function emptyBucket(key: BucketKey): Bucket {
    return { key, label: LABELS[key], count: 0, totalCents: 0 };
}

export function buildBuckets(rows: readonly Invoice[], asOf: string): Bucket[] {
    const byKey: Record<BucketKey, Bucket> = {
        current: emptyBucket("current"),
        d1_30: emptyBucket("d1_30"),
        d31_60: emptyBucket("d31_60"),
        d61_90: emptyBucket("d61_90"),
        d91_plus: emptyBucket("d91_plus"),
    };
    for (const row of rows) {
        const bucket = byKey[bucketFor(daysPastDue(row.dueDate, asOf))];
        bucket.count += 1;
        bucket.totalCents += row.amountCents;
    }
    return BUCKET_KEYS.map((key) => byKey[key]);
}
