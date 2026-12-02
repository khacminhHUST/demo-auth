import { apiClient } from './client'

export const register = (data) => apiClient.post('/auth/register', data)
export const verifyEmail = (data) => apiClient.post('/auth/verify-email', data)
export const resendCode = (data) => apiClient.post('/auth/resend-code', data)
export const login = (data) => apiClient.post('/auth/login', data)
export const refresh = () => apiClient.post('/auth/refresh')
// ssoEverywhere=true: backend trả logout_url (/connect/logout của Hicas IAM) để đăng xuất mọi ứng dụng
export const logout = (ssoEverywhere = false) =>
  apiClient.post('/auth/logout', null, { params: ssoEverywhere ? { sso_everywhere: true } : {} })
export const me = () => apiClient.get('/auth/me')
export const forgotPassword = (data) => apiClient.post('/password/forgot', data)
export const resetPassword = (data) => apiClient.post('/password/reset', data)
export const changePassword = (data) => apiClient.post('/password/change', data)

// Hicas IAM SSO — đăng nhập là điều hướng toàn trang tới backend (BFF), không gọi bằng XHR
export const SSO_LOGIN_URL = '/auth/sso/login'
export const ssoStatus = () => apiClient.get('/auth/sso/status')
export const ssoContext = () => apiClient.get('/auth/sso/context')
export const ssoSetProject = (projectId) => apiClient.post('/auth/sso/project', { project_id: projectId || null })
export const ssoEvents = () => apiClient.get('/auth/sso/events')
