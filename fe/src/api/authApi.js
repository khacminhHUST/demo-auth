import { apiClient } from './client'

// Phiên của app (sau khi đăng nhập Hicas IAM)
export const refresh = () => apiClient.post('/auth/refresh')
// ssoEverywhere=true: backend trả logout_url (/connect/logout của Hicas IAM) để đăng xuất mọi ứng dụng
export const logout = (ssoEverywhere = false) =>
  apiClient.post('/auth/logout', null, { params: ssoEverywhere ? { sso_everywhere: true } : {} })
export const me = () => apiClient.get('/auth/me')

// Hicas IAM SSO — đăng nhập là điều hướng toàn trang tới backend (BFF), không gọi bằng XHR
export const SSO_LOGIN_URL = '/auth/sso/login'
export const ssoStatus = () => apiClient.get('/auth/sso/status')
export const ssoContext = () => apiClient.get('/auth/sso/context')
export const ssoSetProject = (projectId) => apiClient.post('/auth/sso/project', { project_id: projectId || null })
export const ssoEvents = () => apiClient.get('/auth/sso/events')
