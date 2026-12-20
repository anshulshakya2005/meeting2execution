import { NavLink } from "react-router-dom";
import {
  Brain,
  CalendarDays,
  LayoutDashboard,
  LogOut,
  UploadCloud,
  Workflow,
  Zap,
} from "lucide-react";

import type { User } from "../services/api";

interface Props {
  user: User;
  onLogout: () => void;
}

function Navbar({ user, onLogout }: Props) {
  return (
    <header className="top-navbar">
      <div className="top-navbar-inner">
        <NavLink to="/" className="brand top-brand">
          <span className="brand-icon-wrap">
            <Zap size={16} />
          </span>
          <span className="brand-name">Meeting2Execution</span>
        </NavLink>

        <nav className="top-nav-links" aria-label="Main navigation">
          <NavLink to="/" end className="nav-link">
            <LayoutDashboard size={15} />
            <span>Dashboard</span>
          </NavLink>

          <NavLink to="/projects" className="nav-link">
            <Brain size={15} />
            <span>Project Memory</span>
          </NavLink>

          <NavLink to="/executions" className="nav-link">
            <Workflow size={15} />
            <span>Integrations</span>
          </NavLink>

          <NavLink to="/meetings" className="nav-link">
            <CalendarDays size={15} />
            <span>All Meetings</span>
          </NavLink>

          <NavLink to="/upload" className="nav-link nav-link-cta">
            <UploadCloud size={15} />
            <span>Upload Meeting</span>
          </NavLink>
        </nav>

        <div className="top-nav-user">
          <div className="top-user-meta">
            <strong>{user.full_name}</strong>
            <span className={`role-pill role-${user.role}`}>{user.role}</span>
          </div>
          <button
            type="button"
            className="logout-btn top-logout-btn"
            onClick={onLogout}
            title={`Sign out (${user.email})`}
          >
            <LogOut size={14} />
            <span>Sign out</span>
          </button>
        </div>
      </div>
    </header>
  );
}

export default Navbar;
