import {
  ArrowLeft, Camera, CheckCircle2, CloudUpload, FileText, Image as ImageIcon, Search, ShieldCheck, Sparkles, Trash2, Upload,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiFailure, api, createClaim, type NewClaimFields } from "../api/client";
import type { SampleInfo } from "../api/types";
import carThumb from "../assets/car-800.webp";
import CameraCapture from "../components/CameraCapture";
import PageHero, { HeroBadge } from "../design/PageHero";
import Stepper from "../design/Stepper";
import { DocCheck, Shield } from "../design/illustrations";
import { ChipButton, InfoBanner, PrimaryButton, SecondaryButton } from "../design/primitives";

// Mirrors the backend limits (backend/app/config.py + infra/security.py ALLOWED)
const MAX_FILE = 10 * 1024 * 1024;
const MAX_TOTAL = 30 * 1024 * 1024;
const MAX_FILES = 10;
const ALLOWED = [".png", ".jpg", ".jpeg", ".webp", ".svg", ".pdf", ".txt"];

interface Picked { id: string; file: File; preview: string | null; error: string | null; serverError?: string }

const extOf = (n: string) => (n.includes(".") ? "." + n.split(".").pop()!.toLowerCase() : "");
const today = () => new Date().toISOString().slice(0, 10);
const isImage = (f: File) => [".png", ".jpg", ".jpeg", ".webp", ".svg"].includes(extOf(f.name));

function validate(list: Picked[]): Picked[] {
  let total = 0;
  return list.map((p, i) => {
    total += p.file.size;
    let error: string | null = null;
    if (!ALLOWED.includes(extOf(p.file.name))) error = "File type not allowed";
    else if (p.file.size > MAX_FILE) error = "Larger than 10 MB";
    else if (p.file.size === 0) error = "Empty file";
    else if (total > MAX_TOTAL) error = "Total upload over 30 MB";
    else if (i >= MAX_FILES) error = "Max 10 files";
    return { ...p, error };
  });
}

/** Chip label for a demo sample: its neutral title, minus "claim"; the sample number when two titles collide. */
function demoLabels(samples: SampleInfo[]): Record<string, string> {
  const short = (s: SampleInfo) => s.title.replace(/^(\w[\w ]*?) claim,/, "$1,");
  const counts = new Map<string, number>();
  samples.forEach((s) => counts.set(short(s), (counts.get(short(s)) ?? 0) + 1));
  return Object.fromEntries(samples.map((s) => [s.sample_id, counts.get(short(s))! > 1 ? `${short(s)} · ${s.sample_id.split("-").pop()}` : short(s)]));
}

const NEXT_STEPS = [
  { Icon: CloudUpload, text: "We review your documents", tone: "text-royal" },
  { Icon: Search, text: "Our AI analyzes the claim", tone: "text-royal" },
  { Icon: CheckCircle2, text: "You get a clear decision", tone: "text-white fill-ok-icon" },
];

