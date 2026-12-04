import { apiClient } from './client'

export const listUsers = () => apiClient.get('/users')

// Thử quyền thật: mỗi lời gọi do backend hỏi IAM rồi mới trả dữ liệu (403 khi IAM từ chối)
export const myAccess = () => apiClient.get('/access')
export const tryAction = (path) => apiClient.get(`/access/${path}`)
