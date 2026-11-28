import {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import api, { REFRESH_TOKEN_KEY, TOKEN_KEY } from "@/lib/api";
import type {
  User,
  AuthTokens,
  LoginRequest,
  RegisterRequest,
} from "@/types";

interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (data: LoginRequest) => Promise<void>;
  register: (data: RegisterRequest) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);


function storeTokens(tokens: AuthTokens) {
  localStorage.setItem(TOKEN_KEY, tokens.access_token);
  localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
}

function clearTokens() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(REFRESH_TOKEN_KEY);
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const queryClient = useQueryClient();

  const fetchUser = useCallback(async () => {
    const token = localStorage.getItem(TOKEN_KEY);
    if (!token) {
      setIsLoading(false);
      return;
    }
    try {
      const response = await api.get<User>("/auth/me");
      setUser(response.data);
    } catch {
      clearTokens();
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchUser();
  }, [fetchUser]);

  const startSession = useCallback(
    async (tokens: AuthTokens) => {
      queryClient.clear();
      storeTokens(tokens);
      const userResponse = await api.get<User>("/auth/me");
      setUser(userResponse.data);
    },
    [queryClient],
  );

  const login = useCallback(
    async (data: LoginRequest) => {
      const response = await api.post<AuthTokens>("/auth/login", data);
      await startSession(response.data);
    },
    [startSession],
  );

  const register = useCallback(
    async (data: RegisterRequest) => {
      const response = await api.post<AuthTokens>("/auth/register", data);
      await startSession(response.data);
    },
    [startSession],
  );

  const logout = useCallback(() => {
    clearTokens();
    queryClient.clear();
    setUser(null);
  }, [queryClient]);

  const value: AuthContextValue = {
    user,
    isAuthenticated: !!user,
    isLoading,
    login,
    register,
    logout,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
