import { vi } from "vitest";
import { IInputs } from "../AgingBuckets/generated/ManifestTypes";

export type FakeValue = string | number | Date | null | undefined;
export interface FakeRow {
    id: string;
    vendor?: FakeValue;
    dueDate?: FakeValue;
    amountCents?: FakeValue;
}

export interface FakeOptions {
    loading?: boolean;
    hasNextPage?: boolean;
    missingIds?: readonly string[];
}

export interface FakeContext {
    context: ComponentFramework.Context<IInputs>;
    loadNextPage: ReturnType<typeof vi.fn>;
}

export function fakeContext(rows: readonly FakeRow[], options: FakeOptions = {}): FakeContext {
    const records: Record<string, unknown> = {};
    for (const row of rows) {
        const values: Record<string, FakeValue> = { ...row };
        records[row.id] = {
            getRecordId: () => row.id,
            getValue: (name: string) => values[name] ?? null,
        };
    }
    const loadNextPage = vi.fn();
    const dataset = {
        loading: options.loading ?? false,
        sortedRecordIds: [...rows.map((r) => r.id), ...(options.missingIds ?? [])],
        records,
        paging: { hasNextPage: options.hasNextPage ?? false, loadNextPage },
    };
    const context = { parameters: { invoices: dataset } } as unknown as ComponentFramework.Context<IInputs>;
    return { context, loadNextPage };
}
