import {
  ArrowRight, Calculator, ClipboardList, EyeOff, FileCheck2, FileText, Image as ImageIcon, ListChecks, Mail, Quote,
  ShieldCheck, Upload, UserCheck,
} from "lucide-react";
import { Link } from "react-router-dom";
import PageHero, { HeroBadge } from "../design/PageHero";
import { Card, CardTitle, InfoBanner } from "../design/primitives";

const FLOW = [
  { Icon: Upload, title: "Upload", text: "Photos, a repair estimate and the form." },
  { Icon: ShieldCheck, title: "Security checks", text: "File type, size and content are checked before anything is read." },
  { Icon: ListChecks, title: "5 analysis steps", text: "The same five steps you see while your claim is processed." },
  { Icon: FileCheck2, title: "Decision", text: "Covered, not covered, or sent to a person for review." },
  { Icon: Mail, title: "Letter", text: "A letter explains the decision and cites your policy." },
];

const STEPS = [
  { Icon: ClipboardList, title: "Reading Claim", text: "The form: date, type of incident, what happened." },
  { Icon: ImageIcon, title: "Analyzing Photos", text: "Damage on the photos and the figures of the estimate." },
  { Icon: ShieldCheck, title: "Checking Policy", text: "What your policy covers, its dates and the deductible." },
  { Icon: ListChecks, title: "Verifying Consistency", text: "Do the photos, the estimate and the form agree?" },
  { Icon: FileCheck2, title: "Preparing Result", text: "The decision, checked once more, and your letter." },
];

const GUARANTEES = [
  { Icon: EyeOff, title: "A blind decision-maker", text: "The part that decides only sees the checked facts and the policy clauses, never your raw files." },
  { Icon: Quote, title: "Verified citations", text: "Every reason points to a fact from your file or a clause of your policy. A reason with an unknown reference is rejected." },
  { Icon: Calculator, title: "Amounts computed in code", text: "The payout is the repair estimate minus your deductible, calculated by the program, not written by an AI." },
  { Icon: UserCheck, title: "Doubtful cases go to a person", text: "If something is missing, unclear or contradictory, a claims handler reviews it. Nothing is refused on a doubt." },
];

export default function HowItWorks() {
  return (
    <div>
      <PageHero
        badge={<HeroBadge icon={<ShieldCheck className="h-6 w-6 fill-ok-icon text-white" aria-hidden />}>Clear · Verified · Fair</HeroBadge>}
        title="How It Works"
        subtitle="From your upload to a decision you can check, in a few clear steps."
      />

      <Card className="p-6 sm:p-8">
        <CardTitle>From upload to letter</CardTitle>
        <ol className="mt-6 grid gap-4 md:grid-cols-5">
          {FLOW.map(({ Icon, title, text }, i) => (
            <li key={title} className="relative rounded-2xl bg-sky-tint/80 p-5 ring-1 ring-line/50">
              <span className="flex h-12 w-12 items-center justify-center rounded-full bg-royal text-white shadow-md shadow-blue-600/25"><Icon className="h-6 w-6" aria-hidden /></span>
              <p className="mt-3 text-[17px] font-bold text-navy"><span className="sr-only">Step {i + 1}: </span>{title}</p>
              <p className="mt-1 text-sm text-navy-soft">{text}</p>
              {i < FLOW.length - 1 && <ArrowRight className="absolute -right-4 top-1/2 z-10 hidden h-6 w-6 -translate-y-1/2 text-royal md:block" aria-hidden />}
            </li>
          ))}
        </ol>

        <p className="mt-8 text-[17px] font-bold text-navy">The 5 analysis steps</p>
        <ol className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {STEPS.map(({ Icon, title, text }, i) => (
            <li key={title} className="flex gap-3 rounded-2xl p-3 ring-1 ring-line/70">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border-2 border-royal font-bold text-royal">{i + 1}</span>
              <div>
                <p className="flex items-center gap-1.5 font-semibold text-navy"><Icon className="h-4 w-4 text-royal" aria-hidden />{title}</p>
                <p className="text-sm text-navy-soft">{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </Card>

      <h2 className="mt-10 text-section font-bold text-navy">Our four guarantees</h2>
      <ul className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {GUARANTEES.map(({ Icon, title, text }) => (
          <li key={title} className="card p-6">
            <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-sky-chip text-royal"><Icon className="h-6 w-6" aria-hidden /></span>
            <p className="mt-4 text-[17px] font-bold text-navy">{title}</p>
            <p className="mt-1.5 text-body text-navy-soft">{text}</p>
          </li>
        ))}
      </ul>

      <InfoBanner className="mt-8" icon={<FileText className="mt-0.5 h-5 w-5 shrink-0 text-royal" aria-hidden />}>
        All data in this prototype is synthetic: VeriClaim Mutual is a fictional insurer, and the policies, claims and photos are made up for the demo. Nothing here is a real insurance decision.
      </InfoBanner>

      <div className="mt-8 flex justify-end">
        <Link to="/claim/new" className="btn-primary">Start a claim <ArrowRight className="h-5 w-5" aria-hidden /></Link>
      </div>
    </div>
  );
}
