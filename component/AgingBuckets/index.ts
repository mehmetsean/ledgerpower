import { IInputs, IOutputs } from "./generated/ManifestTypes";
import { Invoice, buildBuckets, isDay } from "./aging";
import { Labels, render, renderMessage } from "./view";

const LABELS: Labels = {
    title: "Open invoices by age",
    bucket: "Age",
    count: "Invoices",
    total: "Amount",
    empty: "No open invoices.",
    skipped: "Rows skipped",
};

function pad(value: number): string {
    return String(value).padStart(2, "0");
}

function dayText(date: Date): string {
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function readDay(value: unknown): string | null {
    if (value instanceof Date) {
        return Number.isNaN(value.getTime()) ? null : dayText(value);
    }
    return typeof value === "string" && isDay(value) ? value : null;
}

function readInvoice(record: ComponentFramework.PropertyHelper.DataSetApi.EntityRecord): Invoice | null {
    const dueDate = readDay(record.getValue("dueDate"));
    const amount = record.getValue("amountCents");
    if (dueDate === null || typeof amount !== "number" || !Number.isSafeInteger(amount)) {
        return null;
    }
    return {
        id: record.getRecordId(),
        vendor: String(record.getValue("vendor") ?? ""),
        dueDate,
        amountCents: amount,
    };
}

export class AgingBuckets implements ComponentFramework.StandardControl<IInputs, IOutputs> {
    private container: HTMLElement | undefined;

    constructor(private readonly clock: () => Date = () => new Date()) {}

    public init(
        _context: ComponentFramework.Context<IInputs>,
        _notifyOutputChanged: () => void,
        _state: ComponentFramework.Dictionary,
        container: HTMLDivElement,
    ): void {
        this.container = container;
    }

    public updateView(context: ComponentFramework.Context<IInputs>): void {
        if (this.container === undefined) {
            return;
        }
        const dataset = context.parameters.invoices;
        if (dataset.loading) {
            renderMessage(this.container, "Loading");
            return;
        }
        if (dataset.paging.hasNextPage) {
            dataset.paging.loadNextPage();
            renderMessage(this.container, "Loading");
            return;
        }
        const rows: Invoice[] = [];
        let skipped = 0;
        for (const id of dataset.sortedRecordIds) {
            const record = dataset.records[id];
            const row = record === undefined ? null : readInvoice(record);
            if (row === null) {
                skipped += 1;
            } else {
                rows.push(row);
            }
        }
        const buckets = buildBuckets(rows, dayText(this.clock()));
        render(this.container, buckets, LABELS, skipped);
    }

    public getOutputs(): IOutputs {
        return {};
    }

    public destroy(): void {
        this.container?.replaceChildren();
        this.container = undefined;
    }
}
