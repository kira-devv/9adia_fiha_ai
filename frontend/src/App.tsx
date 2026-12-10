import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import AgentDetail from "./pages/AgentDetail";
import AgentEval from "./pages/AgentEval";
import AgentQueue from "./pages/AgentQueue";
import ClaimHistory from "./pages/ClaimHistory";
import HowItWorks from "./pages/HowItWorks";
import NewClaim from "./pages/NewClaim";
import Processing from "./pages/Processing";
import Result from "./pages/Result";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/claim/new" replace />} />
        <Route path="/claim/new" element={<NewClaim />} />
        <Route path="/claim/:id/processing" element={<Processing />} />
        <Route path="/claim/:id" element={<Result />} />
        <Route path="/claims" element={<ClaimHistory />} />
        <Route path="/how-it-works" element={<HowItWorks />} />
        <Route path="/agent" element={<AgentQueue />} />
        <Route path="/agent/eval" element={<AgentEval />} />
        <Route path="/agent/:id" element={<AgentDetail />} />
        <Route path="*" element={<Navigate to="/claim/new" replace />} />
      </Route>
    </Routes>
  );
}
