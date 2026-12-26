import { useState, type FormEvent } from "react";
import { LogOut, ShieldCheck } from "lucide-react";
import { changePassword, type User } from "../api";

type Props = {
  token: string;
  user: User;
  onLogout: () => void;
};

export function Settings({ token, user, onLogout }: Props) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (newPassword !== confirmPassword) {
      setError("New password and confirmation do not match.");
      return;
    }
    setBusy(true);
    try {
      await changePassword(token, currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setNotice("Password changed successfully.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to change password");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="settings-grid">
      <section className="panel"><div className="section-heading"><div><h2>Profile</h2><p>Current authenticated account.</p></div><ShieldCheck size={20} /></div><div className="profile-details"><div><span>Email</span><b>{user.email}</b></div><div><span>Role</span><b className="role-badge">{user.role}</b></div><div><span>Account status</span><b>{user.is_active ? "Active" : "Inactive"}</b></div></div></section>
      <section className="panel"><div className="section-heading"><div><h2>Change password</h2><p>Use at least 12 characters.</p></div></div><form className="settings-form" onSubmit={submit}><label>Current password<input type="password" required autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} /></label><label>New password<input type="password" required minLength={12} autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /></label><label>Confirm new password<input type="password" required minLength={12} autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} /></label>{error && <div className="message error">{error}</div>}{notice && <div className="message success">{notice}</div>}<button className="primary" disabled={busy}>{busy ? "Changing…" : "Change password"}</button></form></section>
      <section className="panel logout-panel"><div><h2>Sign out</h2><p>End this secure session on this device.</p></div><button type="button" className="secondary danger" onClick={onLogout}><LogOut size={16} /> Logout</button></section>
    </div>
  );
}
