import { useState } from "react";

import { api, downloadFile } from "../api/client";
import Notice from "./Notice";

interface ImportError {
  row: number;
  message: string;
}

interface ImportPreview {
  valid: boolean;
  total_rows: number;
  preview: Record<string, string | number | boolean | null>[];
  errors: ImportError[];
}

interface CsvImportPanelProps {
  kind: "products" | "inventory";
  onImported: () => void;
}

const config = {
  products: {
    title: "Import products from CSV",
    description: "Use the template, then preview and validate before the atomic import.",
    endpoint: "/products/import",
    template: "/products/import-template",
    templateName: "wms-product-import-template.csv",
    successText: "Products imported.",
  },
  inventory: {
    title: "Import opening inventory from CSV",
    description:
      "Adds opening balances only. Existing stock keys are rejected; use a stock adjustment instead.",
    endpoint: "/inventory/import",
    template: "/inventory/import-template",
    templateName: "wms-inventory-opening-template.csv",
    successText: "Opening inventory imported.",
  },
} as const;

export default function CsvImportPanel({ kind, onImported }: CsvImportPanelProps) {
  const options = config[kind];
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function chooseFile(nextFile: File | null) {
    setFile(nextFile);
    setPreview(null);
    setError(null);
    setSuccess(null);
  }

  async function previewFile() {
    if (!file) return;
    setBusy(true);
    setPreview(null);
    setError(null);
    setSuccess(null);
    try {
      const body = new FormData();
      body.append("file", file);
      setPreview(
        await api<ImportPreview>(`${options.endpoint}/preview`, {
          method: "POST",
          body,
        }),
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not validate this CSV.");
    } finally {
      setBusy(false);
    }
  }

  async function importFile() {
    if (!file || !preview?.valid) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const body = new FormData();
      body.append("file", file);
      const result = await api<{ created_count: number }>(options.endpoint, {
        method: "POST",
        body,
      });
      setSuccess(`${options.successText} ${result.created_count} rows created.`);
      setFile(null);
      setPreview(null);
      onImported();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Import failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-bold">{options.title}</h2>
          <p className="mt-1 max-w-3xl text-sm text-ink-soft">{options.description}</p>
        </div>
        <button
          type="button"
          className="rounded border border-ink/20 px-3 py-2 text-sm"
          disabled={busy}
          onClick={() => {
            setError(null);
            void downloadFile(options.template, options.templateName).catch((cause: unknown) =>
              setError(cause instanceof Error ? cause.message : "Could not download template."),
            );
          }}
        >
          Download CSV template
        </button>
      </div>
      <div className="mt-4 flex flex-wrap items-end gap-3">
        <label className="text-sm">
          CSV file
          <input
            className="mt-1 block max-w-full text-sm"
            type="file"
            accept=".csv,text/csv"
            disabled={busy}
            onChange={(event) => chooseFile(event.currentTarget.files?.[0] ?? null)}
          />
        </label>
        <button
          type="button"
          className="rounded bg-ink px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          disabled={!file || busy}
          onClick={() => void previewFile()}
        >
          {busy ? "Working…" : "Preview & validate"}
        </button>
        {preview?.valid && (
          <button
            type="button"
            className="rounded border border-ink/20 px-4 py-2 text-sm font-medium disabled:opacity-50"
            disabled={busy}
            onClick={() => void importFile()}
          >
            Import {preview.total_rows} rows
          </button>
        )}
      </div>
      {error && <div className="mt-4"><Notice>{error}</Notice></div>}
      {success && <div className="mt-4"><Notice tone="success">{success}</Notice></div>}
      {preview && (
        <div className="mt-4">
          <Notice tone={preview.valid ? "success" : "info"}>
            {preview.valid
              ? `All ${preview.total_rows} rows passed validation. Review the sample before importing.`
              : `${preview.errors.length} validation error(s); nothing has been imported.`}
          </Notice>
          {!!preview.errors.length && (
            <ul className="mb-4 max-h-48 overflow-auto rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">
              {preview.errors.slice(0, 100).map((item, index) => (
                <li key={`${item.row}-${index}`}>Row {item.row}: {item.message}</li>
              ))}
              {preview.errors.length > 100 && <li>More errors are available by correcting the first 100 and previewing again.</li>}
            </ul>
          )}
          {!!preview.preview.length && (
            <div className="overflow-x-auto rounded border border-ink/10">
              <table className="w-full text-start text-xs">
                <thead className="bg-cream"><tr>
                  {Object.keys(preview.preview[0]).map((key) => (
                    <th className="p-2 font-semibold" key={key}>{key.replaceAll("_", " ")}</th>
                  ))}
                </tr></thead>
                <tbody>
                  {preview.preview.map((row, index) => (
                    <tr className="border-t border-ink/5" key={index}>
                      {Object.values(row).map((value, cellIndex) => (
                        <td className="p-2" key={cellIndex}>{value === null ? "" : String(value)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
