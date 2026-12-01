import { HashRouter, Route, Routes } from "react-router-dom";
import { AuthGate } from "./components/AuthGate";
import { ContextMenuProvider } from "./components/ContextMenu";
import { Layout } from "./components/Layout";
import { LiveProvider } from "./lib/live";
import { SettingsProvider } from "./lib/settings";
import { ToastProvider } from "./lib/toast";
import { Dashboard } from "./pages/Dashboard";
import { Knowledge } from "./pages/Knowledge";
import { LiveFeed } from "./pages/LiveFeed";
import { Messages } from "./pages/Messages";
import { Model } from "./pages/Model";
import { Limits } from "./pages/Limits";
import { Links } from "./pages/Links";
import { MapPage } from "./pages/MapPage";
import { Nodes } from "./pages/Nodes";
import { Telemetry } from "./pages/Telemetry";
import { Traceroute } from "./pages/Traceroute";
import { Trends } from "./pages/Trends";
import { Radio } from "./pages/Radio";
import { RadioSettings } from "./pages/RadioSettings";
import { SettingsPage } from "./pages/SettingsPage";
import { Wizard } from "./pages/Wizard";

export default function App() {
  return (
    <ToastProvider>
      <AuthGate>
      <SettingsProvider>
        <LiveProvider>
          <ContextMenuProvider>
          <HashRouter>
            <Routes>
              <Route element={<Layout />}>
                <Route index element={<Dashboard />} />
                <Route path="feed" element={<LiveFeed />} />
                <Route path="knowledge" element={<Knowledge />} />
                <Route path="model" element={<Model />} />
                <Route path="radio" element={<Radio />} />
                <Route path="radio/settings" element={<RadioSettings />} />
                <Route path="limits" element={<Limits />} />
                <Route path="messages" element={<Messages />} />
                <Route path="messages/:id" element={<Messages />} />
                <Route path="nodes" element={<Nodes />} />
                <Route path="nodes/:id" element={<Nodes />} />
                <Route path="map" element={<MapPage />} />
                <Route path="traceroute" element={<Traceroute />} />
                <Route path="links" element={<Links />} />
                <Route path="telemetry" element={<Telemetry />} />
                <Route path="trends" element={<Trends />} />
                <Route path="settings" element={<SettingsPage />} />
                <Route path="setup" element={<Wizard />} />
              </Route>
            </Routes>
          </HashRouter>
          </ContextMenuProvider>
        </LiveProvider>
      </SettingsProvider>
      </AuthGate>
    </ToastProvider>
  );
}
