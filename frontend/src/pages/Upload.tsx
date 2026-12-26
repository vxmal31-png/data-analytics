import { useRef, useState, type DragEvent } from "react";
import { AlertTriangle, CheckCircle2, FileUp, UploadCloud } from "lucide-react";
import { importCsv, previewCsv, type UploadPreview, type UploadResult } from "../api";

type Props = {
  token: string;
  role: "admin" | "staff";
  onImported: () => void;
};

export function Upload({ token, role, onImported }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<UploadPreview | null>(null);
  const [result, setResult] = useState<UploadResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  function choose(candidate?: File) {
    setError("");
    setPreview(null);
    setResult(null);
    if (!candidate) return;
    if (!candidate.name.toLowerCase().endsWith(".csv")) {
      setError("Choose a CSV file.");
      return;
    }
    if (candidate.size > 10 * 1024 * 1024) {
      setError("CSV files must be 10 MB or smaller.");
      return;
    }
    setFile(candidate);
  }

  async function analyze() {
    if (!file) return;
    setBusy(true);
    setError("");
    setPreview(null);
    try {
      setPreview(await previewCsv(token, file));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to validate CSV");
    } finally {
      setBusy(false);
    }
  }

  async function confirmImport() {
    if (!file) return;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const response = await importCsv(token, file);
      setResult(response);
      setPreview(null);
      setFile(null);
      onImported();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Import failed");
    } finally {
      setBusy(false);
    }
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    choose(event.dataTransfer.files[0]);
  }

  if (role !== "admin") {
    return <div className="empty-panel"><AlertTriangle size={25} /><h2>Administrator access required</h2><p>Staff accounts can view and download data, but only administrators can upload datasets.</p></div>;
  }

  return (
    <div className="upload-layout">
      <section className="panel">
        <div className="section-heading"><div><h2>Upload supermarket CSV</h2><p>Validate and preview the file before MongoDB import.</p></div><FileUp size={20} /></div>
        <div className="drop-zone" onDragOver={(event) => event.preventDefault()} onDrop={drop}>
          <UploadCloud size={28} />
          <h3>Drop a CSV file here</h3>
          <p>Maximum file size: 10 MB</p>
          <button type="button" className="secondary" onClick={() => input.current?.click()} disabled={busy}>Choose CSV</button>
          <input ref={input} type="file" accept=".csv,text/csv" hidden onChange={(event) => choose(event.target.files?.[0])} />
        </div>
        {file && <div className="selected-file"><span><b>{file.name}</b><small>{(file.size / 1024).toFixed(1)} KB</small></span><button type="button" className="secondary" onClick={analyze} disabled={busy}>{busy ? "Validating…" : "Preview and validate"}</button></div>}
        {error && <div className="message error">{error}</div>}
        {result && <div className="message success"><CheckCircle2 size={16} /> Imported {result.newly_imported_details} new records. Skipped {result.skipped_rows} invalid or duplicate records.{result.invalid_rows ? ` ${result.invalid_rows} invalid rows were not imported.` : ""}</div>}
        {preview && (
          <div className="preview">
            <div className="preview-summary">
              <span><b>{preview.source_rows}</b> source rows</span>
              <span><b>{preview.valid_rows}</b> valid rows</span>
              <span><b>{preview.importable_rows}</b> ready to import</span>
              <span><b>{preview.invalid_rows}</b> invalid</span>
              <span><b>{preview.duplicate_rows}</b> duplicate in file</span>
              <span><b>{preview.existing_duplicates}</b> already in MongoDB</span>
            </div>
            <h3>Data preview</h3>
            <div className="table-scroll"><table><thead><tr>{preview.columns.slice(0, 8).map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>{preview.preview.map((row, index) => <tr key={index}>{preview.columns.slice(0, 8).map((column) => <td key={column}>{String(row[column] ?? "—")}</td>)}</tr>)}</tbody></table></div>
            {Object.keys(preview.missing_values).length > 0 && <div className="message error">Missing values: {Object.entries(preview.missing_values).map(([column, count]) => `${column} (${count})`).join(", ")}</div>}
            {preview.invalid_details.length > 0 && <div className="invalid-list"><h3>Invalid records</h3>{preview.invalid_details.map((item) => <div key={`${item.row}-${item.invoice_id}`}><b>Row {item.row}</b><span>{item.invoice_id || "No invoice ID"}: {item.reasons.join(", ")}</span></div>)}</div>}
            <div className="confirm-row"><p>Only valid, non-duplicate records will be added. Existing MongoDB records are preserved.</p><button type="button" className="primary" disabled={busy || preview.importable_rows === 0} onClick={confirmImport}>{busy ? "Importing…" : `Confirm import (${preview.importable_rows} rows)`}</button></div>
          </div>
        )}
      </section>
      <aside className="panel requirements"><h2>Required columns</h2><p>Use the existing supermarket dataset headers.</p>{["Invoice ID", "Branch", "City", "Customer Type", "Gender", "Product Line", "Unit Price", "Quantity", "Tax", "Total", "Date", "Time", "Payment Method", "Rating"].map((column) => <span key={column}><CheckCircle2 size={14} />{column}</span>)}</aside>
    </div>
  );
}
