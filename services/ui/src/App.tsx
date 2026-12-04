import { Compass, MapPinOff } from 'lucide-react';
import { Link, Navigate, Route, Routes } from 'react-router';

import { Layout, RequireAuth } from './components/Layout';
import { Empty } from './components/States';
import { AuthPage } from './pages/AuthPage';
import { ComparePage } from './pages/ComparePage';
import { DiscoverPage } from './pages/DiscoverPage';
import { HistoryPage } from './pages/HistoryPage';
import { IdeaPage } from './pages/IdeaPage';
import { ProfilePage } from './pages/ProfilePage';
import { TracePage } from './pages/TracePage';
import { ValidatePage } from './pages/ValidatePage';

function NotFound() {
  return (
    <div className="not-found">
      <Empty title="Page not found." icon={<MapPinOff size={22} />}>
        <p>The address may be mistyped, or the page has moved.</p>
        <Link className="btn primary" to="/discover">
          <Compass size={16} />
          Go to Discover
        </Link>
      </Empty>
    </div>
  );
}

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/login" element={<AuthPage key="login" mode="login" />} />
        <Route path="/register" element={<AuthPage key="register" mode="register" />} />
        <Route element={<RequireAuth />}>
          <Route path="/" element={<Navigate to="/discover" replace />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/discover" element={<DiscoverPage />} />
          <Route path="/validate" element={<ValidatePage />} />
          <Route path="/ideas/:ideaId" element={<IdeaPage />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/compare" element={<ComparePage />} />
          <Route path="/runs/:runId/trace" element={<TracePage />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
