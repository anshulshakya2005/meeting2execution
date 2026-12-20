import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import Navbar from "./components/Navbar";
import Dashboard from "./pages/Dashboard";
import Meetings from "./pages/Meetings";
import UploadMeeting from "./pages/UploadMeeting";
import MeetingDetails from "./pages/MeetingDetails";
import Projects from "./pages/Projects";
import Executions from "./pages/Executions";
import Login from "./pages/Login";
import {
  clearStoredToken,
  getCurrentUser,
  getStoredToken,
  type User,
} from "./services/api";

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setChecking(false);
      return;
    }
    getCurrentUser()
      .then((res) => setUser(res.user))
      .catch(() => {
        clearStoredToken();
        setUser(null);
      })
      .finally(() => setChecking(false));
  }, []);

  useEffect(() => {
    const handleExpired = () => setUser(null);
    window.addEventListener("m2e-auth-expired", handleExpired);
    return () => window.removeEventListener("m2e-auth-expired", handleExpired);
  }, []);

  const handleLogout = () => {
    clearStoredToken();
    setUser(null);
  };

  if (checking) {
    return (
      <div className="auth-page">
        <p className="muted-text">Loading workspace...</p>
      </div>
    );
  }

  if (!user) {
    return <Login onAuthenticated={setUser} />;
  }

  return (
    <BrowserRouter>
      <div className="app-layout">
        <Navbar user={user} onLogout={handleLogout} />

        <main className="main-content">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/projects" element={<Projects />} />
            <Route path="/executions" element={<Executions />} />
            <Route path="/meetings" element={<Meetings />} />
            <Route path="/upload" element={<UploadMeeting />} />
            <Route path="/meetings/:id" element={<MeetingDetails />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

export default App;
