import { Bucket } from "./aging";

export interface Labels {
    title: string;
    bucket: string;
    count: string;
    total: string;
    empty: string;
    skipped: string;
}

const WHOLE = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export function formatCents(cents: number): string {
    const sign = cents < 0 ? "-" : "";
    const abs = Math.abs(cents);
    const whole = WHOLE.format(Math.floor(abs / 100));
    const rest = String(abs % 100).padStart(2, "0");
    return `${sign}${whole}.${rest}`;
}

function cell(tag: "th" | "td", text: string, right: boolean): HTMLTableCellElement {
    const element = document.createElement(tag);
    element.textContent = text;
    if (right) {
        element.style.textAlign = "right";
    }
    return element;
}

function headerRow(labels: Labels): HTMLTableRowElement {
    const row = document.createElement("tr");
    for (const [text, right] of [
        [labels.bucket, false],
        [labels.count, true],
        [labels.total, true],
    ] as const) {
        const head = cell("th", text, right);
        head.scope = "col";
        row.appendChild(head);
    }
    return row;
}

function bucketRow(bucket: Bucket): HTMLTableRowElement {
    const row = document.createElement("tr");
    const head = cell("th", bucket.label, false);
    head.scope = "row";
    row.append(head, cell("td", String(bucket.count), true), cell("td", formatCents(bucket.totalCents), true));
    return row;
}

export function renderMessage(container: HTMLElement, text: string): void {
    const message = document.createElement("p");
    message.setAttribute("role", "status");
    message.textContent = text;
    container.replaceChildren(message);
}

export function render(
    container: HTMLElement,
    buckets: readonly Bucket[],
    labels: Labels,
    skipped = 0,
): void {
    if (buckets.every((b) => b.count === 0)) {
        renderMessage(container, labels.empty);
    } else {
        const table = document.createElement("table");
        const caption = document.createElement("caption");
        caption.textContent = labels.title;
        const head = document.createElement("thead");
        head.appendChild(headerRow(labels));
        const body = document.createElement("tbody");
        body.append(...buckets.map(bucketRow));
        table.append(caption, head, body);
        container.replaceChildren(table);
    }
    if (skipped > 0) {
        const note = document.createElement("p");
        note.textContent = `${labels.skipped}: ${skipped}`;
        container.appendChild(note);
    }
}
