import { useState } from "react";
import { LoaderCircle } from "lucide-react";

import ActionOrbitShowcase from "../components/ActionOrbitShowcase";
import {
  loginUser,
  registerUser,
  setStoredToken,
  type User,
} from "../services/api";

interface Props {
  onAuthenticated: (user: User) => void;
}

function Login({ onAuthenticated }: Props) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const res =
        mode === "register"
          ? await registerUser({
              email: email.trim(),
              full_name: fullName.trim(),
              password,
            })
          : await loginUser({ email: email.trim(), password });

      setStoredToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err: any) {
      setError(
        err.response?.data?.detail || "Authentication failed. Please try again."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-page">
      <div className="auth-shell">
        <ActionOrbitShowcase />

        <div className="auth-card">
          <h1>{mode === "login" ? "Sign in" : "Create account"}</h1>
          <p className="muted-text">
            {mode === "login"
              ? "Sign in to review meetings, approve tasks, and execute issues."
              : "The first account created automatically becomes an Admin."}
          </p>

          <form onSubmit={handleSubmit} className="auth-form">
            {mode === "register" && (
              <>
                <label className="field-label">Full Name</label>
                <input
                  className="text-input"
                  type="text"
                  required
                  placeholder="Jane Doe"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </>
            )}

            <label className="field-label">Email</label>
            <input
              className="text-input"
              type="email"
              required
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />

            <label className="field-label">Password</label>
            <input
              className="text-input"
              type="password"
              required
              minLength={mode === "register" ? 8 : 1}
              placeholder={
                mode === "register" ? "At least 8 characters" : "Password"
              }
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />

            {error && <p className="error-text">{error}</p>}

            <button className="primary-btn" type="submit" disabled={loading}>
              {loading && <LoaderCircle className="spin" size={16} />}
              {mode === "login" ? "Sign In" : "Create Account"}
            </button>
          </form>

          <button
            type="button"
            className="link-btn"
            onClick={() => {
              setError("");
              setMode(mode === "login" ? "register" : "login");
            }}
          >
            {mode === "login"
              ? "Need an account? Register"
              : "Already have an account? Sign in"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default Login;