export default function NewClaim() {
  const nav = useNavigate();
  const [step, setStep] = useState<1 | 2>(1);
  const [files, setFiles] = useState<Picked[]>([]);
  const [drag, setDrag] = useState(false);
  const [camera, setCamera] = useState(false);
  const [fields, setFields] = useState<NewClaimFields>({
    policy_id: "", incident_date: "", incident_type: "collision", description: "", claimed_amount_eur: "", language: "en",
  });
  const [touched, setTouched] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [samples, setSamples] = useState<SampleInfo[]>([]);
  const [demoBusy, setDemoBusy] = useState<string | null>(null);
  const browse = useRef<HTMLInputElement>(null);
  const capture = useRef<HTMLInputElement>(null);
  const firstField = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.samples().then(setSamples).catch(() => setSamples([]));
  }, []);
  useEffect(() => () => files.forEach((f) => f.preview && URL.revokeObjectURL(f.preview)), []); // eslint-disable-line
  useEffect(() => { if (step === 2) firstField.current?.focus(); }, [step]);

  const add = (list: FileList | File[] | null) => {
    if (!list) return;
    const next = Array.from(list).map((file) => ({
      id: `${file.name}-${file.size}-${Math.random().toString(36).slice(2, 7)}`,
      file, preview: isImage(file) ? URL.createObjectURL(file) : null, error: null,
    }));
    setFiles((cur) => validate([...cur, ...next]));
  };
  const remove = (id: string) => setFiles((cur) => validate(cur.filter((f) => f.id !== id)));

  const fieldErrors = useMemo(() => {
    const e: Partial<Record<keyof NewClaimFields, string>> = {};
    if (!fields.policy_id.trim()) e.policy_id = "Policy number is required";
    else if (fields.policy_id.length > 64) e.policy_id = "Too long";
    if (!fields.incident_date) e.incident_date = "Incident date is required";
    else if (fields.incident_date > today()) e.incident_date = "The date cannot be in the future";
    if (fields.description.trim().length < 3) e.description = "Describe what happened (min. 3 characters)";
    else if (fields.description.length > 2000) e.description = "Max 2000 characters";
    if (fields.claimed_amount_eur) {
      const n = Number(fields.claimed_amount_eur);
      if (!Number.isFinite(n) || n < 0 || n > 1_000_000) e.claimed_amount_eur = "Enter an amount between 0 and 1,000,000";
    }
    return e;
  }, [fields]);

  const fileProblems = files.some((f) => f.error);
  const canSubmit = !Object.keys(fieldErrors).length && !fileProblems && progress === null;
  const labels = useMemo(() => demoLabels(samples), [samples]);

  const openCamera = () => {
    const coarse = window.matchMedia?.("(pointer: coarse)").matches;
    if (!coarse && "mediaDevices" in navigator) setCamera(true);
    else capture.current?.click();
  };

  const submit = async () => {
    setTouched(true);
    setSubmitError(null);
    if (!canSubmit) return;
    setProgress(0);
    try {
      const res = await createClaim(fields, files.map((f) => f.file), setProgress);
      nav(`/claim/${res.claim_id}/processing`);
    } catch (e) {
      setProgress(null);
      if (e instanceof ApiFailure) {
        setSubmitError(e.body.message);
        if (e.body.details?.length) {
          setFiles((cur) => cur.map((f) => {
            const d = e.body.details.find((x) => x.file && f.file.name.endsWith(x.file));
            return d ? { ...f, serverError: d.message } : f;
          }));
          setStep(1);
        }
      } else setSubmitError("Upload failed.");
    }
  };

  const runDemo = async (id: string) => {
    setDemoBusy(id);
    try {
      const r = await api.runSample(id);
      nav(`/claim/${r.claim_id}/processing`);
    } catch (e) {
      setSubmitError((e as Error).message);
      setDemoBusy(null);
    }
  };

  const set = (k: keyof NewClaimFields) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setFields((f) => ({ ...f, [k]: e.target.value }));
  const err = (k: keyof NewClaimFields) => touched && fieldErrors[k]
    ? <p id={`${k}-err`} className="mt-1 text-xs font-medium text-bad">{fieldErrors[k]}</p> : null;
  const aria = (k: keyof NewClaimFields) => (touched && fieldErrors[k] ? { "aria-invalid": true, "aria-describedby": `${k}-err` } : {});

  return (
    <div>
      <PageHero
        badge={<HeroBadge icon={<ShieldCheck className="h-6 w-6 fill-ok-icon text-white" aria-hidden />}>Fast · Secure · Reliable</HeroBadge>}
        title="Start Your Claim"
        subtitle={<>Upload your documents and tell us what happened.<br className="hidden sm:inline" /> We’ll take care of the rest.</>}
        overlay={<Shield className="absolute -top-6 right-[10%] hidden w-24 drop-shadow-xl md:block lg:-top-12 lg:w-28" />}
      />

      <section className="card relative grid lg:grid-cols-[minmax(0,1fr)_420px]">
        {/* main column */}
        <div className="p-5 sm:p-8 lg:pr-10">
          <Stepper
            inline
            steps={[
              { key: "docs", label: "Your Documents", state: step === 1 ? "active" : "done" },
              { key: "what", label: "What Happened", state: step === 2 ? "active" : "pending" },
            ]}
            onSelect={(k) => k === "docs" && setStep(1)}
          />

          {step === 1 ? (
            <div className="mt-7">
              <div
                onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); }}
                onClick={() => browse.current?.click()}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); browse.current?.click(); } }}
                role="button"
                tabIndex={0}
                aria-label="Upload your documents: drag and drop files here, or press Enter to browse"
                className={`flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed px-5 py-8 text-center transition ${drag ? "border-royal bg-sky-tint" : "border-royal/30 bg-white/60 hover:border-royal/60 hover:bg-sky-tint/50"}`}
              >
                <CloudUpload className="h-16 w-16 text-royal" strokeWidth={1.7} aria-hidden />
                <p className="mt-2 text-[24px] font-bold text-navy">Upload Your Documents</p>
                <p className="mt-1 text-[17px] text-navy-soft">Drag and drop your files here, or click to browse</p>
                <div className="mt-4 flex flex-wrap justify-center gap-2.5">
                  <span className="chip"><ImageIcon className="h-[18px] w-[18px] text-royal" aria-hidden /> Photos (JPG, PNG, WEBP, SVG)</span>
                  <span className="chip"><FileText className="h-[18px] w-[18px] text-royal" aria-hidden /> Documents (PDF, TXT)</span>
                  <span className="chip"><Upload className="h-[18px] w-[18px] text-royal" aria-hidden /> Max 10 MB per file</span>
                </div>
                <input ref={browse} type="file" multiple hidden accept={ALLOWED.join(",")} onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
              </div>

              <div className="mt-5 flex flex-wrap items-end justify-between gap-4">
                <div>
                  <p className="text-[17px] font-bold text-navy">Examples</p>
                  <div className="mt-2 flex flex-wrap gap-2.5">
                    <span className="chip py-1.5 pl-1.5 text-[15px]">
                      <img src={carThumb} alt="" width={40} height={28} className="h-7 w-10 rounded-md bg-white object-cover" loading="lazy" />
                      Photos of the damage
                    </span>
                    <span className="chip text-[15px]"><FileText className="h-5 w-5 text-royal" aria-hidden /> Repair estimate (PDF, TXT, or a photo)</span>
                  </div>
                </div>
                <SecondaryButton type="button" onClick={openCamera} icon={<Camera className="h-5 w-5 text-royal" aria-hidden />}>Take a photo</SecondaryButton>
                <input ref={capture} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
              </div>

              {files.length > 0 && (
                <ul className="mt-5 grid gap-3 sm:grid-cols-2" aria-label="Selected files">
                  {files.map((f) => {
                    const problem = f.error ?? f.serverError;
                    return (
                      <li key={f.id} className={`flex items-center gap-3 rounded-2xl p-2.5 ring-1 motion-safe:animate-fade-up ${problem ? "bg-rose-50 ring-rose-200" : "bg-sky-tint/70 ring-line/60"}`}>
                        {f.preview ? (
                          <img src={f.preview} alt={`Preview of ${f.file.name}`} className="h-14 w-14 rounded-xl bg-white object-cover ring-1 ring-line" />
                        ) : (
                          <span className="flex h-14 w-14 items-center justify-center rounded-xl bg-white ring-1 ring-line"><FileText className="h-6 w-6 text-royal" aria-hidden /></span>
                        )}
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm font-semibold">{f.file.name}</p>
                          <p className="text-xs text-navy-soft">{(f.file.size / 1024).toFixed(0)} KB</p>
                          {problem && <p className="text-xs font-medium text-bad">{problem}</p>}
                        </div>
                        <button type="button" className="btn-ghost" onClick={() => remove(f.id)} aria-label={`Remove ${f.file.name}`}><Trash2 className="h-4 w-4" aria-hidden /></button>
                      </li>
                    );
                  })}
                </ul>
              )}

              <div className="mt-6 flex flex-col gap-4 rounded-2xl bg-sky-tint/90 px-5 py-4 ring-1 ring-line/50">
                <div className="flex items-center gap-4">
                  <Sparkles className="h-8 w-8 shrink-0 fill-royal/15 text-royal" aria-hidden />
                  <div>
                    <p className="text-[17px] font-bold text-navy">No files? Try a demo claim</p>
                    <p className="text-sm text-navy-soft">See how it works with a real example.</p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 sm:pl-12">
                  {samples.length === 0 && <span className="text-sm text-navy-soft">Demo claims are not available right now.</span>}
                  {samples.map((s) => (
                    <ChipButton key={s.sample_id} type="button" onClick={() => runDemo(s.sample_id)} disabled={!!demoBusy} busy={demoBusy === s.sample_id} title={s.title}>
                      {labels[s.sample_id]}
                    </ChipButton>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="mt-7 grid gap-5 sm:grid-cols-2">
              <div>
                <label className="label" htmlFor="policy">Policy number</label>
                <input ref={firstField} id="policy" className="input" placeholder="e.g. POL-SYN-AUTO-001" value={fields.policy_id} onChange={set("policy_id")} maxLength={64} {...aria("policy_id")} />
                <p className="mt-1 text-xs text-navy-soft">Demo policies: POL-SYN-AUTO-001 to POL-SYN-AUTO-004</p>
                {err("policy_id")}
              </div>
              <div>
                <label className="label" htmlFor="date">Incident date</label>
                <input id="date" type="date" className="input" max={today()} value={fields.incident_date} onChange={set("incident_date")} {...aria("incident_date")} />
                {err("incident_date")}
              </div>
              <div>
                <label className="label" htmlFor="type">Incident type</label>
                <select id="type" className="input" value={fields.incident_type} onChange={set("incident_type")}>
                  <option value="collision">Collision</option>
                  <option value="mechanical_failure">Mechanical failure</option>
                  <option value="theft">Theft</option>
                  <option value="glass">Broken glass</option>
                  <option value="other">Other</option>
                </select>
              </div>
              <div>
                <label className="label" htmlFor="amount">Estimated amount (€)</label>
                <input id="amount" type="number" min={0} max={1000000} step="1" className="input" placeholder="e.g. 1850" value={fields.claimed_amount_eur} onChange={set("claimed_amount_eur")} {...aria("claimed_amount_eur")} />
                {err("claimed_amount_eur")}
              </div>
              <div className="sm:col-span-2">
                <label className="label" htmlFor="desc">What happened?</label>
                <textarea id="desc" rows={4} className="input" placeholder="e.g. Lateral impact while parking." value={fields.description} onChange={set("description")} maxLength={2000} {...aria("description")} />
                {err("description")}
              </div>
              <div>
                <label className="label" htmlFor="lang">Letter language</label>
                <select id="lang" className="input" value={fields.language} onChange={set("language")}>
                  <option value="en">English</option>
                  <option value="fr">Français</option>
                </select>
              </div>
              <div className="self-end text-sm text-navy-soft">
                {files.length ? `${files.length} file${files.length > 1 ? "s" : ""} attached.` : "No files attached: you can go back and add photos or an estimate."}
              </div>
            </div>
          )}

          {submitError && <InfoBanner tone="warn" className="mt-5">{submitError}</InfoBanner>}
        </div>

        {/* side panel, inside the same card (mockup 1) */}
        <aside className="border-t border-line/70 p-5 sm:p-8 lg:border-l lg:border-t-0 lg:pl-8">
          <div className="relative overflow-hidden rounded-2xl bg-white p-5 pr-20 ring-1 ring-line/80 shadow-sm">
            <div className="flex items-start gap-3">
              <ShieldCheck className="h-9 w-9 shrink-0 fill-royal text-white" aria-hidden />
              <div>
                <p className="text-[18px] font-bold leading-snug text-navy">Your claim, our priority</p>
                <p className="mt-2 text-body text-navy-soft">Get a clear decision, backed by verified information.</p>
              </div>
            </div>
            <DocCheck className="absolute right-2 top-1/2 h-20 w-20 -translate-y-1/2" />
          </div>

          <p className="mt-7 text-[19px] font-bold text-navy">What happens next?</p>
          <ol className="relative mt-4 space-y-5">
            <span className="absolute left-[21px] top-6 h-[calc(100%-3rem)] w-0.5 bg-line" aria-hidden />
            {NEXT_STEPS.map(({ Icon, text, tone }) => (
              <li key={text} className="relative flex items-center gap-4">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-sky-chip ring-4 ring-white"><Icon className={`h-6 w-6 ${tone}`} aria-hidden /></span>
                <span className="text-[17px] text-navy">{text}</span>
              </li>
            ))}
          </ol>

          <InfoBanner className="mt-7">This process is usually completed within a few minutes.</InfoBanner>
        </aside>
      </section>

      <div className="mt-6 flex flex-col-reverse items-stretch justify-between gap-4 sm:flex-row sm:items-center">
        {step === 2 ? (
          <SecondaryButton type="button" onClick={() => setStep(1)} icon={<ArrowLeft className="h-5 w-5 text-royal" aria-hidden />}>Back to documents</SecondaryButton>
        ) : <span />}
        <div className="flex flex-col items-stretch sm:items-end">
          {progress !== null && (
            <div className="mb-2 h-2 w-full overflow-hidden rounded-full bg-sky-chip sm:w-64" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
              <div className="h-full bg-royal transition-all" style={{ width: `${progress}%` }} />
            </div>
          )}
          {step === 1 ? (
            <PrimaryButton type="button" onClick={() => setStep(2)} disabled={fileProblems}>Continue</PrimaryButton>
          ) : (
            <PrimaryButton type="button" onClick={submit} busy={progress !== null} disabled={progress !== null}>
              {progress !== null ? `Uploading ${progress}%` : "Submit claim"}
            </PrimaryButton>
          )}
          {fileProblems && <p className="mt-1 text-xs font-medium text-bad">Remove the files marked in red first.</p>}
        </div>
      </div>

      {camera && <CameraCapture onClose={() => setCamera(false)} onCapture={(f) => { add([f]); setCamera(false); }} />}
    </div>
  );
}
