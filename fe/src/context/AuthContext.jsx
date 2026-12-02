import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import * as authApi from '../api/authApi'
import { refreshOnce, setAccessToken, setOnAuthExpired } from '../api/client'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [isLoading, setIsLoading] = useState(true)

  const clearAuth = useCallback(() => {
    setAccessToken(null)
    setUser(null)
  }, [])

  useEffect(() => {
    setOnAuthExpired(clearAuth)
  }, [clearAuth])

  useEffect(() => {
    let mounted = true
    refreshOnce()
      .then(({ data }) => {
        if (!mounted) return
        setAccessToken(data.access_token)
        setUser(data.user)
      })
      .catch(() => {
        if (!mounted) return
        clearAuth()
      })
      .finally(() => {
        if (mounted) setIsLoading(false)
      })
    return () => {
      mounted = false
    }
  }, [clearAuth])

  const loginWithCredentials = useCallback(async (email, password) => {
    const { data } = await authApi.login({ email, password })
    setAccessToken(data.access_token)
    setUser(data.user)
    return data.user
  }, [])

  // everywhere=true (chỉ phiên SSO): chuyển trình duyệt tới /connect/logout của IAM để kết thúc phiên IAM
  // ở mọi ứng dụng; IAM đưa người dùng về /login (post_logout_redirect_uri đã đăng ký).
  const logout = useCallback(
    async ({ everywhere = false } = {}) => {
      let logoutUrl = null
      try {
        const { data } = await authApi.logout(everywhere)
        logoutUrl = data?.logout_url
      } finally {
        clearAuth()
      }
      if (logoutUrl) {
        window.location.assign(logoutUrl)
        return true
      }
      return false
    },
    [clearAuth],
  )

  return (
    <AuthContext.Provider value={{ user, isLoading, loginWithCredentials, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth phải được dùng bên trong AuthProvider')
  return ctx
}
