import { NavLink } from "react-router-dom";
import {
  LayoutDashboard,
  CalendarDays,
  PlusCircle,
  Brain,
  Workflow,
  LogOut,
  Zap,
} from "lucide-react";

import type { User } from "../services/api";

interface Props {
  user: User;
  onLogout: () => void;
}

function Navbar({ user, onLogout }: Props) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <Zap size={25} />
        <span>Meeting2Execution</span>
      </div>

      <p className="nav-heading">WORKSPACE</p>

      <NavLink to="/" className="nav-link">
        <LayoutDashboard size={19} />
        Dashboard
      </NavLink>

      <NavLink to="/projects" className="nav-link">
        <Brain size={19} />
        Project Memory
      </NavLink>

      <NavLink to="/executions" className="nav-link">
        <Workflow size={19} />
        Integrations
      </NavLink>

      <NavLink to="/meetings" className="nav-link">
        <CalendarDays size={19} />
        Meetings
      </NavLink>

      <NavLink to="/meetings?upload=true" className="nav-link">
        <PlusCircle size={19} />
        Upload Meeting
      </NavLink>

      <div className="sidebar-bottom">
        <div className="user-info">
          <strong>{user.full_name}</strong>
          <span className={`role-pill role-${user.role}`}>{user.role}</span>
        </div>
        <small>{user.email}</small>
        <button className="logout-btn" onClick={onLogout}>
          <LogOut size={14} /> Sign out
        </button>
      </div>
    </aside>
  );
}

export default Navbar;
