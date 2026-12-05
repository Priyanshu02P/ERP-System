import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api, registerAuthHooks, setCsrfToken } from '../api';

const AuthCtx = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [sandboxExpiredModal, setSandboxExpiredModal] = useState(false);

  const refreshMe = useCallback(async () => {
    try {
      const me = await api('/auth/me');
      setCsrfToken(me.csrf_token);
      // Keep the same object when nothing changed, so consumers don't re-render
      // (and re-trigger data loads) on every /auth/me refresh.
      setUser(prev => (JSON.stringify(prev) === JSON.stringify(me) ? prev : me));
      return me;
    } catch (err) {
      setCsrfToken('');
      setUser(null);
      return null;
    } finally {
      setAuthLoading(false);
    }
  }, []);

  useEffect(() => {
    registerAuthHooks({
      onUnauthorized: () => {
        setCsrfToken('');
        setUser(null);
      },
      onPasswordChangeRequired: () => {
        setUser(prev => (prev ? { ...prev, must_change_password: true } : prev));
      },
      onSandboxExpired: () => {
        setSandboxExpiredModal(true);
      },
    });
    refreshMe();
  }, [refreshMe]);

  const login = useCallback(async (username, password) => {
    const res = await api('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    setCsrfToken(res.csrf_token);
    return refreshMe();
  }, [refreshMe]);

  const logout = useCallback(async () => {
    try {
      await api('/auth/logout', { method: 'POST' });
    } catch (e) {
      // ignore if already expired
    }
    setCsrfToken('');
    setUser(null);
    setSandboxExpiredModal(false);
  }, []);

  const changePassword = useCallback(async (currentPassword, newPassword) => {
    await api('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
    await refreshMe();
  }, [refreshMe]);

  const startSandbox = useCallback(async () => {
    const sb = await api('/auth/sandbox/start', { method: 'POST' });
    setSandboxExpiredModal(false);
    setUser(prev => (prev ? { ...prev, sandbox: sb } : prev));
    return sb;
  }, []);

  const resetSandbox = useCallback(async () => {
    const sb = await api('/auth/sandbox/reset', { method: 'POST' });
    setSandboxExpiredModal(false);
    setUser(prev => (prev ? { ...prev, sandbox: sb } : prev));
    return sb;
  }, []);

  // Key the sets on the *content* of permissions/roles, not on the user object.
  // Otherwise every setUser() creates a new hasPerm -> new loaders -> new init
  // -> the "load everything" effect fires again.
  const permKey = (user?.permissions || []).slice().sort().join('|');
  const roleKey = (user?.roles || []).slice().sort().join('|');
  const permSet = useMemo(() => new Set(permKey ? permKey.split('|') : []), [permKey]);
  const roleSet = useMemo(() => new Set(roleKey ? roleKey.split('|') : []), [roleKey]);

  const hasPerm = useCallback((perm) => permSet.has(perm), [permSet]);
  const hasAnyPerm = useCallback((...perms) => perms.some(p => permSet.has(p)), [permSet]);
  const hasRole = useCallback((role) => roleSet.has(role), [roleSet]);

  const value = {
    user,
    authLoading,
    sandboxExpiredModal,
    setSandboxExpiredModal,
    login,
    logout,
    changePassword,
    refreshMe,
    startSandbox,
    resetSandbox,
    hasPerm,
    hasAnyPerm,
    hasRole,
  };

  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export function useAuth() {
  return useContext(AuthCtx);
}
